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
            period="1y",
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
            close_s = pd.to_numeric(sub["Close"], errors="coerce")
            open_s = pd.to_numeric(sub["Open"], errors="coerce") if "Open" in sub.columns else close_s
            high_s = pd.to_numeric(sub["High"], errors="coerce") if "High" in sub.columns else close_s
            low_s = pd.to_numeric(sub["Low"], errors="coerce") if "Low" in sub.columns else close_s
            vol_s = pd.to_numeric(sub["Volume"], errors="coerce") if "Volume" in sub.columns else pd.Series(0.0, index=sub.index)
            valid = close_s.notna() & (close_s > 0.0)
            sub_v = pd.DataFrame(
                {"o": open_s, "h": high_s, "l": low_s, "c": close_s, "v": vol_s},
                index=sub.index,
            )[valid]
            if len(sub_v) < 1:
                continue
            closes_v = sub_v["c"].astype(float)
            c_now = float(closes_v.iloc[-1])
            c_prev = float(closes_v.iloc[-2]) if len(closes_v) >= 2 else c_now
            chg = c_now - c_prev
            pct = (chg / c_prev * 100.0) if c_prev > 0 else 0.0
            dt_idx = closes_v.index[-1]
            dt_str = str(dt_idx.date()) if hasattr(dt_idx, "date") else str(dt_idx)[:10]

            dates_1y = [str(idx.date()) if hasattr(idx, "date") else str(idx)[:10] for idx in sub_v.index]
            ohlc_1y: list[list[float]] = []
            vols_1y: list[float] = []
            for _, row in sub_v.iterrows():
                cv = round(float(row["c"]), 2)
                ov = round(float(row["o"]), 2) if pd.notna(row["o"]) and float(row["o"]) > 0 else cv
                hv = round(float(row["h"]), 2) if pd.notna(row["h"]) and float(row["h"]) > 0 else max(ov, cv)
                lv = round(float(row["l"]), 2) if pd.notna(row["l"]) and float(row["l"]) > 0 else min(ov, cv)
                ohlc_1y.append([ov, max(hv, ov, cv), min(lv, ov, cv), cv])
                vols_1y.append(round(float(row["v"]), 0) if pd.notna(row["v"]) and float(row["v"]) >= 0 else 0.0)

            ema12 = closes_v.ewm(span=12, adjust=False).mean()
            ema26 = closes_v.ewm(span=26, adjust=False).mean()
            dif = ema12 - ema26
            dea = dif.ewm(span=9, adjust=False).mean()
            osc = dif - dea
            macd_1y = [
                [round(float(dif.iloc[i]), 3), round(float(dea.iloc[i]), 3), round(float(osc.iloc[i]), 3)]
                for i in range(len(closes_v))
            ]
            spark = [round(float(x), 2) for x in closes_v.tail(22).tolist()]

            quotes.append(
                GlobalMarketQuote(
                    symbol=sym,
                    name=label,
                    region=region,
                    trade_date=dt_str,
                    close=round(c_now, 2),
                    change=round(chg, 2),
                    pct_change=round(pct, 2),
                    sparkline=spark,
                    ohlc_1y=ohlc_1y,
                    dates_1y=dates_1y,
                    volumes_1y=vols_1y,
                    macd_1y=macd_1y,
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
