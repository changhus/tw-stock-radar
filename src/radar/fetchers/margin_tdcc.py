from __future__ import annotations
import csv
import datetime
import io
import json
import re
from pathlib import Path
from typing import Any, Optional
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session
from radar.schemas import (
    DailyMarginRecord,
    MarginSnapshot,
    MarketType,
    TdccSnapshot,
    TdccWeeklyRecord,
)

TWSE_MARGIN_URL = "https://openapi.twse.com.tw/v1/exchangeReport/MI_MARGN"
TPEX_MARGIN_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance"
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
TDCC_OPENDATA_URL = "https://smart.tdcc.com.tw/opendata/getOD.ashx?id=1-5"


def _to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace(",", "").replace("%", "")
    if s in ("", "-", "--", "N/A", "nan", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _to_int(val: Any) -> int:
    f = _to_float(val)
    return int(round(f)) if f is not None else 0


def _norm_date(raw: str) -> str:
    txt = str(raw or "").strip()
    m_ad = re.match(r"^(\d{4})[./-]?(\d{2})[./-]?(\d{2})$", txt)
    if m_ad:
        return f"{int(m_ad.group(1)):04d}-{int(m_ad.group(2)):02d}-{int(m_ad.group(3)):02d}"
    m_roc = re.match(r"^(\d{3})[./-]?(\d{2})[./-]?(\d{2})$", txt)
    if m_roc:
        return f"{int(m_roc.group(1)) + 1911:04d}-{int(m_roc.group(2)):02d}-{int(m_roc.group(3)):02d}"
    return txt


def parse_twse_margin_rows(
    rows: list[dict[str, Any]],
    default_date: str = "",
) -> dict[str, MarginSnapshot]:
    """解析證交所官方 MI_MARGN 每日融資融券資料（單位：張）。"""
    out: dict[str, MarginSnapshot] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): v for k, v in row.items()}
        code = str(cleaned.get("股票代號") or "").strip().upper()
        if not code:
            continue
        m_today = _to_int(cleaned.get("融資今日餘額"))
        m_prev = _to_int(cleaned.get("融資前日餘額"))
        m_limit = _to_int(cleaned.get("融資限額"))
        s_today = _to_int(cleaned.get("融券今日餘額"))
        s_prev = _to_int(cleaned.get("融券前日餘額"))
        offset = _to_int(cleaned.get("資券互抵"))
        m_chg = m_today - m_prev
        s_chg = s_today - s_prev
        util = round(m_today / m_limit * 100.0, 2) if m_limit > 0 else None
        sm_ratio = round(s_today / m_today * 100.0, 2) if m_today > 0 else None
        dt = default_date or datetime.date.today().isoformat()
        rec = DailyMarginRecord(
            date=dt,
            margin_balance=m_today,
            margin_change=m_chg,
            short_balance=s_today,
            short_change=s_chg,
            offset_lots=offset,
        )
        out[code] = MarginSnapshot(
            code=code,
            market="TW",
            latest_date=dt,
            margin_balance=m_today,
            margin_change_1d=m_chg,
            margin_change_5d=None,
            margin_utilization_pct=util,
            short_balance=s_today,
            short_change_1d=s_chg,
            short_change_5d=None,
            short_margin_ratio_pct=sm_ratio,
            daily_records=[rec],
        )
    return out


def parse_tpex_margin_rows(rows: list[dict[str, Any]]) -> dict[str, MarginSnapshot]:
    """解析櫃買中心官方上櫃融資融券資料（單位：張）。"""
    out: dict[str, MarginSnapshot] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): v for k, v in row.items()}
        code = str(cleaned.get("SecuritiesCompanyCode") or "").strip().upper()
        if not code:
            continue
        dt = _norm_date(str(cleaned.get("Date") or ""))
        m_today = _to_int(cleaned.get("MarginPurchaseBalance"))
        m_prev = _to_int(cleaned.get("MarginPurchaseBalancePreviousDay"))
        s_today = _to_int(cleaned.get("ShortSaleBalance"))
        s_prev = _to_int(cleaned.get("ShortSaleBalancePreviousDay"))
        offset = _to_int(cleaned.get("Offsetting"))
        util = _to_float(cleaned.get("MarginPurchaseUtilizationRate"))
        m_chg = m_today - m_prev
        s_chg = s_today - s_prev
        sm_ratio = round(s_today / m_today * 100.0, 2) if m_today > 0 else None
        rec = DailyMarginRecord(
            date=dt,
            margin_balance=m_today,
            margin_change=m_chg,
            short_balance=s_today,
            short_change=s_chg,
            offset_lots=offset,
        )
        out[code] = MarginSnapshot(
            code=code,
            market="TWO",
            latest_date=dt,
            margin_balance=m_today,
            margin_change_1d=m_chg,
            margin_change_5d=None,
            margin_utilization_pct=round(util, 2) if util is not None else None,
            short_balance=s_today,
            short_change_1d=s_chg,
            short_change_5d=None,
            short_margin_ratio_pct=sm_ratio,
            daily_records=[rec],
        )
    return out


def parse_finmind_margin_rows(rows: list[dict[str, Any]]) -> list[DailyMarginRecord]:
    """解析 FinMind TaiwanStockMarginPurchaseShortSale 1 年日歷史紀錄（已實測與官方 0 張誤差）。"""
    out: list[DailyMarginRecord] = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("date"):
            continue
        dt = str(row["date"])[:10]
        m_t = _to_int(row.get("MarginPurchaseTodayBalance"))
        m_y = _to_int(row.get("MarginPurchaseYesterdayBalance"))
        s_t = _to_int(row.get("ShortSaleTodayBalance"))
        s_y = _to_int(row.get("ShortSaleYesterdayBalance"))
        off = _to_int(row.get("OffsetLoanAndShort"))
        out.append(
            DailyMarginRecord(
                date=dt,
                margin_balance=m_t,
                margin_change=m_t - m_y,
                short_balance=s_t,
                short_change=s_t - s_y,
                offset_lots=off,
            )
        )
    out.sort(key=lambda r: r.date)
    return out


def build_reconciled_margin_snapshot(
    code: str,
    market: MarketType,
    official_snap: Optional[MarginSnapshot],
    history_records: list[DailyMarginRecord],
) -> Optional[MarginSnapshot]:
    """合併 1 年日歷史與最新官方融資融券（同日以官方覆蓋），精算 5 日增減與券資比。"""
    by_date: dict[str, DailyMarginRecord] = {r.date: r for r in history_records if r.date}
    if official_snap and official_snap.daily_records:
        off_rec = official_snap.daily_records[-1]
        # 若 FinMind 最新日已有同日期，官方直接覆蓋；若官方缺日期則對齊歷史最新日或原值
        if off_rec.date:
            by_date[off_rec.date] = off_rec
    if not by_date:
        return official_snap

    ordered = [by_date[d] for d in sorted(by_date.keys())]
    latest = ordered[-1]
    tail5 = ordered[-5:]
    m_5d = sum(r.margin_change for r in tail5)
    s_5d = sum(r.short_change for r in tail5)
    sm_ratio = (
        round(latest.short_balance / latest.margin_balance * 100.0, 2)
        if latest.margin_balance > 0
        else None
    )
    util = official_snap.margin_utilization_pct if official_snap else None
    return MarginSnapshot(
        code=code,
        market=market,
        latest_date=latest.date,
        margin_balance=latest.margin_balance,
        margin_change_1d=latest.margin_change,
        margin_change_5d=m_5d,
        margin_utilization_pct=util,
        short_balance=latest.short_balance,
        short_change_1d=latest.short_change,
        short_change_5d=s_5d,
        short_margin_ratio_pct=sm_ratio,
        daily_records=ordered[-252:],
    )


class MarginFetcher:
    """台股官方融資融券雙市場抓取器（TWSE + TPEx 全市場一次快取，自選股可選補齊 1 年日歷史）。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        timeout_sec: int = 15,
        ttl_minutes: int = 60,
    ) -> None:
        self.cache = cache
        self.timeout_sec = timeout_sec
        self.ttl_minutes = ttl_minutes
        self._tw_map: Optional[dict[str, MarginSnapshot]] = None
        self._two_map: Optional[dict[str, MarginSnapshot]] = None

    def _get_json(self, cache_key: str, url: str, params: Optional[dict[str, str]] = None, ttl: Optional[int] = None) -> Any:
        if self.cache is not None:
            cached = self.cache.get(cache_key, ttl_minutes=ttl or self.ttl_minutes)
            if cached is not None:
                return cached
        session = create_tw_session()
        try:
            resp = session.get(url, params=params, timeout=self.timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            if self.cache is not None:
                self.cache.set(cache_key, data)
            return data
        except Exception:
            return None

    def _ensure_official(self, ref_date: str = "") -> None:
        if self._two_map is None:
            raw_two = self._get_json("margin_tpex_daily", TPEX_MARGIN_URL)
            if isinstance(raw_two, list):
                parsed_two = parse_tpex_margin_rows(raw_two)
                if parsed_two:
                    self._two_map = parsed_two
                    self._two_ok = True
                else:
                    self._two_ok = False
            else:
                # STK-02 R-02: failure must NOT lock _two_map={} permanently; leave None so subsequent calls can retry
                self._two_ok = False
        # 用上櫃官方最新交易日作為上市 MI_MARGN（無日期欄）之基準日
        inferred_date = ref_date
        if not inferred_date and self._two_map:
            sample = next(iter(self._two_map.values()))
            inferred_date = sample.latest_date
        if self._tw_map is None:
            raw_tw = self._get_json("margin_twse_daily", TWSE_MARGIN_URL)
            if isinstance(raw_tw, list):
                parsed_tw = parse_twse_margin_rows(raw_tw, default_date=inferred_date)
                if parsed_tw:
                    self._tw_map = parsed_tw
                    self._tw_ok = True
                else:
                    self._tw_ok = False
            else:
                self._tw_ok = False

    def get_health_status(self) -> str:
        """Return per-market completeness for official margin fetch ('ok' | 'partial(...)' | 'unavailable')."""
        tw_ok = bool(getattr(self, "_tw_ok", self._tw_map is not None and bool(self._tw_map)))
        two_ok = bool(getattr(self, "_two_ok", self._two_map is not None and bool(self._two_map)))
        if tw_ok and two_ok:
            return "ok"
        if tw_ok:
            return "partial(missing=TPEx)"
        if two_ok:
            return "partial(missing=TWSE)"
        return "unavailable"

    def get_tw_margin_lots(self, ref_date: str = "") -> dict[str, int]:
        """上市每檔融資今日餘額（張）{code: lots}，供全市場融資維持率估算的
        分子使用（每檔餘額張數 × 1000 × 當日收盤價之總和 ÷ 融資餘額金額）。
        資料來自 TWSE MI_MARGN 官方表（與 get_for_stock 共用快取）；抓不到時
        回傳空 dict，呼叫端須顯示「資料不足」，絕不編數字。"""
        self._ensure_official(ref_date=ref_date)
        return {
            code: int(snap.margin_balance or 0)
            for code, snap in (self._tw_map or {}).items()
            if snap.margin_balance
        }

    def get_full_market_margin_map(self, ref_date: str = "") -> dict[str, MarginSnapshot]:
        """回傳全市場上市＋上櫃最新官方融資快照 {code: MarginSnapshot}（共用快取，零額外 API 請求）。"""
        self._ensure_official(ref_date=ref_date)
        merged: dict[str, MarginSnapshot] = {}
        merged.update(self._two_map or {})
        merged.update(self._tw_map or {})
        return merged

    def get_margin_5d_change_pct_map(self, ref_date: str = "") -> dict[str, float]:
        """運用磁碟滾動歷史快照（近 5~9 日曆天）估算全市場個股融資餘額 5 日增幅（%）。

        每日將今日全市場餘額快照存一份 `margin_bal_snap_YYYY-MM-DD`，並與 5~9 日曆天前
        最近的歷史快照比對；若無歷史基準則回傳空值（絕不編造）。
        """
        from radar.fetchers.tw_calendar import latest_tw_trading_day, subtract_tw_trading_days

        full_map = self.get_full_market_margin_map(ref_date=ref_date)
        # STK-04 R-07: key snapshot by actual margin latest_date when available, keep zero-balance entries, use trading-day lookback
        actual_dates = [s.latest_date[:10] for s in full_map.values() if s.latest_date]
        today_str = (max(actual_dates) if actual_dates else (ref_date or latest_tw_trading_day(datetime.date.today()).isoformat()))[:10]
        cur_bal = {c: int(s.margin_balance or 0) for c, s in full_map.items() if s.margin_balance is not None}
        if self.cache is not None and cur_bal:
            self.cache.set(f"margin_bal_snap_{today_str}", cur_bal)
            try:
                base_day = datetime.date.fromisoformat(today_str)
            except ValueError:
                base_day = latest_tw_trading_day(datetime.date.today())
            prev_bal: Optional[dict[str, Any]] = None
            # Target T-5 trading days (6 inclusive trading days), then ±1 trading day fallback
            for td_span in (6, 5, 7, 4, 8):
                cand_d = subtract_tw_trading_days(base_day, td_span).isoformat()
                snap = self.cache.get(f"margin_bal_snap_{cand_d}", ttl_minutes=60 * 24 * 20)
                if isinstance(snap, dict) and snap:
                    prev_bal = snap
                    break
            if prev_bal:
                pct_map: dict[str, float] = {}
                for c, bal_now in cur_bal.items():
                    bal_old = prev_bal.get(c)
                    if bal_old is not None and float(bal_old) > 0:
                        pct_map[c] = round(((bal_now - float(bal_old)) / float(bal_old)) * 100.0, 2)
                return pct_map
        return {}

    def get_margin_5d_change_decimal_map(self, ref_date: str = "") -> dict[str, float]:
        """回傳全市場個股融資餘額 5 日增幅（v2.0 統一 0.0–1.0 小數，例如 +16.04% → 0.1604）。"""
        pct_map = self.get_margin_5d_change_pct_map(ref_date=ref_date)
        return {c: round(v / 100.0, 4) for c, v in pct_map.items()}

    def get_margin_latest_date(self, ref_date: str = "") -> Optional[str]:
        """回傳最新官方融資資料日期（YYYY-MM-DD 或 None）。"""
        full_map = self.get_full_market_margin_map(ref_date=ref_date)
        dates = [str(s.latest_date)[:10] for s in full_map.values() if s.latest_date]
        return max(dates) if dates else None

    def get_for_stock(
        self,
        code: str,
        market: MarketType,
        include_1y_history: bool = False,
        ref_date: str = "",
    ) -> Optional[MarginSnapshot]:
        self._ensure_official(ref_date=ref_date)
        c = str(code or "").strip().upper()
        off_snap = (self._tw_map or {}).get(c) if market == "TW" else (self._two_map or {}).get(c)
        if off_snap is None:
            off_snap = (self._tw_map or {}).get(c) or (self._two_map or {}).get(c)
        if not include_1y_history:
            return off_snap

        start_d = (datetime.date.today() - datetime.timedelta(days=380)).isoformat()
        payload = self._get_json(
            f"finmind_margin_1y_{c}",
            FINMIND_URL,
            params={"dataset": "TaiwanStockMarginPurchaseShortSale", "data_id": c, "start_date": start_d},
            ttl=180,
        )
        hist_records: list[DailyMarginRecord] = []
        if isinstance(payload, dict) and isinstance(payload.get("data"), list):
            hist_records = parse_finmind_margin_rows(payload["data"])
        return build_reconciled_margin_snapshot(c, market, off_snap, hist_records)


def parse_tdcc_csv(csv_text: str) -> dict[str, TdccWeeklyRecord]:
    """解析台灣集中保管結算所 (TDCC) 官方 1-5 股權分散表 CSV，精算大戶與散戶占比。"""
    cleaned_txt = (csv_text or "").lstrip("\ufeff")
    if not cleaned_txt.strip():
        return {}

    grouped: dict[str, dict[int, tuple[str, int, float]]] = {}
    reader = csv.DictReader(io.StringIO(cleaned_txt))
    for row in reader:
        code = str(row.get("證券代號") or "").strip().upper()
        if not code:
            continue
        lv = _to_int(row.get("持股分級"))
        if lv <= 0:
            continue
        dt = _norm_date(str(row.get("資料日期") or ""))
        people = _to_int(row.get("人數"))
        pct = _to_float(row.get("占集保庫存數比例%")) or 0.0
        grouped.setdefault(code, {})[lv] = (dt, people, pct)

    out: dict[str, TdccWeeklyRecord] = {}
    for code, lv_map in grouped.items():
        sample_dt = next((v[0] for v in lv_map.values() if v[0]), "")
        retail_pct = round(sum(lv_map[k][2] for k in (1, 2, 3) if k in lv_map), 2)
        whale_400_pct = round(sum(lv_map[k][2] for k in (12, 13, 14, 15) if k in lv_map), 2)
        whale_1000_pct = round(lv_map[15][2], 2) if 15 in lv_map else 0.0
        mid_pct = round(max(0.0, 100.0 - retail_pct - whale_400_pct), 2)
        whale_400_holders = sum(lv_map[k][1] for k in (12, 13, 14, 15) if k in lv_map)
        whale_1000_holders = lv_map[15][1] if 15 in lv_map else 0
        total_holders = lv_map[17][1] if 17 in lv_map else sum(
            lv_map[k][1] for k in range(1, 16) if k in lv_map
        )
        out[code] = TdccWeeklyRecord(
            date=sample_dt,
            total_holders=total_holders,
            retail_under10_pct=retail_pct,
            mid_10_400_pct=mid_pct,
            whale_400_pct=whale_400_pct,
            whale_1000_pct=whale_1000_pct,
            whale_400_holders=whale_400_holders,
            whale_1000_holders=whale_1000_holders,
        )
    return out


class TdccFetcher:
    """集保結算所 (TDCC) 官方股權分散表抓取器＋每週歷史自動累積（完全免費官方來源）。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        history_path: Optional[Path] = None,
        timeout_sec: int = 30,
        ttl_minutes: int = 240,
    ) -> None:
        self.cache = cache
        self.history_path = history_path
        self.timeout_sec = timeout_sec
        self.ttl_minutes = ttl_minutes
        self._latest_map: Optional[dict[str, TdccWeeklyRecord]] = None
        self._hist_map: Optional[dict[str, list[TdccWeeklyRecord]]] = None

    def _load_history_file(self) -> dict[str, list[TdccWeeklyRecord]]:
        if self._hist_map is not None:
            return self._hist_map
        out: dict[str, dict[str, TdccWeeklyRecord]] = {}
        if self.history_path and self.history_path.exists():
            try:
                for line in self.history_path.read_text(encoding="utf-8").splitlines():
                    ln = line.strip()
                    if not ln:
                        continue
                    obj = json.loads(ln)
                    code = str(obj.get("code") or "").strip().upper()
                    rec_data = obj.get("record")
                    if code and isinstance(rec_data, dict):
                        rec = TdccWeeklyRecord(**rec_data)
                        if rec.date:
                            out.setdefault(code, {})[rec.date] = rec
            except Exception:
                pass
        self._hist_map = {
            c: [dmap[d] for d in sorted(dmap.keys())[-12:]]
            for c, dmap in out.items()
        }
        return self._hist_map

    def persist_watchlist_snapshots(self, codes: list[str]) -> None:
        """將自選股最新每週 TDCC 紀錄去重寫入 tdcc_history.jsonl，讓系統逐週累積大戶週增減趨勢。"""
        if not self.history_path:
            return
        self._ensure_loaded()
        if not self._latest_map:
            return
        hist = self._load_history_file()
        to_append: list[str] = []
        for raw_c in codes:
            c = str(raw_c or "").strip().upper()
            latest = self._latest_map.get(c)
            if not latest or not latest.date:
                continue
            existing_dates = {r.date for r in hist.get(c, [])}
            if latest.date not in existing_dates:
                hist.setdefault(c, []).append(latest)
                hist[c] = sorted(hist[c], key=lambda x: x.date)[-12:]
                to_append.append(
                    json.dumps({"code": c, "record": latest.model_dump()}, ensure_ascii=False)
                )
        if to_append:
            try:
                self.history_path.parent.mkdir(parents=True, exist_ok=True)
                with self.history_path.open("a", encoding="utf-8") as fh:
                    for ln in to_append:
                        fh.write(ln + "\n")
            except Exception:
                pass

    def _ensure_loaded(self) -> None:
        if self._latest_map is not None:
            return
        raw_csv: Optional[str] = None
        if self.cache is not None:
            cached = self.cache.get("tdcc_1_5_csv", ttl_minutes=self.ttl_minutes)
            if isinstance(cached, str) and len(cached) > 1000:
                raw_csv = cached
        if raw_csv is None:
            session = create_tw_session()
            try:
                resp = session.get(TDCC_OPENDATA_URL, timeout=self.timeout_sec)
                resp.raise_for_status()
                raw_csv = resp.text
                if self.cache is not None and len(raw_csv) > 1000:
                    self.cache.set("tdcc_1_5_csv", raw_csv)
            except Exception:
                self._latest_map = {}
                return
        self._latest_map = parse_tdcc_csv(raw_csv)

    def get_for_stock(self, code: str) -> Optional[TdccSnapshot]:
        self._ensure_loaded()
        c = str(code or "").strip().upper()
        latest = (self._latest_map or {}).get(c)
        if latest is None:
            return None
        hist = list(self._load_history_file().get(c, []))
        by_date = {r.date: r for r in hist if r.date}
        if latest.date:
            by_date[latest.date] = latest
        ordered = [by_date[d] for d in sorted(by_date.keys())[-12:]]
        w400_diff: Optional[float] = None
        w1000_diff: Optional[float] = None
        if len(ordered) >= 2:
            prev = ordered[-2]
            w400_diff = round(latest.whale_400_pct - prev.whale_400_pct, 2)
            w1000_diff = round(latest.whale_1000_pct - prev.whale_1000_pct, 2)
        return TdccSnapshot(
            code=c,
            latest_date=latest.date,
            total_holders=latest.total_holders,
            retail_under10_pct=latest.retail_under10_pct,
            mid_10_400_pct=latest.mid_10_400_pct,
            whale_400_pct=latest.whale_400_pct,
            whale_1000_pct=latest.whale_1000_pct,
            whale_400_holders=latest.whale_400_holders,
            whale_1000_holders=latest.whale_1000_holders,
            whale_400_wow_diff=w400_diff,
            whale_1000_wow_diff=w1000_diff,
            weekly_history=ordered,
        )
