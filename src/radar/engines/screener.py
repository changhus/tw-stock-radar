from __future__ import annotations
import datetime
from radar.schemas import MarketCandidateRow, MarketScreenerResult, ScreenerPick


def screen_quality_trend_stocks(
    rows: list[MarketCandidateRow],
    min_turnover_m: float = 50.0,
    max_pe: float = 35.0,
    max_per_sector: int = 3,
    top_n_add: int = 10,
    top_n_hold: int = 10,
) -> MarketScreenerResult:
    """純離線確定性全市場績優股初篩器：分成「建議加碼（成長＋法人買超）」與「建議續抱（低估＋高殖利率）」。"""
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    universe = len(rows)
    passed_liq = 0
    red_excluded = 0

    add_pool: list[ScreenerPick] = []
    hold_pool: list[ScreenerPick] = []

    for r in rows:
        if r.has_red_flag:
            red_excluded += 1
            continue
        if r.turnover_m < min_turnover_m or r.volume_lots < 300:
            continue
        passed_liq += 1

        if r.pe_ratio is None or r.pe_ratio <= 0 or r.pe_ratio > max_pe:
            continue
        # 剔除單日漲停追高過熱或長黑破線崩跌
        if r.pct_change >= 8.5 or r.pct_change <= -5.5:
            continue

        # --- 軌道 A：趨勢加碼候選（績優營收成長 + 三大法人近 5 日買超 + 合理本益比）---
        rev_growth_ok = (r.rev_yoy_pct is not None and r.rev_yoy_pct >= 10.0) or (
            r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct >= 10.0
        )
        chips_bull_ok = r.total_5d_lots > 0 and (r.foreign_5d_lots > 0 or r.trust_5d_lots > 0)
        if rev_growth_ok and chips_bull_ok and r.pe_ratio <= 28.0 and r.pct_change >= -2.5:
            score = 52.0
            reasons: list[str] = []
            if r.rev_yoy_pct is not None and r.rev_yoy_pct >= 25.0:
                score += 14.0
                reasons.append(f"月營收YoY +{r.rev_yoy_pct:.1f}%")
            elif r.rev_yoy_pct is not None and r.rev_yoy_pct >= 10.0:
                score += 8.0
                reasons.append(f"月營收YoY +{r.rev_yoy_pct:.1f}%")
            if r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct >= 15.0:
                score += 7.0
                reasons.append(f"累計營收+{r.rev_cum_yoy_pct:.1f}%")

            if r.foreign_5d_lots > 0 and r.trust_5d_lots > 0:
                score += 14.0
                reasons.append(f"土洋同買(外{r.foreign_5d_lots:+d}/投{r.trust_5d_lots:+d}張)")
            elif r.trust_streak_days >= 2 or r.trust_5d_lots > 0:
                score += 10.0
                reasons.append(f"投信5日買超{r.trust_5d_lots:+d}張")
            else:
                score += 7.0
                reasons.append(f"外資5日買超{r.foreign_5d_lots:+d}張")

            if r.pe_ratio <= 16.0:
                score += 9.0
                reasons.append(f"低PE {r.pe_ratio:.1f}")
            elif r.pe_ratio <= 22.0:
                score += 5.0
                reasons.append(f"合理PE {r.pe_ratio:.1f}")

            if r.dividend_yield_pct is not None and r.dividend_yield_pct >= 3.5:
                score += 4.0
                reasons.append(f"殖利率 {r.dividend_yield_pct:.1f}%")

            add_pool.append(
                ScreenerPick(
                    code=r.code,
                    name=r.name,
                    market=r.market,
                    industry=r.industry or "其他",
                    recommendation="建議加碼",
                    score=round(min(score, 100.0), 1),
                    close=r.close,
                    pct_change=r.pct_change,
                    turnover_m=r.turnover_m,
                    pe_ratio=r.pe_ratio,
                    pb_ratio=r.pb_ratio,
                    dividend_yield_pct=r.dividend_yield_pct,
                    rev_yoy_pct=r.rev_yoy_pct,
                    rev_cum_yoy_pct=r.rev_cum_yoy_pct,
                    foreign_5d_lots=r.foreign_5d_lots,
                    trust_5d_lots=r.trust_5d_lots,
                    total_5d_lots=r.total_5d_lots,
                    reasons=reasons[:4],
                )
            )

        # --- 軌道 B：穩健續抱候選（價值低估 + 高殖利率保護 + 基本面不衰退 + 籌碼無大賣）---
        value_ok = r.pe_ratio <= 18.0 and (
            (r.dividend_yield_pct is not None and r.dividend_yield_pct >= 3.8)
            or (r.pb_ratio is not None and r.pb_ratio <= 1.8)
        )
        rev_not_bad = (r.rev_cum_yoy_pct is None) or (r.rev_cum_yoy_pct >= -5.0)
        chips_stable = r.total_5d_lots >= -500 and r.foreign_streak_days > -4
        if value_ok and rev_not_bad and chips_stable:
            score = 54.0
            reasons = []
            if r.dividend_yield_pct is not None and r.dividend_yield_pct >= 5.0:
                score += 15.0
                reasons.append(f"高殖利率 {r.dividend_yield_pct:.1f}%")
            elif r.dividend_yield_pct is not None and r.dividend_yield_pct >= 3.8:
                score += 10.0
                reasons.append(f"穩健殖利率 {r.dividend_yield_pct:.1f}%")

            if r.pe_ratio <= 12.0:
                score += 12.0
                reasons.append(f"低PE {r.pe_ratio:.1f}")
            else:
                score += 7.0
                reasons.append(f"PE {r.pe_ratio:.1f}")

            if r.pb_ratio is not None and r.pb_ratio <= 1.5:
                score += 7.0
                reasons.append(f"低PB {r.pb_ratio:.2f}")

            if r.total_5d_lots > 0:
                score += 8.0
                reasons.append(f"法人5日淨買{r.total_5d_lots:+d}張")
            if r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct >= 5.0:
                score += 5.0
                reasons.append(f"累計營收+{r.rev_cum_yoy_pct:.1f}%")

            hold_pool.append(
                ScreenerPick(
                    code=r.code,
                    name=r.name,
                    market=r.market,
                    industry=r.industry or "其他",
                    recommendation="建議續抱",
                    score=round(min(score, 100.0), 1),
                    close=r.close,
                    pct_change=r.pct_change,
                    turnover_m=r.turnover_m,
                    pe_ratio=r.pe_ratio,
                    pb_ratio=r.pb_ratio,
                    dividend_yield_pct=r.dividend_yield_pct,
                    rev_yoy_pct=r.rev_yoy_pct,
                    rev_cum_yoy_pct=r.rev_cum_yoy_pct,
                    foreign_5d_lots=r.foreign_5d_lots,
                    trust_5d_lots=r.trust_5d_lots,
                    total_5d_lots=r.total_5d_lots,
                    reasons=reasons[:4],
                )
            )

    def _diversified_top(pool: list[ScreenerPick], limit: int, exclude_codes: set[str]) -> list[ScreenerPick]:
        ordered = sorted(pool, key=lambda p: (-p.score, -p.total_5d_lots, p.code))
        selected: list[ScreenerPick] = []
        sector_cnt: dict[str, int] = {}
        for pick in ordered:
            if pick.code in exclude_codes:
                continue
            ind = pick.industry or "其他"
            if sector_cnt.get(ind, 0) >= max_per_sector:
                continue
            sector_cnt[ind] = sector_cnt.get(ind, 0) + 1
            selected.append(pick)
            if len(selected) >= limit:
                break
        return selected

    add_picks = _diversified_top(add_pool, top_n_add, exclude_codes=set())
    add_codes = {p.code for p in add_picks}
    hold_picks = _diversified_top(hold_pool, top_n_hold, exclude_codes=add_codes)

    return MarketScreenerResult(
        generated_at=now_str,
        universe_scanned=universe,
        passed_liquidity=passed_liq,
        red_flag_excluded=red_excluded,
        add_picks=add_picks,
        hold_picks=hold_picks,
        notes=[
            f"初篩條件：排除重訊紅旗、日成交額 >= {min_turnover_m:.0f} 百萬元、0 < PE <= {max_pe:.0f}、不追單日漲停 (>=+8.5%)。",
            f"產業正交分散：每個台灣官方產業別上限 {max_per_sector} 檔，避免單一族群過度集中。",
        ],
    )
