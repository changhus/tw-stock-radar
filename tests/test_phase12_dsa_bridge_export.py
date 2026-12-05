from __future__ import annotations

import json
from pathlib import Path

from radar.engines.dsa_bridge import build_dsa_bridge_export, write_dsa_bridge_export
from radar.engines.screener import screen_quality_trend_stocks
from radar.reporters.html_report import render_html_report
from radar.schemas import MarketCandidateRow, RadarDsaBridgeExportV1, RegulatoryAlertItem


def _sample_candidate(code: str, *, market: str = "TW", industry: str = "半導體業", score_boost: float = 0.0) -> MarketCandidateRow:
    return MarketCandidateRow(
        code=code,
        name=f"績優股{code}",
        market=market,  # type: ignore[arg-type]
        industry=industry,
        close=120.0 + score_boost,
        change=2.0,
        pct_change=1.65,
        volume_lots=8500,
        turnover_m=920.0,
        pe_ratio=14.5,
        pb_ratio=1.8,
        dividend_yield_pct=4.2,
        rev_yoy_pct=28.0 + score_boost,
        rev_cum_yoy_pct=22.0,
        foreign_5d_lots=1200,
        trust_5d_lots=450,
        total_5d_lots=1650,
        foreign_streak_days=3,
        trust_streak_days=2,
    )


def test_dsa_bridge_export_schema_atomic_write_and_alerts(tmp_path: Path) -> None:
    rows = [
        _sample_candidate("2330", market="TW", industry="半導體業", score_boost=10.0),
        _sample_candidate("5289", market="TWO", industry="電腦及週邊設備業", score_boost=5.0),
        _sample_candidate("3044", market="TW", industry="電子零組件業", score_boost=8.0),
    ]
    screener = screen_quality_trend_stocks(rows)
    screener.disposal_list = [
        RegulatoryAlertItem(code="9999", name="處置測試", market="TW", alert_type="disposal", is_active=True)
    ]
    screener.notice_list = [
        RegulatoryAlertItem(code="5289", name="績優股5289", market="TWO", alert_type="notice", is_active=True)
    ]

    export = build_dsa_bridge_export(screener, trade_date="2026-12-02")
    assert export.schema_version == "radar_dsa_bridge.v1"
    assert export.trade_date == "2026-12-02"
    assert len(export.picks) == 3
    by_code = {p.stock_code: p for p in export.picks}
    assert "2330.TW" in by_code
    assert "5289.TWO" in by_code
    assert by_code["5289.TWO"].is_notice is True
    assert by_code["2330.TW"].is_disposal is False
    assert "9999.TW" in export.disposal_codes
    assert "5289.TWO" in export.notice_codes

    out_file = tmp_path / "exports" / "radar_screener_latest.json"
    write_dsa_bridge_export(out_file, export)
    assert out_file.exists()
    reloaded = RadarDsaBridgeExportV1.model_validate(json.loads(out_file.read_text(encoding="utf-8")))
    assert reloaded.picks[0].stock_code == export.picks[0].stock_code
    assert len(reloaded.industry_top_picks) >= 1


def test_html_report_renders_dsa_bridge_export_buttons_without_syntax_errors() -> None:
    rows = [
        _sample_candidate("2330", market="TW", industry="半導體業", score_boost=10.0),
        _sample_candidate("6488", market="TWO", industry="半導體業", score_boost=6.0),
    ]
    screener = screen_quality_trend_stocks(rows)
    html = render_html_report(
        records=[],
        generated_at="2026-12-02 17:00:00",
        model_id="test",
        elapsed_sec=0.5,
        screener=screener,
    )
    assert "\x08" not in html
    assert "NaN%" not in html
    assert 'id="scr-export-dsa-json-btn"' in html
    assert 'id="scr-export-csv-btn"' in html
    assert "SCREENER_BRIDGE_META" in html
    assert "radar_dsa_bridge.v1" in html
    assert "detectChipsDivergenceJs" in html
    assert "sig-chdiv" in html
    assert "sig-techweak" in html
    assert "多日技術面校正" in html
    assert '<b class=""' not in html


def test_realtek_2379_chips_divergence_and_technical_breakdown_prevent_false_high_score() -> None:
    """Regression: strong fundamentals + foreign buy / trust heavy dump (土洋對作) + multi-day breakdown
    MUST NOT keep score=90 or 建議加碼 in Section 02 or DSA bridge export.
    """
    from radar.engines.screener import (
        apply_technical_audit_to_screener,
        detect_chips_divergence,
        evaluate_screener_technicals,
    )

    is_div, sev, cons, pen = detect_chips_divergence(5000, -3009)
    assert is_div is True
    assert sev == "severe"
    assert cons == "conflict_foreign_buy_trust_sell"
    assert pen == 6.0

    # 2379 Realtek-like candidate: strong monthly YoY +32.11%, cum YoY +17.24%, DY 3.6%,
    # foreign +5000 vs trust -3009 (severe 土洋對作), today -1.2% (passes single-day filter)
    realtek_row = MarketCandidateRow(
        code="2379",
        name="瑞昱",
        market="TW",
        industry="半導體業",
        close=480.0,
        change=-6.0,
        pct_change=-1.23,
        volume_lots=9200,
        turnover_m=4400.0,
        pe_ratio=16.5,
        pb_ratio=3.1,
        dividend_yield_pct=3.6,
        rev_yoy_pct=32.11,
        rev_cum_yoy_pct=17.24,
        foreign_5d_lots=5000,
        trust_5d_lots=-3009,
        total_5d_lots=1991,
        foreign_streak_days=4,
        trust_streak_days=-4,
    )
    # Healthy control: same fundamentals, true 土洋同買 + steady uptrend
    healthy_row = _sample_candidate("2330", market="TW", industry="半導體業", score_boost=6.0)

    scr_base = screen_quality_trend_stocks([realtek_row, healthy_row])
    base_by_code = {p.code: p for p in (scr_base.add_picks + scr_base.hold_picks + scr_base.watch_picks)}
    assert "2379" in base_by_code and "2330" in base_by_code
    p2379_base = base_by_code["2379"]
    assert p2379_base.chips_conflict is True
    assert p2379_base.chips_consensus == "conflict_foreign_buy_trust_sell"
    assert any("土洋對作" in r for r in p2379_base.reasons)
    assert any(t.get("key") == "chdiv" for t in p2379_base.sig_tags)
    assert not any(t.get("key") == "5add" for t in p2379_base.sig_tags)
    assert p2379_base.risk_level != "low"
    assert p2379_base.score < base_by_code["2330"].score

    # Multi-day closing series: 2379 breaks below MA20 & MA60 with 4 consecutive down days
    closes_2379 = [540.0] * 45 + [535.0, 530.0, 526.0, 522.0, 518.0, 515.0, 512.0, 510.0, 508.0, 506.0, 504.0, 500.0, 495.0, 488.0, 480.0]
    closes_2330 = [100.0 + i * 0.5 for i in range(65)]
    t2379 = evaluate_screener_technicals(closes_2379)
    assert t2379["tech_status"] == "breakdown"
    assert int(t2379["down_streak_days"]) >= 4
    assert float(t2379["tech_adjustment"]) <= -18.0

    scr_audited = apply_technical_audit_to_screener(
        scr_base,
        {"2379": closes_2379, "2330": closes_2330},
    )
    add_codes = {p.code for p in scr_audited.add_picks}
    watch_codes = {p.code for p in scr_audited.watch_picks}
    assert "2379" not in add_codes
    assert "2379" in watch_codes
    assert "2330" in add_codes

    p2379 = next(p for p in scr_audited.watch_picks if p.code == "2379")
    assert p2379.recommendation == "趨勢觀察"
    assert p2379.tech_status == "breakdown"
    assert p2379.score <= 62.0
    assert p2379.fundamental_score is not None and p2379.fundamental_score > p2379.score
    assert p2379.risk_level == "high"
    assert any(t.get("key") == "techweak" for t in p2379.sig_tags)
    assert any(t.get("key") == "chdiv" for t in p2379.sig_tags)
    assert not any(t.get("key") in ("5add", "wkup", "long") for t in p2379.sig_tags)

    p2330 = next(p for p in scr_audited.add_picks if p.code == "2330")
    assert p2330.tech_status == "bullish"
    assert p2330.score >= 85.0

    # Verify DSA bridge export propagates exact decomposed fields
    bridge = build_dsa_bridge_export(scr_audited, trade_date="2026-12-05")
    b_map = {p.code: p for p in bridge.picks}
    assert b_map["2379"].score <= 62.0
    assert b_map["2379"].fundamental_score is not None and b_map["2379"].fundamental_score > b_map["2379"].score
    assert b_map["2379"].tech_status == "breakdown"
    assert b_map["2379"].tech_adjustment < 0.0
    assert b_map["2379"].down_streak_days >= 4
    assert b_map["2379"].chips_conflict is True
    assert b_map["2379"].foreign_streak_days == 4
    assert b_map["2379"].trust_streak_days == -4
    assert b_map["2379"].recommendation == "趨勢觀察"
    assert b_map["2379"].risk_level == "high"
