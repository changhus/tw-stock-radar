from __future__ import annotations

import datetime
import re
from typing import Optional

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from radar.schemas import MarketType, SourceHealth

FINMIND_PRICE_URL = "https://api.finmindtrade.com/api/v4/data"
_TW_CODE_RE = re.compile(r"^[0-9A-Z]{4,6}$")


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
        dl = yf.download(symbol, period=period, interval="1d", progress=False)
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
    today = datetime.date.today()
    needs_full_fallback = clean_df.empty
    last_clean_date: Optional[datetime.date] = None
    if not clean_df.empty:
        last_ts = clean_df.index[-1]
        last_clean_date = last_ts.date() if hasattr(last_ts, "date") else None
    needs_recent_patch = (
        (not needs_full_fallback)
        and (
            bool(dropped_dates)
            or (last_clean_date is not None and (today - last_clean_date).days >= 1)
        )
    )

    used_finmind = False
    if market in ("TW", "TWO"):
        if needs_full_fallback:
            start_iso = (today - datetime.timedelta(days=_period_to_lookback_days(period))).isoformat()
            fm_df = fetch_finmind_price_df(code, start_date=start_iso)
            if not fm_df.empty:
                clean_df = fm_df
                used_finmind = True
        elif needs_recent_patch:
            start_iso = (today - datetime.timedelta(days=14)).isoformat()
            fm_recent = fetch_finmind_price_df(code, start_date=start_iso)
            if not fm_recent.empty:
                # 若 dropped_dates 有日期或 FinMind 有更新的交易日，立即併入修補
                fm_last = fm_recent.index[-1].date()
                if dropped_dates or (last_clean_date is None) or (fm_last > last_clean_date):
                    clean_df = _merge_finmind_patch(clean_df, fm_recent)
                    used_finmind = True

    if clean_df.empty:
        return pd.DataFrame(), SourceHealth(
            source_name=f"price:{symbol}",
            ok=False,
            record_count=0,
            error=yf_err or "yfinance 與 FinMind 皆無有效行情資料",
        )

    src_lbl = f"price:{symbol}" + ("+finmind" if used_finmind else "")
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
