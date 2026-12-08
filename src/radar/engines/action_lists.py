"""一鍵選／一鍵賣清單（純離線、確定性；嚴禁聯網）。

買進清單（三層都要過，任一層不過就不列入）：
- 市場層：低位區狀態為「投降日」或「恐慌區」。
- 個股層：標的須同時是 screener 的 add_picks（已通過流動性 min_turnover_m、
  紅旗排除與技術稽核，score 即為評分達標的依據）、三刀流收復小橘（240MA）
  或多頭排列、日線收盤站上 MA20／MA60。
- 風險層：停損價明確（20 日低點 support_20d）、風險報酬比 >= 1.5。
  風險報酬比為「收盤價代理估算」：停損＝20 日低點、目標＝20 日高點，
  與 scoring.py 的參考停損／目標結構相同，僅供篩選參考，非下單價。
  60 分 K 只對自選股計算，故買進清單目前僅限自選股範圍。

賣出清單（任一觸發即列入，僅限持股——賣出以持有部位為準）：
- 60 分 K 跌破小綠（關羽 60MA）或位於其下；
- 日線收盤位於 MA20／MA60 之下；
- 技術評分轉差（tech_score < 0）或列入處置／注意股；
- 停損／停利代理觸發（現價跌破 20 日低點／觸及 20 日高點）；
- VIX >= 30 且該持股未實現報酬率為負。
"""
from __future__ import annotations

from typing import Optional

from radar.schemas import (
    ActionListPick,
    LowZoneState,
    PortfolioSummary,
    ScreenerPick,
    StockReportRecord,
)


def _proxy_risk_reward(
    close: Optional[float],
    support_20d: Optional[float],
    resistance_20d: Optional[float],
) -> Optional[float]:
    """收盤價代理風險報酬比：(目標－收盤)／(收盤－停損)。任一條件不成立回傳 None。"""
    if close is None or support_20d is None or resistance_20d is None:
        return None
    if close <= support_20d or resistance_20d <= close:
        return None
    return round((resistance_20d - close) / (close - support_20d), 2)


def build_buy_list(
    add_picks: list[ScreenerPick],
    records_by_code: dict[str, StockReportRecord],
    low_zone: Optional[LowZoneState],
    *,
    min_risk_reward: float = 1.5,
) -> list[ActionListPick]:
    """三層皆過才列入買進清單；市場層未過時回傳空清單。"""
    if low_zone is None or low_zone.state not in ("投降日", "恐慌區"):
        return []
    market_gate = f"市場層：低位區「{low_zone.state}」（{low_zone.trade_date}）"
    out: list[ActionListPick] = []
    for pick in add_picks:
        record = records_by_code.get(pick.code)
        if record is None or record.tech is None:
            continue
        tech = record.tech
        tech_60m = record.tech_60m
        if tech_60m is None:
            continue
        gates: list[str] = [market_gate]
        reasons: list[str] = []

        blade_ok = tech_60m.reclaimed_ma240 or tech_60m.formation == "多方排列"
        if tech_60m.reclaimed_ma240:
            reasons.append("三刀流：60 分 K 收復小橘（240MA），空方結束")
        elif tech_60m.formation == "多方排列":
            reasons.append("三刀流：多方排列（收盤＞20MA＞60MA＞240MA）")
        else:
            reasons.append(f"三刀流未過：{tech_60m.formation}")
        if blade_ok:
            gates.append("個股層：三刀流收復小橘或多頭排列")

        daily_ok = (
            tech.ma20 is not None
            and tech.close is not None
            and tech.close > tech.ma20
            and tech.ma60 is not None
            and tech.close > tech.ma60
        )
        if daily_ok:
            gates.append("個股層：日線站上 MA20／MA60")
            reasons.append(f"日線收盤 {tech.close:.2f} 站上 MA20／MA60")
        else:
            reasons.append("日線未站上 MA20／MA60")
        gates.append(f"個股層：篩選評分 {pick.score:.1f}（建議加碼，流動性已過 min_turnover_m）")

        stop = tech.support_20d
        target = tech.resistance_20d
        rr = _proxy_risk_reward(tech.close, stop, target)
        risk_ok = rr is not None and rr >= min_risk_reward
        if risk_ok and stop is not None and target is not None:
            gates.append(f"風險層：停損 {stop:.2f}、目標 {target:.2f}、風險報酬比 {rr:.2f} ≥ {min_risk_reward}")
            reasons.append(f"風險報酬比 {rr:.2f}（收盤價代理估算：停損＝20 日低點、目標＝20 日高點）")
        else:
            reasons.append(
                "風險層未過：風險報酬比不足或停損／目標無效"
                + (f"（代理 R/R＝{rr}）" if rr is not None else "")
            )

        if blade_ok and daily_ok and risk_ok:
            out.append(
                ActionListPick(
                    code=pick.code,
                    name=pick.name,
                    market=pick.market,
                    action="買進",
                    score=pick.score,
                    close=pick.close,
                    pct_change=pick.pct_change,
                    gates_passed=gates,
                    reasons=reasons,
                    stop_loss=stop,
                    target_price=target,
                    risk_reward=rr,
                    blade_formation=tech_60m.formation,
                    blade_reclaimed_ma240=bool(tech_60m.reclaimed_ma240),
                    blade_broke_ma60=bool(tech_60m.broke_ma60),
                )
            )
    out.sort(key=lambda p: (p.score or 0.0), reverse=True)
    return out


def build_sell_list(
    records_by_code: dict[str, StockReportRecord],
    portfolio: Optional[PortfolioSummary],
    vix: Optional[float],
    *,
    disposal_codes: Optional[set[str]] = None,
    notice_codes: Optional[set[str]] = None,
    vix_threshold: float = 30.0,
) -> list[ActionListPick]:
    """賣出清單僅限持股；任一觸發條件成立即列入，並逐條列出觸發原因。"""
    if portfolio is None:
        return []
    disposal_codes = disposal_codes or set()
    notice_codes = notice_codes or set()
    out: list[ActionListPick] = []
    for row in portfolio.rows:
        code = row.lot.code
        record = records_by_code.get(code)
        triggers: list[str] = []
        current_price = row.current_price
        if record is not None and record.tech_60m is not None:
            t60 = record.tech_60m
            if t60.broke_ma60:
                triggers.append("60 分 K 跌破小綠（關羽 60MA）")
            elif t60.above_ma60 is False:
                triggers.append("60 分 K 位於關羽（60MA）之下")
        if record is not None and record.tech is not None:
            tech = record.tech
            if tech.ma20 is not None and tech.close is not None and tech.close < tech.ma20:
                triggers.append(f"日線收盤 {tech.close:.2f} 位於 MA20（{tech.ma20:.2f}）之下")
            if tech.ma60 is not None and tech.close is not None and tech.close < tech.ma60:
                triggers.append(f"日線收盤 {tech.close:.2f} 位於 MA60（{tech.ma60:.2f}）之下")
            if tech.tech_score < 0:
                triggers.append(f"技術評分轉差（tech_score={tech.tech_score}）")
            if current_price is not None:
                if tech.support_20d is not None and current_price < tech.support_20d:
                    triggers.append(f"現價 {current_price:.2f} 跌破 20 日低點 {tech.support_20d:.2f}（停損代理）")
                if tech.resistance_20d is not None and current_price >= tech.resistance_20d:
                    bias20 = (
                        ((current_price - tech.ma20) / tech.ma20 * 100.0)
                        if (tech.ma20 is not None and tech.ma20 > 0)
                        else None
                    )
                    t60_ref = record.tech_60m
                    t60_strong = bool(
                        t60_ref is not None
                        and (t60_ref.formation == "多方排列" or t60_ref.reclaimed_ma240)
                    )
                    daily_strong = bool(
                        tech.tech_score >= 2
                        and (tech.ma5 is None or current_price >= tech.ma5)
                        and (tech.ma20 is not None and current_price > tech.ma20)
                        and (tech.ma60 is None or current_price > tech.ma60)
                    )
                    if bias20 is not None and bias20 >= 12.0:
                        triggers.append(
                            f"現價 {current_price:.2f} 觸及 20 日高點且月乖離過熱 +{bias20:.1f}%（分批停利代理）"
                        )
                    elif not (t60_strong and daily_strong):
                        triggers.append(f"現價 {current_price:.2f} 觸及 20 日高點 {tech.resistance_20d:.2f}（停利代理）")
        if code in disposal_codes:
            triggers.append("列入處置股")
        if code in notice_codes:
            triggers.append("列入注意股")
        if (
            vix is not None
            and vix >= vix_threshold
            and row.net_roi_pct is not None
            and row.net_roi_pct < 0
        ):
            triggers.append(f"VIX {vix:.1f} ≥ {vix_threshold:.0f} 且持股未實現報酬率 {row.net_roi_pct:.1f}% 為負")
        if triggers:
            t60 = record.tech_60m if record is not None else None
            out.append(
                ActionListPick(
                    code=code,
                    name=row.lot.name,
                    market=row.lot.market,
                    action="賣出",
                    close=current_price,
                    gates_passed=[],
                    reasons=triggers,
                    unrealized_roi_pct=row.net_roi_pct,
                    blade_formation=(t60.formation if t60 is not None else None),
                    blade_reclaimed_ma240=bool(t60.reclaimed_ma240) if t60 is not None else False,
                    blade_broke_ma60=bool(t60.broke_ma60) if t60 is not None else False,
                )
            )
    out.sort(key=lambda p: (p.unrealized_roi_pct if p.unrealized_roi_pct is not None else 0.0))
    return out
