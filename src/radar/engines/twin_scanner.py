from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Optional
from radar.engines.screener import classify_screener_themes
from radar.schemas import MarketCandidateRow


@dataclass(frozen=True)
class TwinDimensionScores:
    growth: Optional[float] = None
    valuation: Optional[float] = None
    chips: Optional[float] = None
    liquidity: Optional[float] = None
    sector: float = 0.0


@dataclass(frozen=True)
class TwinScanMatch:
    candidate: MarketCandidateRow
    similarity_pct: float
    dimensions: TwinDimensionScores
    shared_highlights: list[str] = field(default_factory=list)
    diff_notes: list[str] = field(default_factory=list)
    lagging_pct_diff: float = 0.0  # anchor.pct_change - candidate.pct_change


def _rbf_sim(a: float, b: float, scale: float) -> float:
    if scale <= 0:
        return 0.0
    z = (a - b) / scale
    return math.exp(-0.5 * z * z)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _sector_cluster(industry: str) -> str:
    ind = (industry or "").strip()
    if any(k in ind for k in ("半導體", "電子", "電腦", "光電", "通信", "資訊", "數位")):
        return "tech"
    if "金融" in ind:
        return "finance"
    if any(k in ind for k in ("航運", "鋼鐵", "塑膠", "化學", "水泥", "油電", "營造", "電機", "汽車")):
        return "industrial"
    if "生技" in ind:
        return "biotech"
    return "other"


def compute_twin_match(
    anchor: MarketCandidateRow,
    cand: MarketCandidateRow,
    anchor_themes: Optional[list[str]] = None,
    cand_themes: Optional[list[str]] = None,
) -> TwinScanMatch:
    """100% 確定性、無網路依賴的 5 維股票體質相似度引擎（0~100%）。"""
    a_th = anchor_themes if anchor_themes is not None else classify_screener_themes(anchor.code, anchor.name, anchor.industry)
    b_th = cand_themes if cand_themes is not None else classify_screener_themes(cand.code, cand.name, cand.industry)

    # 1. 成長爆發力 DNA（月營收 YoY / 累計 YoY / MoM）
    g_parts: list[float] = []
    if anchor.rev_yoy_pct is not None and cand.rev_yoy_pct is not None:
        g_parts.append(_rbf_sim(_clamp(anchor.rev_yoy_pct, -60.0, 180.0), _clamp(cand.rev_yoy_pct, -60.0, 180.0), 45.0))
    if anchor.rev_cum_yoy_pct is not None and cand.rev_cum_yoy_pct is not None:
        g_parts.append(_rbf_sim(_clamp(anchor.rev_cum_yoy_pct, -60.0, 180.0), _clamp(cand.rev_cum_yoy_pct, -60.0, 180.0), 40.0))
    if anchor.rev_mom_pct is not None and cand.rev_mom_pct is not None:
        g_parts.append(_rbf_sim(_clamp(anchor.rev_mom_pct, -50.0, 100.0), _clamp(cand.rev_mom_pct, -50.0, 100.0), 35.0))
    g_score: Optional[float] = (sum(g_parts) / len(g_parts)) if g_parts else None

    # 2. 估值體質 DNA（log PE / log PB / 殖利率）
    v_parts: list[float] = []
    if anchor.pe_ratio is not None and cand.pe_ratio is not None and anchor.pe_ratio > 0 and cand.pe_ratio > 0:
        v_parts.append(_rbf_sim(math.log(anchor.pe_ratio), math.log(cand.pe_ratio), 0.48))
    if anchor.pb_ratio is not None and cand.pb_ratio is not None and anchor.pb_ratio > 0 and cand.pb_ratio > 0:
        v_parts.append(_rbf_sim(math.log(anchor.pb_ratio), math.log(cand.pb_ratio), 0.58))
    if anchor.dividend_yield_pct is not None and cand.dividend_yield_pct is not None:
        v_parts.append(_rbf_sim(_clamp(anchor.dividend_yield_pct, 0.0, 15.0), _clamp(cand.dividend_yield_pct, 0.0, 15.0), 2.4))
    v_score: Optional[float] = (sum(v_parts) / len(v_parts)) if v_parts else None

    # 3. 法人籌碼共識 DNA（外資／投信淨買超佔成交量比＋同向共識＋連買天數）
    a_vol = max(anchor.volume_lots, 500)
    b_vol = max(cand.volume_lots, 500)
    af_r = _clamp(anchor.foreign_5d_lots / a_vol, -2.5, 2.5)
    bf_r = _clamp(cand.foreign_5d_lots / b_vol, -2.5, 2.5)
    at_r = _clamp(anchor.trust_5d_lots / a_vol, -2.5, 2.5)
    bt_r = _clamp(cand.trust_5d_lots / b_vol, -2.5, 2.5)
    c_parts = [
        _rbf_sim(af_r, bf_r, 0.65),
        _rbf_sim(at_r, bt_r, 0.45),
    ]
    a_net = anchor.foreign_5d_lots + anchor.trust_5d_lots
    b_net = cand.foreign_5d_lots + cand.trust_5d_lots
    if (a_net > 0 and b_net > 0) or (a_net < 0 and b_net < 0):
        c_parts.append(0.95)
    elif a_net == 0 and b_net == 0:
        c_parts.append(0.75)
    else:
        c_parts.append(0.15)
    c_score: Optional[float] = sum(c_parts) / len(c_parts)

    # 4. 資金規模與量能位階 DNA（log10 日成交額）
    a_tm = math.log10(max(anchor.turnover_m, 1.0) + 1.0)
    b_tm = math.log10(max(cand.turnover_m, 1.0) + 1.0)
    l_score: Optional[float] = _rbf_sim(a_tm, b_tm, 0.78)

    # 5. 產業與題材基因 DNA
    shared_themes = [t for t in a_th if t != "其他" and t in b_th]
    if anchor.industry and cand.industry and anchor.industry == cand.industry:
        s_score = 1.0
    elif shared_themes:
        s_score = 0.78
    elif _sector_cluster(anchor.industry) == _sector_cluster(cand.industry) and _sector_cluster(anchor.industry) != "other":
        s_score = 0.52
    else:
        s_score = 0.16

    # 加權總相似度（僅對雙方皆具真實數據之維度做正規化，絕不偽造缺值）
    weighted_terms: list[tuple[float, float]] = [(s_score, 0.18)]
    if g_score is not None:
        weighted_terms.append((g_score, 0.26))
    if v_score is not None:
        weighted_terms.append((v_score, 0.22))
    if c_score is not None:
        weighted_terms.append((c_score, 0.20))
    if l_score is not None:
        weighted_terms.append((l_score, 0.14))

    tot_w = sum(w for _, w in weighted_terms)
    sim_pct = round((sum(val * w for val, w in weighted_terms) / max(tot_w, 1e-6)) * 100.0, 1)

    highlights: list[str] = []
    if anchor.industry and cand.industry and anchor.industry == cand.industry:
        highlights.append(f"同產業({cand.industry})")
    elif shared_themes:
        highlights.append(f"同題材({'/'.join(shared_themes[:2])})")
    if g_score is not None and g_score >= 0.72 and (cand.rev_yoy_pct or 0) > 10:
        highlights.append(f"營收成長相近(YoY {cand.rev_yoy_pct:+.1f}%)")
    if v_score is not None and v_score >= 0.72 and cand.pe_ratio is not None:
        highlights.append(f"估值區間相近(PE {cand.pe_ratio:.1f})")
    if anchor.foreign_5d_lots > 0 and anchor.trust_5d_lots > 0 and cand.foreign_5d_lots > 0 and cand.trust_5d_lots > 0:
        highlights.append("同獲土洋同買")
    elif a_net > 0 and b_net > 0:
        highlights.append("同獲法人淨買")
    if l_score is not None and l_score >= 0.78 and cand.turnover_m >= 500:
        highlights.append("同屬機構主流成交規模")

    diffs: list[str] = []
    lag_diff = round(anchor.pct_change - cand.pct_change, 2)
    if lag_diff >= 2.0 and not cand.is_limit_up:
        diffs.append(f"落後標竿 {lag_diff:.1f}%（潛在補漲）")
    if anchor.pe_ratio and cand.pe_ratio and cand.pe_ratio < anchor.pe_ratio * 0.85:
        diffs.append(f"PE更便宜({cand.pe_ratio:.1f} vs {anchor.pe_ratio:.1f})")
    if anchor.rev_yoy_pct is not None and cand.rev_yoy_pct is not None and cand.rev_yoy_pct > anchor.rev_yoy_pct + 10:
        diffs.append(f"營收更強(YoY {cand.rev_yoy_pct:+.1f}%)")

    return TwinScanMatch(
        candidate=cand,
        similarity_pct=sim_pct,
        dimensions=TwinDimensionScores(
            growth=round(g_score * 100.0, 1) if g_score is not None else None,
            valuation=round(v_score * 100.0, 1) if v_score is not None else None,
            chips=round(c_score * 100.0, 1) if c_score is not None else None,
            liquidity=round(l_score * 100.0, 1) if l_score is not None else None,
            sector=round(s_score * 100.0, 1),
        ),
        shared_highlights=highlights[:3] or ["多維財報／量能體質相近"],
        diff_notes=diffs[:2],
        lagging_pct_diff=lag_diff,
    )


def scan_twin_stocks(
    anchor_code: str,
    candidates: list[MarketCandidateRow],
    *,
    top_n: int = 30,
    same_industry_only: bool = False,
    lagging_only: bool = False,
    inst_liquid_only: bool = False,
    chips_positive_only: bool = False,
    exclude_alerts: bool = True,
) -> tuple[Optional[MarketCandidateRow], list[TwinScanMatch]]:
    """依基準標竿股（例如台達電 2308）全市場掃描最相似體質個股。"""
    target_code = str(anchor_code or "").strip().upper().replace(".TWO", "").replace(".TW", "")
    anchor: Optional[MarketCandidateRow] = None
    for row in candidates:
        if row.code.upper() == target_code:
            anchor = row
            break
    if anchor is None:
        return None, []

    anchor_themes = classify_screener_themes(anchor.code, anchor.name, anchor.industry)
    matches: list[TwinScanMatch] = []
    for row in candidates:
        if row.code.upper() == anchor.code.upper():
            continue
        if exclude_alerts and (row.has_red_flag or row.is_disposal or row.is_notice):
            continue
        if same_industry_only and row.industry != anchor.industry:
            continue
        if lagging_only and (row.is_limit_up or row.pct_change >= anchor.pct_change):
            continue
        if inst_liquid_only and not (row.turnover_m >= 500.0 or row.volume_lots >= 5000):
            continue
        if chips_positive_only and (row.foreign_5d_lots + row.trust_5d_lots) <= 0:
            continue
        matches.append(compute_twin_match(anchor, row, anchor_themes=anchor_themes))

    matches.sort(key=lambda m: (m.similarity_pct, m.candidate.turnover_m), reverse=True)
    return anchor, matches[: max(1, top_n)]
