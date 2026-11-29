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
