from __future__ import annotations

"""Pure deterministic Anti-Trap Risk Control Engine (Canonical Spec v2.0 + §0.3 Calibration Lock).

NO network imports, NO fabrication of missing telemetry (missing = None, never 0 or "").

Canonical Rules (v2.0 §0.3, §3, §4, §5, §6):
  A. REGULATORY_ALERT (ONLY veto tag -> BLOCK, excluded from buy list):
     - is_disposal == True OR notice_count_5d >= 2 OR notice_count_10d >= 2
     - Single-day notice (notice_count_5d == 1, notice_count_10d == 1) does NOT BLOCK!
  B. HIGH_MARGIN_RISK (WARN, -10) — ALL ratios unified to 0.0–1.0 decimals:
     - margin_utilization_rate > 0.20 (TPEx percentage 20.08 MUST be divided by 100 on ingest -> 0.2008!)
     - OR (margin_5d_change > 0.15 AND margin_balance_lots >= 500 AND margin_utilization_rate >= 0.05)
       [§0.3 strict null rule: margin_balance_lots is None or margin_utilization_rate is None -> branch does NOT trigger]
     - Outputs short_balance_lots and margin_short_ratio (None when short == 0 or missing).
  C. Director & Related Party Pledge (0.0–1.0 decimals + direct pledge_month display on badge):
     - HIGH_PLEDGE_RISK (WARN, -10): director_pledge_ratio > 0.20
     - RELATED_PLEDGE_RISK (WARN, -5): related_pledge_ratio > 0.40 OR chairman_related_pledge_ratio > 0.40
     - pledge_month is Optional[str] (YYYY-MM; strictly None when missing, NEVER "").
  D1. SUSPECTED_FAKE_FOREIGN (WARN, -5; display label MUST say "疑似假外資拉抬"):
     - 4-AND:
       (1) foreign_5d_buy_share = foreign_5d_lots / volume_5d_lots >= 0.10
       (2) trust_5d_lots <= 0  (ONLY trust; dealer excluded!)
       (3) small/mid cap: paid_in_capital_ntd < 2_000_000_000 (or issued_lots < 200_000)
       (4) HIGH_MARGIN_RISK or HIGH_PLEDGE_RISK already triggered
  D2. BLACKLIST_BROKER_DUMP (WARN, -5; merged single tag, BLACKLIST_BRANCH_SIGNAL retired):
     - Pure domestic 5 branches exact match `==` (NO foreign brokers in this module).
     - Path (a): T-1 net buy in full-market top 2 AND T net sell >= 50% of T-1 buy.
     - Path (b): T-1 net buy in top 5 AND T net sell >= 50%, OR 2+ days in 3 trading days both top 5 buy & sell.
     - Optional manual Sanzhu CSV (`data/manual_brokers/{YYYYMMDD}_{code}.csv`); skipped silently when absent.
  D3. DAYTRADE_PUMP_TRACE (WARN, -5; display label "當沖拉抬痕跡"):
     - 3-AND:
       (1) daytrade_ratio = daytrade_shares / total_shares > 0.50 (None -> skipped)
       (2) upper_shadow_ratio = 0.0 if high == low else (high - max(open, close)) / (high - low) > 0.50
       (3) amplitude = (high - low) / prev_close > 0.05

Verdict Precedence (§5):
  - ONLY REGULATORY_ALERT has veto power -> BLOCK.
  - All other 6 tags downgrade to WARN; penalties accumulate (floor 0) and ALL tags render simultaneously.
"""

from typing import Any, Optional, Sequence
from radar.schemas import AntiTrapAssessment, DailyChipsRecord, DataFreshness

# Pure domestic 5 branches (§3.D2); foreign brokers completely removed from this module
WATCHLIST_BRANCHES_DEFAULT: tuple[str, ...] = (
    "凱基-台北",
    "富邦-建國",
    "群益金鼎-大安",
    "國票-安和",
    "凱基-站前",
)

# Compatibility alias for callers importing DEFAULT_BLACKLIST_BROKERS
DEFAULT_BLACKLIST_BROKERS: tuple[str, ...] = WATCHLIST_BRANCHES_DEFAULT

DEFAULT_ANTI_TRAP_CONFIG: dict[str, Any] = {
    "enabled": True,
    "notice_5d_block_count": 2,
    "notice_10d_block_count": 2,
    "margin_utilization_threshold": 0.20,
    "margin_5d_change_threshold": 0.15,
    "margin_5d_min_balance_lots": 500,
    "margin_5d_min_utilization": 0.05,
    "pledge_director_warn_ratio": 0.20,
    "pledge_related_warn_ratio": 0.40,
    "fake_foreign_5d_vol_share_threshold": 0.10,
    "fake_foreign_max_paid_in_ntd": 2_000_000_000,
    "daytrade_ratio_threshold": 0.50,
    "daytrade_upper_shadow_threshold": 0.50,
    "daytrade_amplitude_threshold": 0.05,
    "manual_brokers_dir": "data/manual_brokers",
    "watchlist_branches": list(WATCHLIST_BRANCHES_DEFAULT),
}


def anti_trap_config_from_settings(settings: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    cfg = dict(DEFAULT_ANTI_TRAP_CONFIG)
    raw = (settings or {}).get("anti_trap")
    if isinstance(raw, dict):
        for k, v in raw.items():
            if v is not None:
                cfg[k] = v
    wb = cfg.get("watchlist_branches")
    if not isinstance(wb, list) or not wb:
        cfg["watchlist_branches"] = list(WATCHLIST_BRANCHES_DEFAULT)
    else:
        cfg["watchlist_branches"] = [str(b).strip() for b in wb if str(b).strip()]
    return cfg


def normalize_tpex_margin_utilization(raw_pct: Optional[float]) -> Optional[float]:
    """Convert TPEx percentage MarginPurchaseUtilizationRate (e.g. 20.08) to 0.0–1.0 decimal (0.2008).

    Returns None when raw_pct is None (missing = None, never 0).
    """
    if raw_pct is None:
        return None
    val = float(raw_pct)
    if val < 0:
        return None
    return round(val / 100.0, 4)


def detect_foreign_flip_flop(
    daily_chips: Optional[Sequence[Any]] = None,
    *,
    volume_lots: int = 0,
) -> bool:
    """Detect T-1 large foreign net buy followed immediately by >= 60% T dump."""
    if not daily_chips or len(daily_chips) < 2:
        return False

    def _get_f(rec: Any) -> int:
        if isinstance(rec, DailyChipsRecord):
            return int(rec.foreign_lots)
        if isinstance(rec, dict):
            return int(rec.get("foreign_lots") or rec.get("foreign") or 0)
        if isinstance(rec, (list, tuple)) and len(rec) >= 2:
            return int(rec[1] or 0)
        return 0

    prev_f = _get_f(daily_chips[-2])
    curr_f = _get_f(daily_chips[-1])
    min_lots = max(300, int(round(volume_lots * 0.05))) if volume_lots > 0 else 300
    return prev_f >= min_lots and curr_f <= -int(round(prev_f * 0.6))


def compute_upper_shadow_ratio(
    open_px: Optional[float],
    high_px: Optional[float],
    low_px: Optional[float],
    close_px: Optional[float],
) -> Optional[float]:
    """(High - max(Open, Close)) / (High - Low); returns 0.0 when High == Low (limit lock)."""
    if open_px is None or high_px is None or low_px is None or close_px is None:
        return None
    h, l, o, c = float(high_px), float(low_px), float(open_px), float(close_px)
    if h < l:
        return None
    if h == l:
        return 0.0
    return round(max(0.0, (h - max(o, c)) / (h - l)), 4)


def compute_amplitude(
    high_px: Optional[float],
    low_px: Optional[float],
    prev_close: Optional[float],
) -> Optional[float]:
    """(High - Low) / Prev_Close (decimal 0.0–1.0); None when prev_close missing or <= 0."""
    if high_px is None or low_px is None or prev_close is None or float(prev_close) <= 0:
        return None
    h, l, pc = float(high_px), float(low_px), float(prev_close)
    if h < l:
        return None
    return round((h - l) / pc, 4)


def evaluate_anti_trap_risk(
    *,
    code: str,
    risk_data_date: Optional[str] = None,
    margin_date: Optional[str] = None,
    notice_date: Optional[str] = None,
    is_disposal: bool = False,
    is_notice: bool = False,
    notice_count_5d: int = 0,
    notice_count_10d: int = 0,
    notice_reasons: Optional[Sequence[str]] = None,
    # v2.0 decimal 0.0–1.0 margin ratios
    margin_utilization_rate: Optional[float] = None,
    margin_5d_change: Optional[float] = None,
    margin_balance_lots: Optional[int] = None,
    short_balance_lots: Optional[int] = None,
    # v2.0 decimal 0.0–1.0 pledge ratios + month
    director_pledge_ratio: Optional[float] = None,
    related_pledge_ratio: Optional[float] = None,
    chairman_related_pledge_ratio: Optional[float] = None,
    pledge_month: Optional[str] = None,
    # D1 inputs (5-day foreign & trust ONLY, 5-day volume, paid-in capital)
    foreign_5d_lots: int = 0,
    trust_5d_lots: int = 0,
    volume_5d_lots: Optional[int] = None,
    foreign_5d_buy_share: Optional[float] = None,
    paid_in_capital_ntd: Optional[int] = None,
    issued_lots: Optional[int] = None,
    # D2 inputs (manual Sanzhu CSV verified trace)
    blacklist_broker_dump: bool = False,
    blacklist_brokers_hit: Optional[Sequence[str]] = None,
    blacklist_broker_traces: Optional[Sequence[dict[str, Any]]] = None,
    broker_csv_loaded: bool = False,
    # D3 inputs (daytrade ratio + OHLC + prev_close)
    daytrade_ratio: Optional[float] = None,
    daytrade_shares: Optional[int] = None,
    total_volume_shares: Optional[int] = None,
    open_px: Optional[float] = None,
    high_px: Optional[float] = None,
    low_px: Optional[float] = None,
    close_px: Optional[float] = None,
    prev_close: Optional[float] = None,
    upper_shadow_ratio: Optional[float] = None,
    amplitude: Optional[float] = None,
    config: Optional[dict[str, Any]] = None,
    data_notes: Optional[Sequence[str]] = None,
) -> AntiTrapAssessment:
    """Evaluate canonical v2.0 (+ §0.3 locked calibration) Anti-Trap rules."""
    cfg = dict(DEFAULT_ANTI_TRAP_CONFIG)
    if config:
        cfg.update(config)

    notice_5d_th = int(cfg.get("notice_5d_block_count", 2))
    notice_10d_th = int(cfg.get("notice_10d_block_count", 2))
    margin_util_th = float(cfg.get("margin_utilization_threshold", 0.20))
    margin_5d_th = float(cfg.get("margin_5d_change_threshold", 0.15))
    margin_min_bal = int(cfg.get("margin_5d_min_balance_lots", 500))
    margin_5d_min_util = float(cfg.get("margin_5d_min_utilization", 0.05))
    pledge_dir_th = float(cfg.get("pledge_director_warn_ratio", 0.20))
    pledge_rel_th = float(cfg.get("pledge_related_warn_ratio", 0.40))
    ff_share_th = float(cfg.get("fake_foreign_5d_vol_share_threshold", 0.10))
    ff_max_cap = int(cfg.get("fake_foreign_max_paid_in_ntd", 2_000_000_000))
    dt_ratio_th = float(cfg.get("daytrade_ratio_threshold", 0.50))
    dt_shadow_th = float(cfg.get("daytrade_upper_shadow_threshold", 0.50))
    dt_amp_th = float(cfg.get("daytrade_amplitude_threshold", 0.05))

    eff_risk_date: Optional[str] = str(risk_data_date or "").strip() or None
    eff_margin_date: Optional[str] = str(margin_date or eff_risk_date or "").strip() or None
    eff_notice_date: Optional[str] = str(notice_date or eff_risk_date or "").strip() or None
    eff_pledge_month: Optional[str] = str(pledge_month or "").strip() or None

    # Strictly preserve None for missing numeric telemetry (NEVER coerce None to 0)
    m_util: Optional[float] = round(float(margin_utilization_rate), 4) if margin_utilization_rate is not None else None
    m_5d: Optional[float] = round(float(margin_5d_change), 4) if margin_5d_change is not None else None
    m_bal: Optional[int] = int(margin_balance_lots) if margin_balance_lots is not None else None
    s_bal: Optional[int] = int(short_balance_lots) if short_balance_lots is not None else None
    ms_ratio: Optional[float] = (
        round(m_bal / s_bal, 2) if (m_bal is not None and s_bal is not None and s_bal > 0) else None
    )

    dir_ratio: Optional[float] = round(float(director_pledge_ratio), 4) if director_pledge_ratio is not None else None
    rel_ratio: Optional[float] = round(float(related_pledge_ratio), 4) if related_pledge_ratio is not None else None
    chair_rel_ratio: Optional[float] = (
        round(float(chairman_related_pledge_ratio), 4) if chairman_related_pledge_ratio is not None else None
    )
    clauses_clean = [str(c).strip() for c in (notice_reasons or []) if str(c).strip()]

    risk_tags: list[str] = []
    reasons: list[str] = []
    badges: list[dict[str, str]] = []
    penalty = 0.0
    date_tag = f"（資料：{eff_risk_date}）" if eff_risk_date else ""

    # --- A. Regulatory Alert (ONLY veto tag -> BLOCK, excluded from buy list) ---
    # §0.3 Micro-Calibration 3 (Option B): is_disposal OR notice_count_5d >= 2 OR notice_count_10d >= 2.
    # Single-day notice (even with empty clauses) NEVER triggers BLOCK!
    n5 = max(0, int(notice_count_5d or 0))
    n10 = max(n5, int(notice_count_10d or 0))
    is_reg_alert = bool(is_disposal) or (n5 >= notice_5d_th) or (n10 >= notice_10d_th)
    if is_reg_alert:
        risk_tags.append("REGULATORY_ALERT")
        if is_disposal:
            r_txt = f"官方處置分盤交易中（一票否決 BLOCK）{date_tag}"
            b_lbl = "⛔處置警戒"
        elif n5 >= notice_5d_th:
            cl_str = ("：" + "、".join(clauses_clean[:3])) if clauses_clean else ""
            r_txt = f"注意股警戒（近5日 {n5} 次{cl_str}，一票否決 BLOCK）{date_tag}"
            b_lbl = f"⛔注意×{n5}"
        else:
            cl_str = ("：" + "、".join(clauses_clean[:3])) if clauses_clean else ""
            r_txt = f"注意股警戒（近10日 {n10} 次{cl_str}，一票否決 BLOCK）{date_tag}"
            b_lbl = f"⛔10日注意×{n10}"
        reasons.append(r_txt)
        badges.append({"key": "trap_reg", "label": b_lbl, "tone": "block", "tip": r_txt})

    # --- B. Margin Crowding (WARN, -10) ---
    # §0.3 Micro-Calibration 1 + 2026-12-10 17:25 §4 fail-visible ruling:
    #   Branch 1: margin_utilization_rate > 0.20
    #   Branch 2: margin_5d_change > 0.15 AND margin_balance_lots >= 500
    #             AND (margin_utilization_rate is None or margin_utilization_rate >= 0.05)
    #   (When margin_utilization_rate is None, Branch 2 still triggers fail-visible if bal >= 500 & 5d > 15%!)
    margin_hits: list[str] = []
    if m_util is not None and m_util > margin_util_th:
        margin_hits.append(f"融資使用率 {m_util * 100.0:.2f}% > {margin_util_th * 100.0:.0f}%")
    margin_5d_triggered = (
        m_5d is not None
        and m_5d > margin_5d_th
        and m_bal is not None
        and m_bal >= margin_min_bal
        and (m_util is None or m_util >= margin_5d_min_util)
    )
    if margin_5d_triggered:
        util_desc = f"、使用率 {m_util * 100.0:.1f}%" if m_util is not None else "、使用率缺值"
        margin_hits.append(f"5日融資暴增 {m_5d * 100.0:+.1f}%（餘額 {m_bal:,} 張{util_desc}）")

    hit_margin = bool(margin_hits)
    if hit_margin:
        risk_tags.append("HIGH_MARGIN_RISK")
        penalty += 10.0
        m_txt = f"高融資擁擠：{'、'.join(margin_hits)}{date_tag}"
        reasons.append(m_txt)
        m_lbl = f"⚠️高融資{m_util * 100.0:.0f}%" if (m_util is not None and m_util > margin_util_th) else "⚠️融資暴增"
        badges.append({"key": "trap_margin", "label": m_lbl, "tone": "warn", "tip": m_txt})

    # --- C. Director & Related Party Pledge (WARN: self -10, related -5; direct month on badge §5) ---
    pm_suffix = f"({eff_pledge_month})" if eff_pledge_month else ""
    pm_str = f"（質押：{eff_pledge_month}）" if eff_pledge_month else "（月資料）"

    hit_pledge_self = dir_ratio is not None and dir_ratio > pledge_dir_th
    if hit_pledge_self:
        risk_tags.append("HIGH_PLEDGE_RISK")
        penalty += 10.0
        p_txt = f"董監高質押：本人設質比 {dir_ratio * 100.0:.1f}% > {pledge_dir_th * 100.0:.0f}%{pm_str}"
        reasons.append(p_txt)
        badges.append({
            "key": "trap_pledge",
            "label": f"⚠️董監高質押{dir_ratio * 100.0:.0f}%{pm_suffix}",
            "tone": "warn",
            "tip": p_txt,
        })

    # §0.3 Micro-Calibration 2: related_pledge_ratio > 0.40 OR chairman_related_pledge_ratio > 0.40
    hit_rel_agg = rel_ratio is not None and rel_ratio > pledge_rel_th
    hit_rel_chair = chair_rel_ratio is not None and chair_rel_ratio > pledge_rel_th
    if hit_rel_agg or hit_rel_chair:
        risk_tags.append("RELATED_PLEDGE_RISK")
        penalty += 5.0
        eff_rel_show = max(
            [v for v in (rel_ratio if hit_rel_agg else None, chair_rel_ratio if hit_rel_chair else None) if v is not None]
        )
        src_desc = "董事長關係人" if (hit_rel_chair and not hit_rel_agg) else "董監關係人"
        rp_txt = f"關係人高質押：{src_desc}設質比 {eff_rel_show * 100.0:.1f}% > {pledge_rel_th * 100.0:.0f}%{pm_str}"
        reasons.append(rp_txt)
        badges.append({
            "key": "trap_pledge_w",
            "label": f"⚠️關係人質押{eff_rel_show * 100.0:.0f}%{pm_suffix}",
            "tone": "warn",
            "tip": rp_txt,
        })

    # --- D1. Suspected Fake Foreign (v2.0 4-AND; WARN, -5; label MUST say "疑似假外資拉抬") ---
    # (1) foreign_5d_buy_share = foreign_5d_lots / volume_5d_lots >= 0.10
    # (2) trust_5d_lots <= 0  (ONLY trust; dealer NOT included)
    # (3) small/mid cap: paid_in_capital_ntd < 2B (or issued_lots < 200,000)
    # (4) HIGH_MARGIN_RISK or HIGH_PLEDGE_RISK already triggered
    if foreign_5d_buy_share is not None:
        eff_f5_share: Optional[float] = round(float(foreign_5d_buy_share), 4)
    elif volume_5d_lots is not None and int(volume_5d_lots) > 0:
        eff_f5_share = round(float(foreign_5d_lots) / float(volume_5d_lots), 4)
    else:
        eff_f5_share = None

    is_small_cap = False
    if paid_in_capital_ntd is not None and int(paid_in_capital_ntd) > 0:
        is_small_cap = int(paid_in_capital_ntd) < ff_max_cap
    elif issued_lots is not None and int(issued_lots) > 0:
        is_small_cap = int(issued_lots) < (ff_max_cap // 10_000)

    fake_foreign_suspected = (
        eff_f5_share is not None
        and eff_f5_share >= ff_share_th
        and int(trust_5d_lots) <= 0
        and is_small_cap
        and (hit_margin or hit_pledge_self)
    )
    if fake_foreign_suspected:
        risk_tags.append("SUSPECTED_FAKE_FOREIGN")
        penalty += 5.0
        cap_s = f"股本 {paid_in_capital_ntd / 1e8:.1f}億" if paid_in_capital_ntd else "中小型股"
        ff_txt = (
            f"疑似假外資拉抬：外資5日買超佔量 {eff_f5_share * 100.0:.1f}% ≥ {ff_share_th * 100.0:.0f}%、"
            f"投信5日 {int(trust_5d_lots):+,}張、{cap_s}且具高融資/高質押結構{date_tag}"
        )
        reasons.append(ff_txt)
        badges.append({"key": "trap_fake", "label": "⚠️疑似假外資拉抬", "tone": "warn", "tip": ff_txt})

    # --- D2. Blacklist Broker Dump (v2.0 merged single tag; WARN, -5) ---
    traces_clean = [dict(tr) for tr in (blacklist_broker_traces or []) if isinstance(tr, dict)]
    hits_clean = [str(b).strip() for b in (blacklist_brokers_hit or []) if str(b).strip()]
    verified_dump = any(bool(tr.get("is_t1_dump") or tr.get("is_broker_dump")) for tr in traces_clean)
    eff_broker_dump = bool(blacklist_broker_dump) or verified_dump
    if eff_broker_dump:
        risk_tags.append("BLACKLIST_BROKER_DUMP")
        penalty += 5.0
        b_list = "、".join(hits_clean[:3]) if hits_clean else "觀察分點"
        b_txt = f"黑名單隔日沖分點倒貨行為（{b_list}）{date_tag}"
        reasons.append(b_txt)
        badges.append({"key": "trap_broker", "label": "⚠️分點隔日沖", "tone": "warn", "tip": b_txt})

    # --- D3. Day-Trade Pump Trace (v2.0 3-AND; WARN, -5; label "當沖拉抬痕跡") ---
    if daytrade_ratio is not None:
        eff_dt_ratio: Optional[float] = round(float(daytrade_ratio), 4)
    elif daytrade_shares is not None and total_volume_shares is not None and int(total_volume_shares) > 0:
        eff_dt_ratio = round(float(daytrade_shares) / float(total_volume_shares), 4)
    else:
        eff_dt_ratio = None

    eff_upper_shadow: Optional[float] = (
        round(float(upper_shadow_ratio), 4)
        if upper_shadow_ratio is not None
        else compute_upper_shadow_ratio(open_px, high_px, low_px, close_px)
    )
    eff_amplitude: Optional[float] = (
        round(float(amplitude), 4)
        if amplitude is not None
        else compute_amplitude(high_px, low_px, prev_close)
    )

    daytrade_pump_trace = (
        eff_dt_ratio is not None
        and eff_dt_ratio > dt_ratio_th
        and eff_upper_shadow is not None
        and eff_upper_shadow > dt_shadow_th
        and eff_amplitude is not None
        and eff_amplitude > dt_amp_th
    )
    if daytrade_pump_trace:
        risk_tags.append("DAYTRADE_PUMP_TRACE")
        penalty += 5.0
        d3_txt = (
            f"當沖拉抬痕跡：當沖比 {eff_dt_ratio * 100.0:.1f}% > {dt_ratio_th * 100.0:.0f}%、"
            f"上影線 {eff_upper_shadow * 100.0:.1f}% > {dt_shadow_th * 100.0:.0f}%、"
            f"振幅 {eff_amplitude * 100.0:.1f}% > {dt_amp_th * 100.0:.0f}%{date_tag}"
        )
        reasons.append(d3_txt)
        badges.append({"key": "trap_daytrade", "label": "⚠️當沖拉抬痕跡", "tone": "warn", "tip": d3_txt})

    # --- Verdict Precedence (§5: ONLY REGULATORY_ALERT -> BLOCK; others -> WARN) ---
    if "REGULATORY_ALERT" in risk_tags:
        severity = "block"
    elif risk_tags:
        severity = "warn"
    else:
        severity = "none"

    penalty = round(penalty, 1)
    date_meta_txt = (
        f"資料日期：{eff_risk_date or '–'}" + (f"（質押：{eff_pledge_month}）" if eff_pledge_month else "")
    )
    summary = ("｜".join(reasons[:5]) + f"｜{date_meta_txt}") if reasons else ""
    risk_level_apd = "HIGH" if severity == "block" else ("MEDIUM" if severity == "warn" else "NONE")

    freshness = DataFreshness(
        margin_date=eff_margin_date,
        notice_date=eff_notice_date,
        pledge_month=eff_pledge_month,
        broker_csv_loaded=bool(broker_csv_loaded),
    )

    anti_pump_dump_obj: dict[str, Any] = {
        "schema_version": "anti_trap.v2",
        "risk_level": risk_level_apd,
        "score_penalty": -penalty if penalty > 0 else 0.0,
        "risk_tags": list(risk_tags),
        "flags": list(risk_tags),
        "data_freshness": freshness.model_dump(),
        "metrics": {
            "is_disposal": bool(is_disposal),
            "notice_count_5d": n5,
            "notice_count_10d": n10,
            "notice_reasons": clauses_clean,
            "margin_utilization_rate": m_util,
            "margin_5d_change": m_5d,
            "margin_balance_lots": m_bal,
            "short_balance_lots": s_bal,
            "margin_short_ratio": ms_ratio,
            "director_pledge_ratio": dir_ratio,
            "related_pledge_ratio": rel_ratio,
            "chairman_related_pledge_ratio": chair_rel_ratio,
            "pledge_month": eff_pledge_month,
            "foreign_5d_buy_share": eff_f5_share,
            "daytrade_ratio": eff_dt_ratio,
            "upper_shadow_ratio": eff_upper_shadow,
            "amplitude": eff_amplitude,
            "fake_foreign_suspected": fake_foreign_suspected,
            "blacklist_broker_dump": eff_broker_dump,
            "daytrade_pump_trace": daytrade_pump_trace,
        },
        "broker_traces": traces_clean,
        "warning_summary": summary,
    }

    return AntiTrapAssessment(
        code=str(code or "").strip().upper(),
        risk_tags=risk_tags,
        flags=list(risk_tags),
        severity=severity,  # type: ignore[arg-type]
        score_penalty=penalty,
        reasons=reasons,
        badges=badges,
        summary=summary,
        risk_data_date=eff_risk_date,
        data_freshness=freshness,
        is_disposal=bool(is_disposal),
        notice_count_5d=n5,
        notice_count_10d=n10,
        notice_reasons=clauses_clean,
        margin_utilization_rate=m_util,
        margin_5d_change=m_5d,
        margin_balance_lots=m_bal,
        short_balance_lots=s_bal,
        margin_short_ratio=ms_ratio,
        director_pledge_ratio=dir_ratio,
        related_pledge_ratio=rel_ratio,
        chairman_related_pledge_ratio=chair_rel_ratio,
        pledge_month=eff_pledge_month,
        pledge_data_month=eff_pledge_month,  # strictly Optional[str] = None, NEVER ""
        foreign_5d_buy_share=eff_f5_share,
        daytrade_ratio=eff_dt_ratio,
        upper_shadow_ratio=eff_upper_shadow,
        amplitude=eff_amplitude,
        fake_foreign_suspected=fake_foreign_suspected,
        blacklist_broker_dump=eff_broker_dump,
        daytrade_pump_trace=daytrade_pump_trace,
        blacklist_brokers_hit=hits_clean,
        blacklist_broker_traces=traces_clean,
        anti_pump_dump=anti_pump_dump_obj,
        data_notes=list(data_notes or []),
    )
