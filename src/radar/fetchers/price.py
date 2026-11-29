from __future__ import annotations
import pandas as pd
import yfinance as yf
from radar.schemas import MarketType, SourceHealth


def fetch_price_history(
    code: str,
    market: MarketType = "TW",
    period: str = "6mo",
) -> tuple[pd.DataFrame, SourceHealth]:
    symbol = f"{code}.{market}"
    try:
        df = yf.download(symbol, period=period, interval="1d", progress=False)
        if df is None or df.empty:
            return pd.DataFrame(), SourceHealth(
                source_name=f"price:{symbol}",
                ok=False,
                record_count=0,
                error="yfinance 回傳空資料集",
            )
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        return df, SourceHealth(
            source_name=f"price:{symbol}",
            ok=True,
            record_count=len(df),
            from_cache=False,
        )
    except Exception as exc:
        return pd.DataFrame(), SourceHealth(
            source_name=f"price:{symbol}",
            ok=False,
            record_count=0,
            error=str(exc),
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
