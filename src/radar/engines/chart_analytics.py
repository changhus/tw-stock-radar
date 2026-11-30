from __future__ import annotations

import datetime
import math
from typing import Any, Optional, Sequence


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        v = float(val)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    if not math.isfinite(val):
        return lo
    return max(lo, min(hi, val))


def resample_ohlcv(
    ohlc: Sequence[Sequence[float]],
    dates: Sequence[str],
    vols: Sequence[float],
    period: str = "D",
) -> dict[str, list[Any]]:
    """Resample daily OHLCV into Daily ('D'), ISO Weekly ('W'), or Monthly ('M') bars."""
    n = min(len(ohlc), len(dates))
    if n == 0:
        return {"ohlc": [], "dates": [], "vols": []}
    p = (period or "D").upper()
    if p == "D":
        return {
            "ohlc": [[round(_safe_float(b[i]), 2) for i in range(4)] for b in ohlc[:n]],
            "dates": [str(d) for d in dates[:n]],
            "vols": [round(_safe_float(vols[i] if i < len(vols) else 0.0), 1) for i in range(n)],
        }

    out_ohlc: list[list[float]] = []
    out_dates: list[str] = []
    out_vols: list[float] = []
    cur_key: Optional[str] = None
    cur_bar: Optional[list[float]] = None
    cur_vol = 0.0
    cur_dt = ""

    for i in range(n):
        bar = ohlc[i]
        dt_str = str(dates[i])[:10]
        v = _safe_float(vols[i] if i < len(vols) else 0.0)
        if p == "W":
            try:
                iso = datetime.date.fromisoformat(dt_str).isocalendar()
                key = f"{iso[0]}-W{iso[1]:02d}"
            except ValueError:
                key = dt_str[:7]
        else:
            key = dt_str[:7]

        o, h, l, c = (_safe_float(bar[0]), _safe_float(bar[1]), _safe_float(bar[2]), _safe_float(bar[3]))
        if key != cur_key:
            if cur_bar is not None:
                out_ohlc.append([round(x, 2) for x in cur_bar])
                out_dates.append(cur_dt)
                out_vols.append(round(cur_vol, 1))
            cur_key = key
            cur_bar = [o, h, l, c]
            cur_vol = v
            cur_dt = dt_str
        else:
            assert cur_bar is not None
            cur_bar[1] = max(cur_bar[1], h)
            cur_bar[2] = min(cur_bar[2], l)
            cur_bar[3] = c
            cur_vol += v
            cur_dt = dt_str

    if cur_bar is not None:
        out_ohlc.append([round(x, 2) for x in cur_bar])
        out_dates.append(cur_dt)
        out_vols.append(round(cur_vol, 1))

    return {"ohlc": out_ohlc, "dates": out_dates, "vols": out_vols}


def compute_bollinger_bands(
    closes: Sequence[float],
    window: int = 20,
    num_std: float = 2.0,
) -> dict[str, list[Optional[float]]]:
    """Deterministic Bollinger Bands (SMA +/- k * population std)."""
    n = len(closes)
    w = max(2, int(window))
    mid: list[Optional[float]] = []
    upper: list[Optional[float]] = []
    lower: list[Optional[float]] = []
    vals = [_safe_float(c) for c in closes]

    for i in range(n):
        if i < w - 1:
            mid.append(None)
            upper.append(None)
            lower.append(None)
            continue
        sl = vals[i - w + 1 : i + 1]
        mean = sum(sl) / w
        var = sum((x - mean) ** 2 for x in sl) / w
        sd = math.sqrt(max(var, 0.0))
        mid.append(round(mean, 2))
        upper.append(round(mean + num_std * sd, 2))
        lower.append(round(mean - num_std * sd, 2))
    return {"mid": mid, "upper": upper, "lower": lower}


def compute_rolling_vwap(
    ohlc: Sequence[Sequence[float]],
    vols: Sequence[float],
    window: int = 20,
) -> list[Optional[float]]:
    """Rolling Volume-Weighted Average Price using typical price (H+L+C)/3."""
    n = len(ohlc)
    w = max(1, int(window))
    tps = [(_safe_float(b[1]) + _safe_float(b[2]) + _safe_float(b[3])) / 3.0 for b in ohlc]
    vs = [max(0.0, _safe_float(vols[i] if i < len(vols) else 0.0)) for i in range(n)]
    out: list[Optional[float]] = []

    for i in range(n):
        start = max(0, i - w + 1)
        pv_sum = 0.0
        v_sum = 0.0
        for j in range(start, i + 1):
            pv_sum += tps[j] * vs[j]
            v_sum += vs[j]
        if v_sum > 0:
            out.append(round(pv_sum / v_sum, 2))
        else:
            sl = tps[start : i + 1]
            out.append(round(sum(sl) / max(len(sl), 1), 2))
    return out


def compute_atr_series(
    ohlc: Sequence[Sequence[float]],
    period: int = 14,
) -> list[Optional[float]]:
    """Wilder's Average True Range (ATR) series."""
    n = len(ohlc)
    if n == 0:
        return []
    p = max(2, int(period))
    trs: list[float] = []
    for i in range(n):
        h = _safe_float(ohlc[i][1])
        l = _safe_float(ohlc[i][2])
        if i == 0:
            trs.append(max(h - l, 0.0))
        else:
            pc = _safe_float(ohlc[i - 1][3])
            trs.append(max(h - l, abs(h - pc), abs(l - pc)))

    out: list[Optional[float]] = [None] * n
    if n < p:
        for i in range(n):
            out[i] = round(sum(trs[: i + 1]) / (i + 1), 2)
        return out

    atr = sum(trs[:p]) / p
    out[p - 1] = round(atr, 2)
    for i in range(p, n):
        atr = ((atr * (p - 1)) + trs[i]) / p
        out[i] = round(atr, 2)
    return out


def compute_obv_series(
    ohlc: Sequence[Sequence[float]],
    vols: Sequence[float],
) -> list[float]:
    """Cumulative On-Balance Volume (in lots)."""
    n = len(ohlc)
    if n == 0:
        return []
    out: list[float] = [0.0]
    for i in range(1, n):
        c_now = _safe_float(ohlc[i][3])
        c_prev = _safe_float(ohlc[i - 1][3])
        v = max(0.0, _safe_float(vols[i] if i < len(vols) else 0.0))
        if c_now > c_prev:
            out.append(round(out[-1] + v, 1))
        elif c_now < c_prev:
            out.append(round(out[-1] - v, 1))
        else:
            out.append(out[-1])
    return out


def compute_dmi_series(
    ohlc: Sequence[Sequence[float]],
    period: int = 14,
) -> dict[str, list[Optional[float]]]:
    """Wilder's Directional Movement Index (+DI, -DI, ADX)."""
    n = len(ohlc)
    p = max(2, int(period))
    pdi: list[Optional[float]] = [None] * n
    mdi: list[Optional[float]] = [None] * n
    adx: list[Optional[float]] = [None] * n
    if n < p + 1:
        return {"pdi": pdi, "mdi": mdi, "adx": adx}

    tr_list = [0.0] * n
    pdm_list = [0.0] * n
    mdm_list = [0.0] * n
    for i in range(1, n):
        h, l = _safe_float(ohlc[i][1]), _safe_float(ohlc[i][2])
        ph, pl, pc = _safe_float(ohlc[i - 1][1]), _safe_float(ohlc[i - 1][2]), _safe_float(ohlc[i - 1][3])
        tr_list[i] = max(h - l, abs(h - pc), abs(l - pc))
        up_move = h - ph
        dn_move = pl - l
        pdm_list[i] = up_move if (up_move > dn_move and up_move > 0) else 0.0
        mdm_list[i] = dn_move if (dn_move > up_move and dn_move > 0) else 0.0

    sm_tr = sum(tr_list[1 : p + 1])
    sm_pdm = sum(pdm_list[1 : p + 1])
    sm_mdm = sum(mdm_list[1 : p + 1])
    dx_vals: list[float] = []

    for i in range(p, n):
        if i > p:
            sm_tr = sm_tr - (sm_tr / p) + tr_list[i]
            sm_pdm = sm_pdm - (sm_pdm / p) + pdm_list[i]
            sm_mdm = sm_mdm - (sm_mdm / p) + mdm_list[i]
        pi = (100.0 * sm_pdm / sm_tr) if sm_tr > 1e-9 else 0.0
        mi = (100.0 * sm_mdm / sm_tr) if sm_tr > 1e-9 else 0.0
        pdi[i] = round(pi, 2)
        mdi[i] = round(mi, 2)
        denom = pi + mi
        dx = (100.0 * abs(pi - mi) / denom) if denom > 1e-9 else 0.0
        dx_vals.append(dx)
        if len(dx_vals) == p:
            adx[i] = round(sum(dx_vals) / p, 2)
        elif len(dx_vals) > p:
            prev_adx = adx[i - 1] if adx[i - 1] is not None else dx
            adx[i] = round(((prev_adx * (p - 1)) + dx) / p, 2)

    return {"pdi": pdi, "mdi": mdi, "adx": adx}


def compute_bias_series(closes: Sequence[float], window: int = 20) -> list[Optional[float]]:
    """Rolling price bias % relative to N-bar SMA."""
    n = len(closes)
    w = max(2, int(window))
    vals = [_safe_float(c) for c in closes]
    out: list[Optional[float]] = []
    for i in range(n):
        if i < w - 1:
            out.append(None)
            continue
        ma = sum(vals[i - w + 1 : i + 1]) / w
        out.append(round(((vals[i] - ma) / ma) * 100.0, 2) if ma > 1e-9 else 0.0)
    return out


def detect_chart_patterns(
    ohlc: Sequence[Sequence[float]],
    dates: Sequence[str],
) -> list[dict[str, Any]]:
    """Deterministic candlestick & structural chart pattern detector (Doji, Engulfing, W-Bottom, H&S Bottom)."""
    n = min(len(ohlc), len(dates))
    if n < 3:
        return []
    patterns: list[dict[str, Any]] = []

    # 1. Candlestick patterns (Doji, Bullish/Bearish Engulfing)
    for i in range(n):
        o, h, l, c = (_safe_float(ohlc[i][0]), _safe_float(ohlc[i][1]), _safe_float(ohlc[i][2]), _safe_float(ohlc[i][3]))
        rng = h - l
        body = abs(c - o)
        if rng > 0 and body <= rng * 0.12 and (h - max(o, c)) >= rng * 0.25 and (min(o, c) - l) >= rng * 0.25:
            patterns.append(
                {
                    "idx": i,
                    "date": str(dates[i]),
                    "type": "doji",
                    "label": "十字星",
                    "bias": "neutral",
                    "price": round(h, 2),
                }
            )
        if i >= 1:
            po, _, _, pc = (
                _safe_float(ohlc[i - 1][0]),
                _safe_float(ohlc[i - 1][1]),
                _safe_float(ohlc[i - 1][2]),
                _safe_float(ohlc[i - 1][3]),
            )
            p_body = abs(pc - po)
            if pc < po and c > o and o <= pc * 1.002 and c >= po * 0.998 and body > max(p_body * 1.1, rng * 0.45):
                patterns.append(
                    {
                        "idx": i,
                        "date": str(dates[i]),
                        "type": "bull_engulf",
                        "label": "多頭吞噬",
                        "bias": "bull",
                        "price": round(l, 2),
                    }
                )
            elif pc > po and c < o and o >= pc * 0.998 and c <= po * 1.002 and body > max(p_body * 1.1, rng * 0.45):
                patterns.append(
                    {
                        "idx": i,
                        "date": str(dates[i]),
                        "type": "bear_engulf",
                        "label": "空頭吞噬",
                        "bias": "bear",
                        "price": round(h, 2),
                    }
                )

    # 2. Pivot lows for W-Bottom & Head-and-Shoulders Bottom
    k = 3
    piv_lows: list[tuple[int, float]] = []
    for i in range(k, n - k):
        lv = _safe_float(ohlc[i][2])
        if all(lv <= _safe_float(ohlc[j][2]) for j in range(i - k, i + k + 1) if j != i):
            piv_lows.append((i, lv))

    last_close = _safe_float(ohlc[-1][3])
    # W-Bottom: inspect latest pairs of pivot lows
    found_w = False
    for a in range(len(piv_lows) - 1, 0, -1):
        i2, l2 = piv_lows[a]
        for b in range(a - 1, -1, -1):
            i1, l1 = piv_lows[b]
            span_bars = i2 - i1
            if span_bars < 5 or span_bars > 48:
                continue
            avg_l = (l1 + l2) / 2.0
            if avg_l <= 0 or abs(l1 - l2) / avg_l > 0.045:
                continue
            mid_slice = ohlc[i1 : i2 + 1]
            neck = max(_safe_float(x[1]) for x in mid_slice)
            if (neck - avg_l) / avg_l < 0.035:
                continue
            broken = last_close >= neck * 0.995
            patterns.append(
                {
                    "idx": i2,
                    "date": str(dates[i2]),
                    "type": "w_bottom",
                    "label": "W底・已過頸線" if broken else "W底・成形中",
                    "bias": "bull",
                    "price": round(l2, 2),
                    "neckline": round(neck, 2),
                    "start_idx": i1,
                    "end_idx": i2,
                }
            )
            found_w = True
            break
        if found_w:
            break

    # Head-and-Shoulders Bottom
    if len(piv_lows) >= 3:
        for a in range(len(piv_lows) - 1, 1, -1):
            i3, r_sh = piv_lows[a]
            i2, head = piv_lows[a - 1]
            i1, l_sh = piv_lows[a - 2]
            if (i3 - i1) < 10 or (i3 - i1) > 85:
                continue
            sh_avg = (l_sh + r_sh) / 2.0
            if sh_avg <= 0 or abs(l_sh - r_sh) / sh_avg > 0.06:
                continue
            if head >= min(l_sh, r_sh) * 0.97:
                continue
            pk1 = max(_safe_float(x[1]) for x in ohlc[i1 : i2 + 1])
            pk2 = max(_safe_float(x[1]) for x in ohlc[i2 : i3 + 1])
            neck = round((pk1 + pk2) / 2.0, 2)
            broken = last_close >= neck * 0.995
            patterns.append(
                {
                    "idx": i2,
                    "date": str(dates[i2]),
                    "type": "hs_bottom",
                    "label": "頭肩底・已過頸線" if broken else "頭肩底・成形中",
                    "bias": "bull",
                    "price": round(head, 2),
                    "neckline": neck,
                    "start_idx": i1,
                    "end_idx": i3,
                }
            )
            break

    patterns.sort(key=lambda x: x["idx"])
    return patterns


def compute_volume_energy_20d(
    ohlc: Sequence[Sequence[float]],
    vols: Sequence[float],
) -> dict[str, Any]:
    """20-day bullish (red candle) vs bearish (green candle) volume energy balance."""
    n = min(len(ohlc), len(vols))
    if n == 0:
        return {"bull_pct": 50.0, "bear_pct": 50.0, "ratio": 1.0, "bull_vol": 0.0, "bear_vol": 0.0}
    start = max(0, n - 20)
    bull_v = 0.0
    bear_v = 0.0
    for i in range(start, n):
        o = _safe_float(ohlc[i][0])
        c = _safe_float(ohlc[i][3])
        v = max(0.0, _safe_float(vols[i]))
        if c >= o:
            bull_v += v
        else:
            bear_v += v
    tot = bull_v + bear_v
    if tot <= 0:
        return {"bull_pct": 50.0, "bear_pct": 50.0, "ratio": 1.0, "bull_vol": 0.0, "bear_vol": 0.0}
    bull_pct = round((bull_v / tot) * 100.0, 1)
    bear_pct = round(100.0 - bull_pct, 1)
    ratio = round(bull_v / bear_v, 2) if bear_v > 0 else 9.99
    return {
        "bull_pct": bull_pct,
        "bear_pct": bear_pct,
        "ratio": ratio,
        "bull_vol": round(bull_v, 1),
        "bear_vol": round(bear_v, 1),
    }


def compute_chip_heat_zones(
    ohlc: Sequence[Sequence[float]],
    vols: Sequence[float],
    lookback: int = 60,
) -> dict[str, Any]:
    """5-tier Volume-by-Price heat zone distribution relative to latest close."""
    n = min(len(ohlc), len(vols))
    if n == 0:
        return {"zones": [], "poc_price": 0.0, "resistance_price": 0.0, "support_price": 0.0}
    start = max(0, n - max(5, lookback))
    c_now = _safe_float(ohlc[n - 1][3])
    if c_now <= 0:
        return {"zones": [], "poc_price": 0.0, "resistance_price": 0.0, "support_price": 0.0}

    buckets = [
        {"key": "res_hi", "label": "高檔壓力區 (>+5%)", "role": "resist", "vol": 0.0},
        {"key": "res_near", "label": "近壓大量區 (+1.5~+5%)", "role": "resist_near", "vol": 0.0},
        {"key": "core", "label": "密集成交區 (±1.5%)", "role": "core", "vol": 0.0},
        {"key": "sup_near", "label": "近撐緩衝區 (-5~-1.5%)", "role": "support_near", "vol": 0.0},
        {"key": "sup_lo", "label": "低檔支撐區 (<-5%)", "role": "support", "vol": 0.0},
    ]

    hi_max = _safe_float(ohlc[start][1])
    lo_min = _safe_float(ohlc[start][2])
    tot_v = 0.0
    for i in range(start, n):
        h = _safe_float(ohlc[i][1])
        l = _safe_float(ohlc[i][2])
        c = _safe_float(ohlc[i][3])
        hi_max = max(hi_max, h)
        lo_min = min(lo_min, l)
        tp = (h + l + c) / 3.0
        v = max(1.0, _safe_float(vols[i]))
        tot_v += v
        diff_pct = ((tp - c_now) / c_now) * 100.0
        if diff_pct > 5.0:
            buckets[0]["vol"] += v
        elif diff_pct > 1.5:
            buckets[1]["vol"] += v
        elif diff_pct >= -1.5:
            buckets[2]["vol"] += v
        elif diff_pct >= -5.0:
            buckets[3]["vol"] += v
        else:
            buckets[4]["vol"] += v

    # POC calculation across 16 price bins
    n_bins = 16
    span = max(hi_max - lo_min, c_now * 0.01, 1e-4)
    bin_v = [0.0] * n_bins
    for i in range(start, n):
        tp = (_safe_float(ohlc[i][1]) + _safe_float(ohlc[i][2]) + _safe_float(ohlc[i][3])) / 3.0
        bi = max(0, min(n_bins - 1, int((tp - lo_min) / span * n_bins)))
        bin_v[bi] += max(1.0, _safe_float(vols[i]))
    poc_idx = max(range(n_bins), key=lambda x: bin_v[x])
    poc_price = round(lo_min + (poc_idx + 0.5) * (span / n_bins), 2)

    zones = []
    for b in buckets:
        pct = round((b["vol"] / tot_v) * 100.0, 1) if tot_v > 0 else 0.0
        zones.append({"key": b["key"], "label": b["label"], "role": b["role"], "pct": pct})

    return {
        "zones": zones,
        "poc_price": poc_price,
        "resistance_price": round(hi_max, 2),
        "support_price": round(lo_min, 2),
    }


def compute_six_axis_radar_and_lights(
    *,
    momentum: float,
    stability: float,
    chips: float,
    value: float,
    adjusted_score: float,
    close: float,
    ma5: float,
    ma20: float,
    ma60: Optional[float],
    turnover_m: float,
    vol_ma5_lots: float,
    risk_level: str,
    inst_5d_lots: Optional[int] = None,
    pct_20d: Optional[float] = None,
) -> dict[str, Any]:
    """Deterministic 6-axis radar score, A-D grade, and 4-dimension traffic lights (0 NaN guaranteed)."""
    # Trend axis (0..100)
    trend = 50.0
    if close > 0:
        if ma5 > 0:
            trend += 12.0 if close >= ma5 else -10.0
        if ma20 > 0:
            trend += 16.0 if close >= ma20 else -14.0
        if ma60 and ma60 > 0:
            trend += 12.0 if close >= ma60 else -10.0
        if ma5 > 0 and ma20 > 0 and ma5 >= ma20:
            trend += 8.0
    if pct_20d is not None and math.isfinite(pct_20d):
        trend += max(-12.0, min(12.0, pct_20d * 0.6))
    trend = round(_clamp(trend), 1)

    # Liquidity axis (0..100)
    tm = max(0.0, _safe_float(turnover_m))
    vl = max(0.0, _safe_float(vol_ma5_lots))
    if tm >= 2000.0 or vl >= 20000:
        liq = 94.0
    elif tm >= 500.0 or vl >= 5000:
        liq = 78.0 + min(14.0, (tm - 500.0) / 1500.0 * 14.0) if tm >= 500 else 78.0
    elif tm >= 100.0 or vl >= 1000:
        liq = 54.0 + min(22.0, (tm - 100.0) / 400.0 * 22.0) if tm >= 100 else 54.0
    elif tm > 0 or vl > 0:
        liq = 24.0 + min(26.0, (tm / 100.0) * 26.0)
    else:
        liq = 40.0
    liq = round(_clamp(liq), 1)

    axes = [
        {"key": "momentum", "label": "動能", "val": round(_clamp(_safe_float(momentum, 50.0)), 1)},
        {"key": "trend", "label": "趨勢", "val": trend},
        {"key": "chips", "label": "籌碼", "val": round(_clamp(_safe_float(chips, 50.0)), 1)},
        {"key": "liquidity", "label": "流動性", "val": liq},
        {"key": "stability", "label": "穩定", "val": round(_clamp(_safe_float(stability, 50.0)), 1)},
        {"key": "value", "label": "估值", "val": round(_clamp(_safe_float(value, 50.0)), 1)},
    ]

    tot = round(_clamp(_safe_float(adjusted_score, 50.0)), 1)
    if tot >= 75.0:
        grade = "A"
    elif tot >= 62.0:
        grade = "B"
    elif tot >= 48.0:
        grade = "C"
    else:
        grade = "D"

    # 4-Dimension Traffic Lights ("bull" = 偏多/安全, "neutral" = 中性/觀望, "warn" = 偏空/警戒)
    trend_light = "bull" if trend >= 65 else ("warn" if trend < 42 else "neutral")
    trend_txt = "多頭排列" if trend >= 65 else ("空頭破線" if trend < 42 else "區間震盪")

    ch_val = axes[2]["val"]
    if ch_val >= 62 or (inst_5d_lots is not None and inst_5d_lots > 500):
        chip_light, chip_txt = "bull", "法人偏多"
    elif ch_val < 42 or (inst_5d_lots is not None and inst_5d_lots < -500):
        chip_light, chip_txt = "warn", "籌碼偏弱"
    else:
        chip_light, chip_txt = "neutral", "籌碼中性"

    mom_val = axes[0]["val"]
    mom_light = "bull" if mom_val >= 62 else ("warn" if mom_val < 42 else "neutral")
    mom_txt = "動能偏強" if mom_val >= 62 else ("動能轉弱" if mom_val < 42 else "動能平緩")

    r_lvl = (risk_level or "medium").lower()
    if r_lvl == "low":
        risk_light, risk_txt = "bull", "風險可控"
    elif r_lvl == "high":
        risk_light, risk_txt = "warn", "高風險警戒"
    else:
        risk_light, risk_txt = "neutral", "中度波動"

    return {
        "axes": axes,
        "total_score": tot,
        "grade": grade,
        "lights": [
            {"key": "trend", "label": "趨勢", "state": trend_light, "text": trend_txt},
            {"key": "chips", "label": "籌碼", "state": chip_light, "text": chip_txt},
            {"key": "momentum", "label": "動能", "state": mom_light, "text": mom_txt},
            {"key": "risk", "label": "風險", "state": risk_light, "text": risk_txt},
        ],
    }
