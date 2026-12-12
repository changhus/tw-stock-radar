from __future__ import annotations

import csv
import datetime
import io
import re
import time
from typing import Optional

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from radar.schemas import MarketType, SourceHealth

FINMIND_PRICE_URL = "https://api.finmindtrade.com/api/v4/data"
TWSE_OFFICIAL_DAILY_CSV_URL = "https://www.twse.com.tw/exchangeReport/STOCK_DAY_ALL?response=open_data"
TPEX_OFFICIAL_DAILY_JSON_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
_TW_CODE_RE = re.compile(r"^[0-9A-Z]{4,6}$")
_OFFICIAL_BARS_CACHE: dict[str, tuple[float, dict[str, dict[str, object]]]] = {}
_OFFICIAL_CACHE_TTL_SEC = 600.0


def clear_official_daily_cache() -> None:
    """清除同進程官方收盤快取（供單元測試隔離用）。"""
    _OFFICIAL_BARS_CACHE.clear()


def _parse_roc_or_iso_date(raw: object) -> Optional[str]:
    digits = "".join(ch for ch in str(raw or "").strip() if ch.isdigit())
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    if len(digits) == 7:
        y = int(digits[:3]) + 1911
        return f"{y:04d}-{digits[3:5]}-{digits[5:7]}"
    return None


def _parse_pos_float(raw: object) -> Optional[float]:
    txt = str(raw or "").strip().replace(",", "").replace("+", "")
    if txt in ("", "-", "--", "N/A", "nan", "None", "X0.00"):
        return None
    try:
        v = float(txt)
        return v if (np.isfinite(v) and v > 0) else None
    except ValueError:
        return None


def _parse_nonneg_float(raw: object) -> float:
    txt = str(raw or "").strip().replace(",", "").replace("+", "")
    if txt in ("", "-", "--", "N/A", "nan", "None"):
        return 0.0
    try:
        v = float(txt)
        return max(0.0, v) if np.isfinite(v) else 0.0
    except ValueError:
        return 0.0


def _load_official_market_bars(market: MarketType, timeout_sec: int = 12) -> dict[str, dict[str, object]]:
    """單次請求抓回全市場最新一日官方收盤 OHLCV（TWSE open_data CSV / TPEx OpenAPI），免 FinMind 402 配額限制。"""
    now_t = time.monotonic()
    cached = _OFFICIAL_BARS_CACHE.get(market)
    if cached is not None and (now_t - cached[0]) < _OFFICIAL_CACHE_TTL_SEC:
        return cached[1]

    out: dict[str, dict[str, object]] = {}
    headers = {"User-Agent": "Mozilla/5.0 TWStockRadar/2.0"}
    try:
        if market == "TW":
            resp = requests.get(TWSE_OFFICIAL_DAILY_CSV_URL, timeout=timeout_sec, headers=headers)
            if resp.status_code == 200 and resp.content:
                text = resp.content.decode("utf-8-sig", errors="replace")
                for row in csv.DictReader(io.StringIO(text)):
                    code = str(row.get("證券代號") or row.get("Code") or "").strip().upper()
                    if not code:
                        continue
                    iso_d = _parse_roc_or_iso_date(row.get("日期") or row.get("Date"))
                    cl = _parse_pos_float(row.get("收盤價") or row.get("ClosingPrice"))
                    if not iso_d or cl is None:
                        continue
                    op = _parse_pos_float(row.get("開盤價") or row.get("OpeningPrice")) or cl
                    hi = _parse_pos_float(row.get("最高價") or row.get("HighestPrice")) or cl
                    lo = _parse_pos_float(row.get("最低價") or row.get("LowestPrice")) or cl
                    vol = _parse_nonneg_float(row.get("成交股數") or row.get("TradeVolume"))
                    out[code] = {
                        "date": iso_d,
                        "Open": op,
                        "High": max(hi, op, cl),
                        "Low": min(lo, op, cl),
                        "Close": cl,
                        "Volume": vol,
                    }
        elif market == "TWO":
            resp = requests.get(TPEX_OFFICIAL_DAILY_JSON_URL, timeout=timeout_sec, headers=headers)
            if resp.status_code == 200:
                rows = resp.json()
                if isinstance(rows, list):
                    for row in rows:
                        if not isinstance(row, dict):
                            continue
                        code = str(row.get("SecuritiesCompanyCode") or "").strip().upper()
                        if not code:
                            continue
                        iso_d = _parse_roc_or_iso_date(row.get("Date"))
                        cl = _parse_pos_float(row.get("Close"))
                        if not iso_d or cl is None:
                            continue
                        op = _parse_pos_float(row.get("Open")) or cl
                        hi = _parse_pos_float(row.get("High")) or cl
                        lo = _parse_pos_float(row.get("Low")) or cl
                        vol = _parse_nonneg_float(row.get("TradingShares"))
                        out[code] = {
                            "date": iso_d,
                            "Open": op,
                            "High": max(hi, op, cl),
                            "Low": min(lo, op, cl),
                            "Close": cl,
                            "Volume": vol,
                        }
    except Exception:
        pass

    if out:
        _OFFICIAL_BARS_CACHE[market] = (now_t, out)
    return out


def fetch_official_daily_bar(
    code: str,
    market: MarketType = "TW",
    timeout_sec: int = 12,
) -> pd.DataFrame:
    """從證交所 / 櫃買中心官方當日全市場檔案取得單檔最新日線 OHLCV（1 列 DataFrame）。"""
    c = (code or "").strip().upper()
    if not _TW_CODE_RE.match(c) or market not in ("TW", "TWO"):
        return pd.DataFrame()
    bars_map = _load_official_market_bars(market, timeout_sec=timeout_sec)
    rec = bars_map.get(c)
    if not rec:
        return pd.DataFrame()
    idx = pd.DatetimeIndex([pd.Timestamp(str(rec["date"]))], name="Date")
    return pd.DataFrame(
        [
            {
                "Open": float(rec["Open"]),
                "High": float(rec["High"]),
                "Low": float(rec["Low"]),
                "Close": float(rec["Close"]),
                "Volume": float(rec["Volume"]),
            }
        ],
        index=idx,
    )


def _period_to_lookback_days(period: str) -> int:
    p = (period or "6mo").strip().lower()
    if p.endswith("y"):
        try:
            return max(30, int(p[:-1]) * 375)
        except ValueError:
            return 375
    if p.endswith("mo"):
        try:
            return max(14, int(p[:-2]) * 33)
        except ValueError:
            return 200
    if p.endswith("d"):
        try:
            return max(7, int(p[:-1]) + 10)
        except ValueError:
            return 21
    return 200


def sanitize_price_df(df: Optional[pd.DataFrame]) -> tuple[pd.DataFrame, list[str]]:
    """清理行情 DataFrame 中 yfinance 偶發的 NaN/Inf/非正數異常列，並回傳被剔除的日期清單。"""
    if df is None or df.empty:
        return pd.DataFrame(), []
    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)
    if "Close" not in work.columns:
        return pd.DataFrame(), []

    for col in ("Open", "High", "Low", "Close", "Volume"):
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

    close_s = work["Close"]
    valid_mask = np.isfinite(close_s.to_numpy(dtype=float, na_value=np.nan)) & (close_s.fillna(-1.0) > 0.0)
    dropped_dates: list[str] = []
    for ts in work.index[~valid_mask]:
        dropped_dates.append(str(ts.date()) if hasattr(ts, "date") else str(ts)[:10])

    cleaned = work.loc[valid_mask].copy()
    if cleaned.empty:
        return pd.DataFrame(), dropped_dates

    # 若收盤有效但 Open/High/Low 偶有缺失，以 Close 補齊並確保 High >= max(O,C) 且 Low <= min(O,C)
    c_col = cleaned["Close"]
    if "Open" not in cleaned.columns:
        cleaned["Open"] = c_col
    else:
        cleaned["Open"] = cleaned["Open"].where(np.isfinite(cleaned["Open"]) & (cleaned["Open"] > 0), c_col)
    if "High" not in cleaned.columns:
        cleaned["High"] = c_col
    else:
        cleaned["High"] = cleaned["High"].where(np.isfinite(cleaned["High"]) & (cleaned["High"] > 0), c_col)
    if "Low" not in cleaned.columns:
        cleaned["Low"] = c_col
    else:
        cleaned["Low"] = cleaned["Low"].where(np.isfinite(cleaned["Low"]) & (cleaned["Low"] > 0), c_col)

    cleaned["High"] = np.maximum.reduce([cleaned["High"].to_numpy(), cleaned["Open"].to_numpy(), c_col.to_numpy()])
    cleaned["Low"] = np.minimum.reduce([cleaned["Low"].to_numpy(), cleaned["Open"].to_numpy(), c_col.to_numpy()])
    if "Volume" not in cleaned.columns:
        cleaned["Volume"] = 0.0
    else:
        cleaned["Volume"] = cleaned["Volume"].where(np.isfinite(cleaned["Volume"]) & (cleaned["Volume"] >= 0), 0.0)

    cleaned = cleaned[~cleaned.index.duplicated(keep="last")].sort_index()
    return cleaned, dropped_dates


def fetch_finmind_price_df(
    code: str,
    start_date: str,
    timeout_sec: int = 12,
) -> pd.DataFrame:
    """從官方 FinMind TaiwanStockPrice 抓取乾淨的台股日線 OHLCV（作為 Yahoo Finance NaN / 斷線自動修補來源）。"""
    c = (code or "").strip().upper()
    if not _TW_CODE_RE.match(c):
        return pd.DataFrame()
    try:
        resp = requests.get(
            FINMIND_PRICE_URL,
            params={"dataset": "TaiwanStockPrice", "data_id": c, "start_date": start_date},
            timeout=timeout_sec,
            headers={"User-Agent": "Mozilla/5.0 TWStockRadar/2.0"},
        )
        if resp.status_code != 200:
            return pd.DataFrame()
        payload = resp.json()
        raw_rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_rows, list) or not raw_rows:
            return pd.DataFrame()

        records: list[dict[str, object]] = []
        for row in raw_rows:
            if not isinstance(row, dict) or not row.get("date"):
                continue
            cl = row.get("close")
            if cl is None:
                continue
            try:
                cl_f = float(cl)
                if not np.isfinite(cl_f) or cl_f <= 0:
                    continue
                op_f = float(row["open"]) if row.get("open") is not None else cl_f
                hi_f = float(row["max"]) if row.get("max") is not None else cl_f
                lo_f = float(row["min"]) if row.get("min") is not None else cl_f
                vol_f = float(row["Trading_Volume"]) if row.get("Trading_Volume") is not None else 0.0
            except (TypeError, ValueError):
                continue
            records.append(
                {
                    "Date": pd.Timestamp(str(row["date"])[:10]),
                    "Open": op_f if (np.isfinite(op_f) and op_f > 0) else cl_f,
                    "High": max(hi_f if np.isfinite(hi_f) else cl_f, op_f if np.isfinite(op_f) else cl_f, cl_f),
                    "Low": min(lo_f if np.isfinite(lo_f) else cl_f, op_f if np.isfinite(op_f) else cl_f, cl_f),
                    "Close": cl_f,
                    "Volume": max(0.0, vol_f if np.isfinite(vol_f) else 0.0),
                }
            )
        if not records:
            return pd.DataFrame()
        out = pd.DataFrame(records).set_index("Date").sort_index()
        out = out[~out.index.duplicated(keep="last")]
        return out[["Open", "High", "Low", "Close", "Volume"]]
    except Exception:
        return pd.DataFrame()


def _merge_finmind_patch(base_df: pd.DataFrame, patch_df: pd.DataFrame) -> pd.DataFrame:
    if patch_df is None or patch_df.empty:
        return base_df
    if base_df is None or base_df.empty:
        return patch_df.copy()

    cols = ["Open", "High", "Low", "Close", "Volume"]
    b = base_df.copy()
    if getattr(b.index, "tz", None) is not None:
        b.index = b.index.tz_localize(None)
    b.index = pd.to_datetime(b.index).normalize()
    p = patch_df.copy()
    if getattr(p.index, "tz", None) is not None:
        p.index = p.index.tz_localize(None)
    p.index = pd.to_datetime(p.index).normalize()

    # 用官方 FinMind 補齊缺失日期或覆寫異常日期（保留原歷史其餘列）
    combined = pd.concat([b[cols], p[cols]], axis=0)
    combined = combined[~combined.index.duplicated(keep="last")].sort_index()
    return combined


def fetch_price_history(
    code: str,
    market: MarketType = "TW",
    period: str = "6mo",
) -> tuple[pd.DataFrame, SourceHealth]:
    symbol = f"{code}.{market}"
    raw_df = pd.DataFrame()
    yf_err: Optional[str] = None
    try:
        # STK-04 R-11: pin auto_adjust=False so Yahoo unadjusted OHLCV stays consistent with TWSE/TPEx & FinMind patches
        dl = yf.download(symbol, period=period, interval="1d", progress=False, auto_adjust=False)
        if dl is not None and not dl.empty:
            raw_df = dl
        else:
            yf_err = "yfinance 回傳空資料集"
    except Exception as exc:
        yf_err = str(exc)

    clean_df, dropped_dates = sanitize_price_df(raw_df)

    # 雙來源自癒機制：
    # 1) 若 yfinance 全部失敗 -> 以 FinMind 官方日線完整補抓
    # 2) 若 yfinance 出現尾部 NaN 列（如 2026-11-30 全市場 NaN）或最新日期落後今日 -> 以 FinMind 近 14 日官方收盤自動修補
    from radar.fetchers.tw_calendar import latest_tw_trading_day

    today = datetime.date.today()
    expected_latest_td = latest_tw_trading_day(today)
    needs_full_fallback = clean_df.empty
    last_clean_date: Optional[datetime.date] = None
    if not clean_df.empty:
        last_ts = clean_df.index[-1]
        last_clean_date = last_ts.date() if hasattr(last_ts, "date") else None
    # STK-04 R-11: compare against latest TW trading day (not calendar today) so weekends/holidays never burn FinMind quota
    needs_recent_patch = (
        (not needs_full_fallback)
        and (
            bool(dropped_dates)
            or (last_clean_date is not None and last_clean_date < expected_latest_td)
        )
    )

    patch_suffix = ""
    if market in ("TW", "TWO"):
        if needs_full_fallback:
            start_iso = (today - datetime.timedelta(days=_period_to_lookback_days(period))).isoformat()
            fm_df = fetch_finmind_price_df(code, start_date=start_iso)
            if not fm_df.empty:
                clean_df = fm_df
                patch_suffix = "+finmind"
            off_bar = fetch_official_daily_bar(code, market=market)
            if not off_bar.empty:
                off_d = off_bar.index[-1].date()
                cur_d = clean_df.index[-1].date() if not clean_df.empty else None
                if cur_d is None or off_d >= cur_d:
                    clean_df = _merge_finmind_patch(clean_df, off_bar)
                    if not patch_suffix:
                        patch_suffix = "+official"
        elif needs_recent_patch:
            # 第一優先：證交所 / 櫃買中心免費官方當日收盤（0 配額上限，不受 FinMind 402 影響）
            healed_by_official = False
            off_bar = fetch_official_daily_bar(code, market=market)
            if not off_bar.empty:
                off_d = off_bar.index[-1].date()
                off_iso = off_d.isoformat()
                if (off_iso in dropped_dates) or (last_clean_date is None) or (off_d > last_clean_date):
                    clean_df = _merge_finmind_patch(clean_df, off_bar)
                    last_clean_date = clean_df.index[-1].date()
                    patch_suffix = "+official"
                    remaining_dropped = [d for d in dropped_dates if d != off_iso]
                    healed_by_official = len(remaining_dropped) == 0

            # 第二優先：若官方當日仍缺多日或尚未涵蓋異常日，再向 FinMind 補抓近 14 日
            if not healed_by_official:
                start_iso = (today - datetime.timedelta(days=14)).isoformat()
                fm_recent = fetch_finmind_price_df(code, start_date=start_iso)
                if not fm_recent.empty:
                    fm_last = fm_recent.index[-1].date()
                    if dropped_dates or (last_clean_date is None) or (fm_last > last_clean_date):
                        clean_df = _merge_finmind_patch(clean_df, fm_recent)
                        patch_suffix = "+finmind"

    if clean_df.empty:
        return pd.DataFrame(), SourceHealth(
            source_name=f"price:{symbol}",
            ok=False,
            record_count=0,
            error=yf_err or "yfinance、官方日盤與 FinMind 皆無有效行情資料",
        )

    src_lbl = f"price:{symbol}{patch_suffix}"
    return clean_df, SourceHealth(
        source_name=src_lbl,
        ok=True,
        record_count=len(clean_df),
        from_cache=False,
    )


def fetch_latest_close_map(
    targets: list[tuple[str, MarketType]],
) -> dict[str, tuple[float, str]]:
    """快速批次取得多檔股票最新收盤價與日期，供持股損益即時比對。"""
    result: dict[str, tuple[float, str]] = {}
    for code, market in targets:
        df, health = fetch_price_history(code, market, period="10d")
        if health.ok and not df.empty and "Close" in df.columns:
            close_series = pd.to_numeric(df["Close"], errors="coerce").dropna()
            if not close_series.empty:
                last_idx = close_series.index[-1]
                dt_str = str(last_idx.date()) if hasattr(last_idx, "date") else str(last_idx)[:10]
                result[code] = (round(float(close_series.iloc[-1]), 2), dt_str)
    return result


def fetch_intraday_5m_map(
    targets: list[tuple[str, MarketType]],
    official_close_map: dict[str, tuple[float, str]] | None = None,
) -> dict[str, list[list[object]]]:
    """一次批次抓取自選股最新交易日 5 分 K 走勢（09:00~13:30），供 M2 左右分欄看盤室與多圖走勢牆使用。"""
    if not targets:
        return {}
    sym_to_code: dict[str, str] = {}
    symbols: list[str] = []
    for code, market in targets:
        sym = f"{code}.{market}"
        if sym not in sym_to_code:
            sym_to_code[sym] = code.upper()
            symbols.append(sym)
    try:
        df = yf.download(
            tickers=symbols,
            period="5d",
            interval="5m",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=True,
        )
    except Exception:
        return {}
    if df is None or df.empty:
        return {}

    is_multi = isinstance(df.columns, pd.MultiIndex)
    out: dict[str, list[list[object]]] = {}
    for sym, code in sym_to_code.items():
        try:
            sub = df[sym] if (is_multi and sym in df.columns.get_level_values(0)) else (df if not is_multi else None)
            if sub is None or "Close" not in sub.columns:
                continue
            sub = sub.dropna(subset=["Close"])
            if sub.empty:
                continue
            idx_dates = [str(ts)[:10] for ts in sub.index]
            last_day = idx_dates[-1]
            bars: list[list[object]] = []
            for ts, row in sub.iterrows():
                if str(ts)[:10] != last_day:
                    continue
                c_val = float(row["Close"])
                v_val = float(row["Volume"]) if ("Volume" in sub.columns and pd.notna(row["Volume"])) else 0.0
                if not pd.notna(c_val) or c_val <= 0:
                    continue
                hhmm = ts.strftime("%H:%M") if hasattr(ts, "strftime") else str(ts)[11:16]
                bars.append([hhmm, round(c_val, 2), int(round(max(v_val, 0.0) / 1000.0))])
            if not bars:
                continue
            # 若最後一筆早於 13:30 集合競價，且官方收盤日期相符，補齊 13:30 官方收盤點確保走勢終點精準
            if official_close_map and code in official_close_map:
                off_close, off_date = official_close_map[code]
                if off_date == last_day and off_close > 0 and str(bars[-1][0]) < "13:30":
                    bars.append(["13:30", round(float(off_close), 2), 0])
            out[code] = bars
        except Exception:
            continue
    return out


def fetch_60m_history_map(
    targets: list[tuple[str, MarketType]],
    period: str = "6mo",
    *,
    cache: Optional[object] = None,
    chunk_size: int = 45,
    ttl_minutes: int = 360,
) -> dict[str, pd.DataFrame]:
    """批次抓取 60 分 K 歷史（供自選股與全市場精選 100 檔三刀流 MA20/60/240 計算）。

    yfinance ``interval="60m"``，period 預設 6 個月（約 26 週 × 5 日 × 4.5 根 ≈ 580 根，
    理論上可覆蓋 240 根；Yahoo 實際回溯可能不足——樣本不足時下游比照 MA60 的
    None／「資料不足」模式，絕不編數字）。台股 09:00–13:30 一天約 4 根完整 60 分 K
    加一根 30 分鐘尾巴（13:00–13:30），故 240MA ≈ 53–60 個交易日 ≈ 季線。
    支援 LocalDiskCache 分批快取與 .TW/.TWO 自動備援，回傳每檔一個 DataFrame
    （Open/High/Low/Close/Volume，時間索引轉為 naive Asia/Taipei）。
    """
    if not targets:
        return {}

    out: dict[str, pd.DataFrame] = {}
    missing: list[tuple[str, MarketType]] = []
    seen: set[str] = set()

    for raw_code, raw_mkt in targets:
        code = str(raw_code or "").strip().upper()
        mkt: MarketType = "TWO" if str(raw_mkt or "").strip().upper() == "TWO" else "TW"
        if not code or code in seen:
            continue
        seen.add(code)
        cache_key = f"bars_60m_v1_{code}_{mkt}"
        if cache is not None and hasattr(cache, "get"):
            cached = cache.get(cache_key, ttl_minutes=ttl_minutes)
            if isinstance(cached, dict) and isinstance(cached.get("rows"), list) and cached["rows"]:
                try:
                    rows = cached["rows"]
                    idx = pd.to_datetime([r[0] for r in rows])
                    df_c = pd.DataFrame(
                        {
                            "Open": [float(r[1]) for r in rows],
                            "High": [float(r[2]) for r in rows],
                            "Low": [float(r[3]) for r in rows],
                            "Close": [float(r[4]) for r in rows],
                            "Volume": [float(r[5]) for r in rows],
                        },
                        index=idx,
                    )
                    if not df_c.empty:
                        out[code] = df_c
                        continue
                except Exception:
                    pass
        missing.append((code, mkt))

    def _download_pairs(pairs: list[tuple[str, MarketType]]) -> dict[str, pd.DataFrame]:
        fetched: dict[str, pd.DataFrame] = {}
        for i in range(0, len(pairs), max(1, chunk_size)):
            chunk = pairs[i : i + max(1, chunk_size)]
            sym_to_pair: dict[str, tuple[str, MarketType]] = {
                f"{c}.{m}": (c, m) for c, m in chunk
            }
            symbols = list(sym_to_pair.keys())
            try:
                df = yf.download(
                    tickers=symbols,
                    period=period,
                    interval="60m",
                    group_by="ticker",
                    auto_adjust=False,
                    progress=False,
                    threads=True,
                )
            except Exception:
                continue
            if df is None or df.empty:
                continue
            is_multi = isinstance(df.columns, pd.MultiIndex)
            for sym, (code, mkt) in sym_to_pair.items():
                try:
                    sub = (
                        df[sym]
                        if (is_multi and sym in df.columns.get_level_values(0))
                        else (df if (not is_multi and len(symbols) == 1) else None)
                    )
                    if sub is None or "Close" not in sub.columns:
                        continue
                    sub = sub.dropna(subset=["Close"])
                    if sub.empty:
                        continue
                    sub = sub.copy()
                    if hasattr(sub.index, "tz") and sub.index.tz is not None:
                        try:
                            sub.index = sub.index.tz_convert("Asia/Taipei").tz_localize(None)
                        except Exception:
                            pass
                    fetched[code] = sub
                    if cache is not None and hasattr(cache, "set"):
                        try:
                            rows_ser = [
                                [
                                    ts.strftime("%Y-%m-%d %H:%M"),
                                    round(float(row["Open"]), 4) if pd.notna(row.get("Open")) else round(float(row["Close"]), 4),
                                    round(float(row["High"]), 4) if pd.notna(row.get("High")) else round(float(row["Close"]), 4),
                                    round(float(row["Low"]), 4) if pd.notna(row.get("Low")) else round(float(row["Close"]), 4),
                                    round(float(row["Close"]), 4),
                                    float(row["Volume"]) if pd.notna(row.get("Volume")) else 0.0,
                                ]
                                for ts, row in sub.iterrows()
                                if pd.notna(row.get("Close")) and float(row["Close"]) > 0
                            ]
                            if rows_ser:
                                cache.set(f"bars_60m_v1_{code}_{mkt}", {"rows": rows_ser})
                        except Exception:
                            pass
                except Exception:
                    continue
        return fetched

    if missing:
        primary_res = _download_pairs(missing)
        out.update(primary_res)
        # 若有標的主市場抓取為空（例如市場別誤植），自動嘗試另一市場後綴 (.TW <-> .TWO)
        still_missing: list[tuple[str, MarketType]] = [
            (c, "TWO" if m == "TW" else "TW")
            for c, m in missing
            if c not in primary_res
        ]
        if still_missing:
            alt_res = _download_pairs(still_missing)
            out.update(alt_res)

    return out


def fetch_batch_close_history(
    targets: list[tuple[str, MarketType]],
    *,
    cache: Optional[object] = None,
    period: str = "4mo",
    official_close_map: Optional[dict[str, tuple[float, str]]] = None,
    chunk_size: int = 50,
    ttl_minutes: int = 360,
) -> dict[str, list[float]]:
    """批次抓取精選標的近 4 個月日線真實收盤價序列（供全市場初篩技術面 MA5/MA20/MA60 與連跌校正）。
    優先讀取 LocalDiskCache，僅對缺快取標的以 yf.download 分批抓取；絕不偽造缺失數值。
    """
    if not targets:
        return {}

    out: dict[str, list[float]] = {}
    missing: list[tuple[str, MarketType]] = []
    seen: set[str] = set()

    for raw_code, raw_mkt in targets:
        code = str(raw_code or "").strip().upper()
        mkt: MarketType = "TWO" if str(raw_mkt or "").strip().upper() == "TWO" else "TW"
        if not code or code in seen:
            continue
        seen.add(code)
        cache_key = f"scr_close_v1_{code}_{mkt}"
        if cache is not None and hasattr(cache, "get"):
            cached = cache.get(cache_key, ttl_minutes=ttl_minutes)
            if isinstance(cached, dict) and isinstance(cached.get("closes"), list) and len(cached["closes"]) >= 6:
                closes_c = [float(x) for x in cached["closes"] if isinstance(x, (int, float)) and float(x) > 0]
                last_d_c = str(cached.get("last_date") or "")
                if official_close_map and code in official_close_map:
                    off_c, off_d = official_close_map[code]
                    if off_c > 0 and off_d:
                        if off_d > last_d_c:
                            closes_c.append(round(float(off_c), 2))
                        elif off_d == last_d_c and closes_c:
                            closes_c[-1] = round(float(off_c), 2)
                if len(closes_c) >= 6:
                    out[code] = closes_c
                    continue
        missing.append((code, mkt))

    for i in range(0, len(missing), max(1, chunk_size)):
        chunk = missing[i : i + max(1, chunk_size)]
        sym_to_pair: dict[str, tuple[str, MarketType]] = {
            f"{c}.{m}": (c, m) for c, m in chunk
        }
        symbols = list(sym_to_pair.keys())
        try:
            df = yf.download(
                tickers=symbols,
                period=period,
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
        except Exception:
            continue
        if df is None or df.empty:
            continue
        is_multi = isinstance(df.columns, pd.MultiIndex)
        for sym, (code, mkt) in sym_to_pair.items():
            try:
                sub = (
                    df[sym]
                    if (is_multi and sym in df.columns.get_level_values(0))
                    else (df if (not is_multi and len(symbols) == 1) else None)
                )
                if sub is None or "Close" not in sub.columns:
                    continue
                close_s = pd.to_numeric(sub["Close"], errors="coerce").dropna()
                close_s = close_s[np.isfinite(close_s.to_numpy(dtype=float)) & (close_s > 0.0)]
                if len(close_s) < 6:
                    continue
                dates_list = [str(ts)[:10] for ts in close_s.index]
                closes_list = [round(float(v), 2) for v in close_s.to_numpy(dtype=float)]
                last_d = dates_list[-1]
                if cache is not None and hasattr(cache, "set"):
                    cache.set(f"scr_close_v1_{code}_{mkt}", {"last_date": last_d, "closes": closes_list})
                if official_close_map and code in official_close_map:
                    off_c, off_d = official_close_map[code]
                    if off_c > 0 and off_d:
                        if off_d > last_d:
                            closes_list.append(round(float(off_c), 2))
                        elif off_d == last_d and closes_list:
                            closes_list[-1] = round(float(off_c), 2)
                out[code] = closes_list
            except Exception:
                continue

    return out


def _compute_macd_series(closes: list[float], tail_n: int = 20) -> list[list[float]]:
    """純離線確定性 MACD (12, 26, 9)，回傳近 tail_n 根 [DIF, DEA, OSC]。"""
    if len(closes) < 6:
        return []
    s = pd.Series(closes, dtype=float)
    ema12 = s.ewm(span=12, adjust=False).mean()
    ema26 = s.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9, adjust=False).mean()
    osc = dif - dea
    n = min(tail_n, len(closes))
    return [
        [round(float(dif.iloc[i]), 3), round(float(dea.iloc[i]), 3), round(float(osc.iloc[i]), 3)]
        for i in range(len(closes) - n, len(closes))
    ]


def fetch_batch_ohlc_history(
    targets: list[tuple[str, MarketType]],
    *,
    cache: Optional[object] = None,
    period: str = "4mo",
    official_close_map: Optional[dict[str, tuple[float, str]]] = None,
    chunk_size: int = 50,
    ttl_minutes: int = 360,
) -> dict[str, dict[str, object]]:
    """一次批次抓取近 4 個月真實日線 OHLC，同時輸出收盤價序列（供技術面校正）與近 20 日迷你 K 線／MACD。
    與原 fetch_batch_close_history 相同請求數（零額外 API 成本）；缺資料絕不編造。
    """
    if not targets:
        return {}

    out: dict[str, dict[str, object]] = {}
    missing: list[tuple[str, MarketType]] = []
    seen: set[str] = set()

    for raw_code, raw_mkt in targets:
        code = str(raw_code or "").strip().upper()
        mkt: MarketType = "TWO" if str(raw_mkt or "").strip().upper() == "TWO" else "TW"
        if not code or code in seen:
            continue
        seen.add(code)
        cache_key = f"scr_ohlc_v2_{code}_{mkt}"
        if cache is not None and hasattr(cache, "get"):
            cached = cache.get(cache_key, ttl_minutes=ttl_minutes)
            if isinstance(cached, dict) and isinstance(cached.get("closes"), list) and len(cached["closes"]) >= 6:
                closes_c = [float(x) for x in cached["closes"] if isinstance(x, (int, float)) and float(x) > 0]
                ohlc_c = [
                    [round(float(b[0]), 2), round(float(b[1]), 2), round(float(b[2]), 2), round(float(b[3]), 2)]
                    for b in (cached.get("ohlc_20d") or [])
                    if isinstance(b, (list, tuple)) and len(b) >= 4 and float(b[3]) > 0
                ]
                last_d_c = str(cached.get("last_date") or "")
                if official_close_map and code in official_close_map:
                    off_c, off_d = official_close_map[code]
                    if off_c > 0 and off_d:
                        oc = round(float(off_c), 2)
                        if off_d > last_d_c:
                            closes_c.append(oc)
                            prev_c = ohlc_c[-1][3] if ohlc_c else oc
                            ohlc_c.append([prev_c, max(prev_c, oc), min(prev_c, oc), oc])
                            ohlc_c = ohlc_c[-20:]
                        elif off_d == last_d_c and closes_c:
                            closes_c[-1] = oc
                            if ohlc_c:
                                ohlc_c[-1][1] = max(ohlc_c[-1][1], oc)
                                ohlc_c[-1][2] = min(ohlc_c[-1][2], oc)
                                ohlc_c[-1][3] = oc
                if len(closes_c) >= 6:
                    v5_c = cached.get("volume_5d_lots")
                    out[code] = {
                        "closes": closes_c,
                        "ohlc_20d": ohlc_c[-20:],
                        "macd_20d": _compute_macd_series(closes_c, 20),
                        "volume_5d_lots": int(v5_c) if isinstance(v5_c, (int, float)) and int(v5_c) > 0 else None,
                    }
                    continue
        missing.append((code, mkt))

    for i in range(0, len(missing), max(1, chunk_size)):
        chunk = missing[i : i + max(1, chunk_size)]
        sym_to_pair: dict[str, tuple[str, MarketType]] = {f"{c}.{m}": (c, m) for c, m in chunk}
        symbols = list(sym_to_pair.keys())
        try:
            df = yf.download(
                tickers=symbols,
                period=period,
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
        except Exception:
            continue
        if df is None or df.empty:
            continue
        is_multi = isinstance(df.columns, pd.MultiIndex)
        for sym, (code, mkt) in sym_to_pair.items():
            try:
                sub = (
                    df[sym]
                    if (is_multi and sym in df.columns.get_level_values(0))
                    else (df if (not is_multi and len(symbols) == 1) else None)
                )
                if sub is None or "Close" not in sub.columns:
                    continue
                close_s = pd.to_numeric(sub["Close"], errors="coerce")
                open_s = pd.to_numeric(sub["Open"], errors="coerce") if "Open" in sub.columns else close_s
                high_s = pd.to_numeric(sub["High"], errors="coerce") if "High" in sub.columns else close_s
                low_s = pd.to_numeric(sub["Low"], errors="coerce") if "Low" in sub.columns else close_s
                vol_s = pd.to_numeric(sub["Volume"], errors="coerce") if "Volume" in sub.columns else pd.Series(np.nan, index=sub.index)
                valid_mask = np.isfinite(close_s.to_numpy(dtype=float)) & (close_s.to_numpy(dtype=float) > 0.0)
                sub_valid = pd.DataFrame(
                    {"o": open_s, "h": high_s, "l": low_s, "c": close_s, "v": vol_s},
                    index=sub.index,
                )[valid_mask]
                if len(sub_valid) < 6:
                    continue
                # STK-04 R-05: true 5-trading-day volume sum (lots) from real historical volume series
                vol5_lots: Optional[int] = None
                tail5_v = sub_valid["v"].tail(5).to_numpy(dtype=float)
                if len(tail5_v) == 5 and np.isfinite(tail5_v).all() and (tail5_v >= 0).all():
                    v5_sum_lots = int(round(float(tail5_v.sum()) / 1000.0))
                    if v5_sum_lots > 0:
                        vol5_lots = v5_sum_lots
                dates_list = [str(ts)[:10] for ts in sub_valid.index]
                closes_list = [round(float(v), 2) for v in sub_valid["c"].to_numpy(dtype=float)]
                tail_df = sub_valid.tail(20)
                ohlc_20d: list[list[float]] = []
                for _, row_b in tail_df.iterrows():
                    cv = round(float(row_b["c"]), 2)
                    ov = round(float(row_b["o"]), 2) if np.isfinite(row_b["o"]) and float(row_b["o"]) > 0 else cv
                    hv = round(float(row_b["h"]), 2) if np.isfinite(row_b["h"]) and float(row_b["h"]) > 0 else max(ov, cv)
                    lv = round(float(row_b["l"]), 2) if np.isfinite(row_b["l"]) and float(row_b["l"]) > 0 else min(ov, cv)
                    ohlc_20d.append([ov, max(hv, ov, cv), min(lv, ov, cv), cv])
                last_d = dates_list[-1]
                if cache is not None and hasattr(cache, "set"):
                    cache.set(
                        f"scr_ohlc_v2_{code}_{mkt}",
                        {"last_date": last_d, "closes": closes_list, "ohlc_20d": ohlc_20d, "volume_5d_lots": vol5_lots},
                    )
                if official_close_map and code in official_close_map:
                    off_c, off_d = official_close_map[code]
                    if off_c > 0 and off_d:
                        oc = round(float(off_c), 2)
                        if off_d > last_d:
                            closes_list.append(oc)
                            prev_c = ohlc_20d[-1][3] if ohlc_20d else oc
                            ohlc_20d.append([prev_c, max(prev_c, oc), min(prev_c, oc), oc])
                            ohlc_20d = ohlc_20d[-20:]
                        elif off_d == last_d and closes_list:
                            closes_list[-1] = oc
                            if ohlc_20d:
                                ohlc_20d[-1][1] = max(ohlc_20d[-1][1], oc)
                                ohlc_20d[-1][2] = min(ohlc_20d[-1][2], oc)
                                ohlc_20d[-1][3] = oc
                out[code] = {
                    "closes": closes_list,
                    "ohlc_20d": ohlc_20d[-20:],
                    "macd_20d": _compute_macd_series(closes_list, 20),
                    "volume_5d_lots": vol5_lots,
                }
            except Exception:
                continue

    return out
