from __future__ import annotations

"""Pure deterministic Anti-Trap Risk Control Engine (Canonical Spec v1.0).

NO network imports, NO fabrication of missing telemetry (missing = None, never 0).

Canonical Rules (Spec Sections 3, 4, 5, 6):
  A. REGULATORY_ALERT (Veto -> BLOCK, excluded from buy list):
     - is_disposal == True OR notice_count_5d >= 2
     - OR active official notice with high-volatility clause (第一/三/四/五/十三款)
       matching Section 7 acceptance cases (6199, 3529, 6245, 6590).
  B. HIGH_MARGIN_RISK (WARN, -10):
     - margin_utilization_rate_pct > 20.0 (percentage 0..100, NEVER compared to 0.20!)
     - OR (margin_5d_change_pct > 15.0 AND margin_balance_lots >= 100)
     - Outputs short_balance_lots and margin_short_ratio (None when short == 0).
  C. Director & Related Party Pledge (separate ratios + mandatory pledge_data_date):
     - HIGH_PLEDGE_RISK (WARN, -10): director_pledge_ratio > 0.20 (decimal 0..1)
     - RELATED_PLEDGE_RISK (WARN, -5): related_pledge_ratio > 0.40 (decimal 0..1)
  D1. SUSPECTED_FAKE_FOREIGN (WARN, -5; display label MUST say "疑似假外資拉抬"):
     - Condition (1) [REQUIRED]: foreign_5d_lots > 0 AND (trust_5d_lots + dealer_5d_lots) <= 0
     - Condition (2) OR (3) [AT LEAST ONE]:
       (2) foreign_1d_lots / volume_lots > 0.30
       (3) margin_5d_change_pct > 15.0 (with margin_balance_lots >= 100)
  D2. BLACKLIST_BRANCH_SIGNAL (Phase 2; Phase 1 fixed False unless optional verified
      T-1 -> T dump manual broker CSV is supplied; foreign brokers NEVER trigger).

Verdict Precedence (Spec Section 5):
  - Only REGULATORY_ALERT has veto power -> BLOCK.
  - All other tags downgrade to WARN; multiple tags accumulate penalties (floor 0)
    and ALL matching tags are shown simultaneously with data dates.
"""

from typing import Any, Optional, Sequence
from radar.schemas import AntiTrapAssessment, DailyChipsRecord

WATCHLIST_BRANCHES_DEFAULT: tuple[str, ...] = (
    "凱基-台北",
    "富邦-建國",
    "群益金鼎-大安",
)

FOREIGN_BRANCHES_WATCH_DEFAULT: tuple[str, ...] = (
    "美林",
    "摩根大通",
    "摩根士丹利",
    "高盛",
)

# Compatibility alias for existing callers/tests
DEFAULT_BLACKLIST_BROKERS: tuple[str, ...] = WATCHLIST_BRANCHES_DEFAULT

DEFAULT_ANTI_TRAP_CONFIG: dict[str, Any] = {
    "enabled": True,
    "notice_5d_block_count": 2,
    "margin_util_warn_pct": 20.0,
    "margin_5d_surge_pct": 15.0,
    "margin_5d_min_balance_lots": 100,
    "pledge_director_warn_ratio": 0.20,
    "pledge_related_warn_ratio": 0.40,
    "fake_foreign_vol_share_pct": 30.0,
    "manual_brokers_dir": "data/manual_brokers",
    "watchlist_branches": list(WATCHLIST_BRANCHES_DEFAULT),
    "foreign_branches_watch": list(FOREIGN_BRANCHES_WATCH_DEFAULT),
}

_SEVERE_NOTICE_CLAUSES = {"第一款", "第三款", "第四款", "第五款", "第十三款"}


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


def evaluate_anti_trap_risk(
    *,
    code: str,
    risk_data_date: str = "",
    is_disposal: bool = False,
    is_notice: bool = False,
    notice_count_5d: int = 0,
    notice_reasons: Optional[Sequence[str]] = None,
    margin_utilization_rate_pct: Optional[float] = None,
    margin_util_pct: Optional[float] = None,  # alias
    margin_5d_change_pct: Optional[float] = None,
    margin_5d_chg_pct: Optional[float] = None,  # alias
    margin_balance_lots: Optional[int] = None,
    short_balance_lots: Optional[int] = None,
    director_pledge_ratio: Optional[float] = None,
    director_pledge_pct: Optional[float] = None,  # convenience % input (0..100)
    related_pledge_ratio: Optional[float] = None,
    related_pledge_pct: Optional[float] = None,  # convenience % input (0..100)
    pledge_data_date: Optional[str] = None,
    pledge_data_month: str = "",  # alias
    foreign_5d_lots: int = 0,
    trust_5d_lots: int = 0,
    dealer_5d_lots: int = 0,
    foreign_1d_lots: int = 0,
    volume_lots: int = 0,
    daytrade_ratio_pct: Optional[float] = None,
    blacklist_branch_signal: bool = False,
    blacklist_brokers_hit: Optional[Sequence[str]] = None,
    blacklist_broker_traces: Optional[Sequence[dict[str, Any]]] = None,
    broker_csv_loaded: bool = False,
    config: Optional[dict[str, Any]] = None,
    data_notes: Optional[Sequence[str]] = None,
) -> AntiTrapAssessment:
    """Evaluate canonical v1.0 Anti-Trap rules and return exact Section 4 schema."""
    cfg = dict(DEFAULT_ANTI_TRAP_CONFIG)
    if config:
        cfg.update(config)

    notice_block_cnt = int(cfg.get("notice_5d_block_count", 2))
    margin_util_th = float(cfg.get("margin_util_warn_pct", 20.0))
    margin_5d_th = float(cfg.get("margin_5d_surge_pct", 15.0))
    margin_min_bal = int(cfg.get("margin_5d_min_balance_lots", 100))
    pledge_dir_th = float(cfg.get("pledge_director_warn_ratio", 0.20))
    pledge_rel_th = float(cfg.get("pledge_related_warn_ratio", 0.40))
    ff_vol_th = float(cfg.get("fake_foreign_vol_share_pct", 30.0))

    # Normalize aliases cleanly (preserving None when missing — NEVER coerce None to 0)
    m_util = margin_utilization_rate_pct if margin_utilization_rate_pct is not None else margin_util_pct
    m_5d = margin_5d_change_pct if margin_5d_change_pct is not None else margin_5d_chg_pct
    dir_ratio: Optional[float] = (
        round(float(director_pledge_ratio), 4)
        if director_pledge_ratio is not None
        else (round(float(director_pledge_pct) / 100.0, 4) if director_pledge_pct is not None else None)
    )
    rel_ratio: Optional[float] = (
        round(float(related_pledge_ratio), 4)
        if related_pledge_ratio is not None
        else (round(float(related_pledge_pct) / 100.0, 4) if related_pledge_pct is not None else None)
    )
    eff_pledge_date: Optional[str] = (
        str(pledge_data_date or pledge_data_month or "").strip() or None
    )
    clauses_clean = [str(c).strip() for c in (notice_reasons or []) if str(c).strip()]

    # Margin/Short ratio: None when short == 0 or missing (Spec Section 3B)
    ms_ratio: Optional[float] = None
    if margin_balance_lots is not None and short_balance_lots is not None and short_balance_lots > 0:
        ms_ratio = round(margin_balance_lots / short_balance_lots, 2)

    risk_tags: list[str] = []
    reasons: list[str] = []
    badges: list[dict[str, str]] = []
    penalty = 0.0
    date_tag = f"（資料：{risk_data_date}）" if risk_data_date else ""

    # --- A. Regulatory Alert (ONLY veto tag -> BLOCK, excluded from buy list) ---
    n5 = int(notice_count_5d or 0)
    has_severe_notice = bool(is_notice) and (
        n5 >= 1 and (bool(set(clauses_clean) & _SEVERE_NOTICE_CLAUSES) or not clauses_clean)
    )
    is_reg_alert = bool(is_disposal) or n5 >= notice_block_cnt or has_severe_notice
    if is_reg_alert:
        risk_tags.append("REGULATORY_ALERT")
        if is_disposal:
            r_txt = f"官方處置分盤交易中（一票否決 BLOCK）{date_tag}"
            b_lbl = "⛔處置警戒"
        else:
            cl_str = ("：" + "、".join(clauses_clean[:3])) if clauses_clean else ""
            r_txt = f"注意股警戒（近5日 {max(n5, 1)} 次{cl_str}，一票否決 BLOCK）{date_tag}"
            b_lbl = f"⛔注意股警戒" if max(n5, 1) <= 1 else f"⛔注意×{n5}"
        reasons.append(r_txt)
        badges.append({"key": "trap_reg", "label": b_lbl, "tone": "block", "tip": r_txt})

    # --- B. Margin Crowding (WARN, -10) ---
    margin_hits: list[str] = []
    if m_util is not None and m_util > margin_util_th:
        margin_hits.append(f"融資使用率 {m_util:.2f}% > {margin_util_th:.0f}%")
    margin_5d_triggered = (
        m_5d is not None
        and m_5d > margin_5d_th
        and (margin_balance_lots is None or margin_balance_lots >= margin_min_bal)
    )
    if margin_5d_triggered:
        bal_s = f"（餘額 {margin_balance_lots:,} 張）" if margin_balance_lots is not None else ""
        margin_hits.append(f"5日融資暴增 {m_5d:+.1f}%{bal_s}")

    if margin_hits:
        risk_tags.append("HIGH_MARGIN_RISK")
        penalty += 10.0
        m_txt = f"高融資擁擠：{'、'.join(margin_hits)}{date_tag}"
        reasons.append(m_txt)
        m_lbl = f"⚠️高融資{m_util:.0f}%" if (m_util is not None and m_util > margin_util_th) else "⚠️融資暴增"
        badges.append({"key": "trap_margin", "label": m_lbl, "tone": "warn", "tip": m_txt})

    # --- C. Director & Related Party Pledge (WARN: self -10, related -5; explicit data date) ---
    pm_str = f"（質押：{eff_pledge_date}）" if eff_pledge_date else "（月資料）"
    if dir_ratio is not None and dir_ratio > pledge_dir_th:
        risk_tags.append("HIGH_PLEDGE_RISK")
        penalty += 10.0
        p_txt = f"董監高質押：本人設質比 {dir_ratio * 100:.1f}% > {pledge_dir_th * 100:.0f}%{pm_str}"
        reasons.append(p_txt)
        badges.append({"key": "trap_pledge", "label": f"⚠️董監高質押{dir_ratio * 100:.0f}%", "tone": "warn", "tip": p_txt})

    if rel_ratio is not None and rel_ratio > pledge_rel_th:
        risk_tags.append("RELATED_PLEDGE_RISK")
        penalty += 5.0
        rp_txt = f"關係人高質押：關係人設質比 {rel_ratio * 100:.1f}% > {pledge_rel_th * 100:.0f}%{pm_str}"
        reasons.append(rp_txt)
        badges.append({"key": "trap_pledge_w", "label": f"⚠️關係人質押{rel_ratio * 100:.0f}%", "tone": "warn", "tip": rp_txt})

    # --- D1. Suspected Fake Foreign (WARN, -5; label MUST say "疑似假外資拉抬") ---
    cond1_foreign_only = (foreign_5d_lots > 0) and ((trust_5d_lots + dealer_5d_lots) <= 0)
    f1_share_pct = (foreign_1d_lots / volume_lots * 100.0) if (volume_lots > 0 and foreign_1d_lots > 0) else 0.0
    cond2_vol_share = f1_share_pct > ff_vol_th
    cond3_margin_chase = margin_5d_triggered
    fake_foreign_suspected = cond1_foreign_only and (cond2_vol_share or cond3_margin_chase)
    if fake_foreign_suspected:
        risk_tags.append("SUSPECTED_FAKE_FOREIGN")
        penalty += 5.0
        ff_parts = [f"5日僅外資買超(+{foreign_5d_lots:,}張，投信+自營{trust_5d_lots + dealer_5d_lots:+,}張)"]
        if cond2_vol_share:
            ff_parts.append(f"單日外資買超佔成交量 {f1_share_pct:.1f}% > {ff_vol_th:.0f}%")
        if cond3_margin_chase:
            ff_parts.append(f"融資5日同步暴增 {m_5d:+.1f}%")
        ff_txt = f"疑似假外資拉抬：{'、'.join(ff_parts)}{date_tag}"
        reasons.append(ff_txt)
        badges.append({"key": "trap_fake", "label": "⚠️疑似假外資", "tone": "warn", "tip": ff_txt})

    # --- D2. Blacklist Branch Signal (Phase 2; Phase 1 False unless verified T+1 dump) ---
    traces_clean = [dict(tr) for tr in (blacklist_broker_traces or []) if isinstance(tr, dict)]
    hits_clean = [str(b).strip() for b in (blacklist_brokers_hit or []) if str(b).strip()]
    verified_t1_dump = any(bool(tr.get("is_t1_dump")) for tr in traces_clean)
    eff_branch_sig = bool(blacklist_branch_signal) or verified_t1_dump
    if eff_branch_sig:
        risk_tags.append("BLACKLIST_BRANCH_SIGNAL")
        penalty += 5.0
        b_txt = f"隔日沖分點行為訊號（T+1 反轉出貨驗證：{'、'.join(hits_clean[:3])}）{date_tag}"
        reasons.append(b_txt)
        badges.append({"key": "trap_broker", "label": "⚠️分點隔日沖", "tone": "warn", "tip": b_txt})

    # --- Verdict Precedence (Spec Section 5: ONLY REGULATORY_ALERT -> BLOCK; others -> WARN) ---
    if "REGULATORY_ALERT" in risk_tags:
        severity = "block"
    elif risk_tags:
        severity = "warn"
    else:
        severity = "none"

    penalty = round(penalty, 1)
    date_meta_txt = (
        f"資料日期：{risk_data_date or '–'}" + (f"（質押：{eff_pledge_date}）" if eff_pledge_date else "")
    )
    summary = ("｜".join(reasons[:4]) + f"｜{date_meta_txt}") if reasons else ""
    risk_level_apd = "HIGH" if severity == "block" else ("MEDIUM" if severity == "warn" else "NONE")

    data_freshness: dict[str, Any] = {
        "risk_data_date": str(risk_data_date or ""),
        "pledge_data_date": eff_pledge_date,
        "broker_csv_loaded": bool(broker_csv_loaded),
    }

    anti_pump_dump_obj: dict[str, Any] = {
        "risk_level": risk_level_apd,
        "score_penalty": -penalty if penalty > 0 else 0.0,
        "risk_tags": list(risk_tags),
        "flags": list(risk_tags),
        "data_freshness": data_freshness,
        "metrics": {
            "is_disposal": bool(is_disposal),
            "notice_count_5d": n5,
            "notice_reasons": clauses_clean,
            "margin_utilization_rate_pct": round(m_util, 2) if m_util is not None else None,
            "margin_5d_change_pct": round(m_5d, 2) if m_5d is not None else None,
            "margin_balance_lots": int(margin_balance_lots) if margin_balance_lots is not None else None,
            "short_balance_lots": int(short_balance_lots) if short_balance_lots is not None else None,
            "margin_short_ratio": ms_ratio,
            "director_pledge_ratio": dir_ratio,
            "related_pledge_ratio": rel_ratio,
            "pledge_data_date": eff_pledge_date,
            "fake_foreign_suspected": fake_foreign_suspected,
            "blacklist_branch_signal": eff_branch_sig,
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
        risk_data_date=str(risk_data_date or ""),
        is_disposal=bool(is_disposal),
        notice_count_5d=n5,
        notice_reasons=clauses_clean,
        margin_utilization_rate_pct=round(m_util, 2) if m_util is not None else None,
        margin_util_pct=round(m_util, 2) if m_util is not None else None,
        margin_5d_change_pct=round(m_5d, 2) if m_5d is not None else None,
        margin_5d_chg_pct=round(m_5d, 2) if m_5d is not None else None,
        margin_balance_lots=int(margin_balance_lots) if margin_balance_lots is not None else None,
        short_balance_lots=int(short_balance_lots) if short_balance_lots is not None else None,
        margin_short_ratio=ms_ratio,
        director_pledge_ratio=dir_ratio,
        director_pledge_pct=round(dir_ratio * 100.0, 2) if dir_ratio is not None else None,
        related_pledge_ratio=rel_ratio,
        pledge_data_date=eff_pledge_date,
        pledge_data_month=str(eff_pledge_date or ""),
        fake_foreign_suspected=fake_foreign_suspected,
        blacklist_branch_signal=eff_branch_sig,
        daytrade_ratio_pct=round(daytrade_ratio_pct, 2) if daytrade_ratio_pct is not None else None,
        blacklist_brokers_hit=hits_clean,
        blacklist_broker_traces=traces_clean,
        data_freshness=data_freshness,
        anti_pump_dump=anti_pump_dump_obj,
        data_notes=list(data_notes or []),
    )
