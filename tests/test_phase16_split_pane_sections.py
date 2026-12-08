"""Phase 16：左右分欄・專業工作台接進 02 另外兩個區塊。

對應 2026-12-08 使用者確認：全市場趨勢績優股雷達、自由選股器、
官方處置／注意排雷三個都要有左右分欄；自由選股器＝02 初篩表已接好。
本次補兩個缺口：
- 官方處置／注意排雷牆：處置列與注意列原本是純文字，改為分欄連結。
- 全市場趨勢績優股雷達主表已在 3dc1749 接好；同一區塊內尚未接上的
  是固定列（scr-pin-bar）chips，點了開左右分欄、× 仍解除固定。
非自選股右欄三刀流顯示「資料不足」（60m 只對自選股計算，本次不擴大）。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile

import pytest

from radar.reporters.html_report import _render_screener_section, render_html_report
from radar.schemas import MarketScreenerResult, RegulatoryAlertItem, ScreenerPick


def _alerts_screener() -> MarketScreenerResult:
    return MarketScreenerResult(
        generated_at="2026-12-07 17:00:00",
        disposal_list=[
            RegulatoryAlertItem(
                code="2330", name="台積電", market="TW", alert_type="disposal",
                announce_date="2026-11-27", period="2026-11-27 ~ 2026-12-03",
                measures="第一次處置", reason="連續三次", is_active=True,
            ),
        ],
        notice_list=[
            RegulatoryAlertItem(
                code="5289", name="績優股5289", market="TWO", alert_type="notice",
                announce_date="2026-12-07", reason="注意交易資訊", count=3,
                close=100.0, is_active=True,
            ),
        ],
    )


def test_alerts_wall_stocks_open_split_pane() -> None:
    """處置列與注意列的股票是分欄連結（走 openStockInSplit），不再是純文字；
    處置措施與注意次數等資訊保留。"""
    html = _render_screener_section(_alerts_screener())
    assert 'id="scr-pane-alerts"' in html
    pane = html.split('id="scr-pane-alerts"')[1]
    for code, name, market in (("2330", "台積電", "TW"), ("5289", "績優股5289", "TWO")):
        link = re.search(
            r'<a href="javascript:void\(0\)" class="wl-stock-link scr-stock-link" '
            rf'data-stock-code="{code}" data-stock-name="{name}" data-stock-market="{market}"',
            pane,
        )
        assert link is not None, f"{code} 應為分欄連結（wl-stock-link scr-stock-link）"
    assert "第一次處置" in pane
    assert "累計 3 次" in pane


def test_pin_bar_chips_open_split_pane() -> None:
    """固定列 chips 的股名是分欄連結；解除固定的 × 按鈕在連結外面，
    點 × 不會誤開分欄。"""
    html = render_html_report(
        records=[], generated_at="2026-12-07 17:00:00", model_id="test", elapsed_sec=0.5,
    )
    assert "function renderScrPinBar()" in html
    fn = html.split("function renderScrPinBar()")[1].split("function renderScreenerRows()")[0]
    assert 'class="wl-stock-link scr-stock-link"' in fn
    assert 'data-stock-code="' in fn
    assert 'data-stock-name="' in fn
    assert 'data-stock-market="' in fn
    # × 解除固定按鈕必須在 </a> 之後（連結外面），否則點 × 會誤開分欄
    assert fn.index("</a>") < fn.index("scr-pin-chip-x")


def test_non_watchlist_blade_missing_shows_insufficient() -> None:
    """非自選股無 60 分 K 快照時，三刀流欄誠實顯示「資料不足」，不編數字。"""
    screener = MarketScreenerResult(
        generated_at="2026-12-07 17:00:00",
        add_picks=[
            ScreenerPick(
                code="2317", name="測試2317", market="TW", industry="半導體業",
                recommendation="建議加碼", score=75.0, close=100.0, pct_change=1.0,
                turnover_m=900.0, blade_formation=None,
            ),
        ],
    )
    html = _render_screener_section(screener)
    assert "col-scr-blade" in html
    assert "資料不足" in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node 未安裝，跳過 JS 語法檢查")
def test_rendered_inline_js_parses_with_node() -> None:
    """把報表內所有行內 <script> 丟給 node --check，確保 pin bar 改動沒有語法錯誤。"""
    html = render_html_report(
        records=[], generated_at="2026-12-07 17:00:00", model_id="test", elapsed_sec=0.5,
    )
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert scripts, "報表內應有行內 script"
    assert any("renderScrPinBar" in s for s in scripts)
    for src in scripts:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(src)
            tmp = f.name
        res = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
