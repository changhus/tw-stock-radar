from __future__ import annotations
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from radar.schemas import (
    HotStockItem,
    MarketBreadthBucket,
    MarketBreadthSnapshot,
    MarketCandidateRow,
)


def _tw_tick_size(price: Decimal) -> Decimal:
    """台股上市櫃官方升降單位（元）。"""
    if price < Decimal("10"):
        return Decimal("0.01")
    if price < Decimal("50"):
        return Decimal("0.05")
    if price < Decimal("100"):
        return Decimal("0.1")
    if price < Decimal("500"):
        return Decimal("0.5")
    if price < Decimal("1000"):
        return Decimal("1")
    return Decimal("5")


def calc_tw_limit_prices(prev_close: float) -> tuple[float, float]:
    """依證交所／櫃買中心 ±10% 升降單位規則精算漲停價與跌停價。"""
    if prev_close <= 0:
        return 0.0, 0.0
    p = Decimal(str(round(prev_close, 4)))
    raw_up = p * Decimal("1.10")
    tick_up = _tw_tick_size(raw_up)
    limit_up = (raw_up / tick_up).to_integral_value(rounding=ROUND_FLOOR) * tick_up

    raw_dn = p * Decimal("0.90")
    tick_dn = _tw_tick_size(raw_dn)
    limit_down = (raw_dn / tick_dn).to_integral_value(rounding=ROUND_CEILING) * tick_dn
    return float(limit_up), float(limit_down)


def detect_tw_limit_status(close: float, change: float) -> tuple[bool, bool]:
    """判斷是否達台股官方漲停／跌停價（排除非正價或新上市異常）。"""
    prev_close = close - change
    if close <= 0 or prev_close <= 0:
        return False, False
    pct = (change / prev_close) * 100.0
    lim_up, lim_dn = calc_tw_limit_prices(prev_close)
    is_up = (lim_up > 0) and (close >= lim_up - 1e-6) and (pct >= 9.0)
    is_dn = (lim_dn > 0) and (close <= lim_dn + 1e-6) and (pct <= -9.0)
    return is_up, is_dn


def compute_market_breadth(
    rows: list[MarketCandidateRow],
    trade_date: str = "",
) -> MarketBreadthSnapshot:
    """純離線統計全台股普通股漲跌家數分布（11 區間長條圖 + 漲跌停家數，總和嚴格守恆）。"""
    bucket_defs: list[tuple[str, str]] = [
        (">5%", "up"),
        ("3~5%", "up"),
        ("2~3%", "up"),
        ("1~2%", "up"),
        ("0~1%", "up"),
        ("0%", "flat"),
        ("0~-1%", "down"),
        ("-1~-2%", "down"),
        ("-2~-3%", "down"),
        ("-3~-5%", "down"),
        ("<-5%", "down"),
    ]
    counts = [0] * len(bucket_defs)
    limit_up = 0
    limit_down = 0
    up_cnt = 0
    flat_cnt = 0
    down_cnt = 0

    for r in rows:
        if r.close <= 0:
            continue
        is_lu = r.is_limit_up
        is_ld = r.is_limit_down
        if not is_lu and not is_ld and r.change != 0.0:
            is_lu, is_ld = detect_tw_limit_status(r.close, r.change)
        if is_lu:
            limit_up += 1
        elif is_ld:
            limit_down += 1

        pct = float(r.pct_change)
        if pct > 0:
            up_cnt += 1
            if pct > 5.0:
                counts[0] += 1
            elif pct > 3.0:
                counts[1] += 1
            elif pct > 2.0:
                counts[2] += 1
            elif pct > 1.0:
                counts[3] += 1
            else:
                counts[4] += 1
        elif pct < 0:
            down_cnt += 1
            if pct >= -1.0:
                counts[6] += 1
            elif pct >= -2.0:
                counts[7] += 1
            elif pct >= -3.0:
                counts[8] += 1
            elif pct >= -5.0:
                counts[9] += 1
            else:
                counts[10] += 1
        else:
            flat_cnt += 1
            counts[5] += 1

    buckets = [
        MarketBreadthBucket(label=lbl, count=cnt, tone=tone)  # type: ignore[arg-type]
        for (lbl, tone), cnt in zip(bucket_defs, counts)
    ]
    return MarketBreadthSnapshot(
        trade_date=trade_date,
        total_stocks=up_cnt + flat_cnt + down_cnt,
        limit_up_count=limit_up,
        limit_down_count=limit_down,
        up_count=up_cnt,
        flat_count=flat_cnt,
        down_count=down_cnt,
        buckets=buckets,
    )


def compute_hot_rankings(
    rows: list[MarketCandidateRow],
    top_n: int = 20,
    min_vol_for_pct: int = 100,
) -> dict[str, list[HotStockItem]]:
    """純離線計算 6 大全市場熱股排行：強勢股、弱勢股、成交量、成交額、漲停股、跌停股。"""

    def _to_hot(r: MarketCandidateRow) -> HotStockItem:
        is_lu, is_ld = r.is_limit_up, r.is_limit_down
        if not is_lu and not is_ld and r.change != 0.0:
            is_lu, is_ld = detect_tw_limit_status(r.close, r.change)
        return HotStockItem(
            code=r.code,
            name=r.name,
            market=r.market,
            industry=r.industry or "其他業",
            close=round(r.close, 2),
            change=round(r.change, 2),
            pct_change=round(r.pct_change, 2),
            volume_lots=int(r.volume_lots),
            turnover_m=round(r.turnover_m, 1),
            is_limit_up=is_lu,
            is_limit_down=is_ld,
        )

    valid = [_to_hot(r) for r in rows if r.close > 0]
    liquid = [h for h in valid if h.volume_lots >= min_vol_for_pct]

    strong = sorted(
        [h for h in liquid if h.pct_change > 0],
        key=lambda h: (-h.pct_change, -h.turnover_m, h.code),
    )[:top_n]
    weak = sorted(
        [h for h in liquid if h.pct_change < 0],
        key=lambda h: (h.pct_change, -h.turnover_m, h.code),
    )[:top_n]
    volume = sorted(
        valid,
        key=lambda h: (-h.volume_lots, -h.turnover_m, h.code),
    )[:top_n]
    turnover = sorted(
        valid,
        key=lambda h: (-h.turnover_m, -h.volume_lots, h.code),
    )[:top_n]
    limit_up = sorted(
        [h for h in valid if h.is_limit_up],
        key=lambda h: (-h.turnover_m, -h.volume_lots, h.code),
    )[:30]
    limit_down = sorted(
        [h for h in valid if h.is_limit_down],
        key=lambda h: (-h.turnover_m, -h.volume_lots, h.code),
    )[:30]

    return {
        "strong": strong,
        "weak": weak,
        "volume": volume,
        "turnover": turnover,
        "limit_up": limit_up,
        "limit_down": limit_down,
    }
