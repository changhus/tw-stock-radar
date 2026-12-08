"""Phase 14：跳轉代替滑動＋個股卡片 60 分 K 三刀流圖。"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from radar.engines.scoring import compute_factor_scores, compute_timeframe_metrics
from radar.engines.technicals import build_60m_chart, compute_technicals, compute_technicals_60m
from radar.reporters.html_report import (
    _render_blade60m_reading_html,
    render_html_report,
)
from radar.schemas import (
    DataGateResult,
    GateResult,
    RiskAssessment,
    StockReportRecord,
    TechSnapshot60m,
    ValuationSnapshot,
    WatchlistItem,
)


def _bars_60m(values: list[float]) -> pd.DataFrame:
    idx = pd.date_range("2026-11-02 09:00", periods=len(values), freq="60min")
    return pd.DataFrame(
        {
            "Open": values,
            "High": [v * 1.01 for v in values],
            "Low": [v * 0.99 for v in values],
            "Close": values,
            "Volume": [1000] * len(values),
        },
        index=idx,
    )


def test_build_60m_chart_values_match_pandas_rolling() -> None:
    values = [50.0 + i * 0.5 for i in range(300)]
    chart = build_60m_chart(_bars_60m(values), "2330")
    assert chart is not None
    assert chart.code == "2330"
    assert chart.bars_count == 300
    assert len(chart.ohlc) == 300 and len(chart.dates) == 300
    assert chart.dates[0] == "11-02 09:00"
    assert chart.ohlc[0] == [50.0, 50.5, 49.5, 50.0]
    assert all(isinstance(v, int) for v in chart.volumes)
    closes = pd.Series(values)
    assert chart.ma20[-1] == round(float(closes.rolling(20).mean().iloc[-1]), 2)
    assert chart.ma60[-1] == round(float(closes.rolling(60).mean().iloc[-1]), 2)
    assert chart.ma240[-1] == round(float(closes.rolling(240).mean().iloc[-1]), 2)
    # 均線對齊：前 19 根 ma20 為 None，第 20 根起有值
    assert chart.ma20[:19] == [None] * 19
    assert chart.ma20[19] is not None
    assert chart.ma240[:239] == [None] * 239
    assert chart.ma240[239] is not None


def test_build_60m_chart_caps_at_300_without_edge_error() -> None:
    values = [50.0 + i * 0.5 for i in range(620)]
    chart = build_60m_chart(_bars_60m(values), "2330")
    assert chart is not None
    assert chart.bars_count == 300
    assert len(chart.ohlc) == 300
    # 截取後左緣的 ma240 必須等於完整歷史的 rolling 值（先算再截取），不是 None
    closes = pd.Series(values)
    full_ma240 = closes.rolling(240).mean()
    assert chart.ma240[0] == round(float(full_ma240.iloc[-300]), 2)
    assert chart.ma240[-1] == round(float(full_ma240.iloc[-1]), 2)


def test_build_60m_chart_insufficient_and_empty() -> None:
    chart = build_60m_chart(_bars_60m([100.0] * 100), "2330")
    assert chart is not None
    assert chart.bars_count == 100
    assert all(v is None for v in chart.ma240)
    assert chart.ma20[-1] == 100.0 and chart.ma60[-1] == 100.0
    assert build_60m_chart(_bars_60m([]), "2330") is None
    assert build_60m_chart(pd.DataFrame({"Open": [1.0]}), "2330") is None
    assert build_60m_chart(pd.DataFrame({"Close": [float("nan")] * 10}), "2330") is None


def test_blade60m_reading_text_per_formation() -> None:
    bull = TechSnapshot60m(code="2330", formation="多方排列", ma20=98.0, ma60=95.0, ma240=90.0, close=100.0, bars_count=300, reclaimed_ma240=True)
    html = _render_blade60m_reading_html(bull)
    assert "多頭排列" in html and "可做多" in html
    assert "收復小橘" in html and "空方結束" in html
    bear = TechSnapshot60m(code="2330", formation="空方排列", ma20=98.0, ma60=95.0, ma240=90.0, close=80.0, bars_count=300, broke_ma60=True)
    html_b = _render_blade60m_reading_html(bear)
    assert "空頭排列" in html_b and "不做多" in html_b
    assert "跌破小綠" in html_b
    tangled = TechSnapshot60m(code="2330", formation="糾結", ma20=98.0, ma60=95.0, ma240=90.0, close=96.0, bars_count=300)
    html_c = _render_blade60m_reading_html(tangled)
    assert "糾結觀望" in html_c and "陣型亂了就收兵" in html_c
    assert "NaN%" not in html_c
    assert "#3B82F6" in html and "#22C55E" in html and "#F59E0B" in html
    assert "資料不足" in _render_blade60m_reading_html(None)
    assert "資料不足" in _render_blade60m_reading_html(
        TechSnapshot60m(code="2330", formation="資料不足", bars_count=100)
    )


def _full_record(*, chart=None, t60=None) -> StockReportRecord:
    dates = pd.bdate_range(end="2026-12-07", periods=130)
    xs = np.linspace(900.0, 1050.0, 130)
    df = pd.DataFrame(
        {"Open": xs * 0.996, "High": xs * 1.01, "Low": xs * 0.99, "Close": xs, "Volume": np.full(130, 25_000_000.0)},
        index=dates,
    )
    tech = compute_technicals(df)
    val = ValuationSnapshot(code="2330", industry="Semiconductors", pe_ratio=18.5, pb_ratio=4.8, dividend_yield_pct=2.1)
    factors = compute_factor_scores(df, tech, valuation=val, industry="半導體業", name="台積電")
    risk = RiskAssessment(
        risk_score=18.0, risk_level="low", risk_penalty=0.0,
        red_flags=[], risk_flags=[], red_flag_capped=False, adjusted_score=76.0,
    )
    tf = compute_timeframe_metrics(df, tech, factors, risk, base_action="分批低接", base_rr=2.1)
    return StockReportRecord(
        item=WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"]),
        data_gate=DataGateResult(passed=True),
        tech=tech,
        valuation=val,
        factors=factors,
        risk=risk,
        signal_gate=GateResult(passed=True, final_action="分批低接", computed_rr=2.1),
        tf_metrics=tf,
        tech_60m=t60,
        chart_60m=chart,
        ohlc_1y=[[round(float(r.Open), 2), round(float(r.High), 2), round(float(r.Low), 2), round(float(r.Close), 2)] for r in df.itertuples()],
        ohlc_dates_1y=[d.strftime("%Y-%m-%d") for d in df.index],
        volumes_1y=[25000] * len(df),
        macd_1y=[[1.2, 0.9, 0.3]] * len(df),
    )


def _render(rec: StockReportRecord) -> str:
    return render_html_report(
        records=[rec],
        generated_at="2026-12-07 17:00:00",
        model_id="test",
        elapsed_sec=0.5,
    )


def test_full_report_has_blade60m_tab_payload_and_split_pane() -> None:
    t60 = compute_technicals_60m(_bars_60m([50.0 + i * 0.5 for i in range(300)]), "2330")
    assert t60.formation == "多方排列"
    chart = build_60m_chart(_bars_60m([50.0 + i * 0.5 for i in range(300)]), "2330")
    html = _render(_full_record(chart=chart, t60=t60))
    assert "\x08" not in html
    assert "NaN%" not in html
    # 三刀流頁籤與容器
    assert 'data-sc-view="blade60m"' in html
    assert 'class="sc-blade60m-wrap"' in html
    assert 'class="sc-blade60m-stage"' in html
    assert "60分 · 三刀流" in html
    assert "多頭排列" in html
    assert "三刀流只在 60 分鐘 K 線上" in html
    # JS payload 含 60m 圖表序列（前端只繪圖不重算）
    assert '"chart_60m"' in html
    assert "renderBlade60mChart" in html
    assert "switchScChartView" in html
    # 左右分欄（取代 77a326e 跳轉）：點股票開右欄詳細資料；跳轉與返回程式碼已拆
    assert 'id="wl-view-split"' in html
    assert 'id="split-right-pane"' in html
    assert "openStockInSplit" in html
    assert 'switchWlView("split"' in html
    assert "renderSplitRightPane" in html
    assert "floating-back-wl-btn" not in html
    assert "back-to-wl-btn" not in html
    assert "returnToWatchlistView" not in html
    assert "lastWlScrollY" not in html
    assert "cm-jump-card-btn" not in html
    assert "跳至深度卡片" not in html
    assert 'href="#stock-' not in html
    # 常駐回到頂端按鈕保留
    assert 'window.scrollTo({ top: 0, behavior: "instant" })' in html
    assert 'id="back-to-top-btn"' in html


def test_full_report_without_60m_data_shows_insufficient() -> None:
    html = _render(_full_record())
    assert "\x08" not in html
    assert "NaN%" not in html
    assert 'data-sc-view="blade60m"' in html
    assert 'class="sc-blade60m-stage"' in html
    assert "三刀流（60分K）：資料不足" in html
    assert '"chart_60m":null' in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node 未安裝，跳過 JS 語法檢查")
def test_rendered_inline_js_parses_with_node() -> None:
    """把報表內所有行內 <script> 丟給 node --check，確保新加的 JS 沒有語法錯誤。"""
    t60 = compute_technicals_60m(_bars_60m([50.0 + i * 0.5 for i in range(300)]), "2330")
    chart = build_60m_chart(_bars_60m([50.0 + i * 0.5 for i in range(300)]), "2330")
    html = _render(_full_record(chart=chart, t60=t60))
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert scripts, "報表內應有行內 script"
    assert any("renderBlade60mChart" in s for s in scripts)
    for i, src in enumerate(scripts):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(src)
            tmp = f.name
        try:
            res = subprocess.run(["node", "--check", tmp], capture_output=True, text=True, timeout=30)
            assert res.returncode == 0, f"第 {i} 段 script 語法錯誤：{res.stderr[:2000]}"
        finally:
            Path(tmp).unlink(missing_ok=True)
