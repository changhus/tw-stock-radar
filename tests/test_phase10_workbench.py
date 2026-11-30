from __future__ import annotations

import ast
import math
from pathlib import Path

import numpy as np
import pandas as pd

from radar.engines.chart_analytics import (
    compute_atr_series,
    compute_bias_series,
    compute_bollinger_bands,
    compute_chip_heat_zones,
    compute_dmi_series,
    compute_obv_series,
    compute_rolling_vwap,
    compute_six_axis_radar_and_lights,
    compute_volume_energy_20d,
    detect_chart_patterns,
    resample_ohlcv,
)
from radar.engines.scoring import compute_factor_scores, compute_timeframe_metrics
from radar.engines.screener import screen_quality_trend_stocks
from radar.engines.technicals import compute_technicals
from radar.reporters.html_report import render_html_report
from radar.schemas import (
    DataGateResult,
    GateResult,
    MarketCandidateRow,
    RiskAssessment,
    StockReportRecord,
    ValuationSnapshot,
    WatchlistItem,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_framework_1_0_architecture_redline_engines_network_free() -> None:
    """Gate 5 Prevention Rule: src/radar/engines/ MUST remain 100% network-free."""
    forbidden = {"requests", "urllib", "yfinance", "openai", "httpx", "aiohttp", "socket"}
    engines_dir = REPO_ROOT / "src" / "radar" / "engines"
    for py_file in engines_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in forbidden, f"{py_file.name} imports forbidden network module: {top}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in forbidden, f"{py_file.name} imports forbidden network module: {top}"

    # Verify Framework 1.0 governance docs are present
    assert (REPO_ROOT / "AGENTS.md").is_file()
    assert (REPO_ROOT / "docs" / "ARCHITECTURE.md").is_file()
    assert (REPO_ROOT / "docs" / "QUALITY_GATES.md").is_file()


def test_wave1_resample_and_indicators_deterministic() -> None:
    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-07-01", periods=65)]
    ohlc = []
    vols = []
    for i in range(65):
        base = 100.0 + i * 0.8 + (1.5 if i % 4 == 0 else -0.4)
        ohlc.append([round(base - 0.5, 2), round(base + 1.8, 2), round(base - 1.2, 2), round(base + 0.6, 2)])
        vols.append(2000 + i * 35)

    # 1. Resample Weekly & Monthly
    wk = resample_ohlcv(ohlc, dates, vols, "W")
    mo = resample_ohlcv(ohlc, dates, vols, "M")
    assert 10 <= len(wk["ohlc"]) <= 16
    assert 3 <= len(mo["ohlc"]) <= 5
    assert wk["ohlc"][0][0] == ohlc[0][0]
    assert wk["ohlc"][-1][3] == ohlc[-1][3]
    assert round(sum(wk["vols"]), 1) == round(sum(vols), 1)
    assert round(sum(mo["vols"]), 1) == round(sum(vols), 1)

    # 2. Bollinger Bands (20, 2)
    closes = [b[3] for b in ohlc]
    bb = compute_bollinger_bands(closes, window=20, num_std=2.0)
    assert bb["mid"][18] is None
    assert bb["mid"][19] is not None
    assert bb["upper"][-1] > bb["mid"][-1] > bb["lower"][-1]

    # 3. Rolling VWAP weighted by volume
    vwap = compute_rolling_vwap(
        [[10, 10, 10, 10], [20, 20, 20, 20]],
        [100, 900],
        window=20,
    )
    assert vwap[-1] == 19.0  # (10*100 + 20*900)/1000 = 19.0
    # Zero volume fallback must not divide by zero or return NaN
    vwap_zero = compute_rolling_vwap([[10, 10, 10, 10], [20, 20, 20, 20]], [0, 0], window=20)
    assert vwap_zero[-1] == 15.0

    # 4. ATR, OBV, DMI, Bias
    atr = compute_atr_series(ohlc, period=14)
    assert atr[-1] is not None and atr[-1] > 0
    obv = compute_obv_series(ohlc, vols)
    assert len(obv) == len(ohlc) and obv[-1] > 0
    dmi = compute_dmi_series(ohlc, period=14)
    assert dmi["pdi"][-1] is not None and dmi["mdi"][-1] is not None and dmi["adx"][-1] is not None
    assert dmi["pdi"][-1] > dmi["mdi"][-1]  # strong uptrend
    bias = compute_bias_series(closes, window=20)
    assert bias[18] is None and bias[-1] is not None and math.isfinite(bias[-1])


def test_wave1_patterns_energy_heat_and_six_axis_radar() -> None:
    # 1. Synthetic candlestick patterns (Doji, Bullish Engulfing, Bearish Engulfing) + W-Bottom
    dates = [f"2026-10-{(i % 28) + 1:02d}" for i in range(40)]
    # Build a W-bottom shape: low at idx 8 (~90), peak at idx 16 (~105), low at idx 24 (~91), rally to 108 at end
    prices = [
        106, 104, 101, 98, 96, 94, 92, 91, 90.0, 92, 95, 97, 99, 101, 103, 104, 105.0,
        103, 100, 98, 96, 94, 93, 92, 91.0, 93, 95, 98, 100, 102, 104, 106, 107, 108,
        108, 107, 106, 107, 108, 109,
    ]
    ohlc = [[p - 0.5, p + 1.0, p - 1.0, p + 0.5] for p in prices]
    # Inject a crisp Doji at idx 30
    ohlc[30] = [104.0, 106.0, 102.0, 104.1]
    # Inject Bullish Engulfing at idx 35-36
    ohlc[35] = [108.0, 108.2, 106.0, 106.2]
    ohlc[36] = [105.8, 109.0, 105.5, 108.6]
    # Inject Bearish Engulfing at idx 37-38
    ohlc[37] = [107.0, 108.8, 106.8, 108.5]
    ohlc[38] = [109.0, 109.2, 105.5, 106.0]

    pats = detect_chart_patterns(ohlc, dates)
    types = {p["type"] for p in pats}
    assert "doji" in types
    assert "bull_engulf" in types
    assert "bear_engulf" in types
    assert "w_bottom" in types
    w_pat = next(p for p in pats if p["type"] == "w_bottom")
    assert "已過頸線" in w_pat["label"]
    assert w_pat["neckline"] >= 105.0

    # 2. Volume Energy 20d (including zero-volume anti-NaN test)
    en_zero = compute_volume_energy_20d(ohlc, [0.0] * len(ohlc))
    assert en_zero["bull_pct"] == 50.0 and en_zero["bear_pct"] == 50.0 and en_zero["ratio"] == 1.0
    en = compute_volume_energy_20d(ohlc, [1000.0] * len(ohlc))
    assert abs((en["bull_pct"] + en["bear_pct"]) - 100.0) < 0.2
    assert math.isfinite(en["ratio"])

    # 3. Chip Heat Zones
    hz = compute_chip_heat_zones(ohlc, [1000.0] * len(ohlc))
    assert len(hz["zones"]) == 5
    assert abs(sum(z["pct"] for z in hz["zones"]) - 100.0) <= 0.5
    assert hz["support_price"] <= hz["poc_price"] <= hz["resistance_price"]

    # 4. 6-Axis Radar & 4 Traffic Lights (anti-NaN with extreme/None inputs)
    rd = compute_six_axis_radar_and_lights(
        momentum=78.0,
        stability=72.0,
        chips=80.0,
        value=68.0,
        adjusted_score=77.5,
        close=1050.0,
        ma5=1020.0,
        ma20=990.0,
        ma60=940.0,
        turnover_m=28000.0,
        vol_ma5_lots=26000.0,
        risk_level="low",
        inst_5d_lots=12000,
        pct_20d=8.5,
    )
    assert len(rd["axes"]) == 6
    assert rd["grade"] == "A"
    assert len(rd["lights"]) == 4
    assert all(l["state"] == "bull" for l in rd["lights"])
    assert all(math.isfinite(a["val"]) and 0.0 <= a["val"] <= 100.0 for a in rd["axes"])


def test_wave1_and_wave2_workbench_html_integration() -> None:
    dates = pd.bdate_range(end="2026-11-30", periods=130)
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
    rec = StockReportRecord(
        item=WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"]),
        data_gate=DataGateResult(passed=True),
        tech=tech,
        valuation=val,
        factors=factors,
        risk=risk,
        signal_gate=GateResult(passed=True, final_action="分批低接", computed_rr=2.1),
        tf_metrics=tf,
        ohlc_1y=[[round(float(r.Open), 2), round(float(r.High), 2), round(float(r.Low), 2), round(float(r.Close), 2)] for r in df.itertuples()],
        ohlc_dates_1y=[d.strftime("%Y-%m-%d") for d in df.index],
        volumes_1y=[25000] * len(df),
        macd_1y=[[1.2, 0.9, 0.3]] * len(df),
    )

    cands = [
        MarketCandidateRow(code="2330", name="台積電", market="TW", industry="半導體業", close=1050.0, pct_change=2.4, volume_lots=25000, turnover_m=26250.0, pe_ratio=18.5, pb_ratio=4.8, dividend_yield_pct=2.1, rev_yoy_pct=34.0, foreign_5d_lots=12000, trust_5d_lots=2000, total_5d_lots=14000),
        MarketCandidateRow(code="2454", name="聯發科", market="TW", industry="半導體業", close=1380.0, pct_change=1.8, volume_lots=6800, turnover_m=9384.0, pe_ratio=21.0, pb_ratio=5.1, dividend_yield_pct=3.2, rev_yoy_pct=22.0, foreign_5d_lots=3200, trust_5d_lots=800, total_5d_lots=4000),
        MarketCandidateRow(code="2379", name="瑞昱", market="TW", industry="半導體業", close=748.0, pct_change=-1.1, volume_lots=2600, turnover_m=1944.8, pe_ratio=24.0, pb_ratio=4.2, dividend_yield_pct=3.8, rev_yoy_pct=11.0, foreign_5d_lots=-1200, trust_5d_lots=100, total_5d_lots=-1100),
        MarketCandidateRow(code="2303", name="聯電", market="TW", industry="半導體業", close=48.5, pct_change=-0.8, volume_lots=42000, turnover_m=2037.0, pe_ratio=12.5, pb_ratio=1.6, dividend_yield_pct=5.8, rev_yoy_pct=5.0, foreign_5d_lots=-5000, trust_5d_lots=300, total_5d_lots=-4700),
    ]
    scr = screen_quality_trend_stocks(cands, min_turnover_m=50.0)

    html_text = render_html_report(
        records=[rec],
        screener=scr,
        generated_at="2026-11-30 23:10:00",
        model_id="test-wb",
        elapsed_sec=1.0,
    )
    for token in [
        'id="wb-subtabs"',
        'id="wb-pane-lab"',
        'id="wb-pane-radar"',
        'id="wb-pane-starlink"',
        'id="wb-pane-fundamental"',
        'id="wb-export-csv-btn"',
        'id="wb-export-png-btn"',
        'id="cm-open-wb-btn"',
        'data-wb-period="W"',
        'data-wb-period="M"',
        'data-wb-ov="bb"',
        'data-wb-ov="vwap"',
        'data-wb-ov="pat"',
        'data-wb-sub="atr"',
        'data-wb-sub="obv"',
        'data-wb-sub="dmi"',
        'data-wb-sub="bias"',
        'data-wb-tool="trend"',
        'data-wb-tool="hline"',
        'data-wb-tool="fib"',
        "tw_stock_radar_drawings_v1",
        "function renderWbLab(",
        "function renderWbRadar(",
        "function renderWbStarlink(",
        "function renderWbFundamental(",
        "function wbExportCsv(",
        "function wbExportPng(",
        "TaiwanStockMonthRevenue",
        "TaiwanStockPER",
        "TaiwanStockDividend",
        "TaiwanStockShareholding",
        '"industry":"半導體業"',
        '"energy_20d":',
        '"heat_zones":',
        '"radar":',
        "padR = 58",
    ]:
        assert token in html_text, f"Missing Wave 1/2 token: {token}"
    assert "\x08" not in html_text
    assert ":NaN" not in html_text
