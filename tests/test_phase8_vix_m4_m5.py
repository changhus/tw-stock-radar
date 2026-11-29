from pathlib import Path
import pandas as pd

from radar.engines.scoring import assess_deterministic_risk, compute_factor_scores
from radar.engines.technicals import compute_technicals
from radar.fetchers.margin_tdcc import (
    TdccFetcher,
    build_reconciled_margin_snapshot,
    parse_finmind_margin_rows,
    parse_tdcc_csv,
    parse_tpex_margin_rows,
    parse_twse_margin_rows,
)
from radar.fetchers.market_overview import classify_macro_regime
from radar.notify import format_action_grouped_summary
from radar.reporters.html_report import render_html_report
from radar.schemas import (
    DataGateResult,
    GateResult,
    MarginSnapshot,
    MarketCandidateRow,
    MarketDashboardData,
    MarketIndexQuote,
    MarketScreenerResult,
    StockReportRecord,
    TdccSnapshot,
    TdccWeeklyRecord,
    WatchlistItem,
)


def test_macro_regime_classification_vix_tnx_dxy() -> None:
    assert "低恐慌" in classify_macro_regime("^VIX", 13.5)
    assert "溫和" in classify_macro_regime("^VIX", 18.0)
    assert "警戒" in classify_macro_regime("^VIX", 23.81)
    assert "極度恐慌" in classify_macro_regime("^VIX", 35.0)
    assert "壓抑" in classify_macro_regime("^TNX", 4.936)
    assert "寬鬆" in classify_macro_regime("^TNX", 3.7)
    assert "強勢美元" in classify_macro_regime("DX-Y.NYB", 106.2)
    assert "弱勢美元" in classify_macro_regime("DX-Y.NYB", 98.5)


def test_twse_tpex_finmind_margin_zero_error_reconciliation() -> None:
    twse_map = parse_twse_margin_rows(
        [
            {
                "股票代號": "2330",
                "融資前日餘額": "29267",
                "融資今日餘額": "28191",
                "融資限額": "6483092",
                "融券前日餘額": "27",
                "融券今日餘額": "42",
                "資券互抵": "21",
            }
        ],
        default_date="2026-11-27",
    )
    assert twse_map["2330"].margin_balance == 28191
    assert twse_map["2330"].margin_change_1d == -1076
    assert twse_map["2330"].short_balance == 42
    assert twse_map["2330"].short_change_1d == 15
    assert twse_map["2330"].short_margin_ratio_pct == round(42 / 28191 * 100.0, 2)

    tpex_map = parse_tpex_margin_rows(
        [
            {
                "Date": "1151127",
                "SecuritiesCompanyCode": "8069",
                "MarginPurchaseBalancePreviousDay": "9984",
                "MarginPurchaseBalance": "9974",
                "MarginPurchaseUtilizationRate": "3.64",
                "ShortSaleBalancePreviousDay": "63",
                "ShortSaleBalance": "56",
                "Offsetting": "1",
            }
        ]
    )
    assert tpex_map["8069"].latest_date == "2026-11-27"
    assert tpex_map["8069"].margin_balance == 9974
    assert tpex_map["8069"].margin_change_1d == -10
    assert tpex_map["8069"].margin_utilization_pct == 3.64

    hist = parse_finmind_margin_rows(
        [
            {"date": "2026-11-25", "MarginPurchaseYesterdayBalance": 29000, "MarginPurchaseTodayBalance": 29100, "ShortSaleYesterdayBalance": 20, "ShortSaleTodayBalance": 25},
            {"date": "2026-11-26", "MarginPurchaseYesterdayBalance": 29100, "MarginPurchaseTodayBalance": 29267, "ShortSaleYesterdayBalance": 25, "ShortSaleTodayBalance": 27},
            {"date": "2026-11-27", "MarginPurchaseYesterdayBalance": 29267, "MarginPurchaseTodayBalance": 99999, "ShortSaleYesterdayBalance": 27, "ShortSaleTodayBalance": 999},
        ]
    )
    # 官方當日必覆蓋 FinMind 同日資料
    merged = build_reconciled_margin_snapshot("2330", "TW", twse_map["2330"], hist)
    assert merged is not None
    assert merged.margin_balance == 28191
    assert merged.margin_change_5d == (100 + 167 - 1076)


def test_tdcc_csv_parser_bom_exact_whale_tiers_and_wow_persistence(tmp_path: Path) -> None:
    sample_csv = "\ufeff資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%\n" + "\n".join(
        [
            "20261127,2330,1,2788390,332366639,1.28",
            "20261127,2330,2,485989,929925651,3.58",
            "20261127,2330,3,55923,399120589,1.53",
            "20261127,2330,12,584,282892956,1.09",
            "20261127,2330,13,344,238468856,0.91",
            "20261127,2330,14,220,197539731,0.76",
            "20261127,2330,15,1464,21808829716,84.09",
            "20261127,2330,17,3381152,25932370067,100.00",
        ]
    )
    parsed = parse_tdcc_csv(sample_csv)
    rec = parsed["2330"]
    assert rec.date == "2026-11-27"
    assert rec.total_holders == 3381152
    assert rec.retail_under10_pct == 6.39
    assert rec.whale_400_pct == 86.85
    assert rec.whale_1000_pct == 84.09
    assert rec.whale_400_holders == (584 + 344 + 220 + 1464)

    # 測試每週歷史累積與週增減 (WoW) 計算
    hist_file = tmp_path / "tdcc_history.jsonl"
    hist_file.write_text(
        '{"code":"2330","record":{"date":"2026-11-20","total_holders":3370000,"retail_under10_pct":6.5,"mid_10_400_pct":7.0,"whale_400_pct":86.50,"whale_1000_pct":83.80,"whale_400_holders":2600,"whale_1000_holders":1460}}\n',
        encoding="utf-8",
    )
    fetcher = TdccFetcher(history_path=hist_file)
    fetcher._latest_map = parsed
    fetcher.persist_watchlist_snapshots(["2330"])
    snap = fetcher.get_for_stock("2330")
    assert snap is not None
    assert snap.whale_400_wow_diff == 0.35
    assert snap.whale_1000_wow_diff == 0.29
    assert len(snap.weekly_history) == 2


def test_m4_risk_flags_and_full_vix_m4_m5_html_render() -> None:
    dates = pd.bdate_range("2026-08-01", periods=40)
    closes = [120.0 - i * 0.5 for i in range(40)]  # 下跌破月線
    df = pd.DataFrame(
        {"Open": closes, "High": [c + 1 for c in closes], "Low": [c - 1 for c in closes], "Close": closes, "Volume": [5_000_000.0] * 40},
        index=dates,
    )
    tech = compute_technicals(df)
    factors = compute_factor_scores(df, tech)
    margin = MarginSnapshot(
        code="2330", market="TW", latest_date="2026-11-27",
        margin_balance=10000, margin_change_1d=500, margin_change_5d=2000,
        margin_utilization_pct=4.5, short_balance=1200, short_change_1d=50, short_margin_ratio_pct=12.0,
    )
    tdcc = TdccSnapshot(
        code="2330", latest_date="2026-11-27", total_holders=3381152,
        retail_under10_pct=6.39, mid_10_400_pct=6.76, whale_400_pct=86.85, whale_1000_pct=84.09,
        whale_400_holders=2612, whale_1000_holders=1464, whale_400_wow_diff=-1.25,
    )
    risk = assess_deterministic_risk(tech, factors, [], margin=margin, tdcc=tdcc)
    assert any("融資5日急增" in f for f in risk.risk_flags)
    assert any("集保400張大戶週減" in f for f in risk.risk_flags)

    rec = StockReportRecord(
        item=WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"]),
        data_gate=DataGateResult(passed=True),
        tech=tech,
        margin=margin,
        tdcc=tdcc,
        factors=factors,
        risk=risk,
        signal_gate=GateResult(passed=True, final_action="觀望", computed_rr=1.6),
    )
    dash = MarketDashboardData(
        trade_date="2026-11-27",
        usd_twd_rate=32.92,
        major_indices=[MarketIndexQuote(symbol="TAIEX", name="加權指數", category="tw_index", trade_date="2026-11-27", close=39308.08, change=156.27, pct_change=0.4)],
        macro_indicators=[
            MarketIndexQuote(symbol="^VIX", name="VIX 恐慌指數", category="macro", trade_date="2026-11-27", close=23.81, change=-2.99, pct_change=-11.16, note="警戒區 · 波動放大"),
            MarketIndexQuote(symbol="^TNX", name="美債10年殖利率(%)", category="macro", trade_date="2026-11-27", close=4.936, change=0.088, pct_change=1.82, note="高利率壓抑成長股估值"),
        ],
    )
    scr = MarketScreenerResult(
        generated_at="2026-11-29 22:25:00",
        universe_scanned=1,
        all_candidates=[
            MarketCandidateRow(code="2330", name="台積電", market="TW", industry="半導體業", close=2180.0, whale_400_pct=86.85, short_margin_ratio_pct=12.0)
        ],
    )

    notify_txt = format_action_grouped_summary([rec], market_dashboard=dash)
    assert "🌡️ 總經風險：" in notify_txt
    assert "VIX" in notify_txt

    html_out = render_html_report(
        records=[rec],
        generated_at="2026-11-29 22:28:00",
        model_id="qwen/qwen3.8-27b",
        elapsed_sec=2.0,
        screener=scr,
        market_dashboard=dash,
        us_series_1y={"NVDA": {"dates": ["2026-11-26", "2026-11-27"], "closes": [140.0, 145.0], "close": 145.0}},
    )
    for token in (
        'id="macro-thermometer"',
        "VIX 恐慌指數",
        "美債10年殖利率(%)",
        'id="sp-chk-margin"',
        'id="split-m4-cards"',
        'value="whale_50"',
        'value="short_ratio_10"',
        'id="pf-privacy-btn"',
        'id="pf-range-tabs"',
        'id="pf-market-tabs"',
        'id="pf-currency-tabs"',
        'id="pf-pnl-calendar"',
        'option value="US"',
        "var USD_TWD_RATE = 32.92;",
        "var US_SERIES_1Y =",
        "function renderM5AnalyticsAndCalendar(",
        "集保大戶",
        "融資融券",
    ):
        assert token in html_out, f"Missing expected token: {token}"
