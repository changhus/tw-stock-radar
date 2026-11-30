from __future__ import annotations
import datetime
import re
from typing import Any, Optional
import pandas as pd
import yfinance as yf
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session
from radar.schemas import FuturesChipsSummary, MarketIndexQuote

TWSE_MI_INDEX_URL = "https://openapi.twse.com.tw/v1/exchangeReport/MI_INDEX"
TWSE_FMTQIK_URL = "https://openapi.twse.com.tw/v1/exchangeReport/FMTQIK"
TPEX_INDEX_URL = "https://www.tpex.org.tw/openapi/v1/tpex_index"
FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
CNYES_LIVE_INDEX_URL = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/TWS:TSE01:INDEX,TWS:OTC01:INDEX"

TWSE_SECTOR_INDEX_NAMES: list[tuple[str, str]] = [
    ("電子工業類指數", "電子類"),
    ("半導體類指數", "半導體類"),
    ("金融保險類指數", "金融保險類"),
    ("電腦及週邊設備類指數", "電腦週邊類"),
    ("光電類指數", "光電類"),
    ("通信網路類指數", "通信網路類"),
    ("航運類指數", "航運類"),
]

GLOBAL_FUTURES_FX: list[tuple[str, str, str]] = [
    ("YM=F", "小道瓊期貨", "futures"),
    ("NQ=F", "小那斯達克期貨", "futures"),
    ("ES=F", "小標普期貨", "futures"),
    ("TWD=X", "美元 / 台幣", "fx"),
]

GLOBAL_MACRO_TARGETS: list[tuple[str, str, str]] = [
    ("^VIX", "VIX 恐慌指數", "macro"),
    ("^TNX", "美債10年殖利率(%)", "macro"),
    ("DX-Y.NYB", "美元指數 DXY", "macro"),
]


def classify_macro_regime(symbol: str, value: float) -> str:
    """依總經指標區間標註確定性風險溫度，協助判斷隔日台股風險偏好。"""
    if symbol == "^VIX":
        if value < 15.0:
            return "低恐慌 · 風險偏好高"
        if value < 20.0:
            return "溫和正常區間"
        if value < 30.0:
            return "警戒區 · 波動放大"
        return "極度恐慌 · 嚴控部位"
    if symbol == "^TNX":
        if value >= 4.5:
            return "高利率壓抑成長股估值"
        if value >= 4.0:
            return "偏高區間 · 留意科技股波動"
        return "中性寬鬆區間"
    if symbol == "DX-Y.NYB":
        if value >= 105.0:
            return "強勢美元 · 外資偏保守"
        if value >= 100.0:
            return "中性偏強區間"
        return "弱勢美元 · 利多新興市場"
    return ""


def _f(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace(",", "").replace("%", "").replace("+", "")
    if s in ("", "-", "--", "N/A", "nan", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _roc_to_iso(raw: str) -> str:
    txt = str(raw or "").strip()
    m = re.match(r"^(\d{3})[./-]?(\d{2})[./-]?(\d{2})$", txt)
    if m:
        yr = int(m.group(1)) + 1911
        return f"{yr:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m2 = re.match(r"^(\d{4})[./-]?(\d{2})[./-]?(\d{2})$", txt)
    if m2:
        return f"{int(m2.group(1)):04d}-{int(m2.group(2)):02d}-{int(m2.group(3)):02d}"
    return txt


def parse_finmind_tx_quotes(rows: list[dict[str, Any]]) -> list[MarketIndexQuote]:
    """從 FinMind/TAIFEX 台指期日資料選出成交量最大之近月契約（含日盤與夜盤，嚴格排除價差單）。"""
    out: list[MarketIndexQuote] = []
    for session_key, label, note_prefix in (
        ("position", "台指期 (日盤)", "日盤"),
        ("after_market", "台指期 (夜盤)", "夜盤"),
    ):
        clean_rows = [
            r
            for r in rows
            if isinstance(r, dict)
            and r.get("trading_session") == session_key
            and "/" not in str(r.get("contract_date") or "")
            and _f(r.get("close")) is not None
            and float(_f(r.get("close")) or 0.0) > 0
        ]
        if not clean_rows:
            continue
        by_date: dict[str, dict[str, Any]] = {}
        for r in clean_rows:
            d = str(r.get("date") or "")[:10]
            if not d:
                continue
            cur = by_date.get(d)
            score_r = (int(_f(r.get("volume")) or 0), int(_f(r.get("open_interest")) or 0))
            if cur is None:
                by_date[d] = r
            else:
                score_c = (int(_f(cur.get("volume")) or 0), int(_f(cur.get("open_interest")) or 0))
                if score_r > score_c:
                    by_date[d] = r
        if not by_date:
            continue
        ordered_dates = sorted(by_date.keys())
        latest = by_date[ordered_dates[-1]]
        tail_dates = ordered_dates[-250:]
        spark = [round(float(_f(by_date[d].get("close")) or 0.0), 2) for d in tail_dates[-20:]]
        ohlc_1y: list[list[float]] = []
        dates_1y: list[str] = []
        vols_1y: list[float] = []
        for d in tail_dates:
            row_d = by_date[d]
            cl = float(_f(row_d.get("close")) or 0.0)
            if cl <= 0:
                continue
            op = float(_f(row_d.get("open")) or cl)
            hi = float(_f(row_d.get("max")) or max(op, cl))
            lo = float(_f(row_d.get("min")) or min(op, cl))
            vo = float(_f(row_d.get("volume")) or 0.0)
            ohlc_1y.append([round(op, 2), round(hi, 2), round(lo, 2), round(cl, 2)])
            dates_1y.append(d)
            vols_1y.append(round(vo, 0))
        close_v = float(_f(latest.get("close")) or 0.0)
        chg_v = float(_f(latest.get("spread")) or 0.0)
        pct_v = float(_f(latest.get("spread_per")) or 0.0)
        contract = str(latest.get("contract_date") or "").strip()
        out.append(
            MarketIndexQuote(
                symbol=f"TX_{session_key}",
                name=label,
                category="futures",
                trade_date=ordered_dates[-1],
                close=round(close_v, 2),
                change=round(chg_v, 2),
                pct_change=round(pct_v, 2),
                sparkline=spark,
                ohlc_1y=ohlc_1y,
                dates_1y=dates_1y,
                volumes_1y=vols_1y,
                note=f"{note_prefix} {contract}".strip(),
            )
        )
    return out


def parse_finmind_tx_insti(rows: list[dict[str, Any]]) -> Optional[FuturesChipsSummary]:
    """從 FinMind/TAIFEX 計算最新交易日三大法人台指期淨未平倉口數及外資未平倉日增減。"""
    valid = [r for r in rows if isinstance(r, dict) and r.get("date")]
    if not valid:
        return None
    dates = sorted({str(r.get("date"))[:10] for r in valid})
    latest_date = dates[-1]
    prev_date = dates[-2] if len(dates) >= 2 else None

    def _net_map(target_d: str) -> dict[str, int]:
        m: dict[str, int] = {}
        for r in valid:
            if str(r.get("date"))[:10] != target_d:
                continue
            who = str(r.get("institutional_investors") or "").strip()
            l_oi = int(_f(r.get("long_open_interest_balance_volume")) or 0)
            s_oi = int(_f(r.get("short_open_interest_balance_volume")) or 0)
            net_oi = l_oi - s_oi
            if "外資" in who:
                m["foreign"] = net_oi
            elif "投信" in who:
                m["trust"] = net_oi
            elif "自營" in who:
                m["dealer"] = net_oi
        return m

    cur = _net_map(latest_date)
    if not cur:
        return None
    prev = _net_map(prev_date) if prev_date else {}
    foreign_oi = cur.get("foreign", 0)
    foreign_chg = (foreign_oi - prev["foreign"]) if "foreign" in prev else 0
    return FuturesChipsSummary(
        trade_date=latest_date,
        contract="TX",
        foreign_net_oi=foreign_oi,
        trust_net_oi=cur.get("trust", 0),
        dealer_net_oi=cur.get("dealer", 0),
        foreign_daily_net=foreign_chg,
    )


class MarketOverviewFetcher:
    """抓取台股官方加權、櫃買、類股指數、台指期日夜盤與三大法人未平倉，以及美股期貨與美元/台幣匯率。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        timeout_sec: int = 15,
        ttl_minutes: int = 45,
    ) -> None:
        self.cache = cache
        self.timeout_sec = timeout_sec
        self.ttl_minutes = ttl_minutes

    def _get_json(self, cache_key: str, url: str, params: Optional[dict[str, str]] = None) -> Any:
        if self.cache is not None:
            cached = self.cache.get(cache_key, ttl_minutes=self.ttl_minutes)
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

    def fetch_full(
        self,
    ) -> tuple[
        list[MarketIndexQuote],
        list[MarketIndexQuote],
        list[MarketIndexQuote],
        Optional[FuturesChipsSummary],
        float,
    ]:
        major: list[MarketIndexQuote] = []
        sectors: list[MarketIndexQuote] = []
        macro: list[MarketIndexQuote] = []
        usd_twd_rate: float = 32.5

        # 1. TWSE FMTQIK（加權 20 日走勢＋官方成交金額）
        fmt_data = self._get_json("mkt_twse_fmtqik", TWSE_FMTQIK_URL)
        taiex_spark: list[float] = []
        taiex_turnover_b: Optional[float] = None
        if isinstance(fmt_data, list) and fmt_data:
            for row in fmt_data[-20:]:
                v = _f(row.get("TAIEX"))
                if v and v > 0:
                    taiex_spark.append(round(v, 2))
            last_fmt = fmt_data[-1]
            tv = _f(last_fmt.get("TradeValue"))
            if tv and tv > 0:
                taiex_turnover_b = round(tv / 1e8, 1)

        # 1.5 FinMind 1 年完整日 K 線與成交金額（TAIEX 加權指數 & TPEx 櫃買指數）
        idx_start = (datetime.date.today() - datetime.timedelta(days=385)).isoformat()
        finmind_idx_series: dict[str, tuple[list[list[float]], list[str], list[float]]] = {}
        for fm_id in ("TAIEX", "TPEx"):
            fm_p = self._get_json(
                f"finmind_idx_1y_{fm_id}_{idx_start}",
                FINMIND_URL,
                params={"dataset": "TaiwanStockPrice", "data_id": fm_id, "start_date": idx_start},
            )
            raw_rows = fm_p.get("data", []) if isinstance(fm_p, dict) else []
            if isinstance(raw_rows, list) and raw_rows:
                valid_r = [r for r in raw_rows if isinstance(r, dict) and (_f(r.get("close")) or 0.0) > 0]
                valid_r.sort(key=lambda r: str(r.get("date") or ""))
                o_list: list[list[float]] = []
                d_list: list[str] = []
                v_list: list[float] = []
                for r in valid_r[-255:]:
                    cl = float(_f(r.get("close")) or 0.0)
                    op = float(_f(r.get("open")) or cl)
                    hi = float(_f(r.get("max")) or max(op, cl))
                    lo = float(_f(r.get("min")) or min(op, cl))
                    tm_b = round(float(_f(r.get("Trading_money")) or 0.0) / 1e8, 1)
                    o_list.append([round(op, 2), round(hi, 2), round(lo, 2), round(cl, 2)])
                    d_list.append(str(r.get("date") or "")[:10])
                    v_list.append(tm_b)
                if o_list:
                    finmind_idx_series[fm_id] = (o_list, d_list, v_list)

        # 2. TWSE MI_INDEX（官方加權＋主要類股指數）
        mi_data = self._get_json("mkt_twse_mi_index", TWSE_MI_INDEX_URL)
        if isinstance(mi_data, list):
            mi_map: dict[str, dict[str, Any]] = {}
            for row in mi_data:
                if isinstance(row, dict):
                    nm = str(row.get("指數") or "").strip()
                    if nm and nm not in mi_map:
                        mi_map[nm] = row

            def _make_twse_quote(raw_name: str, disp_name: str, sym: str, cat: str, spark: list[float], tb: Optional[float]) -> Optional[MarketIndexQuote]:
                row = mi_map.get(raw_name)
                if not row:
                    return None
                c = _f(row.get("收盤指數"))
                if c is None or c <= 0:
                    return None
                sign_raw = str(row.get("漲跌") or "").strip()
                pts = abs(_f(row.get("漲跌點數")) or 0.0)
                if sign_raw == "-":
                    pts = -pts
                pct = _f(row.get("漲跌百分比"))
                if pct is None:
                    prev = c - pts
                    pct = (pts / prev * 100.0) if prev > 0 else 0.0
                s_o, s_d, s_v = finmind_idx_series.get(sym, ([], [], []))
                if not spark and s_o:
                    spark = [b[3] for b in s_o[-20:]]
                return MarketIndexQuote(
                    symbol=sym,
                    name=disp_name,
                    category=cat,  # type: ignore[arg-type]
                    trade_date=_roc_to_iso(str(row.get("日期") or "")),
                    close=round(c, 2),
                    change=round(pts, 2),
                    pct_change=round(pct, 2),
                    turnover_b=tb,
                    sparkline=spark,
                    ohlc_1y=s_o,
                    dates_1y=s_d,
                    volumes_1y=s_v,
                )

            taiex_q = _make_twse_quote("發行量加權股價指數", "加權指數", "TAIEX", "tw_index", taiex_spark, taiex_turnover_b)
            if taiex_q:
                major.append(taiex_q)
            for idx_i, (raw_nm, short_nm) in enumerate(TWSE_SECTOR_INDEX_NAMES, start=1):
                sq = _make_twse_quote(raw_nm, short_nm, f"TWSE_SEC_{idx_i}", "tw_sector", [], None)
                if sq:
                    sectors.append(sq)

        # 3. TPEx 官方櫃買指數（含 1 年走勢）
        tpex_data = self._get_json("mkt_tpex_index", TPEX_INDEX_URL)
        if isinstance(tpex_data, list) and tpex_data:
            tpex_spark: list[float] = []
            for row in tpex_data[-20:]:
                c_v = _f(row.get("Close"))
                if c_v and c_v > 0:
                    tpex_spark.append(round(c_v, 2))
            last_t = tpex_data[-1]
            c_now = _f(last_t.get("Close"))
            chg_now = _f(last_t.get("Change")) or 0.0
            if c_now and c_now > 0:
                prev_t = c_now - chg_now
                pct_t = (chg_now / prev_t * 100.0) if prev_t > 0 else 0.0
                tp_o, tp_d, tp_v = finmind_idx_series.get("TPEx", ([], [], []))
                major.append(
                    MarketIndexQuote(
                        symbol="TPEX",
                        name="櫃買指數",
                        category="tw_index",
                        trade_date=_roc_to_iso(str(last_t.get("Date") or "")),
                        close=round(c_now, 2),
                        change=round(chg_now, 2),
                        pct_change=round(pct_t, 2),
                        turnover_b=tp_v[-1] if tp_v and tp_v[-1] > 0 else None,
                        sparkline=tpex_spark or ([b[3] for b in tp_o[-20:]] if tp_o else []),
                        ohlc_1y=tp_o,
                        dates_1y=tp_d,
                        volumes_1y=tp_v,
                    )
                )

        # 3.5 盤中／最新交易即時同步（避免盤中 MI_INDEX 仍停留在前一交易日，與 01 區自選股不同日）
        try:
            session_rt = create_tw_session()
            r_rt = session_rt.get(CNYES_LIVE_INDEX_URL, timeout=min(self.timeout_sec, 10))
            if r_rt.ok:
                rt_json = r_rt.json()
                rt_rows = rt_json.get("data", []) if isinstance(rt_json, dict) else []
                rt_map: dict[str, dict[str, Any]] = {}
                for item_rt in rt_rows:
                    if not isinstance(item_rt, dict):
                        continue
                    sid = str(item_rt.get("0") or "")
                    if sid == "TWS:TSE01:INDEX":
                        rt_map["TAIEX"] = item_rt
                    elif sid == "TWS:OTC01:INDEX":
                        rt_map["TPEX"] = item_rt
                tz_tw = datetime.timezone(datetime.timedelta(hours=8))
                for idx_m, mq in enumerate(major):
                    live_row = rt_map.get(mq.symbol)
                    if not live_row:
                        continue
                    lp = _f(live_row.get("6"))
                    ts_raw = _f(live_row.get("200007"))
                    if lp is None or lp <= 0 or ts_raw is None:
                        continue
                    dt_tw = datetime.datetime.fromtimestamp(float(ts_raw), tz=tz_tw)
                    live_iso = dt_tw.date().isoformat()
                    if mq.trade_date and live_iso < mq.trade_date:
                        continue
                    l_chg = _f(live_row.get("11"))
                    l_pct = _f(live_row.get("56"))
                    l_prev = _f(live_row.get("21"))
                    if l_chg is None and l_prev and l_prev > 0:
                        l_chg = lp - l_prev
                    if l_pct is None and l_prev and l_prev > 0 and l_chg is not None:
                        l_pct = l_chg / l_prev * 100.0
                    l_tv = _f(live_row.get("200067"))
                    l_tb = round(l_tv / 1e8, 1) if (l_tv and l_tv > 0) else mq.turnover_b
                    l_open = _f(live_row.get("19")) or lp
                    l_high = _f(live_row.get("12")) or max(l_open, lp)
                    l_low = _f(live_row.get("13")) or min(l_open, lp)
                    new_ohlc = list(mq.ohlc_1y)
                    new_dates = list(mq.dates_1y)
                    new_vols = list(mq.volumes_1y)
                    new_spark = list(mq.sparkline)
                    live_bar = [round(l_open, 2), round(l_high, 2), round(l_low, 2), round(lp, 2)]
                    if new_dates and new_dates[-1] == live_iso:
                        new_ohlc[-1] = live_bar
                        if new_vols and l_tb is not None:
                            new_vols[-1] = l_tb
                        if new_spark:
                            new_spark[-1] = round(lp, 2)
                    elif live_iso > (mq.trade_date or ""):
                        new_ohlc.append(live_bar)
                        new_dates.append(live_iso)
                        new_vols.append(l_tb or 0.0)
                        new_spark.append(round(lp, 2))
                        if len(new_spark) > 20:
                            new_spark = new_spark[-20:]
                    hhmm_note = f"盤中 {dt_tw.strftime('%H:%M')}" if (dt_tw.hour < 13 or (dt_tw.hour == 13 and dt_tw.minute < 30)) else mq.note
                    major[idx_m] = mq.model_copy(
                        update={
                            "trade_date": live_iso,
                            "close": round(lp, 2),
                            "change": round(l_chg if l_chg is not None else mq.change, 2),
                            "pct_change": round(l_pct if l_pct is not None else mq.pct_change, 2),
                            "turnover_b": l_tb,
                            "sparkline": new_spark,
                            "ohlc_1y": new_ohlc,
                            "dates_1y": new_dates,
                            "volumes_1y": new_vols,
                            "note": hhmm_note,
                        }
                    )
        except Exception:
            pass

        # 4. FinMind TAIFEX 台指期日/夜盤（1 年完整日 K）與法人未平倉
        start_d = (datetime.date.today() - datetime.timedelta(days=380)).isoformat()
        tx_payload = self._get_json(
            f"finmind_tx_daily_1y_{start_d}",
            FINMIND_URL,
            params={"dataset": "TaiwanFuturesDaily", "data_id": "TX", "start_date": start_d},
        )
        if isinstance(tx_payload, dict) and isinstance(tx_payload.get("data"), list):
            major.extend(parse_finmind_tx_quotes(tx_payload["data"]))

        inst_start = (datetime.date.today() - datetime.timedelta(days=10)).isoformat()
        fi_payload = self._get_json(
            f"finmind_tx_inst_{inst_start}",
            FINMIND_URL,
            params={"dataset": "TaiwanFuturesInstitutionalInvestors", "data_id": "TX", "start_date": inst_start},
        )
        futures_chips: Optional[FuturesChipsSummary] = None
        if isinstance(fi_payload, dict) and isinstance(fi_payload.get("data"), list):
            futures_chips = parse_finmind_tx_insti(fi_payload["data"])

        # 5. 美股期貨、美元/台幣匯率 ＋ 總經溫度計（1 年完整日 K：VIX、美債10年殖利率、美元指數 DXY）
        all_yf_targets = GLOBAL_FUTURES_FX + GLOBAL_MACRO_TARGETS
        try:
            yf_syms = [s for s, _, _ in all_yf_targets]
            df = yf.download(
                tickers=yf_syms,
                period="1y",
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
            if df is not None and not df.empty:
                is_multi = isinstance(df.columns, pd.MultiIndex)
                for sym, label, cat in all_yf_targets:
                    try:
                        sub = df[sym] if (is_multi and sym in df.columns.get_level_values(0)) else (df if not is_multi else None)
                        if sub is None or "Close" not in sub.columns:
                            continue
                        clean_sub = sub.dropna(subset=["Close"]).tail(255)
                        if clean_sub.empty:
                            continue
                        closes = clean_sub["Close"].astype(float)
                        c_now = float(closes.iloc[-1])
                        c_prev = float(closes.iloc[-2]) if len(closes) >= 2 else c_now
                        chg = c_now - c_prev
                        pct = (chg / c_prev * 100.0) if c_prev > 0 else 0.0
                        dt_idx = closes.index[-1]
                        dt_str = str(dt_idx.date()) if hasattr(dt_idx, "date") else str(dt_idx)[:10]
                        digits = 3 if sym == "^TNX" else 2
                        ohlc_yf: list[list[float]] = []
                        dates_yf: list[str] = []
                        vols_yf: list[float] = []
                        for ts_i, row_y in clean_sub.iterrows():
                            cl_v = float(row_y["Close"])
                            op_v = float(row_y["Open"]) if ("Open" in clean_sub.columns and pd.notna(row_y["Open"])) else cl_v
                            hi_v = float(row_y["High"]) if ("High" in clean_sub.columns and pd.notna(row_y["High"])) else max(op_v, cl_v)
                            lo_v = float(row_y["Low"]) if ("Low" in clean_sub.columns and pd.notna(row_y["Low"])) else min(op_v, cl_v)
                            vo_v = float(row_y["Volume"]) if ("Volume" in clean_sub.columns and pd.notna(row_y["Volume"])) else 0.0
                            ohlc_yf.append([round(op_v, digits), round(hi_v, digits), round(lo_v, digits), round(cl_v, digits)])
                            dates_yf.append(str(ts_i.date()) if hasattr(ts_i, "date") else str(ts_i)[:10])
                            vols_yf.append(round(vo_v, 0))
                        quote = MarketIndexQuote(
                            symbol=sym,
                            name=label,
                            category=cat,  # type: ignore[arg-type]
                            trade_date=dt_str,
                            close=round(c_now, digits),
                            change=round(chg, digits),
                            pct_change=round(pct, 2),
                            sparkline=[round(float(x), 3) for x in closes.tail(20).tolist()],
                            ohlc_1y=ohlc_yf,
                            dates_1y=dates_yf,
                            volumes_1y=vols_yf,
                            note=classify_macro_regime(sym, c_now) if cat == "macro" else "",
                        )
                        if sym == "TWD=X" and c_now > 20.0:
                            usd_twd_rate = round(c_now, 3)
                        if cat == "macro":
                            macro.append(quote)
                        else:
                            major.append(quote)
                    except Exception:
                        continue
        except Exception:
            pass

        return major, sectors, macro, futures_chips, usd_twd_rate

    def fetch(self) -> tuple[list[MarketIndexQuote], list[MarketIndexQuote], Optional[FuturesChipsSummary]]:
        major, sectors, _, futures_chips, _ = self.fetch_full()
        return major, sectors, futures_chips
