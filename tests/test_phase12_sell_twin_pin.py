from __future__ import annotations
from pathlib import Path
from radar.engines.screener import SCREENER_CHIPS_WINDOWS, screen_quality_trend_stocks
from radar.engines.twin_scanner import compute_twin_match, scan_twin_stocks
from radar.reporters.html_report import render_html_report
from radar.schemas import (
    DataGateResult,
    FactorScores,
    GateResult,
    HoldingLot,
    MarketCandidateRow,
    RiskAssessment,
    StockReportRecord,
    TechSnapshot,
    ValuationSnapshot,
    WatchlistItem,
)


def _cand(
    code: str,
    name: str,
    industry: str,
    close: float,
    pct: float,
    tm: float,
    pe: float,
    pb: float,
    dy: float,
    yoy: float,
    cyoy: float,
    f5: int,
    t5: int,
    vl: int = 12000,
    lu: bool = False,
    disp: bool = False,
) -> MarketCandidateRow:
    return MarketCandidateRow(
        code=code,
        name=name,
        market="TW",
        industry=industry,
        close=close,
        change=round(close * pct / 100.0, 2),
        pct_change=pct,
        volume_lots=vl,
        turnover_m=tm,
        pe_ratio=pe,
        pb_ratio=pb,
        dividend_yield_pct=dy,
        rev_yoy_pct=yoy,
        rev_cum_yoy_pct=cyoy,
        rev_mom_pct=5.0,
        foreign_5d_lots=f5,
        trust_5d_lots=t5,
        total_5d_lots=f5 + t5,
        is_limit_up=lu,
        is_disposal=disp,
        chips_windows={str(w): [f5, t5, w] for w in SCREENER_CHIPS_WINDOWS},
        chips_days=65,
    )


def test_twin_scanner_ranks_same_dna_peer_highest_and_supports_lagging_filter() -> None:
    anchor = _cand("2308", "台達電", "電子零組件業", 420.0, 9.95, 18000.0, 28.0, 4.8, 2.2, 32.0, 26.0, 8500, 3200, vl=42000, lu=True)
    twin_lag = _cand("2301", "光寶科", "電子零組件業", 118.0, 1.80, 5200.0, 24.5, 4.1, 2.9, 28.0, 22.0, 4200, 1500, vl=24000)
    twin_hot = _cand("2383", "台光電", "電子零組件業", 680.0, 9.98, 12000.0, 30.0, 5.2, 2.0, 35.0, 29.0, 5000, 2100, vl=18000, lu=True)
    unrelated = _cand("1101", "台泥", "水泥工業", 32.0, -1.20, 420.0, 12.0, 0.9, 5.8, -12.0, -9.0, -4500, -800, vl=14000)
    disposal_peer = _cand("9999", "處置測試", "電子零組件業", 200.0, 2.0, 6000.0, 27.0, 4.5, 2.3, 31.0, 25.0, 4000, 1200, vl=20000, disp=True)

    got_anchor, all_matches = scan_twin_stocks("2308", [anchor, twin_lag, twin_hot, unrelated, disposal_peer])
    assert got_anchor is not None and got_anchor.code == "2308"
    codes = [m.candidate.code for m in all_matches]
    assert "9999" not in codes  # disposal excluded by default
    assert codes[0] in ("2383", "2301")
    assert codes[-1] == "1101"

    m_twin = compute_twin_match(anchor, twin_lag)
    m_unrel = compute_twin_match(anchor, unrelated)
    assert m_twin.similarity_pct > m_unrel.similarity_pct + 20.0
    assert m_twin.lagging_pct_diff > 7.0
    assert any("補漲" in d for d in m_twin.diff_notes)

    _, lag_matches = scan_twin_stocks("2308", [anchor, twin_lag, twin_hot, unrelated], lagging_only=True)
    lag_codes = [m.candidate.code for m in lag_matches]
    assert "2383" not in lag_codes  # limit-up excluded by lagging_only
    assert lag_codes[0] == "2301"


def test_twin_scanner_engine_is_strictly_network_free() -> None:
    src = (Path(__file__).resolve().parents[1] / "src" / "radar" / "engines" / "twin_scanner.py").read_text(encoding="utf-8")
    for forbidden in ("import requests", "import urllib", "import httpx", "import yfinance"):
        assert forbidden not in src


def test_html_report_contains_sell_realized_twin_scanner_and_pin_dots() -> None:
    cands = [
        _cand("2308", "台達電", "電子零組件業", 420.0, 9.95, 18000.0, 28.0, 4.8, 2.2, 32.0, 26.0, 8500, 3200, vl=42000, lu=True),
        _cand("2301", "光寶科", "電子零組件業", 118.0, 1.80, 5200.0, 24.5, 4.1, 2.9, 28.0, 22.0, 4200, 1500, vl=24000),
    ]
    scr = screen_quality_trend_stocks(cands)
    rec = StockReportRecord(
        item=WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"]),
        data_gate=DataGateResult(passed=True),
        tech=TechSnapshot(
            date="2026-12-03", close=1080.0, pct_change=1.5, volume_lots=35000, vol_ma5_lots=30000,
            ma5=1070.0, ma10=1060.0, ma20=1040.0, ma60=1000.0,
            kd_k=65.0, kd_d=60.0, rsi14=62.0, macd_hist=2.1, atr14=18.0,
            support_20d=1010.0, resistance_20d=1120.0, bias_ma5_pct=0.9, ma_bull_aligned=True, tech_score=76, tech_reasons=["多頭排列"],
        ),
        valuation=ValuationSnapshot(code="2330", industry="半導體業", pe_ratio=21.0, pb_ratio=5.2, dividend_yield_pct=1.8),
        factors=FactorScores(
            momentum=75.0, stability=72.0, chips=78.0, value=70.0, composite_score=74.0,
            volatility_20d_pct=1.7, max_drawdown_20d_pct=-3.5, pullback_to_ma20_pct=1.1, overhead_supply_pct=4.0,
            ref_buy_low=1040.0, ref_buy_high=1070.0, ref_stop_loss=990.0, ref_target_price=1180.0,
        ),
        risk=RiskAssessment(risk_score=20.0, risk_level="low", risk_penalty=1.0, adjusted_score=73.0),
        signal_gate=GateResult(passed=True, final_action="續抱", computed_rr=2.2, computed_news_score=0.0),
    )
    lots = [
        HoldingLot(
            lot_id="L_1", owner="規劃", code="2379", name="瑞昱", market="TW",
            security_type="stock", buy_date="2026-11-30", buy_price=740.0, shares=2000, fee_discount=0.6,
        )
    ]
    html = render_html_report(
        records=[rec],
        generated_at="2026-12-03 11:30:00",
        model_id="rule-only",
        elapsed_sec=0.9,
        screener=scr,
        holdings_lots=lots,
    )
    assert "\x08" not in html
    # Feature 1: Portfolio sell + realized P&L modal
    for tok in (
        'id="pf-modal-kpi-bar"',
        'id="pf-modal-tabs"',
        'id="pf-sell-panel"',
        'id="pf-confirm-sell-btn"',
        'id="pf-rz-tbody"',
        "function startSellHoldingLot(",
        "function confirmSellHoldingLot(",
        "function pfBookToYaml(",
        "data-sec3-sell",
    ):
        assert tok in html

    # Feature 2: Same-DNA Twin Stock Scanner
    for tok in (
        'data-scr-mode="twin"',
        'id="scr-pane-twin"',
        'id="twin-anchor-input"',
        'id="twin-lagging-cb"',
        'id="twin-compare-box"',
        "function computeTwinMatchJs(",
        "function runTwinScanner(",
        "data-twin-jump",
    ):
        assert tok in html

    # Feature 3: Section 01 sequence pin-lock dots
    for tok in (
        "wl-pin-dot",
        'data-pin-code="2330"',
        "LS_WL_PINNED_KEY",
        'id="wl-pin-status-btn"',
        "function renderWlRankCellHtml(",
        "var pinnedRows = [];",
    ):
        assert tok in html

    # Layout & dedup polish: non-duplicate category & compact reason chips
    from radar.reporters.html_report import _render_scr_reasons_html, _render_scr_theme_industry_html

    semi_html = _render_scr_theme_industry_html(["半導體"], "半導體業", "6770")
    assert "半導體" in semi_html and "半導體業</div>" not in semi_html and "scr-ind-sub" not in semi_html
    ai_html = _render_scr_theme_industry_html(["AI概念"], "電腦及週邊設備業", "3231")
    assert "AI概念" in ai_html and "電腦週邊" in ai_html and "scr-ind-sub" in ai_html
    other_html = _render_scr_theme_industry_html(["其他"], "文化創意業", "3293")
    assert "文創" in other_html and ">其他<" not in other_html

    rsn_html = _render_scr_reasons_html(["月營收YoY +94.2%", "土洋同買(外+14927/投+174張)", "低PE 10.7"])
    assert "scr-r-chip" in rsn_html and "營收+94.2%" in rsn_html and ">土洋同買<" in rsn_html
    assert "renderScrThemeIndustryHtmlJs(" in html
    assert "renderScrReasonsHtmlJs(" in html

    # Section 02 pin-lock dots + pinned twin bar + rich floating score breakdown popover
    for tok in (
        "LS_SCR_PINNED_KEY",
        'id="scr-pin-bar"',
        "scr-pin-dot",
        "data-scr-pin-code",
        "function renderScrPinBar(",
        'id="score-hover-popover"',
        "function buildOvScorePopoverHtml(",
        "function buildScrScorePopoverHtml(",
        "data-ov-score-code",
        "data-scr-score-code",
    ):
        assert tok in html
    assert '<b class=""' not in html
    # Full HD (1920px), QHD (2560px), and 4K (3840px) responsive layout tiers
    assert "@media (min-width: 1680px)" in html
    assert "@media (min-width: 2240px)" in html
    assert "@media (min-width: 3200px)" in html
    assert "max-width: 3240px" in html
    # Slim single-row #master-tf-tabs toolbar
    assert "#master-tf-tabs { flex-wrap: nowrap;" in html
    assert 'class="tf-bar-actions"' in html
    assert 'data-tf-key="2d" data-tf-bars="2"' in html
    assert ">2日</button>" in html
    assert ">1月</button>" in html
