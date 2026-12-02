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
