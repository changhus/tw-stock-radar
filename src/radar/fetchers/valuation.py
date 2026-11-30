from __future__ import annotations
import math
from typing import Any, Optional
import yfinance as yf
from radar.fetchers.cache import LocalDiskCache
from radar.schemas import MarketType, QuarterlyEpsItem, SourceHealth, ValuationSnapshot


def _finite(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def sanitize_pb(
    pb: Optional[float],
    trading_currency: str = "",
    financial_currency: str = "",
) -> Optional[float]:
    """參考 AlphaSift snapshot_yahoo.py：濾除幣別錯位導致的極端異常 PB。"""
    if pb is None or pb <= 0 or pb < 0.05:
        return None
    if pb < 0.1 and trading_currency and financial_currency and trading_currency != financial_currency:
        return None
    return round(pb, 2)


def sanitize_dividend_yield(
    raw_dy: Optional[float],
    *,
    trailing_dy: Optional[float] = None,
    dividend_rate: Optional[float] = None,
    price: Optional[float] = None,
    same_ccy: bool = True,
) -> Optional[float]:
    """安全標準化 yfinance 殖利率為百分比(%)：
    新版 yfinance info['dividendYield'] 已直接為百分比（如 0.44 = 0.44%、3.27 = 3.27%），
    而 trailingAnnualDividendYield 為小數（如 0.00487 = 0.49%）。
    透過 dividendRate / price 與 trailingAnnualDividendYield 雙重交叉驗證，徹底杜絕 <0.5% 被誤乘 100 倍（如 2408 顯示 44.0%）。
    """
    anchor_pct: Optional[float] = None
    if same_ccy and dividend_rate is not None and dividend_rate > 0 and price is not None and price > 0:
        calc = (dividend_rate / price) * 100.0
        if 0.0 < calc <= 25.0:
            anchor_pct = calc
    if anchor_pct is None and trailing_dy is not None and trailing_dy > 0:
        cand_t = trailing_dy * 100.0 if trailing_dy < 0.5 else trailing_dy
        if 0.0 < cand_t <= 25.0:
            anchor_pct = cand_t

    if raw_dy is not None and raw_dy >= 0:
        if raw_dy == 0:
            return 0.0
        if anchor_pct is not None:
            cands = [c for c in (raw_dy, raw_dy * 100.0) if 0.0 < c <= 25.0]
            if cands:
                best = min(cands, key=lambda c: abs(c - anchor_pct))
                if abs(best - anchor_pct) > 2.0 and (best > anchor_pct * 3.0 or anchor_pct > best * 3.0):
                    return round(anchor_pct, 2)
                return round(best, 2)
            return round(anchor_pct, 2)
        if raw_dy <= 25.0:
            return round(raw_dy, 2)
        return None

    if anchor_pct is not None:
        return round(anchor_pct, 2)
    return None


def fetch_valuation_snapshot(
    code: str,
    market: MarketType = "TW",
    cache: Optional[LocalDiskCache] = None,
    ttl_minutes: int = 720,
) -> tuple[Optional[ValuationSnapshot], SourceHealth]:
    symbol = f"{code}.{market}"
    cache_key = f"valuation_{code}_{market}"
    source_name = f"valuation:{symbol}"

    if cache is not None:
        cached = cache.get(cache_key, ttl_minutes=ttl_minutes)
        if isinstance(cached, dict):
            try:
                return ValuationSnapshot(**cached), SourceHealth(
                    source_name=source_name,
                    ok=True,
                    record_count=1,
                    from_cache=True,
                )
            except Exception:
                pass

    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info or {}
        t_ccy = str(info.get("currency") or "").upper()
        f_ccy = str(info.get("financialCurrency") or t_ccy).upper()
        same_ccy = (not t_ccy) or (not f_ccy) or (t_ccy == f_ccy)

        price = _finite(info.get("currentPrice") or info.get("regularMarketPrice"))
        trailing_eps = _finite(info.get("trailingEps"))
        forward_eps = _finite(info.get("forwardEps"))
        book_value = _finite(info.get("bookValue"))

        pe = _finite(info.get("trailingPE"))
        if pe is None and same_ccy and price and trailing_eps and trailing_eps > 0:
            pe = price / trailing_eps
        if pe is not None and (pe <= 0 or pe > 500):
            pe = None

        pb = _finite(info.get("priceToBook"))
        if pb is None and same_ccy and price and book_value and book_value > 0:
            pb = price / book_value
        pb = sanitize_pb(pb, trading_currency=t_ccy, financial_currency=f_ccy)

        raw_dy = _finite(info.get("dividendYield"))
        trailing_dy = _finite(info.get("trailingAnnualDividendYield"))
        div_rate = _finite(info.get("dividendRate"))
        dy_pct = sanitize_dividend_yield(
            raw_dy,
            trailing_dy=trailing_dy,
            dividend_rate=div_rate,
            price=price,
            same_ccy=same_ccy,
        )

        mcap = _finite(info.get("marketCap"))
        mcap_b = round(mcap / 1e8, 1) if mcap and mcap > 0 else None  # 換算為「億元」

        quarterly_items: list[QuarterlyEpsItem] = []
        try:
            q_stmt = ticker.quarterly_income_stmt
            if q_stmt is not None and not q_stmt.empty:
                for col in list(q_stmt.columns)[:8]:
                    period_label = str(col.date())[:7] if hasattr(col, "date") else str(col)[:7]
                    eps_val = None
                    for row_name in ("Diluted EPS", "Basic EPS"):
                        if row_name in q_stmt.index:
                            eps_val = _finite(q_stmt.at[row_name, col])
                            if eps_val is not None:
                                break
                    rev_val = None
                    for row_name in ("Total Revenue", "Operating Revenue"):
                        if row_name in q_stmt.index:
                            v = _finite(q_stmt.at[row_name, col])
                            if v is not None:
                                rev_val = round(v / 1e8, 2)
                                break
                    ni_val = None
                    for row_name in ("Net Income", "Net Income Common Stockholders"):
                        if row_name in q_stmt.index:
                            v = _finite(q_stmt.at[row_name, col])
                            if v is not None:
                                ni_val = round(v / 1e8, 2)
                                break
                    if eps_val is not None or rev_val is not None or ni_val is not None:
                        quarterly_items.append(
                            QuarterlyEpsItem(
                                period=period_label,
                                eps=round(eps_val, 2) if eps_val is not None else None,
                                revenue_b=rev_val,
                                net_income_b=ni_val,
                            )
                        )
        except Exception:
            pass

        snap = ValuationSnapshot(
            code=code,
            sector=str(info.get("sector") or ""),
            industry=str(info.get("industry") or ""),
            pe_ratio=round(pe, 1) if pe is not None else None,
            pb_ratio=pb,
            dividend_yield_pct=dy_pct,
            trailing_eps=round(trailing_eps, 2) if trailing_eps is not None else None,
            forward_eps=round(forward_eps, 2) if forward_eps is not None else None,
            book_value=round(book_value, 2) if book_value is not None else None,
            market_cap_b=mcap_b,
            quarterly_history=quarterly_items,
        )
        if cache is not None:
            cache.set(cache_key, snap.model_dump())

        return snap, SourceHealth(
            source_name=source_name,
            ok=True,
            record_count=1 + len(quarterly_items),
            from_cache=False,
        )
    except Exception as exc:
        return None, SourceHealth(
            source_name=source_name,
            ok=False,
            record_count=0,
            from_cache=False,
            error=str(exc),
        )
