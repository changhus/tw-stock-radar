from __future__ import annotations
from typing import Literal
import pandas as pd
import yfinance as yf
from radar.schemas import GlobalMarketQuote

GLOBAL_MARKET_TARGETS: list[tuple[str, str, Literal["US", "IN"]]] = [
    ("^DJI", "道瓊工業", "US"),
    ("^GSPC", "標普 500", "US"),
    ("^IXIC", "那斯達克", "US"),
    ("^SOX", "費城半導體", "US"),
    ("TSM", "台積電 ADR", "US"),
    ("NVDA", "輝達 NVDA", "US"),
    ("AAPL", "蘋果 AAPL", "US"),
    ("MSFT", "微軟 MSFT", "US"),
    ("^NSEI", "印度 Nifty 50", "IN"),
    ("^BSESN", "孟買 Sensex 30", "IN"),
    ("^NSEBANK", "印度 Nifty Bank", "IN"),
    ("INDA", "印度大盤 ETF", "IN"),
]


def fetch_global_market_quotes(
    targets: list[tuple[str, str, Literal["US", "IN"]]] | None = None,
) -> list[GlobalMarketQuote]:
    """抓取前一日重要美股與印度股市收盤價與漲跌幅（失敗項目靜默略過，不阻斷台股主流程）。"""
    spec = targets or GLOBAL_MARKET_TARGETS
    symbols = [s for s, _, _ in spec]
    if not symbols:
        return []

    quotes: list[GlobalMarketQuote] = []
    try:
        df = yf.download(
            tickers=symbols,
            period="7d",
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=True,
        )
    except Exception:
        return []

    if df is None or df.empty:
        return []

    is_multi = isinstance(df.columns, pd.MultiIndex)
    for sym, label, region in spec:
        try:
            sub = df[sym] if (is_multi and sym in df.columns.get_level_values(0)) else (df if not is_multi else None)
            if sub is None or "Close" not in sub.columns:
                continue
            closes = sub["Close"].dropna().astype(float)
            if len(closes) < 1:
                continue
            c_now = float(closes.iloc[-1])
            c_prev = float(closes.iloc[-2]) if len(closes) >= 2 else c_now
            chg = c_now - c_prev
            pct = (chg / c_prev * 100.0) if c_prev > 0 else 0.0
            dt_idx = closes.index[-1]
            dt_str = str(dt_idx.date()) if hasattr(dt_idx, "date") else str(dt_idx)[:10]
            quotes.append(
                GlobalMarketQuote(
                    symbol=sym,
                    name=label,
                    region=region,
                    trade_date=dt_str,
                    close=round(c_now, 2),
                    change=round(chg, 2),
                    pct_change=round(pct, 2),
                )
            )
        except Exception:
            continue
    return quotes


DEFAULT_US_PORTFOLIO_SYMBOLS: list[str] = ["TSM", "NVDA", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "SPY", "QQQ"]


def fetch_us_close_series_1y(
    extra_symbols: list[str] | None = None,
) -> dict[str, dict[str, object]]:
    """抓取常見美股與使用者美股庫存近 1 年每日收盤序列，供 M5 台美股庫存分析與紅綠報酬日曆計算。"""
    syms = list(dict.fromkeys(DEFAULT_US_PORTFOLIO_SYMBOLS + [s.upper() for s in (extra_symbols or []) if s]))
    if not syms:
        return {}
    try:
        df = yf.download(
            tickers=syms,
            period="1y",
            interval="1d",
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
    out: dict[str, dict[str, object]] = {}
    for sym in syms:
        try:
            sub = df[sym] if (is_multi and sym in df.columns.get_level_values(0)) else (df if not is_multi else None)
            if sub is None or "Close" not in sub.columns:
                continue
            closes = sub["Close"].dropna().astype(float)
            if closes.empty:
                continue
            dates = [str(idx.date()) if hasattr(idx, "date") else str(idx)[:10] for idx in closes.index]
            vals = [round(float(x), 2) for x in closes.tolist()]
            out[sym.upper()] = {"dates": dates, "closes": vals, "close": vals[-1]}
        except Exception:
            continue
    return out
