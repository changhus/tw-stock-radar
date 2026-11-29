from __future__ import annotations
import datetime
import math
from typing import Optional
from radar.schemas import HoldingLot, HoldingPnLRow, PortfolioSummary, SecurityCategoryType

TW_BROKER_FEE_RATE = 0.001425  # 台灣法定券商手續費上限 0.1425%
TW_TAX_RATE_MAP: dict[SecurityCategoryType, float] = {
    "stock": 0.003,     # 一般個股賣出證交稅 0.3%
    "etf": 0.001,       # 股票型 ETF 賣出證交稅 0.1%
    "bond_etf": 0.0,    # 債券 ETF 免徵證交稅 0%
}


def compute_tw_broker_fee(
    amount: float,
    fee_discount: float = 0.6,
    shares: int = 1000,
    min_fee_regular: int = 20,
    min_fee_odd_lot: int = 1,
) -> int:
    """台股券商手續費精算：無條件捨去至整數元，並套用整張 / 零股最低手續費。"""
    if amount <= 0:
        return 0
    raw = math.floor(amount * TW_BROKER_FEE_RATE * max(fee_discount, 0.0))
    floor_fee = min_fee_regular if shares >= 1000 else min_fee_odd_lot
    return max(floor_fee, raw)


def compute_tw_sell_tax(amount: float, security_type: SecurityCategoryType = "stock") -> int:
    """台股賣出證交稅精算：無條件捨去至整數元（個股 0.3%、股票型 ETF 0.1%、債券 ETF 0%）。"""
    if amount <= 0:
        return 0
    rate = TW_TAX_RATE_MAP.get(security_type, 0.003)
    return math.floor(amount * rate)


def compute_lot_pnl(
    lot: HoldingLot,
    current_price: Optional[float],
    price_date: str = "",
    as_of_date: Optional[datetime.date] = None,
    min_fee_regular: int = 20,
    min_fee_odd_lot: int = 1,
) -> HoldingPnLRow:
    ref_day = as_of_date or datetime.date.today()
    buy_gross = int(round(lot.buy_price * lot.shares))

    if lot.buy_fee is not None and lot.buy_fee >= 0:
        buy_fee_used = int(lot.buy_fee)
        buy_fee_auto = False
    else:
        buy_fee_used = compute_tw_broker_fee(
            buy_gross,
            fee_discount=lot.fee_discount,
            shares=lot.shares,
            min_fee_regular=min_fee_regular,
            min_fee_odd_lot=min_fee_odd_lot,
        )
        buy_fee_auto = True

    total_cost = buy_gross + buy_fee_used
    tax_rate = TW_TAX_RATE_MAP.get(lot.security_type, 0.003)
    sell_drag = TW_BROKER_FEE_RATE * max(lot.fee_discount, 0.0) + tax_rate
    breakeven = round(total_cost / max(lot.shares * (1.0 - sell_drag), 1e-6), 2)

    holding_days: Optional[int] = None
    try:
        bd = datetime.date.fromisoformat(lot.buy_date[:10])
        holding_days = max(0, (ref_day - bd).days)
    except ValueError:
        pass

    market_value: Optional[int] = None
    est_sell_fee: Optional[int] = None
    est_sell_tax: Optional[int] = None
    net_proceeds: Optional[int] = None
    unrealized_pnl: Optional[int] = None
    net_roi_pct: Optional[float] = None

    if current_price is not None and math.isfinite(current_price) and current_price > 0:
        market_value = int(round(current_price * lot.shares))
        est_sell_fee = compute_tw_broker_fee(
            market_value,
            fee_discount=lot.fee_discount,
            shares=lot.shares,
            min_fee_regular=min_fee_regular,
            min_fee_odd_lot=min_fee_odd_lot,
        )
        est_sell_tax = compute_tw_sell_tax(market_value, lot.security_type)
        net_proceeds = market_value - est_sell_fee - est_sell_tax
        unrealized_pnl = net_proceeds - total_cost
        net_roi_pct = round((unrealized_pnl / total_cost) * 100.0, 2) if total_cost > 0 else 0.0

    return HoldingPnLRow(
        lot=lot,
        current_price=round(current_price, 2) if current_price is not None else None,
        price_date=price_date,
        holding_days=holding_days,
        buy_gross=buy_gross,
        buy_fee_used=buy_fee_used,
        buy_fee_is_auto=buy_fee_auto,
        total_cost=total_cost,
        market_value=market_value,
        est_sell_fee=est_sell_fee,
        est_sell_tax=est_sell_tax,
        tax_rate_pct=round(tax_rate * 100.0, 2),
        net_proceeds=net_proceeds,
        unrealized_net_pnl=unrealized_pnl,
        net_roi_pct=net_roi_pct,
        breakeven_price=breakeven,
    )


def compute_portfolio_summary(
    lots: list[HoldingLot],
    price_map: dict[str, tuple[float, str]],
    as_of_date: Optional[datetime.date] = None,
    min_fee_regular: int = 20,
    min_fee_odd_lot: int = 1,
) -> PortfolioSummary:
    ref_day = as_of_date or datetime.date.today()
    rows: list[HoldingPnLRow] = []
    tot_cost = 0
    tot_mv = 0
    tot_buy_fee = 0
    tot_sell_fee = 0
    tot_sell_tax = 0
    tot_pnl = 0
    priced_cnt = 0
    priced_cost = 0

    for lot in lots:
        p_info = price_map.get(lot.code.upper())
        cur_p = p_info[0] if p_info else None
        p_dt = p_info[1] if p_info else ""
        row = compute_lot_pnl(
            lot,
            current_price=cur_p,
            price_date=p_dt,
            as_of_date=ref_day,
            min_fee_regular=min_fee_regular,
            min_fee_odd_lot=min_fee_odd_lot,
        )
        rows.append(row)
        tot_cost += row.total_cost
        tot_buy_fee += row.buy_fee_used
        if row.market_value is not None and row.unrealized_net_pnl is not None:
            priced_cnt += 1
            priced_cost += row.total_cost
            tot_mv += row.market_value
            tot_sell_fee += row.est_sell_fee or 0
            tot_sell_tax += row.est_sell_tax or 0
            tot_pnl += row.unrealized_net_pnl

    roi = round((tot_pnl / priced_cost) * 100.0, 2) if priced_cost > 0 else None
    return PortfolioSummary(
        as_of_date=ref_day.isoformat(),
        lot_count=len(rows),
        priced_lot_count=priced_cnt,
        total_cost=tot_cost,
        total_market_value=tot_mv,
        total_buy_fees=tot_buy_fee,
        total_est_sell_fees=tot_sell_fee,
        total_est_sell_tax=tot_sell_tax,
        total_unrealized_net_pnl=tot_pnl,
        total_net_roi_pct=roi,
        rows=rows,
    )
