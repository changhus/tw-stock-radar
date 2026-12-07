from __future__ import annotations

"""Pure offline deterministic Time Machine (萬次歷史重抽樣模擬)、型態掃描、出場計劃與台股進場前風控引擎.

Inspired by the strongest analytical modules of day-trader-skill (trader-timemachine, trader-exit,
trader-budget, trader-risk, trader-scanner) and adapted natively for Taiwan equities:
- ZERO network imports, ZERO fabrication of missing data.
- Seeded deterministic 10,000-path empirical OHLC bootstrap (stop-first conservative tie-breaking).
- Taiwan tick-size rounding, lot/odd-share position sizing with TW fee & tax math, and PASS/WARN/BLOCK risk gate.
- All 10,000-run simulation labels and verdicts are prefixed with 「萬次」.
"""

import math
from typing import Any, Optional

import numpy as np


DEFAULT_REPLAYS = 10_000
DEFAULT_SEED = 19
DEFAULT_HORIZON_DAYS = 10
MIN_POOL_BARS = 20
HIST_BINS = 24
COIN_FLIP_PP = 5.0
STRONG_EDGE_PP = 15.0
MANY_NEITHER_PCT = 40.0

TW_FEE_RATE = 0.001425
TW_DEFAULT_FEE_DISCOUNT = 0.6
TW_STOCK_TAX_RATE = 0.003
TW_ETF_TAX_RATE = 0.001

DAILY_SETUP_META: dict[str, tuple[str, str]] = {
    "breakout_20d": ("20日收盤創高突破", "bull"),
    "bull_flag": ("多頭旗形壓縮", "bull"),
    "reclaim_ma20": ("重返月線MA20", "bull"),
    "oversold_bounce": ("超賣收紅反彈", "bull"),
    "oversold": ("RSI14超賣(<30)", "neutral"),
}


def tw_tick_size(price: float) -> float:
    """證交所／櫃買中心官方升降單位 (Tick Size)。"""
    p = float(price)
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


def tw_tick_round(price: float, direction: str = "nearest") -> float:
    """依台股升降單位取整；停損向下 (down)、目標四捨五入 (nearest) 或向上 (up)。"""
    p = float(price)
    if not math.isfinite(p) or p <= 0.0:
        return 0.0
    tick = tw_tick_size(p)
    steps = p / tick
    if direction == "down":
        val = math.floor(steps + 1e-9) * tick
    elif direction == "up":
        val = math.ceil(steps - 1e-9) * tick
    else:
        val = round(steps) * tick
    return round(max(tick, val), 2)


def _clean_ohlc_bars(ohlc: list[list[float]]) -> list[tuple[float, float, float, float]]:
    bars: list[tuple[float, float, float, float]] = []
    for row in ohlc or []:
        if not isinstance(row, (list, tuple)) or len(row) < 4:
            continue
        try:
            o, h, lo, c = float(row[0]), float(row[1]), float(row[2]), float(row[3])
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(o) and math.isfinite(h) and math.isfinite(lo) and math.isfinite(c)):
            continue
        if o <= 0 or h <= 0 or lo <= 0 or c <= 0:
            continue
        hi = max(h, o, c)
        low = min(lo, o, c)
        bars.append((o, hi, low, c))
    return bars


def _wilder_rsi14(closes: list[float]) -> list[Optional[float]]:
    n = len(closes)
    out: list[Optional[float]] = [None] * n
    if n < 15:
        return out
    gains = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, n)]
    losses = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, n)]
    avg_g = sum(gains[:14]) / 14.0
    avg_l = sum(losses[:14]) / 14.0
    out[14] = 100.0 if avg_l == 0 else (100.0 - 100.0 / (1.0 + avg_g / avg_l))
    for i in range(15, n):
        avg_g = (avg_g * 13.0 + gains[i - 1]) / 14.0
        avg_l = (avg_l * 13.0 + losses[i - 1]) / 14.0
        out[i] = 100.0 if avg_l == 0 else (100.0 - 100.0 / (1.0 + avg_g / avg_l))
    return out


def detect_daily_setups(ohlc: list[list[float]]) -> list[dict[str, str]]:
    """純離線確定性 5 大日線形態掃描（移植自 day-trader-skill/trader-scanner）。"""
    bars = _clean_ohlc_bars(ohlc)
    n = len(bars)
    if n < 21:
        return []
    closes = [b[3] for b in bars]
    last_c = closes[-1]
    prev_c = closes[-2]
    hits: list[dict[str, str]] = []

    # 1. breakout_20d: 最新收盤價高於前 20 日所有收盤價
    prev20_max = max(closes[-21:-1])
    if last_c > prev20_max:
        pct_over = ((last_c / prev20_max) - 1.0) * 100.0
        lbl, tone = DAILY_SETUP_META["breakout_20d"]
        hits.append({
            "key": "breakout_20d",
            "label": lbl,
            "tone": tone,
            "detail": f"收盤 {last_c:.2f} 突破前20日收盤高點 {prev20_max:.2f} (+{pct_over:.2f}%)",
        })

    # 2. bull_flag: 近5日前的10個交易日漲幅 > 10%，且近5日收盤壓縮在 5% 區間內
    if n >= 16:
        pole_start = closes[-16]
        pole_end = closes[-6]
        flag_slice = closes[-5:]
        flag_lo = min(flag_slice)
        flag_hi = max(flag_slice)
        if pole_start > 0 and flag_lo > 0:
            pole_gain_pct = ((pole_end / pole_start) - 1.0) * 100.0
            flag_rng_pct = ((flag_hi - flag_lo) / flag_lo) * 100.0
            if pole_gain_pct >= 10.0 and flag_rng_pct <= 5.0:
                lbl, tone = DAILY_SETUP_META["bull_flag"]
                hits.append({
                    "key": "bull_flag",
                    "label": lbl,
                    "tone": tone,
                    "detail": f"前10日急漲 +{pole_gain_pct:.1f}%，近5日收盤收斂於 {flag_rng_pct:.1f}% 窄幅旗形",
                })

    # 3. reclaim_ma20: 前一日收於 MA20 下方，今日重新站回 MA20 上方
    if n >= 21:
        ma20_now = sum(closes[-20:]) / 20.0
        ma20_prev = sum(closes[-21:-1]) / 20.0
        if prev_c < ma20_prev and last_c > ma20_now:
            lbl, tone = DAILY_SETUP_META["reclaim_ma20"]
            hits.append({
                "key": "reclaim_ma20",
                "label": lbl,
                "tone": tone,
                "detail": f"收盤 {last_c:.2f} 重新站回20日月線 {ma20_now:.2f}（前日位於月線下）",
            })

    # 4 & 5. oversold / oversold_bounce (Wilder RSI14 < 30)
    rsi_arr = _wilder_rsi14(closes)
    rsi_now = rsi_arr[-1]
    rsi_prev = rsi_arr[-2]
    if rsi_prev is not None and rsi_prev < 30.0 and last_c > prev_c:
        lbl, tone = DAILY_SETUP_META["oversold_bounce"]
        hits.append({
            "key": "oversold_bounce",
            "label": lbl,
            "tone": tone,
            "detail": f"前日 RSI14={rsi_prev:.1f}(<30) 超賣，今日收紅反彈 ({((last_c / prev_c) - 1.0) * 100.0:+.2f}%)",
        })
    elif rsi_now is not None and rsi_now < 30.0:
        lbl, tone = DAILY_SETUP_META["oversold"]
        hits.append({
            "key": "oversold",
            "label": lbl,
            "tone": tone,
            "detail": f"Wilder RSI14={rsi_now:.1f} (<30) 進入短線超賣區，留意止跌訊號",
        })

    return hits


def build_trade_plan(
    *,
    entry: float,
    stop: Optional[float] = None,
    target: Optional[float] = None,
    stop_rule: str = "support",
    stop_param: Optional[float] = None,
    target_r: float = 2.0,
    support_20d: Optional[float] = None,
    atr14: Optional[float] = None,
) -> dict[str, Any]:
    """進場前結構化停損／目標計劃器（台股升降單位取整，確保停損 < 進場 < 目標）。"""
    e = tw_tick_round(entry, "nearest")
    if e <= 0:
        return {"valid": False, "error": "進場價必須大於 0"}

    if stop is not None and stop > 0:
        sl_raw = float(stop)
        sl_label = "自訂／預設防守停損"
    elif stop_rule == "atr" and atr14 is not None and atr14 > 0:
        mult = float(stop_param or 1.5)
        sl_raw = e - mult * float(atr14)
        sl_label = f"{mult:g}×ATR14 停損"
    elif stop_rule == "pct":
        pct = float(stop_param or 5.0)
        sl_raw = e * (1.0 - pct / 100.0)
        sl_label = f"固定 -{pct:g}% 停損"
    elif support_20d is not None and 0 < support_20d < e * 0.992:
        sl_raw = float(support_20d) * 0.995
        sl_label = "20日結構支撐下方"
    elif atr14 is not None and atr14 > 0:
        sl_raw = e - 1.5 * float(atr14)
        sl_label = "1.5×ATR14 停損"
    else:
        sl_raw = e * 0.94
        sl_label = "預設 -6% 停損"

    sl = tw_tick_round(sl_raw, "down")
    if sl >= e:
        sl = tw_tick_round(e * 0.95, "down")
        sl_label = "自動校正 -5% 停損"
    risk = round(e - sl, 4)
    if risk <= 0:
        return {"valid": False, "error": "停損價必須低於進場價"}

    risk_pct = round((risk / e) * 100.0, 2)
    if target is not None and target > e:
        tp = tw_tick_round(target, "nearest")
        r_mult = round((tp - e) / risk, 2)
        tp_label = f"目標價 {tp:.2f} ({r_mult:.2f}R)"
    else:
        r_use = max(0.5, float(target_r or 2.0))
        tp = tw_tick_round(e + r_use * risk, "up")
        r_mult = round((tp - e) / risk, 2)
        tp_label = f"{r_use:g}R 目標"

    if tp <= e:
        return {"valid": False, "error": "目標價必須高於進場價"}

    return {
        "valid": True,
        "entry": round(e, 2),
        "stop": round(sl, 2),
        "target": round(tp, 2),
        "risk_per_share": round(risk, 2),
        "risk_pct": risk_pct,
        "target_pct": round(((tp - e) / e) * 100.0, 2),
        "reward_risk": round((tp - e) / risk, 2),
        "stop_label": sl_label,
        "target_label": tp_label,
    }


def _build_verdict_10k(
    p_target: float,
    p_stop: float,
    p_neither: float,
    avg_r: float,
    r_at_target: float,
    horizon_days: int,
) -> tuple[str, str, str, list[str], Optional[float], Optional[float], Optional[float]]:
    """依 day-trader-skill/timemachine.py 門檻計算萬次模擬公平勝率優勢與誠實判讀（全部以「萬次」開頭）。"""
    decided = p_target + p_stop
    breakeven = 1.0 / (1.0 + max(0.05, r_at_target))
    if decided <= 1e-9:
        return (
            "萬次區間震盪",
            "neutral",
            f"萬次模擬在 {horizon_days} 日內皆未觸及目標或停損，勝負完全取決於到期收盤價。",
            [],
            round(breakeven * 100.0, 1),
            None,
            None,
        )

    share = p_target / decided
    edge_pp = (share - breakeven) * 100.0
    one_r = abs(r_at_target - 1.0) < 0.02

    if abs(edge_pp) < COIN_FLIP_PP:
        short = "萬次接近丟硬幣" if one_r else "萬次接近損平"
        level = "coin_flip"
    elif abs(edge_pp) < STRONG_EDGE_PP:
        short = "萬次略偏多" if edge_pp > 0 else "萬次略偏空"
        level = "lean_bull" if edge_pp > 0 else "lean_bear"
    else:
        short = "萬次顯著偏多" if edge_pp > 0 else "萬次顯著偏空"
        level = "strong_bull" if edge_pp > 0 else "strong_bear"

    verdict = (
        f"{short}：在 {r_at_target:.2f}R 風報比下，已分勝負路徑須達 {breakeven * 100.0:.1f}% 先觸目標才損平，"
        f"萬次實測為 {share * 100.0:.1f}%（優勢 {edge_pp:+.1f}pp；先觸目標 {p_target * 100.0:.1f}% vs 先觸停損 {p_stop * 100.0:.1f}%）。"
    )
    notes: list[str] = []
    if p_neither * 100.0 > MANY_NEITHER_PCT:
        notes.append(
            f"萬次模擬有 {p_neither * 100.0:.1f}% 在 {horizon_days} 個交易日到期時仍未觸價，最終損益取決於到期收盤。"
        )
    if abs(edge_pp) >= COIN_FLIP_PP and avg_r != 0.0 and ((avg_r > 0) != (edge_pp > 0)):
        notes.append(
            f"萬次平均期望為 {avg_r:+.3f}R，與先觸價勝率方向相反：未觸價到期路徑拉動了整體期望值。"
        )
    return (
        short,
        level,
        verdict,
        notes,
        round(breakeven * 100.0, 1),
        round(share * 100.0, 1),
        round(edge_pp, 1),
    )


def run_time_machine_10k(
    ohlc: list[list[float]],
    *,
    entry: float,
    stop: float,
    target: float,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    replays: int = DEFAULT_REPLAYS,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """純離線向量化 10,000 次歷史 K 棒重抽樣模擬（萬次模擬核心）。

    1. 僅從個股自身歷史日 K 計算相對於前日收盤的真實比率 (O, H, L, C) / prev_C（保留台股 ±10% 漲跌停與真實厚尾）。
    2. 以固定隨機種子 (seed=19) 抽樣 10,000 條未來 H 個交易日路徑（可 100% 重現）。
    3. 每根 K 棒皆採「保守停損優先」規則：若單日高低點同時觸及停損與目標，一律計為先觸停損。
    """
    bars = _clean_ohlc_bars(ohlc)
    h_days = max(1, min(60, int(horizon_days)))
    n_rep = max(100, min(100_000, int(replays)))
    e = float(entry)
    sl = float(stop)
    tp = float(target)

    if len(bars) < MIN_POOL_BARS + 1 or not (sl < e < tp):
        return {
            "available": False,
            "replays": n_rep,
            "seed": int(seed),
            "horizon_days": h_days,
            "pool_bars": max(0, len(bars) - 1),
            "reason": "歷史日K不足20根或停損/進場/目標價位關係無效",
        }

    # 建立真實相對前收比率池 (N_pool, 4) -> [o_r, h_r, l_r, c_r]
    ratios_list: list[tuple[float, float, float, float]] = []
    for i in range(1, len(bars)):
        pc = bars[i - 1][3]
        if pc <= 0:
            continue
        o, hi, lo, c = bars[i]
        # 排除極端除權息資料異常值（> 35% 單日跳空）以免污染抽樣池
        if c / pc > 1.35 or c / pc < 0.65:
            continue
        ratios_list.append((o / pc, hi / pc, lo / pc, c / pc))

    if len(ratios_list) < MIN_POOL_BARS:
        return {
            "available": False,
            "replays": n_rep,
            "seed": int(seed),
            "horizon_days": h_days,
            "pool_bars": len(ratios_list),
            "reason": f"有效日K抽樣池僅 {len(ratios_list)} 根（低於 {MIN_POOL_BARS} 根門檻）",
        }

    pool = np.asarray(ratios_list, dtype=np.float64)
    rng = np.random.default_rng(int(seed))
    idx = rng.integers(0, pool.shape[0], size=(n_rep, h_days))
    sampled = pool[idx]  # shape: (n_rep, h_days, 4)

    risk = e - sl
    r_at_target = round((tp - e) / risk, 4)

    cur_p = np.full(n_rep, e, dtype=np.float64)
    min_low = np.full(n_rep, e, dtype=np.float64)
    # 0 = open/neither, 1 = target, -1 = stop
    state = np.zeros(n_rep, dtype=np.int8)

    bands: list[list[float]] = [[round(e, 2)] * 5]
    band_q = (5, 25, 50, 75, 95)

    for step in range(h_days):
        h_ratio = sampled[:, step, 1]
        l_ratio = sampled[:, step, 2]
        c_ratio = sampled[:, step, 3]
        bar_hi = cur_p * h_ratio
        bar_lo = cur_p * l_ratio
        bar_cl = cur_p * c_ratio

        min_low = np.minimum(min_low, bar_lo)
        active = state == 0
        # 停損優先檢查（保守原則）
        hit_stop = active & (bar_lo <= sl)
        state[hit_stop] = -1
        hit_target = active & (~hit_stop) & (bar_hi >= tp)
        state[hit_target] = 1

        cur_p = bar_cl
        qs = np.percentile(cur_p, band_q)
        bands.append([round(float(x), 2) for x in qs])

    n_target = int(np.sum(state == 1))
    n_stop = int(np.sum(state == -1))
    n_neither = int(np.sum(state == 0))

    p_target = n_target / n_rep
    p_stop = n_stop / n_rep
    p_neither = n_neither / n_rep

    is_green = (state == 1) | ((state == 0) & (cur_p > e))
    p_green = float(np.sum(is_green)) / n_rep

    r_vals = np.where(state == 1, r_at_target, np.where(state == -1, -1.0, (cur_p - e) / risk))
    avg_r = round(float(np.mean(r_vals)), 3)

    term_qs = np.percentile(cur_p, [1, 5, 25, 50, 75, 95, 99])
    p1_c, p5_c, p25_c, p50_c, p75_c, p95_c, p99_c = [float(x) for x in term_qs]

    dd_pct = ((min_low - e) / e) * 100.0
    max_dd_p95 = round(float(np.percentile(dd_pct, 5)), 2)

    hist_lo = round(p1_c, 2)
    hist_hi = round(p99_c, 2)
    if hist_hi > hist_lo:
        counts, _ = np.histogram(cur_p, bins=HIST_BINS, range=(hist_lo, hist_hi))
        hist_bins = [int(x) for x in counts.tolist()]
    else:
        hist_bins = [n_rep] + [0] * (HIST_BINS - 1)

    v_short, v_level, v_text, v_notes, be_wr, dec_share, edge_pp = _build_verdict_10k(
        p_target, p_stop, p_neither, avg_r, r_at_target, h_days
    )

    return {
        "available": True,
        "replays": n_rep,
        "seed": int(seed),
        "horizon_days": h_days,
        "pool_bars": int(pool.shape[0]),
        "p_target": round(p_target, 4),
        "p_stop": round(p_stop, 4),
        "p_neither": round(p_neither, 4),
        "p_green": round(p_green, 4),
        "p_target_pct": round(p_target * 100.0, 1),
        "p_stop_pct": round(p_stop * 100.0, 1),
        "p_neither_pct": round(p_neither * 100.0, 1),
        "p_green_pct": round(p_green * 100.0, 1),
        "avg_R": avg_r,
        "r_at_target": round(r_at_target, 2),
        "breakeven_win_pct": be_wr,
        "decided_target_share_pct": dec_share,
        "edge_pp": edge_pp,
        "median_close": round(p50_c, 2),
        "p5_close": round(p5_c, 2),
        "p25_close": round(p25_c, 2),
        "p75_close": round(p75_c, 2),
        "p95_close": round(p95_c, 2),
        "max_dd_p95_pct": max_dd_p95,
        "bands": bands,
        "hist": {"lo": hist_lo, "hi": hist_hi, "bins": hist_bins},
        "verdict_short": v_short,
        "verdict_level": v_level,
        "verdict": v_text,
        "verdict_notes": v_notes,
    }


def run_historical_rule_replay(
    ohlc: list[list[float]],
    dates: list[str],
    *,
    stop_pct: float,
    target_r: float,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
) -> dict[str, Any]:
    """在個股自身近一年真實日線中，以相同停損幅度、目標倍數與持有天數進行不重疊歷史回放（對照萬次模擬）。"""
    bars = _clean_ohlc_bars(ohlc)
    n = len(bars)
    h = max(1, min(60, int(horizon_days)))
    if n < h + 5 or stop_pct <= 0 or target_r <= 0:
        return {
            "sessions": n,
            "triggered": 0,
            "target": 0,
            "stop": 0,
            "close": 0,
            "green": 0,
            "win_rate_pct": None,
            "avg_R": None,
            "trades": [],
        }

    frac = float(stop_pct) / 100.0
    trades: list[dict[str, Any]] = []
    # 不重疊步進回放（前一次出場後才開始下一次模擬進場）
    i = 0
    while i < n - h:
        e = bars[i][3]
        sl = e * (1.0 - frac)
        risk = e - sl
        if risk <= 0:
            i += 1
            continue
        tp = e + float(target_r) * risk
        oc = "close"
        exit_idx = i + h
        for j in range(i + 1, min(n, i + h + 1)):
            _, hi, lo, _ = bars[j]
            if lo <= sl:
                oc = "stop"
                exit_idx = j
                break
            if hi >= tp:
                oc = "target"
                exit_idx = j
                break
        exit_cl = bars[exit_idx][3]
        r_val = float(target_r) if oc == "target" else (-1.0 if oc == "stop" else (exit_cl - e) / risk)
        dt_str = dates[i] if (dates and i < len(dates)) else f"T-{n - i}"
        trades.append({
            "date": str(dt_str),
            "entry": round(e, 2),
            "stop": round(sl, 2),
            "target": round(tp, 2),
            "outcome": oc,
            "R": round(r_val, 2),
        })
        i = exit_idx + 1

    trig = len(trades)
    n_t = sum(1 for x in trades if x["outcome"] == "target")
    n_s = sum(1 for x in trades if x["outcome"] == "stop")
    n_c = sum(1 for x in trades if x["outcome"] == "close")
    n_g = sum(1 for x in trades if float(x["R"]) > 0.0)
    avg_r = round(sum(float(x["R"]) for x in trades) / trig, 3) if trig else None
    wr = round((n_g / trig) * 100.0, 1) if trig else None
    return {
        "sessions": n,
        "triggered": trig,
        "target": n_t,
        "stop": n_s,
        "close": n_c,
        "green": n_g,
        "win_rate_pct": wr,
        "avg_R": avg_r,
        "trades": trades[-12:],
    }


def evaluate_pretrade_plan(
    *,
    entry: float,
    stop: float,
    target: float,
    budget_ntd: float = 500_000.0,
    max_loss_ntd: float = 10_000.0,
    max_pos_pct: float = 25.0,
    cash_buffer_pct: float = 10.0,
    min_rr: float = 1.5,
    fee_discount: float = TW_DEFAULT_FEE_DISCOUNT,
    is_etf: bool = False,
    is_disposal: bool = False,
    is_notice: bool = False,
    has_red_flag: bool = False,
    tm_result: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """台股倉位精算 (trader-budget) ＋ 進場前風控閘門 PASS / WARN / BLOCK (trader-risk)。"""
    e = float(entry)
    sl = float(stop)
    tp = float(target)
    budget = max(0.0, float(budget_ntd))
    max_loss = max(0.0, float(max_loss_ntd))
    max_pos_ntd = budget * max(0.0, min(100.0, float(max_pos_pct))) / 100.0
    usable_cash = budget * max(0.0, (100.0 - max(0.0, min(95.0, float(cash_buffer_pct)))) / 100.0)
    tax_rate = TW_ETF_TAX_RATE if is_etf else TW_STOCK_TAX_RATE
    eff_fee_rate = TW_FEE_RATE * max(0.1, min(1.0, float(fee_discount)))

    blocks: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, str]] = []

    if not (sl > 0 and e > sl and tp > e):
        blocks.append("價位無效：多單必須滿足 停損價 < 進場價 < 目標價")
        return {
            "status": "BLOCK",
            "blocks": blocks,
            "warnings": warnings,
            "checks": [{"name": "價位結構", "status": "BLOCK", "detail": blocks[0]}],
            "sizing": {"shares": 0, "lots": 0, "odd_shares": 0},
        }

    risk_per_share = e - sl
    reward_per_share = tp - e
    rr = round(reward_per_share / risk_per_share, 2)
    risk_pct = round((risk_per_share / e) * 100.0, 2)

    # 1. 停損距離檢查
    if risk_pct < 0.5:
        blocks.append(f"停損距離過窄（僅 {risk_pct:.2f}% < 0.5%），正常盤中震盪即容易掃損")
        checks.append({"name": "停損結構", "status": "BLOCK", "detail": f"風險幅 {risk_pct:.2f}% 過窄"})
    elif risk_pct > 15.0:
        warnings.append(f"停損距離偏寬（{risk_pct:.1f}% > 15%），請留意跳空缺口風險")
        checks.append({"name": "停損結構", "status": "WARN", "detail": f"風險幅 {risk_pct:.1f}% 偏寬"})
    else:
        checks.append({"name": "停損結構", "status": "PASS", "detail": f"每股風險 {risk_per_share:.2f} 元（-{risk_pct:.2f}%）"})

    # 2. 風報比檢查
    if rr < float(min_rr):
        blocks.append(f"風報比 {rr:.2f}x 低於下限 {min_rr:.2f}x")
        checks.append({"name": "風報比", "status": "BLOCK", "detail": f"{rr:.2f}x < {min_rr:.2f}x"})
    else:
        checks.append({"name": "風報比", "status": "PASS", "detail": f"{rr:.2f}x ≥ {min_rr:.2f}x"})

    # 3. 倉位精算（以最大虧損、單檔權重上限、可用現金三者取最小值，並計入台股雙邊交易成本）
    cost_per_share_stop = risk_per_share + e * eff_fee_rate + sl * (eff_fee_rate + tax_rate)
    sh_by_loss = int(math.floor(max_loss / max(0.01, cost_per_share_stop))) if max_loss > 0 else 0
    sh_by_pos = int(math.floor(max_pos_ntd / (e * (1.0 + eff_fee_rate)))) if max_pos_ntd > 0 else 0
    sh_by_cash = int(math.floor(usable_cash / (e * (1.0 + eff_fee_rate)))) if usable_cash > 0 else 0

    candidates = [
        ("單筆最大虧損上限", sh_by_loss),
        (f"單檔權重上限({max_pos_pct:g}%)", sh_by_pos),
        (f"保留現金緩衝({cash_buffer_pct:g}%)", sh_by_cash),
    ]
    binding_label, rec_shares = min(candidates, key=lambda kv: kv[1])
    rec_shares = max(0, rec_shares)
    lots = rec_shares // 1000
    odd_shares = rec_shares % 1000

    gross_buy = round(rec_shares * e)
    buy_fee = max(20, int(round(gross_buy * eff_fee_rate))) if rec_shares > 0 else 0
    stop_sell_gross = round(rec_shares * sl)
    stop_sell_fee = max(20, int(round(stop_sell_gross * eff_fee_rate))) if rec_shares > 0 else 0
    stop_sell_tax = int(round(stop_sell_gross * tax_rate)) if rec_shares > 0 else 0
    est_max_loss = (gross_buy + buy_fee) - (stop_sell_gross - stop_sell_fee - stop_sell_tax) if rec_shares > 0 else 0

    tp_sell_gross = round(rec_shares * tp)
    tp_sell_fee = max(20, int(round(tp_sell_gross * eff_fee_rate))) if rec_shares > 0 else 0
    tp_sell_tax = int(round(tp_sell_gross * tax_rate)) if rec_shares > 0 else 0
    est_net_profit = (tp_sell_gross - tp_sell_fee - tp_sell_tax) - (gross_buy + buy_fee) if rec_shares > 0 else 0
    pos_weight_pct = round((gross_buy / budget) * 100.0, 1) if budget > 0 else 0.0

    if rec_shares <= 0:
        blocks.append("依目前單筆最大虧損與資金規則，建議可買股數為 0 股（停損距離或股價超出上限）")
        checks.append({"name": "倉位與虧損額度", "status": "BLOCK", "detail": "可買股數 0 股"})
    else:
        checks.append({
            "name": "倉位與虧損額度",
            "status": "PASS",
            "detail": f"建議 {rec_shares:,} 股（{lots}張+{odd_shares}股，受限於{binding_label}），停損預估虧損 NT${est_max_loss:,}",
        })

    # 4. 監理排雷與紅旗
    if is_disposal or has_red_flag:
        blocks.append("處置股或重大紅旗警示：禁止積極追價進場")
        checks.append({"name": "監理排雷", "status": "BLOCK", "detail": "處置股／紅旗攔截"})
    elif is_notice:
        warnings.append("官方注意股：短線波動劇烈，宜縮小倉位")
        checks.append({"name": "監理排雷", "status": "WARN", "detail": "官方注意股警示"})
    else:
        checks.append({"name": "監理排雷", "status": "PASS", "detail": "無處置或重大紅旗"})

    # 5. 萬次模擬統計檢驗
    if tm_result and tm_result.get("available"):
        avg_r = float(tm_result.get("avg_R") or 0.0)
        v_short = str(tm_result.get("verdict_short") or "")
        v_level = str(tm_result.get("verdict_level") or "")
        if v_level == "strong_bear" or avg_r <= -0.15:
            blocks.append(f"萬次模擬顯著不利（{v_short}，萬次平均期望 {avg_r:+.3f}R），不建議執行此計劃")
            checks.append({"name": "萬次模擬檢驗", "status": "BLOCK", "detail": f"{v_short} · 期望 {avg_r:+.3f}R"})
        elif v_level in ("lean_bear", "coin_flip") or avg_r < 0.0:
            warnings.append(f"萬次模擬優勢有限（{v_short}，萬次平均期望 {avg_r:+.3f}R），建議等待更佳進場點")
            checks.append({"name": "萬次模擬檢驗", "status": "WARN", "detail": f"{v_short} · 期望 {avg_r:+.3f}R"})
        else:
            checks.append({"name": "萬次模擬檢驗", "status": "PASS", "detail": f"{v_short} · 期望 {avg_r:+.3f}R"})

    status = "BLOCK" if blocks else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "blocks": blocks,
        "warnings": warnings,
        "checks": checks,
        "sizing": {
            "shares": rec_shares,
            "lots": lots,
            "odd_shares": odd_shares,
            "binding_limit": binding_label,
            "gross_buy_ntd": int(gross_buy),
            "pos_weight_pct": pos_weight_pct,
            "est_max_loss_ntd": int(est_max_loss),
            "est_net_profit_ntd": int(est_net_profit),
            "net_rr": round(est_net_profit / max(1, est_max_loss), 2) if rec_shares > 0 else 0.0,
        },
    }


def build_stock_time_machine_pack(
    *,
    ohlc_1y: list[list[float]],
    dates_1y: list[str],
    entry: float,
    stop: Optional[float] = None,
    target: Optional[float] = None,
    support_20d: Optional[float] = None,
    atr14: Optional[float] = None,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    replays: int = DEFAULT_REPLAYS,
    seed: int = DEFAULT_SEED,
    is_etf: bool = False,
    is_disposal: bool = False,
    is_notice: bool = False,
    has_red_flag: bool = False,
) -> dict[str, Any]:
    """為單檔個股建立完整「萬次模擬 + 歷史回放 + 5大形態 + 預先風控閘門」離線封包。"""
    plan = build_trade_plan(
        entry=entry,
        stop=stop,
        target=target,
        support_20d=support_20d,
        atr14=atr14,
    )
    setups = detect_daily_setups(ohlc_1y)
    if not plan.get("valid"):
        return {
            "available": False,
            "plan": plan,
            "setups": setups,
            "mc": {"available": False, "replays": replays, "seed": seed, "reason": plan.get("error", "計劃無效")},
            "history": {"sessions": len(ohlc_1y or []), "triggered": 0, "trades": []},
            "pretrade": {"status": "BLOCK", "blocks": [str(plan.get("error") or "計劃無效")], "warnings": [], "checks": [], "sizing": {"shares": 0, "lots": 0, "odd_shares": 0}},
        }

    mc = run_time_machine_10k(
        ohlc_1y,
        entry=float(plan["entry"]),
        stop=float(plan["stop"]),
        target=float(plan["target"]),
        horizon_days=horizon_days,
        replays=replays,
        seed=seed,
    )
    hist = run_historical_rule_replay(
        ohlc_1y,
        dates_1y,
        stop_pct=float(plan["risk_pct"]),
        target_r=float(plan["reward_risk"]),
        horizon_days=horizon_days,
    )
    pretrade = evaluate_pretrade_plan(
        entry=float(plan["entry"]),
        stop=float(plan["stop"]),
        target=float(plan["target"]),
        is_etf=is_etf,
        is_disposal=is_disposal,
        is_notice=is_notice,
        has_red_flag=has_red_flag,
        tm_result=mc,
    )
    return {
        "available": bool(mc.get("available")),
        "plan": plan,
        "setups": setups,
        "mc": mc,
        "history": hist,
        "pretrade": pretrade,
    }
