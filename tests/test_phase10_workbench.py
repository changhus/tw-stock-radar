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
        "初篩 / 風險",
        "getScrPickRiskAndTagsJs",
        "renderCustomCandRiskHtml",
        "isKnifeCond",
    ]:
        assert token in html_text, f"Missing Wave 1/2 token: {token}"
    assert "\x08" not in html_text
    assert ":NaN" not in html_text


def test_screener_risk_badges_and_knife_5add_mutex() -> None:
    """Gate 7 Regression: Section 02 displays risk & constitution tags; 接刀警 and 5加 are mutually exclusive."""
    from radar.engines.scoring import compute_constitution_signals
    from radar.schemas import ChipsSnapshot, TechSnapshot

    # 1. Section 02 screener risk_level & sig_tags across strong mainstream, cyclical low-liq, and notice stocks
    cands = [
        MarketCandidateRow(
            code="3023", name="信邦", market="TW", industry="電子零組件業",
            close=267.5, pct_change=1.9, volume_lots=5900, turnover_m=1578.0,
            pe_ratio=19.0, pb_ratio=3.62, dividend_yield_pct=3.7, rev_yoy_pct=32.0,
            foreign_5d_lots=707, trust_5d_lots=557, total_5d_lots=1264,
            foreign_streak_days=2, trust_streak_days=3,
        ),
        MarketCandidateRow(
            code="1326", name="台化", market="TW", industry="塑膠工業",
            close=62.3, pct_change=-0.95, volume_lots=11000, turnover_m=685.0,
            pe_ratio=20.9, pb_ratio=0.61, dividend_yield_pct=1.0, rev_yoy_pct=61.79,
            foreign_5d_lots=897, trust_5d_lots=194, total_5d_lots=1091,
        ),
        MarketCandidateRow(
            code="2501", name="國建", market="TW", industry="建材營造",
            close=21.4, pct_change=0.8, volume_lots=600, turnover_m=12.8,
            pe_ratio=5.7, pb_ratio=1.1, dividend_yield_pct=3.0, rev_yoy_pct=350.0,
            foreign_5d_lots=200, trust_5d_lots=0, total_5d_lots=200,
        ),
        MarketCandidateRow(
            code="9999", name="測試注意股", market="TW", industry="光電業",
            close=55.0, pct_change=2.1, volume_lots=3000, turnover_m=165.0,
            pe_ratio=16.0, pb_ratio=2.0, dividend_yield_pct=2.0, rev_yoy_pct=28.0,
            foreign_5d_lots=500, trust_5d_lots=100, total_5d_lots=600,
            is_notice=True,
        ),
    ]
    scr = screen_quality_trend_stocks(cands, min_turnover_m=10.0)
    picks_map = {p.code: p for p in list(scr.add_picks) + list(scr.hold_picks)}

    p_main = picks_map["3023"]
    assert p_main.risk_level == "low"
    s_main = [t["short"] for t in p_main.sig_tags]
    assert "5加" in s_main
    assert "周上" in s_main
    assert "長投" in s_main
    assert "低量" not in s_main
    assert "循環" not in s_main

    p_petro = picks_map["1326"]
    assert p_petro.is_cyclical is True
    assert p_petro.risk_level == "medium"
    s_petro = [t["short"] for t in p_petro.sig_tags]
    assert "循環" in s_petro
    assert "長投" not in s_petro

    p_cyc = picks_map["2501"]
    assert p_cyc.risk_level == "medium"
    s_cyc = [t["short"] for t in p_cyc.sig_tags]
    assert "低量" in s_cyc
    assert "循環" in s_cyc
    assert "5加" not in s_cyc
    assert "長投" not in s_cyc

    p_not = picks_map["9999"]
    assert p_not.risk_level == "high"
    s_not = [t["short"] for t in p_not.sig_tags]
    assert "注意股" in s_not
    assert "5加" not in s_not

    # 2. Regression: Falling-knife stock (adj_score < 50 & RR >= 1.5) rebounding +3.5% over 5d
    #    MUST emit 接刀警 and MUST NOT simultaneously emit 5加!
    dates = pd.bdate_range(end="2026-11-30", periods=65)
    xs = np.linspace(120.0, 90.0, 65)
    df = pd.DataFrame({"Open": xs, "High": xs * 1.01, "Low": xs * 0.99, "Close": xs, "Volume": np.full(65, 5_000_000.0)}, index=dates)
    tech = TechSnapshot(
        date="2026-11-30", close=92.0, pct_change=1.8, volume_lots=5000, vol_ma5_lots=4800,
        ma5=89.0, ma10=91.0, ma20=98.0, ma60=108.0, kd_k=48.0, kd_d=40.0, rsi14=46.0,
        macd_hist=0.15, atr14=3.0, support_20d=84.0, resistance_20d=110.0,
        bias_ma5_pct=3.3, ma_bull_aligned=False, tech_score=0, tech_reasons=[],
    )
    chips = ChipsSnapshot(
        code="3006", market="TW", latest_date="2026-11-30", days_collected=5,
        foreign_1d_lots=300, trust_1d_lots=100, dealer_1d_lots=0, total_1d_lots=400,
        foreign_5d_lots=900, trust_5d_lots=200, dealer_5d_lots=0, total_5d_lots=1100,
        foreign_streak_days=2, trust_streak_days=2,
    )
    factors = compute_factor_scores(df, tech, chips=chips)
    weak_risk = RiskAssessment(
        risk_score=28.0, risk_level="low", risk_penalty=0.0,
        red_flags=[], risk_flags=[], red_flag_capped=False, adjusted_score=46.0,
    )
    tags_mutex = compute_constitution_signals(
        tech=tech, factors=factors, risk=weak_risk, chips=chips,
        tf_metrics={"3d": {"pct_change": 2.1}, "5d": {"pct_change": 3.5}},
        code="3006", rr=2.4, turnover_m=460.0,
    )
    shorts = [t["short"] for t in tags_mutex]
    assert "接刀警" in shorts
    assert "5加" not in shorts

    # 3. Rendered Section 02 HTML renders risk & constitution badges cleanly
    html_out = render_html_report(records=[], screener=scr, generated_at="2026-11-30 23:55:00", model_id="test", elapsed_sec=0.5)
    assert 'class="badge ok">低風險</span>' in html_out
    assert 'class="badge warn">中風險</span>' in html_out
    assert 'class="badge bad">高風險</span>' in html_out
    assert 'class="badge sig-5add"' in html_out
    assert 'class="badge sig-long"' in html_out
    assert 'class="badge sig-cyc"' in html_out
    assert 'class="badge sig-lowliq"' in html_out
    assert "\x08" not in html_out


def test_price_fetcher_heals_yfinance_trailing_nan_with_finmind_and_passes_data_gate(monkeypatch) -> None:
    """Gate 7 P0 Regression: reproduce yfinance 2026-11-30 trailing NaN outage and verify self-healing via FinMind."""
    import datetime
    from radar.fetchers import price as price_mod
    from radar.verifiers.data_gate import verify_input_data

    dates = pd.bdate_range(end="2026-11-30", periods=25)
    opens = [2145.0] * 24 + [float("nan")]
    highs = [2180.0] * 24 + [float("nan")]
    lows = [2130.0] * 24 + [float("nan")]
    closes = [2180.0] * 24 + [float("nan")]
    vols = [37731063.0] * 24 + [60053671.0]
    corrupted_yf = pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": vols},
        index=dates,
    )
    finmind_patch = pd.DataFrame(
        {
            "Open": [2145.0, 2225.0],
            "High": [2180.0, 2295.0],
            "Low": [2135.0, 2205.0],
            "Close": [2180.0, 2280.0],
            "Volume": [42505491.0, 67300182.0],
        },
        index=pd.to_datetime(["2026-11-27", "2026-11-30"]),
    )

    monkeypatch.setattr(price_mod.yf, "download", lambda *a, **kw: corrupted_yf)
    monkeypatch.setattr(price_mod, "fetch_official_daily_bar", lambda code, market="TW", timeout_sec=12: pd.DataFrame())
    monkeypatch.setattr(price_mod, "fetch_finmind_price_df", lambda code, start_date, timeout_sec=12: finmind_patch)

    df, health = price_mod.fetch_price_history("2330", "TW", period="1mo")
    assert health.ok is True
    assert "+finmind" in health.source_name
    assert str(df.index[-1].date()) == "2026-11-30"
    assert float(df["Close"].iloc[-1]) == 2280.0
    assert np.isfinite(df["Close"].to_numpy()).all()

    gate = verify_input_data(
        WatchlistItem(code="2330", name="台積電", market="TW"),
        df,
        [health],
        reference_date=datetime.date(2026, 12, 1),
    )
    assert gate.passed is True, f"DataGate should pass after FinMind self-heal: {gate.blocking_errors}"

    # Even if FinMind is offline, trailing NaN row MUST still be dropped so DataGate does not fail D02
    monkeypatch.setattr(price_mod, "fetch_finmind_price_df", lambda code, start_date, timeout_sec=12: pd.DataFrame())
    df_fb, health_fb = price_mod.fetch_price_history("2330", "TW", period="1mo")
    assert health_fb.ok is True
    assert str(df_fb.index[-1].date()) == "2026-11-27"
    assert float(df_fb["Close"].iloc[-1]) == 2180.0
    gate_fb = verify_input_data(
        WatchlistItem(code="2330", name="台積電", market="TW"),
        df_fb,
        [health_fb],
        reference_date=datetime.date(2026, 12, 1),
    )
    assert gate_fb.passed is True, f"DataGate should pass with NaN-stripped fallback: {gate_fb.blocking_errors}"


def test_price_fetcher_heals_trailing_nan_via_official_twse_without_finmind(monkeypatch) -> None:
    """Gate 7 P1 Regression: when FinMind hits HTTP 402, official TWSE/TPEx daily bar heals trailing NaN."""
    import datetime
    from radar.fetchers import price as price_mod
    from radar.verifiers.data_gate import verify_input_data

    dates = pd.bdate_range(end="2026-11-30", periods=25)
    corrupted_yf = pd.DataFrame(
        {
            "Open": [2145.0] * 24 + [float("nan")],
            "High": [2180.0] * 24 + [float("nan")],
            "Low": [2130.0] * 24 + [float("nan")],
            "Close": [2180.0] * 24 + [float("nan")],
            "Volume": [40_000_000.0] * 24 + [60_053_671.0],
        },
        index=dates,
    )
    official_bar = pd.DataFrame(
        [{"Open": 2225.0, "High": 2295.0, "Low": 2205.0, "Close": 2280.0, "Volume": 67_300_182.0}],
        index=pd.DatetimeIndex([pd.Timestamp("2026-11-30")], name="Date"),
    )
    monkeypatch.setattr(price_mod.yf, "download", lambda *a, **kw: corrupted_yf)
    monkeypatch.setattr(price_mod, "fetch_official_daily_bar", lambda code, market="TW", timeout_sec=12: official_bar)
    monkeypatch.setattr(
        price_mod,
        "fetch_finmind_price_df",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Should not call FinMind when official bar already healed")),
    )

    df, health = price_mod.fetch_price_history("2330", "TW", period="1mo")
    assert health.ok is True
    assert "+official" in health.source_name
    assert str(df.index[-1].date()) == "2026-11-30"
    assert float(df["Close"].iloc[-1]) == 2280.0
    gate = verify_input_data(
        WatchlistItem(code="2330", name="台積電", market="TW"),
        df,
        [health],
        reference_date=datetime.date(2026, 12, 1),
    )
    assert gate.passed is True


def test_risk_assessment_calibration_no_low_risk_paradoxes() -> None:
    """Gate 7 P0 Regression: crashing/knife/low-liq/cyclical stocks MUST NOT be labeled low risk."""
    from radar.engines.scoring import assess_deterministic_risk
    from radar.schemas import FactorScores, TechSnapshot

    # 1. Severe crash stock (8261-like: -34% 20d DD, 91% overhead, 62% vol, bouncing +7.46%) -> MUST be HIGH risk
    tech_crash = TechSnapshot(
        date="2026-11-30", close=108.0, pct_change=7.46, volume_lots=1054, vol_ma5_lots=1200,
        ma5=102.0, ma10=106.0, ma20=125.0, ma60=132.0, kd_k=40.0, kd_d=35.0, rsi14=42.0,
        macd_hist=0.1, atr14=6.5, support_20d=98.0, resistance_20d=145.0,
        bias_ma5_pct=5.8, ma_bull_aligned=False, tech_score=-1, tech_reasons=[],
    )
    fac_crash = FactorScores(
        momentum=45.0, stability=5.0, chips=55.0, value=60.0, composite_score=44.0,
        volatility_20d_pct=62.0, max_drawdown_20d_pct=-34.0, pullback_to_ma20_pct=-13.6,
        overhead_supply_pct=91.0, ref_buy_low=102.0, ref_buy_high=108.0,
        ref_stop_loss=96.0, ref_target_price=149.0,
    )
    r_crash = assess_deterministic_risk(tech_crash, fac_crash, [], name="富鼎", code="8261")
    assert r_crash.risk_level == "high", f"Expected high risk for -34% DD crash stock, got {r_crash}"
    assert any("重挫回撤" in f for f in r_crash.risk_flags)

    # 2. Low-liquidity stock (6263-like: 53 lots/day, -17.5% DD) -> MUST NOT be low risk
    tech_lowliq = TechSnapshot(
        date="2026-11-30", close=145.5, pct_change=1.75, volume_lots=53, vol_ma5_lots=60,
        ma5=143.0, ma10=146.0, ma20=155.0, ma60=162.0, kd_k=38.0, kd_d=34.0, rsi14=41.0,
        macd_hist=0.05, atr14=4.0, support_20d=138.0, resistance_20d=170.0,
        bias_ma5_pct=1.7, ma_bull_aligned=False, tech_score=0, tech_reasons=[],
    )
    fac_lowliq = FactorScores(
        momentum=50.0, stability=40.0, chips=45.0, value=60.0, composite_score=49.0,
        volatility_20d_pct=30.0, max_drawdown_20d_pct=-17.5, pullback_to_ma20_pct=-6.1,
        overhead_supply_pct=90.0, ref_buy_low=140.0, ref_buy_high=145.5,
        ref_stop_loss=135.0, ref_target_price=175.0,
    )
    r_lowliq = assess_deterministic_risk(tech_lowliq, fac_lowliq, [], name="普萊德", code="6263")
    assert r_lowliq.risk_level in ("medium", "high")
    assert any("低流動性" in f for f in r_lowliq.risk_flags)

    # 3. Cyclical stock (2002 中鋼) -> aligned with Section 02, MUST be >= medium risk
    tech_cyc = TechSnapshot(
        date="2026-11-30", close=18.45, pct_change=3.0, volume_lots=45000, vol_ma5_lots=38000,
        ma5=17.8, ma10=17.9, ma20=18.1, ma60=18.2, kd_k=58.0, kd_d=52.0, rsi14=56.0,
        macd_hist=0.1, atr14=0.4, support_20d=17.2, resistance_20d=19.5,
        bias_ma5_pct=3.6, ma_bull_aligned=True, tech_score=2, tech_reasons=[],
    )
    fac_cyc = FactorScores(
        momentum=62.0, stability=65.0, chips=58.0, value=60.0, composite_score=61.0,
        volatility_20d_pct=20.0, max_drawdown_20d_pct=-5.0, pullback_to_ma20_pct=1.9,
        overhead_supply_pct=35.0, ref_buy_low=17.9, ref_buy_high=18.45,
        ref_stop_loss=16.9, ref_target_price=20.1,
    )
    r_cyc = assess_deterministic_risk(tech_cyc, fac_cyc, [], industry="鋼鐵工業", name="中鋼", code="2002")
    assert r_cyc.risk_level == "medium"
    assert any("景氣循環" in f for f in r_cyc.risk_flags)

    # 4. Healthy mega-cap with PB 8.45 & reasonable PE 23.4 (2330-like) -> NOT falsely pushed to medium by PB alone
    tech_tsmc = TechSnapshot(
        date="2026-11-30", close=2280.0, pct_change=2.5, volume_lots=67000, vol_ma5_lots=50000,
        ma5=2210.0, ma10=2190.0, ma20=2200.0, ma60=2100.0, kd_k=62.0, kd_d=55.0, rsi14=58.0,
        macd_hist=12.0, atr14=55.0, support_20d=2110.0, resistance_20d=2380.0,
        bias_ma5_pct=3.1, ma_bull_aligned=True, tech_score=3, tech_reasons=[],
    )
    fac_tsmc = FactorScores(
        momentum=70.0, stability=68.0, chips=55.0, value=65.0, composite_score=65.0,
        volatility_20d_pct=26.0, max_drawdown_20d_pct=-6.0, pullback_to_ma20_pct=3.6,
        overhead_supply_pct=30.0, ref_buy_low=2180.0, ref_buy_high=2280.0,
        ref_stop_loss=2078.0, ref_target_price=2450.0,
    )
    val_tsmc = ValuationSnapshot(code="2330", industry="半導體業", pe_ratio=23.4, pb_ratio=8.45, dividend_yield_pct=1.1)
    r_tsmc = assess_deterministic_risk(tech_tsmc, fac_tsmc, [], valuation=val_tsmc, industry="半導體業", name="台積電", code="2330")
    assert r_tsmc.risk_level == "low"
    assert not any("高股價淨值比" in f for f in r_tsmc.risk_flags)


def test_sanitize_dividend_yield_prevents_100x_inflation() -> None:
    """Gate 7 P0 Regression: reproduce 2408 yfinance dividendYield=0.44 (%) turning into 44.0%."""
    from radar.fetchers.valuation import sanitize_dividend_yield

    # 2408 南亞科 exact yfinance 1.8.0 payload: dy=0.44 (%), trailingDY=0.00487, dividendRate=1.35, price=338.5
    assert sanitize_dividend_yield(0.44, trailing_dy=0.00487, dividend_rate=1.35, price=338.5) == 0.44
    # 2330 台積電
    assert sanitize_dividend_yield(1.1, trailing_dy=0.0128, dividend_rate=24.0, price=2280.0) == 1.1
    # 0050 / 00981A ETFs (no dividendRate)
    assert sanitize_dividend_yield(1.53, trailing_dy=None, dividend_rate=None, price=96.9) == 1.53
    assert sanitize_dividend_yield(6.29, trailing_dy=0.0, dividend_rate=None, price=23.04) == 6.29
    # Legacy decimal format with matching trailing anchor
    assert sanitize_dividend_yield(0.032, trailing_dy=0.032, dividend_rate=3.2, price=100.0) == 3.2
    # Corrupted 44.0% payload corrected by dividendRate/price anchor
    assert sanitize_dividend_yield(44.0, trailing_dy=0.00487, dividend_rate=1.35, price=338.5) == 0.4


def test_market_snapshot_prefers_newer_twse_csv_over_stale_openapi() -> None:
    """Gate 7 P1 Regression: Section 02 prefers TWSE open_data CSV (1151130) over stale OpenAPI (1151127)."""
    from radar.fetchers.market_snapshot import FullMarketSnapshotFetcher

    assert FullMarketSnapshotFetcher._max_roc_date([{"Date": "1151130"}]) == "1151130"
    assert FullMarketSnapshotFetcher._max_roc_date([{"Date": "1151127"}]) == "1151127"
    assert FullMarketSnapshotFetcher._max_roc_date([{"Date": "1151130"}]) > FullMarketSnapshotFetcher._max_roc_date([{"Date": "1151127"}])


def test_revenue_collapse_blocked_from_hold_and_long_term_tags() -> None:
    """Gate 7 P0 Regression: reproduce Screenshot 4 — stocks with -28% to -358% monthly YoY MUST NOT get 穩健續抱 or 長投."""
    from radar.engines.scoring import compute_constitution_signals
    from radar.engines.screener import evaluate_screener_risk_and_tags
    from radar.schemas import MonthlyRevenueSnapshot

    rows = [
        # Exact Screenshot 4 bad actors: low PE / high trailing DY, but collapsing monthly revenue
        MarketCandidateRow(
            code="5864", name="致和證券", market="TWO", industry="其他業",
            close=24.35, pct_change=4.73, volume_lots=2300, turnover_m=56.0,
            pe_ratio=2.2, pb_ratio=0.95, dividend_yield_pct=6.6, rev_yoy_pct=-358.24, rev_cum_yoy_pct=12.0,
            foreign_5d_lots=955, trust_5d_lots=0, total_5d_lots=955,
        ),
        MarketCandidateRow(
            code="2883", name="凱基金", market="TW", industry="金融保險業",
            close=30.65, pct_change=2.34, volume_lots=86000, turnover_m=2657.0,
            pe_ratio=11.1, pb_ratio=1.10, dividend_yield_pct=3.3, rev_yoy_pct=-77.49, rev_cum_yoy_pct=133.2,
            foreign_5d_lots=-15836, trust_5d_lots=9350, total_5d_lots=992,
        ),
        MarketCandidateRow(
            code="2501", name="國建", market="TW", industry="建材營造業",
            close=21.25, pct_change=-1.39, volume_lots=2350, turnover_m=50.0,
            pe_ratio=5.7, pb_ratio=0.72, dividend_yield_pct=5.6, rev_yoy_pct=-52.76, rev_cum_yoy_pct=8.0,
            foreign_5d_lots=1549, trust_5d_lots=0, total_5d_lots=1549,
        ),
        MarketCandidateRow(
            code="2851", name="中再保", market="TW", industry="金融保險業",
            close=41.80, pct_change=1.83, volume_lots=2600, turnover_m=109.0,
            pe_ratio=3.9, pb_ratio=1.23, dividend_yield_pct=5.4, rev_yoy_pct=-47.89, rev_cum_yoy_pct=5.0,
            foreign_5d_lots=1146, trust_5d_lots=-126, total_5d_lots=1020,
        ),
        MarketCandidateRow(
            code="6121", name="新普", market="TWO", industry="電腦及週邊設備業",
            close=281.50, pct_change=-0.71, volume_lots=1225, turnover_m=345.0,
            pe_ratio=8.8, pb_ratio=1.27, dividend_yield_pct=7.7, rev_yoy_pct=-28.82, rev_cum_yoy_pct=-2.0,
            foreign_5d_lots=-292, trust_5d_lots=-100, total_5d_lots=-392,
        ),
        # Healthy value control: modest positive YoY + low PE + solid DY -> MUST still qualify for 穩健續抱 & 長投
        MarketCandidateRow(
            code="2412", name="中華電", market="TW", industry="通信網路業",
            close=125.0, pct_change=0.8, volume_lots=12000, turnover_m=1500.0,
            pe_ratio=16.5, pb_ratio=2.1, dividend_yield_pct=4.5, rev_yoy_pct=4.2, rev_cum_yoy_pct=3.5,
            foreign_5d_lots=2000, trust_5d_lots=500, total_5d_lots=2500,
        ),
    ]
    scr = screen_quality_trend_stocks(rows, min_turnover_m=50.0)
    add_codes = {p.code for p in scr.add_picks}
    hold_codes = {p.code for p in scr.hold_picks}
    for bad in ("5864", "2883", "2501", "2851", "6121"):
        assert bad not in add_codes, f"{bad} with collapsing monthly YoY must NOT enter add_picks"
        assert bad not in hold_codes, f"{bad} with collapsing monthly YoY must NOT enter hold_picks (穩健續抱)"
    assert "2412" in hold_codes

    # Direct evaluate_screener_risk_and_tags checks
    for bad_row in rows[:5]:
        r_lvl, s_tags = evaluate_screener_risk_and_tags(
            bad_row, recommendation="趨勢觀察", score=70.0, is_cyclical=(bad_row.code == "2501"), is_inst_liquid=True,
        )
        shorts = [t["short"] for t in s_tags]
        assert "長投" not in shorts, f"{bad_row.code} must NOT receive 長投 when YoY={bad_row.rev_yoy_pct}%"
        assert "營收弱" in shorts, f"{bad_row.code} must receive 營收弱 warning"
        assert r_lvl != "low", f"{bad_row.code} must NOT be low risk when YoY={bad_row.rev_yoy_pct}%"
        if bad_row.rev_yoy_pct <= -40.0:
            assert r_lvl == "high", f"{bad_row.code} with YoY={bad_row.rev_yoy_pct}% must escalate to high risk"

    # Control 2412 still gets low risk + 長投
    r_ctrl, t_ctrl = evaluate_screener_risk_and_tags(
        rows[5], recommendation="建議續抱", score=78.0, is_cyclical=False, is_inst_liquid=True,
    )
    assert r_ctrl == "low"
    assert "長投" in [t["short"] for t in t_ctrl]
    assert "營收弱" not in [t["short"] for t in t_ctrl]

    # Section 01 scoring.py parity check: collapsing revenue blocks 長投 & 黃金買 and lowers value factor
    dates = pd.bdate_range(end="2026-11-30", periods=70)
    xs = np.linspace(90.0, 100.0, 70)
    df = pd.DataFrame({"Open": xs * 0.996, "High": xs * 1.01, "Low": xs * 0.99, "Close": xs, "Volume": np.full(70, 10_000_000.0)}, index=dates)
    tech = compute_technicals(df)
    val = ValuationSnapshot(code="2851", pe_ratio=6.0, pb_ratio=1.2, dividend_yield_pct=5.4)
    rev_good = MonthlyRevenueSnapshot(code="2851", company_name="測試", market="TW", year_month="2026-10", revenue_k=1e6, yoy_pct=15.0, cum_yoy_pct=12.0)
    rev_bad = MonthlyRevenueSnapshot(code="2851", company_name="測試", market="TW", year_month="2026-10", revenue_k=1e6, yoy_pct=-47.9, cum_yoy_pct=5.0)
    f_good = compute_factor_scores(df, tech, valuation=val, revenue=rev_good)
    f_bad = compute_factor_scores(df, tech, valuation=val, revenue=rev_bad)
    assert f_bad.value < f_good.value - 20.0
    low_r = RiskAssessment(risk_score=18.0, risk_level="low", risk_penalty=0.0, red_flags=[], risk_flags=[], red_flag_capped=False, adjusted_score=70.0)
    tags_01 = compute_constitution_signals(
        tech=tech, factors=f_bad, risk=low_r, valuation=val, revenue=rev_bad,
        tf_metrics={"3d": {"pct_change": 1.0}, "5d": {"pct_change": 2.5}}, code="2851", rr=2.0, turnover_m=1000.0,
    )
    shorts_01 = [t["short"] for t in tags_01]
    assert "長投" not in shorts_01
    assert "黃金買" not in shorts_01
    assert "營收弱" in shorts_01


def test_group_rename_quick_x_holding_edit_and_section04_guide_html() -> None:
    """Verify UI controls for free group renaming, quick X removal, holding lot edit, and Section 04 explainer."""
    from radar.schemas import BacktestHorizonSummary, BacktestReport

    bt = BacktestReport(
        generated_at="2026-12-01 10:00:00",
        ledger_records_total=60,
        unique_signal_days=2,
        horizons={
            "5": BacktestHorizonSummary(horizon=5, total_signals=60, evaluated_count=0, pending_count=37),
            "10": BacktestHorizonSummary(horizon=10, total_signals=60, evaluated_count=0, pending_count=37),
        },
        notes=["測試註記"],
    )
    html_text = render_html_report(
        records=[],
        backtest=bt,
        generated_at="2026-12-01 10:30:00",
        model_id="test",
        elapsed_sec=1.0,
    )
    for token in [
        "tw_stock_radar_grp_renames_v1",
        "function renameWatchlistGroup(",
        "function promptRenameWatchlistGroup(",
        "function removeStockFromSingleGroup(",
        "data-wlm-rename=",
        "data-wl-owner-rename=",
        'class="wl-grp-x"',
        "data-wl-rm-code=",
        "data-wl-rm-grp=",
        'id="pf-owner"',
        'id="pf-cancel-edit-btn"',
        "function startEditHoldingLot(",
        "function resetPfEditForm(",
        "data-pf-edit=",
        "自我測謊成績單",
        'id="bt-details-wrap"',
        ".badge.sig-revweak",
        '"revweak": "sig-revweak"',
    ]:
        assert token in html_text, f"Missing expected UX/Safety token: {token}"
    assert "\x08" not in html_text




