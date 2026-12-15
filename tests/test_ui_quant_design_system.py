"""Regression guardrails for the single-source 5-tier quant table & industry bar design system."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML_REPORT = ROOT / "src" / "radar" / "reporters" / "html_report.py"


def _css_block(src: str) -> str:
    m = re.search(r"<style>(.*?)</style>", src, flags=re.S)
    assert m, "Missing <style> block in html_report.py"
    return m.group(1)


def test_tsr_five_tier_tokens_and_single_source_table_css() -> None:
    src = HTML_REPORT.read_text(encoding="utf-8")
    css = _css_block(src)

    # 1. All 5 canonical type-scale CSS tokens exist in :root
    for token in ("--fs-name:", "--fs-kpi:", "--fs-num:", "--fs-th:", "--fs-badge:"):
        assert token in css, f"Missing canonical token {token}"

    # 2. No stacked STK-11/13/14/15/16/17 table patch blocks remain
    for legacy_patch in ("/* STK-11", "/* STK-13", "/* STK-14", "/* STK-15", "/* STK-16", "/* STK-17"):
        assert legacy_patch not in css, f"Legacy stacked patch comment found: {legacy_patch}"

    # 3. Single-source .radar-unified-table rules: zero !important on table or industry bar
    table_lines = [
        ln for ln in css.splitlines()
        if any(k in ln for k in (".radar-unified-table", ".scr-ind-", ".sig-legend-bar"))
    ]
    important_hits = [ln for ln in table_lines if "!important" in ln]
    assert not important_hits, f"!important forbidden in quant table / industry CSS: {important_hits}"

    # 4. Both tables declare explicit <colgroup> and grouped header rows
    assert src.count("<colgroup>") >= 2, "Both 49-period and screener tables must declare <colgroup>"
    assert src.count('class="th-grp-row"') >= 2, "Both quant tables must have grouped colspan header row"

    # 5. Horizontal scroll + sticky stock column + mobile breakpoint present
    assert "position: sticky; left: 0;" in css
    assert "@media (max-width: 768px)" in css

    # 6. Industry tag bar uses non-wrapping badges inside multi-row expandable flow
    assert "scr-ind-flow" in src
    assert "scr-ind-title" in src

    # 7. Zero inline font-size on quant-table badges, legend, and screener warning
    for forbidden in (
        'sig-lowliq" style="padding:0 4px;font-size:',
        'sig-gold" style="padding:1px 5px;font-size:',
        'sig-gold" style="padding:0 4px;font-size:',
        'warn-box" style="padding:7px 11px;font-size:',
    ):
        assert forbidden not in src, f"Forbidden inline font-size remains: {forbidden}"
