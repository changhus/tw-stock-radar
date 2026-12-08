from __future__ import annotations
import csv
import io
import re
from typing import Any, Optional
from radar.engines.market_board import detect_tw_limit_status
from radar.engines.scoring import scan_adverse_red_flags
from radar.engines.screener import compute_chips_windows, sanitize_market_dividend_yield
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.chips import ChipsFetcher
from radar.fetchers.fundamentals import RevenueFetcher
from radar.fetchers.http_client import create_tw_session
from radar.fetchers.margin_tdcc import MarginFetcher, TdccFetcher
from radar.fetchers.mops import MopsFetcher, mops_to_news_items
from radar.fetchers.registry import SecurityRegistry
from radar.fetchers.regulatory import RegulatoryAlertFetcher
from radar.schemas import MarketCandidateRow, MarketType

TWSE_DAILY_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TWSE_DAILY_CSV_URL = "https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data"
TWSE_VAL_URL = "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"
TPEX_DAILY_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
TPEX_VAL_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis"

_COMMON_TW_STOCK_RE = re.compile(r"^[1-9]\d{3}$")


def _f(val: Any) -> Optional[float]:
    if val is None:
        return None
    text = str(val).strip().replace(",", "").replace("%", "").replace("+", "")
    if text in ("", "-", "--", "N/A", "nan", "None", "X0.00"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _i(val: Any) -> int:
    num = _f(val)
    return int(round(num)) if num is not None else 0


class FullMarketSnapshotFetcher:
    """全市場上市＋上櫃每日行情、估值 (PE/PB/殖利率)、月營收、5日法人與重訊整合抓取器。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        registry: Optional[SecurityRegistry] = None,
        mops_fetcher: Optional[MopsFetcher] = None,
        rev_fetcher: Optional[RevenueFetcher] = None,
        chips_fetcher: Optional[ChipsFetcher] = None,
        regulatory_fetcher: Optional[RegulatoryAlertFetcher] = None,
        margin_fetcher: Optional[MarginFetcher] = None,
        tdcc_fetcher: Optional[TdccFetcher] = None,
        timeout_sec: int = 15,
        ttl_minutes: int = 60,
    ) -> None:
        self.cache = cache
        self.registry = registry or SecurityRegistry(cache=cache, timeout_sec=timeout_sec)
        self.mops_fetcher = mops_fetcher or MopsFetcher(cache=cache, timeout_sec=timeout_sec)
        self.rev_fetcher = rev_fetcher or RevenueFetcher(cache=cache, timeout_sec=timeout_sec)
        self.chips_fetcher = chips_fetcher or ChipsFetcher(cache=cache, timeout_sec=timeout_sec)
        self.regulatory_fetcher = regulatory_fetcher or RegulatoryAlertFetcher(cache=cache, timeout_sec=timeout_sec)
        self.margin_fetcher = margin_fetcher
        self.tdcc_fetcher = tdcc_fetcher
        self.timeout_sec = timeout_sec
        self.ttl_minutes = ttl_minutes
        self.twse_all_closes: dict[str, float] = {}

    def _fetch_cached_list(self, cache_key: str, url: str) -> list[dict[str, Any]]:
        if self.cache is not None:
            cached = self.cache.get(cache_key, ttl_minutes=self.ttl_minutes)
            if isinstance(cached, list):
                return cached
        session = create_tw_session()
        try:
            resp = session.get(url, timeout=self.timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                if self.cache is not None:
                    self.cache.set(cache_key, data)
                return data
        except Exception:
            return []
        return []

    def _fetch_twse_daily_csv(self) -> list[dict[str, Any]]:
        """抓取證交所官網當日 STOCK_DAY_ALL open_data CSV（常比 openapi.twse.com.tw 早更新 1 個交易日）。"""
        cache_key = "mkt_twse_daily_csv"
        if self.cache is not None:
            cached = self.cache.get(cache_key, ttl_minutes=self.ttl_minutes)
            if isinstance(cached, list) and cached:
                return cached
        session = create_tw_session()
        try:
            resp = session.get(TWSE_DAILY_CSV_URL, timeout=self.timeout_sec)
            resp.raise_for_status()
            text = resp.content.decode("utf-8-sig", errors="replace")
            rows: list[dict[str, Any]] = []
            for raw in csv.DictReader(io.StringIO(text)):
                code = str(raw.get("證券代號") or raw.get("Code") or "").strip().upper()
                if not code:
                    continue
                rows.append(
                    {
                        "Date": str(raw.get("日期") or raw.get("Date") or "").strip(),
                        "Code": code,
                        "Name": str(raw.get("證券名稱") or raw.get("Name") or code).strip(),
                        "TradeVolume": raw.get("成交股數") or raw.get("TradeVolume") or "0",
                        "TradeValue": raw.get("成交金額") or raw.get("TradeValue") or "0",
                        "OpeningPrice": raw.get("開盤價") or raw.get("OpeningPrice") or "",
                        "HighestPrice": raw.get("最高價") or raw.get("HighestPrice") or "",
                        "LowestPrice": raw.get("最低價") or raw.get("LowestPrice") or "",
                        "ClosingPrice": raw.get("收盤價") or raw.get("ClosingPrice") or "",
                        "Change": raw.get("漲跌價差") or raw.get("Change") or "0",
                    }
                )
            if rows:
                if self.cache is not None:
                    self.cache.set(cache_key, rows)
                return rows
        except Exception:
            return []
        return []

    @staticmethod
    def _max_roc_date(rows: list[dict[str, Any]]) -> str:
        best = ""
        for r in rows[:20]:
            if isinstance(r, dict):
                d = "".join(ch for ch in str(r.get("Date") or "") if ch.isdigit())
                if len(d) in (7, 8) and d > best:
                    best = d
        return best

    def fetch_all_common_stocks(self) -> list[MarketCandidateRow]:
        reg_map = self.registry.ensure_loaded()
        twse_csv = self._fetch_twse_daily_csv()
        twse_api = self._fetch_cached_list("mkt_twse_daily", TWSE_DAILY_URL)
        if twse_csv and (not twse_api or self._max_roc_date(twse_csv) >= self._max_roc_date(twse_api)):
            twse_daily = twse_csv
        else:
            twse_daily = twse_api
        twse_val = self._fetch_cached_list("mkt_twse_val", TWSE_VAL_URL)
        tpex_daily = self._fetch_cached_list("mkt_tpex_daily", TPEX_DAILY_URL)
        tpex_val = self._fetch_cached_list("mkt_tpex_val", TPEX_VAL_URL)

        val_map: dict[str, dict[str, Optional[float]]] = {}
        for row in twse_val:
            if not isinstance(row, dict):
                continue
            cleaned = {str(k).strip(): v for k, v in row.items()}
            code = str(cleaned.get("Code") or cleaned.get("證券代號") or "").strip().upper()
            if code:
                val_map[code] = {
                    "pe": _f(cleaned.get("PEratio") or cleaned.get("本益比")),
                    "pb": _f(cleaned.get("PBratio") or cleaned.get("股價淨值比")),
                    "dy": _f(cleaned.get("DividendYield") or cleaned.get("殖利率(%)")),
                }
        for row in tpex_val:
            if not isinstance(row, dict):
                continue
            cleaned = {str(k).strip(): v for k, v in row.items()}
            code = str(cleaned.get("SecuritiesCompanyCode") or cleaned.get("股票代號") or "").strip().upper()
            if code:
                val_map[code] = {
                    "pe": _f(cleaned.get("PriceEarningRatio") or cleaned.get("本益比")),
                    "pb": _f(cleaned.get("PriceBookRatio") or cleaned.get("股價淨值比")),
                    "dy": _f(cleaned.get("YieldRatio") or cleaned.get("殖利率(%)")),
                }

        candidates: list[MarketCandidateRow] = []

        def _append_row(
            code: str,
            name: str,
            market: MarketType,
            close: Optional[float],
            change_val: Optional[float],
            vol_lots: int,
            turnover_m: float,
        ) -> None:
            if not _COMMON_TW_STOCK_RE.match(code) or close is None or close <= 0:
                return
            prev_close = close - (change_val or 0.0)
            pct_chg = round((change_val / prev_close) * 100.0, 2) if (change_val is not None and prev_close > 0) else 0.0

            info = reg_map.get(code)
            industry = info.industry if (info and info.industry) else "其他"
            v = val_map.get(code, {})
            rev_snap, _ = self.rev_fetcher.get_for_stock(code, market)
            chips_snap, _ = self.chips_fetcher.get_for_stock(code, market)
            mops_list, _ = self.mops_fetcher.get_for_stock(code, market, limit=3)
            red_flags = scan_adverse_red_flags(mops_to_news_items(mops_list)) if mops_list else []
            reg_alerts = self.regulatory_fetcher.get_for_code(code) if self.regulatory_fetcher else []
            is_disp = any(a.alert_type == "disposal" and a.is_active for a in reg_alerts)
            is_not = any(a.alert_type == "notice" for a in reg_alerts)
            alert_parts = []
            for a in reg_alerts:
                if a.alert_type == "disposal" and a.is_active:
                    alert_parts.append(f"處置({a.period or a.measures})")
                elif a.alert_type == "notice":
                    alert_parts.append(f"注意({a.count}次)")
            chg_f = float(change_val) if change_val is not None else 0.0
            is_lu, is_ld = detect_tw_limit_status(close, chg_f)
            margin_snap = self.margin_fetcher.get_for_stock(code, market, include_1y_history=False) if self.margin_fetcher else None
            tdcc_snap = self.tdcc_fetcher.get_for_stock(code) if self.tdcc_fetcher else None
            resolved_name = info.name if info else name
            clean_dy = sanitize_market_dividend_yield(v.get("dy"), name=resolved_name)
            cw_map, cw_days = (
                compute_chips_windows(chips_snap.daily_records)
                if (chips_snap and chips_snap.daily_records)
                else ({}, 0)
            )

            candidates.append(
                MarketCandidateRow(
                    code=code,
                    name=resolved_name,
                    market=market,
                    industry=industry,
                    close=round(close, 2),
                    change=round(chg_f, 2),
                    pct_change=pct_chg,
                    volume_lots=vol_lots,
                    turnover_m=round(turnover_m, 1),
                    pe_ratio=v.get("pe"),
                    pb_ratio=v.get("pb"),
                    dividend_yield_pct=clean_dy,
                    rev_mom_pct=rev_snap.mom_pct if rev_snap else None,
                    rev_yoy_pct=rev_snap.yoy_pct if rev_snap else None,
                    rev_cum_yoy_pct=rev_snap.cum_yoy_pct if rev_snap else None,
                    foreign_5d_lots=chips_snap.foreign_5d_lots if chips_snap else 0,
                    trust_5d_lots=chips_snap.trust_5d_lots if chips_snap else 0,
                    total_5d_lots=chips_snap.total_5d_lots if chips_snap else 0,
                    foreign_streak_days=chips_snap.foreign_streak_days if chips_snap else 0,
                    trust_streak_days=chips_snap.trust_streak_days if chips_snap else 0,
                    chips_windows=cw_map,
                    chips_days=cw_days,
                    has_red_flag=(len(red_flags) > 0) or is_disp,
                    is_disposal=is_disp,
                    is_notice=is_not,
                    alert_summary=" / ".join(alert_parts),
                    is_limit_up=is_lu,
                    is_limit_down=is_ld,
                    margin_balance=margin_snap.margin_balance if margin_snap else None,
                    short_margin_ratio_pct=margin_snap.short_margin_ratio_pct if margin_snap else None,
                    whale_400_pct=tdcc_snap.whale_400_pct if tdcc_snap else None,
                    whale_1000_pct=tdcc_snap.whale_1000_pct if tdcc_snap else None,
                )
            )

        # 上市（同步記錄全部上市證券含 ETF 收盤價供大盤融資維持率估算分子對齊分母）
        twse_all_closes: dict[str, float] = {}
        for row in twse_daily:
            if not isinstance(row, dict):
                continue
            cleaned = {str(k).strip(): v for k, v in row.items()}
            code = str(cleaned.get("Code") or "").strip().upper()
            name = str(cleaned.get("Name") or code).strip()
            close = _f(cleaned.get("ClosingPrice"))
            if code and close is not None and close > 0:
                twse_all_closes[code] = round(close, 2)
            chg = _f(cleaned.get("Change"))
            vol_shares = _i(cleaned.get("TradeVolume"))
            val_ntd = _f(cleaned.get("TradeValue")) or 0.0
            _append_row(code, name, "TW", close, chg, int(round(vol_shares / 1000.0)), val_ntd / 1e6)
        self.twse_all_closes = twse_all_closes

        # 上櫃
        for row in tpex_daily:
            if not isinstance(row, dict):
                continue
            cleaned = {str(k).strip(): v for k, v in row.items()}
            code = str(cleaned.get("SecuritiesCompanyCode") or "").strip().upper()
            name = str(cleaned.get("CompanyName") or code).strip()
            close = _f(cleaned.get("Close"))
            chg = _f(cleaned.get("Change"))
            vol_shares = _i(cleaned.get("TradingShares"))
            val_ntd = _f(cleaned.get("TransactionAmount")) or 0.0
            _append_row(code, name, "TWO", close, chg, int(round(vol_shares / 1000.0)), val_ntd / 1e6)

        return candidates

    def get_twse_all_closes(self) -> dict[str, float]:
        """回傳全上市證券（含普通股與 ETF）最新收盤價字典，供大盤融資維持率分子對齊 MarginPurchaseMoney 分母。"""
        if self.twse_all_closes:
            return dict(self.twse_all_closes)
        twse_csv = self._fetch_twse_daily_csv()
        twse_api = self._fetch_cached_list("mkt_twse_daily", TWSE_DAILY_URL)
        twse_daily = (
            twse_csv
            if (twse_csv and (not twse_api or self._max_roc_date(twse_csv) >= self._max_roc_date(twse_api)))
            else twse_api
        )
        out: dict[str, float] = {}
        for row in twse_daily:
            if not isinstance(row, dict):
                continue
            cleaned = {str(k).strip(): v for k, v in row.items()}
            code = str(cleaned.get("Code") or "").strip().upper()
            close = _f(cleaned.get("ClosingPrice"))
            if code and close is not None and close > 0:
                out[code] = round(close, 2)
        self.twse_all_closes = out
        return dict(out)
