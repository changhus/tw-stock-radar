from __future__ import annotations
import datetime
import math
from typing import Optional
from radar.schemas import (
    DividendRecord,
    HoldingLot,
    HoldingPnLRow,
    OwnerPortfolioStats,
    PortfolioSummary,
    RealizedTrade,
    RealizedTradePnLRow,
    SecurityCategoryType,
)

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


def tw_tick_size(price: float, security_type: SecurityCategoryType = "stock") -> float:
    """台股官方升降單位（Tick Size）：ETF <50 為 0.01、≥50 為 0.05；一般個股分 6 級距。"""
    p = max(float(price), 0.0)
    if security_type in ("etf", "bond_etf"):
        return 0.01 if p < 50.0 else 0.05
    if p < 10.0:
        return 0.01
    if p < 50.0:
        return 0.05
    if p < 100.0:
        return 0.1
    if p < 500.0:
        return 0.5
    if p < 1000.0:
        return 1.0
    return 5.0


def ceil_tw_tick(price: float, security_type: SecurityCategoryType = "stock") -> float:
    """無條件進位至最近一個合法台股委託價位（Tick）。"""
    p = max(float(price), 0.0)
    if p <= 0.0:
        return 0.0
    step = tw_tick_size(p, security_type)
    # 避免浮點數 1095.14 / 5 出現微誤差
    ticks = math.ceil((p / step) - 1e-9)
    cand = round(ticks * step, 2)
    # 若剛好跨進下一級距（例如 999.9 -> 1000.0），確保符合新級距步長
    step2 = tw_tick_size(cand, security_type)
    if step2 > step:
        cand = round(math.ceil((cand / step2) - 1e-9) * step2, 2)
    return cand


def compute_tw_breakeven_tick(
    total_cost: int,
    shares: int,
    fee_discount: float = 0.6,
    security_type: SecurityCategoryType = "stock",
    min_fee_regular: int = 20,
    min_fee_odd_lot: int = 1,
) -> tuple[float, int]:
    """精算台股實際可成交保本掛單價（保證扣除 6 折手續費與證交稅後淨損益 >= 0）及該價賣出淨損益。"""
    if shares <= 0 or total_cost <= 0:
        return 0.0, 0
    tax_rate = TW_TAX_RATE_MAP.get(security_type, 0.003)
    sell_drag = TW_BROKER_FEE_RATE * max(fee_discount, 0.0) + tax_rate
    raw_be = total_cost / max(shares * (1.0 - sell_drag), 1e-6)
    p = ceil_tw_tick(raw_be, security_type)
    for _ in range(20):
        gross = int(round(p * shares))
        s_fee = compute_tw_broker_fee(
            gross,
            fee_discount=fee_discount,
            shares=shares,
            min_fee_regular=min_fee_regular,
            min_fee_odd_lot=min_fee_odd_lot,
        )
        s_tax = compute_tw_sell_tax(gross, security_type)
        net_pnl = gross - s_fee - s_tax - total_cost
        if net_pnl >= 0:
            return round(p, 2), int(net_pnl)
        step = tw_tick_size(p, security_type)
        p = round(p + step, 2)
    gross = int(round(p * shares))
    s_fee = compute_tw_broker_fee(gross, fee_discount=fee_discount, shares=shares, min_fee_regular=min_fee_regular, min_fee_odd_lot=min_fee_odd_lot)
    s_tax = compute_tw_sell_tax(gross, security_type)
    return round(p, 2), int(gross - s_fee - s_tax - total_cost)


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
    is_us = str(lot.market).upper() == "US"
    tax_rate = 0.0 if is_us else TW_TAX_RATE_MAP.get(lot.security_type, 0.003)
    div_adj = max(0, int(getattr(lot, "cash_dividend", 0) or 0))
    eff_cost_for_be = max(0, total_cost - div_adj)
    sell_drag = TW_BROKER_FEE_RATE * max(lot.fee_discount, 0.0) + tax_rate
    breakeven = round(eff_cost_for_be / max(lot.shares * (1.0 - sell_drag), 1e-6), 2)
    if is_us:
        be_tick_price, be_tick_pnl = breakeven, 0
    else:
        be_tick_price, be_tick_pnl = compute_tw_breakeven_tick(
            total_cost=eff_cost_for_be,
            shares=lot.shares,
            fee_discount=lot.fee_discount,
            security_type=lot.security_type,
            min_fee_regular=min_fee_regular,
            min_fee_odd_lot=min_fee_odd_lot,
        )
    cash_cost = 0 if lot.is_gift else total_cost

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
        est_sell_tax = 0 if is_us else compute_tw_sell_tax(market_value, lot.security_type)
        net_proceeds = market_value - est_sell_fee - est_sell_tax
        unrealized_pnl = net_proceeds - total_cost + div_adj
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
        breakeven_tick_price=be_tick_price,
        breakeven_tick_net_pnl=be_tick_pnl,
        cash_cost=cash_cost,
    )


def compute_realized_trade_pnl(
    trade: RealizedTrade,
    min_fee_regular: int = 20,
    min_fee_odd_lot: int = 1,
) -> RealizedTradePnLRow:
    """精算已實現賣出交易：買進成本＋賣出淨入帳（含券商折數手續費與台股證交稅）。"""
    buy_gross = int(round(trade.buy_price * trade.shares))
    sell_gross = int(round(trade.sell_price * trade.shares))

    buy_fee_used = (
        int(trade.buy_fee)
        if (trade.buy_fee is not None and trade.buy_fee >= 0)
        else compute_tw_broker_fee(
            buy_gross,
            fee_discount=trade.fee_discount,
            shares=trade.shares,
            min_fee_regular=min_fee_regular,
            min_fee_odd_lot=min_fee_odd_lot,
        )
    )
    sell_fee_used = (
        int(trade.sell_fee)
        if (trade.sell_fee is not None and trade.sell_fee >= 0)
        else compute_tw_broker_fee(
            sell_gross,
            fee_discount=trade.fee_discount,
            shares=trade.shares,
            min_fee_regular=min_fee_regular,
            min_fee_odd_lot=min_fee_odd_lot,
        )
    )
    is_us_trade = str(trade.market).upper() == "US"
    sell_tax_used = (
        int(trade.sell_tax)
        if (trade.sell_tax is not None and trade.sell_tax >= 0)
        else (0 if is_us_trade else compute_tw_sell_tax(sell_gross, trade.security_type))
    )

    total_cost = buy_gross + buy_fee_used
    net_proceeds = sell_gross - sell_fee_used - sell_tax_used
    div_adj = max(0, int(getattr(trade, "cash_dividend", 0) or 0))
    realized_pnl = net_proceeds - total_cost + div_adj
    roi_pct = round((realized_pnl / total_cost) * 100.0, 2) if total_cost > 0 else 0.0

    holding_days: Optional[int] = None
    try:
        bd = datetime.date.fromisoformat(trade.buy_date[:10])
        sd = datetime.date.fromisoformat(trade.sell_date[:10])
        holding_days = max(0, (sd - bd).days)
    except ValueError:
        pass

    return RealizedTradePnLRow(
        trade=trade,
        holding_days=holding_days,
        buy_gross=buy_gross,
        buy_fee_used=buy_fee_used,
        sell_gross=sell_gross,
        sell_fee_used=sell_fee_used,
        sell_tax_used=sell_tax_used,
        total_cost=total_cost,
        net_proceeds=net_proceeds,
        realized_net_pnl=realized_pnl,
        realized_roi_pct=roi_pct,
    )


def compute_portfolio_summary(
    lots: list[HoldingLot],
    price_map: dict[str, tuple[float, str]],
    as_of_date: Optional[datetime.date] = None,
    min_fee_regular: int = 20,
    min_fee_odd_lot: int = 1,
    realized_trades: Optional[list[RealizedTrade]] = None,
    dividends: Optional[list[DividendRecord]] = None,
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

    realized_rows: list[RealizedTradePnLRow] = [
        compute_realized_trade_pnl(
            t,
            min_fee_regular=min_fee_regular,
            min_fee_odd_lot=min_fee_odd_lot,
        )
        for t in (realized_trades or [])
    ]
    div_list = list(dividends or [])

    tot_realized_cost = sum(r.total_cost for r in realized_rows)
    tot_realized_pnl = sum(r.realized_net_pnl for r in realized_rows)
    tot_dividends = sum(d.total_cash for d in div_list)
    tot_pnl_with_div = tot_pnl + tot_realized_pnl + tot_dividends
    tot_capital = priced_cost + tot_realized_cost
    tot_ret_with_div = round((tot_pnl_with_div / tot_capital) * 100.0, 2) if tot_capital > 0 else None

    # 依購買者 (owner) 分組統計未實現、已實現、現金股利與含息總報酬率
    owner_order: list[str] = []
    for o in (
        [r.lot.owner or "自選股1" for r in rows]
        + [r.trade.owner or "自選股1" for r in realized_rows]
        + [d.owner or "自選股1" for d in div_list]
    ):
        if o not in owner_order:
            owner_order.append(o)

    owner_stats: list[OwnerPortfolioStats] = []
    for owner in owner_order:
        o_rows = [r for r in rows if (r.lot.owner or "自選股1") == owner]
        o_real = [r for r in realized_rows if (r.trade.owner or "自選股1") == owner]
        o_divs = [d for d in div_list if (d.owner or "自選股1") == owner]

        o_h_cost = sum(r.total_cost for r in o_rows)
        o_priced_cost = sum(r.total_cost for r in o_rows if r.unrealized_net_pnl is not None)
        o_mv = sum(r.market_value or 0 for r in o_rows if r.market_value is not None)
        o_unr = sum(r.unrealized_net_pnl or 0 for r in o_rows if r.unrealized_net_pnl is not None)
        o_r_cost = sum(r.total_cost for r in o_real)
        o_r_pnl = sum(r.realized_net_pnl for r in o_real)
        o_div_cash = sum(d.total_cash for d in o_divs)
        o_cap = o_priced_cost + o_r_cost
        o_tot_pnl = o_unr + o_r_pnl + o_div_cash
        o_ret = round((o_tot_pnl / o_cap) * 100.0, 2) if o_cap > 0 else None

        owner_stats.append(
            OwnerPortfolioStats(
                owner=owner,
                holding_count=len(o_rows),
                realized_count=len(o_real),
                dividend_count=len(o_divs),
                holding_cost=o_h_cost,
                holding_market_value=o_mv,
                unrealized_net_pnl=o_unr,
                realized_cost=o_r_cost,
                realized_net_pnl=o_r_pnl,
                total_cash_dividends=o_div_cash,
                total_capital_deployed=o_cap,
                total_pnl_with_dividends=o_tot_pnl,
                total_return_with_dividends_pct=o_ret,
            )
        )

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
        total_realized_net_pnl=tot_realized_pnl,
        total_cash_dividends=tot_dividends,
        total_pnl_with_dividends=tot_pnl_with_div,
        total_return_with_dividends_pct=tot_ret_with_div,
        rows=rows,
        realized_rows=realized_rows,
        dividends=div_list,
        owner_stats=owner_stats,
    )
