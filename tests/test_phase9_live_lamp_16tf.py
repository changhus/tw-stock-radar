from __future__ import annotations

import datetime
from pathlib import Path

import pandas as pd

from radar.ai.strata_client import StrataAnalyst
from radar.engines.scoring import TIMEFRAME_WINDOWS, compute_timeframe_metrics
from radar.reporters.html_report import render_html_report
from radar.reporters.pro_views import TF_BUTTONS_16
from radar.schemas import (
    ChipsSnapshot,
    DailyChipsRecord,
    DataGateResult,
    FactorScores,
    GateResult,
    GlobalMarketQuote,
    MarginSnapshot,
    RiskAssessment,
    StockReportRecord,
    TdccSnapshot,
    TechSnapshot,
    WatchlistItem,
)

EXPECTED_16_KEYS = [
    "1d",
    "2d",
    "3d",
    "4d",
    "5d",
    "7d",
    "10d",
    "2w",
    "3w",
    "1m",
    "2m",
    "3m",
    "4m",
    "6m",
    "8m",
    "1y",
]

EXPECTED_16_LABELS = [
    "1日",
    "近2日",
    "近3日",
    "近4日",
    "近5日",
    "近7日",
    "近10日",
    "近2週",
    "近3週",
    "近1個月",
    "近2個月",
    "近3個月",
    "近4個月",
    "近半年",
    "近8個月",
    "近1年",
]


def _make_df(n: int = 260) -> pd.DataFrame:
    base = datetime.date(2025, 11, 1)
    rows = []
    px = 100.0
    for i in range(n):
        d = base + datetime.timedelta(days=i)
        px = round(px * (1.0015 if i % 3 != 0 else 0.999), 2)
        rows.append(
            {
                "Date": pd.Timestamp(d),
                "Open": round(px * 0.995, 2),
                "High": round(px * 1.015, 2),
                "Low": round(px * 0.985, 2),
                "Close": px,
                "Volume": 2_500_000 + i * 1_000,
            }
        )
    return pd.DataFrame(rows).set_index("Date")


def _make_record(df: pd.DataFrame) -> StockReportRecord:
    last_date = df.index[-1].strftime("%Y-%m-%d")
    last_close = float(df["Close"].iloc[-1])
    item = WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"])
    tech = TechSnapshot(
        date=last_date,
        close=last_close,
        pct_change=1.25,
        volume_lots=2500,
        vol_ma5_lots=2200,
        ma5=round(last_close * 0.99, 2),
        ma10=round(last_close * 0.98, 2),
        ma20=round(last_close * 0.97, 2),
        ma60=round(last_close * 0.95, 2),
        kd_k=62.0,
        kd_d=55.0,
        rsi14=58.0,
        macd_hist=0.35,
        atr14=3.2,
        support_20d=round(last_close * 0.94, 2),
        resistance_20d=round(last_close * 1.06, 2),
        tech_score=4,
        tech_reasons=["均線多頭排列"],
    )
    tail_dates = [d.strftime("%Y-%m-%d") for d in df.index[-30:]]
    chips_daily = [
        DailyChipsRecord(
            date=d,
            foreign_lots=150 if idx % 2 == 0 else -40,
            trust_lots=80,
            dealer_lots=10,
            total_lots=240 if idx % 2 == 0 else 50,
        )
        for idx, d in enumerate(tail_dates)
    ]
    chips = ChipsSnapshot(
        code="2330",
        market="TW",
        latest_date=last_date,
        days_collected=len(chips_daily),
        foreign_1d_lots=150,
        trust_1d_lots=80,
        dealer_1d_lots=10,
        total_1d_lots=240,
        foreign_5d_lots=500,
        trust_5d_lots=400,
        dealer_5d_lots=50,
        total_5d_lots=950,
        foreign_streak_days=3,
        trust_streak_days=5,
        daily_records=chips_daily,
    )
    factors = FactorScores(
        momentum=70.0,
        stability=68.0,
        chips=72.0,
        value=65.0,
        composite_score=69.2,
        max_drawdown_20d_pct=-4.5,
        overhead_supply_pct=18.0,
        ref_buy_low=round(last_close * 0.96, 2),
        ref_buy_high=round(last_close * 0.99, 2),
        ref_stop_loss=round(last_close * 0.92, 2),
        ref_target_price=round(last_close * 1.12, 2),
    )
    risk = RiskAssessment(
        risk_score=18.0,
        risk_level="low",
        risk_penalty=0.0,
        red_flags=[],
        risk_flags=[],
        adjusted_score=69.2,
    )
    sg = GateResult(
        passed=True,
        final_action="分批低接",
        computed_rr=2.1,
        computed_news_score=0.0,
    )
    tf = compute_timeframe_metrics(
        df=df,
        tech=tech,
        factors=factors,
        risk=risk,
        chips=chips,
        base_action="分批低接",
        base_rr=2.1,
    )
    tail250 = df.tail(250)
    ohlc_1y = [
        [float(r.Open), float(r.High), float(r.Low), float(r.Close)]
        for r in tail250.itertuples()
    ]
    macd_1y = [[round(0.4 + i * 0.01, 2), round(0.3 + i * 0.01, 2), 0.1] for i in range(len(ohlc_1y))]
    return StockReportRecord(
        item=item,
        data_gate=DataGateResult(passed=True),
        tech=tech,
        chips=chips,
        margin=MarginSnapshot(
            code="2330",
            market="TW",
            latest_date="2026-11-27",
            margin_balance=12345,
            margin_change_1d=120,
            margin_change_5d=450,
            short_balance=500,
            short_change_1d=-20,
            short_margin_ratio_pct=4.05,
        ),
        tdcc=TdccSnapshot(
            code="2330",
            latest_date="2026-11-27",
            total_holders=1200000,
            retail_under10_pct=12.5,
            mid_10_400_pct=18.5,
            whale_400_pct=69.0,
            whale_1000_pct=65.0,
            whale_400_holders=1200,
            whale_1000_holders=450,
        ),
        factors=factors,
        risk=risk,
        signal_gate=sg,
        ohlc_1y=ohlc_1y,
        ohlc_dates_1y=[d.strftime("%Y-%m-%d") for d in tail250.index],
        volumes_1y=[int(v // 1000) for v in tail250["Volume"]],
        macd_1y=macd_1y,
        tf_metrics=tf,
    )


def test_sixteen_timeframes_exact_order_and_metrics() -> None:
    assert [k for k, _, _ in TIMEFRAME_WINDOWS] == EXPECTED_16_KEYS
    assert [lbl for _, lbl, _ in TIMEFRAME_WINDOWS] == EXPECTED_16_LABELS
    assert [(k, lbl) for k, lbl, _, _ in TF_BUTTONS_16] == list(zip(EXPECTED_16_KEYS, EXPECTED_16_LABELS))

    df = _make_df(260)
    rec = _make_record(df)
    assert set(rec.tf_metrics.keys()) == set(EXPECTED_16_KEYS)
    for key in ("1d", "4d", "7d", "10d", "2w", "1m", "4m", "8m", "1y"):
        m = rec.tf_metrics[key]
        assert m["pct_change"] is not None
        assert m["score"] is not None
        assert m["action"] in {"分批低接", "續抱", "觀望", "減碼", "避開"}


def test_html_contains_live_lamp_timestamps_16tf_and_modal() -> None:
    df = _make_df(260)
    rec = _make_record(df)
    html_text = render_html_report(
        records=[rec],
        generated_at="2026-11-29 23:00:00",
        model_id="test-model",
        elapsed_sec=1.2,
        global_markets=[
            GlobalMarketQuote(
                symbol="^GSPC",
                name="S&P 500",
                region="US",
                trade_date="2026-11-27",
                close=6012.5,
                change=22.4,
                pct_change=0.37,
            ),
        ],
    )

    # 1. Live GitHub Actions lamp + full data freshness timestamps
    assert 'id="cloud-status-panel"' in html_text
    assert 'data-repo="changhus/tw-stock-radar"' in html_text
    assert 'id="cloud-lamp-dot"' in html_text
    assert 'id="data-freshness-strip"' in html_text
    assert "api.github.com/repos/" in html_text
    assert "daily_radar.yml/runs" in html_text
    assert "報表產出" in html_text
    assert "台股收盤" in html_text
    assert "三大法人" in html_text
    assert "融資融券" in html_text
    assert "集保大戶" in html_text
    assert "美股 / VIX" in html_text
    assert "2026-11-27" in html_text

    # 2. All 16 period buttons in master table, split view, detail modal, and individual stock card
    for key in EXPECTED_16_KEYS:
        assert f'data-tf-key="{key}"' in html_text, f"missing master tf {key}"
        assert f'data-sp-key="{key}"' in html_text, f"missing split tf {key}"
        assert f'data-cm-key="{key}"' in html_text, f"missing modal tf {key}"
        assert f'data-sc-key="{key}"' in html_text, f"missing stock card tf {key}"

    # 3. Interactive modal + clickable K-line/MACD cells + Split View MACD checked by default
    assert 'id="chart-detail-modal"' in html_text
    assert 'id="cm-tf-btns"' in html_text
    assert 'class="kline-cell" data-code="2330"' in html_text
    assert 'class="macd-cell" data-code="2330"' in html_text
    assert 'id="sp-chk-macd" checked' in html_text
    assert 'class="sub-panel sc-chart-panel" data-sc-code="2330"' in html_text

    # 4. Regression guard: DEFAULT_OWNERS / customOwners / wlGroupOverrides MUST be initialized
    #    before any portfolio/owner function or localStorage hydration runs (prevents crash on GitHub Pages
    #    when a user has saved holdings in localStorage and INITIAL_HOLDINGS is empty).
    idx_owners = html_text.index("var DEFAULT_OWNERS =")
    idx_main_pf = html_text.index("function renderMainPortfolioSection()")
    idx_book_pf = html_text.index("function renderPortfolioBook()")
    idx_wl_init = html_text.rindex("renderWlOwnerTabs();")
    assert idx_owners < idx_main_pf < idx_book_pf < idx_wl_init
    assert "if (!IS_SERVER_MODE && holdings.length && !INITIAL_HOLDINGS.length)" not in html_text

    # 5. Live quick-add watchlist row injection, localStorage persistence, FinMind live fetch & group editor
    assert 'id="wl-copy-yaml-btn"' in html_text
    assert "https://github.com/changhus/tw-stock-radar/edit/main/config/watchlist.yaml" in html_text
    assert "function ensureOverviewRowForWatchlistItem(" in html_text
    assert "function syncAllQuickAddButtons()" in html_text
    assert "tw_stock_radar_wl_added_v1" in html_text
    assert 'id="wl-group-modal"' in html_text
    assert 'class="btn wl-row-btn wl-edit-grp-btn"' in html_text
    assert 'class="btn danger wl-row-btn wl-row-remove-btn"' in html_text
    assert "api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice" in html_text
    assert "function formatWlGroupBtnLabel(" in html_text


def test_strata_cloud_max_tokens_capped_for_groq_throughput() -> None:
    cloud = StrataAnalyst(
        base_url="https://api.groq.com/openai/v1",
        model_id="qwen/qwen3.8-27b",
        api_key="gsk_test",
        max_tokens=1400,
    )
    local = StrataAnalyst(
        base_url="http://127.0.0.1:47831/v1",
        model_id="unsloth-ud-q3_k_xl",
        max_tokens=1400,
    )
    cp = cloud._build_payload([{"role": "user", "content": "hi"}], include_extras=False)
    lp = local._build_payload([{"role": "user", "content": "hi"}], include_extras=False)
    assert cp["max_tokens"] == 700
    assert lp["max_tokens"] == 1400


def test_calendar_lookback_distinguishes_10d_vs_2w_and_market_detail_modal() -> None:
    from radar.schemas import MarketDashboardData, MarketIndexQuote

    # Build weekday-only business calendar (exact Mon-Fri trading days)
    bdays = pd.bdate_range("2025-11-03", periods=260)
    rows = []
    px = 100.0
    for i, ts in enumerate(bdays):
        px = round(px * (1.002 if i % 4 != 0 else 0.997), 2)
        rows.append({"Date": ts, "Open": px, "High": round(px * 1.01, 2), "Low": round(px * 0.99, 2), "Close": px, "Volume": 1_000_000})
    df_b = pd.DataFrame(rows).set_index("Date")
    rec = _make_record(df_b)
    # 10d = strict 10 trading days; 2w = 14 calendar days (inclusive Mon-Fri span = 11 bars -> distinct from 10d!)
    assert rec.tf_metrics["10d"]["bars"] == 10
    assert rec.tf_metrics["2w"]["bars"] == 11
    assert rec.tf_metrics["2w"]["start_date"] < rec.tf_metrics["10d"]["start_date"]

    # Market & Macro clickable detail modal verification
    dates_sample = [ts.strftime("%Y-%m-%d") for ts in bdays[-30:]]
    ohlc_sample = [[39000.0 + i * 10, 39100.0 + i * 10, 38900.0 + i * 10, 39050.0 + i * 10] for i in range(30)]
    vix_ohlc = [[18.0 + (i % 5), 19.5 + (i % 5), 17.5 + (i % 5), 18.5 + (i % 5)] for i in range(30)]
    dash = MarketDashboardData(
        generated_at="2026-11-30 08:20:00",
        trade_date=dates_sample[-1],
        major_indices=[
            MarketIndexQuote(
                symbol="TAIEX",
                name="加權指數",
                category="tw_index",
                trade_date=dates_sample[-1],
                close=39308.08,
                change=156.27,
                pct_change=0.40,
                turnover_b=6946.6,
                sparkline=[b[3] for b in ohlc_sample[-15:]],
                ohlc_1y=ohlc_sample,
                dates_1y=dates_sample,
                volumes_1y=[6500.0 + i * 20 for i in range(30)],
            )
        ],
        macro_indicators=[
            MarketIndexQuote(
                symbol="^VIX",
                name="VIX 恐慌指數",
                category="macro",
                trade_date=dates_sample[-1],
                close=23.81,
                change=-2.99,
                pct_change=-11.16,
                sparkline=[b[3] for b in vix_ohlc[-15:]],
                ohlc_1y=vix_ohlc,
                dates_1y=dates_sample,
                note="警戒區 · 波動放大",
            )
        ],
    )
    html_text = render_html_report(
        records=[rec],
        generated_at="2026-11-30 08:20:00",
        model_id="test",
        elapsed_sec=1.0,
        market_dashboard=dash,
    )
    assert 'id="mkt-detail-modal"' in html_text
    assert 'data-mkt-sym="TAIEX"' in html_text
    assert 'data-mkt-sym="^VIX"' in html_text
    assert "var MARKET_INDEX_SERIES =" in html_text
    assert "function openMarketDetailModal(" in html_text
    assert 'data-mm-key="1m"' in html_text
    assert 'data-mm-key="1y"' in html_text

    # Smart batch watchlist import & group restore
    assert 'id="wl-batch-modal"' in html_text
    assert 'id="wb-raw-input"' in html_text
    assert 'id="wb-confirm-btn"' in html_text
    assert "function parseSmartStockInput(" in html_text
    assert "function upsertWatchlistStocksToGroup(" in html_text
    assert "wl-restore-default-btn" in html_text
    assert "\x08" not in html_text  # guard against unescaped \b in Python f-string regexes


def test_overview_and_screener_click_to_sort_headers_and_js() -> None:
    from radar.schemas import MarketScreenerResult, ScreenerPick

    df = _make_df(260)
    rec = _make_record(df)
    scr = MarketScreenerResult(
        generated_at="2026-11-30 10:25:00",
        universe_scanned=1953,
        passed_liquidity=416,
        red_flag_excluded=25,
        add_picks=[
            ScreenerPick(
                code="9945",
                name="潤泰新",
                market="TW",
                industry="其他業",
                theme_tags=["其他"],
                close=25.7,
                pct_change=-1.34,
                turnover_m=520.0,
                pe_ratio=4.2,
                pb_ratio=0.4,
                dividend_yield_pct=4.3,
                rev_yoy_pct=47.7,
                foreign_5d_lots=3848,
                trust_5d_lots=116,
                total_5d_lots=3964,
                score=100.0,
                recommendation="建議加碼",
                reasons=["月營收YoY +47.7%", "低PE 4.2"],
            )
        ],
        hold_picks=[],
        industry_top_picks={},
    )
    html_text = render_html_report(
        records=[rec],
        generated_at="2026-11-30 10:25:00",
        model_id="test",
        elapsed_sec=1.0,
        screener=scr,
    )

    # Section 01: all 13 sortable column headers + inner span labels so timeframe switching preserves sort arrows
    assert 'id="overview-thead"' in html_text
    for col in ("rank", "code", "close", "pct", "kline", "macd", "score", "bias", "pe", "chips", "ov", "action", "rr"):
        assert f'data-ov-sort="{col}"' in html_text, f"missing 01 sort col {col}"
    for span_id in ("th-pct-lbl", "th-kline-lbl", "th-macd-lbl", "th-bias-lbl", "th-chips-lbl", "th-ov-lbl"):
        assert f'<span id="{span_id}">' in html_text, f"missing inner span {span_id}"

    # Section 02: all 11 sortable column headers
    assert 'id="scr-thead"' in html_text
    for col in ("rec", "code", "industry", "close", "pct", "pe", "dy", "yoy", "chips", "score", "reasons"):
        assert f'data-scr-sort="{col}"' in html_text, f"missing 02 sort col {col}"

    # Shared sorting JS primitives
    assert "function compareSortVals(" in html_text
    assert "function getScrSortVal(" in html_text
    assert "function getOvRowSortVal(" in html_text
    assert "function updateOvSortHeaders(" in html_text
    assert "function updateScrSortHeaders(" in html_text
    assert "function sigBadgesHtmlJs(" in html_text
    assert "function computeClientConstitutionTagsJs(" in html_text
    assert "\x08" not in html_text


def test_constitution_signals_5add_wkup_3esc_long_and_mutual_exclusion() -> None:
    from radar.engines.scoring import compute_constitution_signals
    from radar.schemas import MonthlyRevenueSnapshot, ValuationSnapshot

    base_tech = dict(
        date="2026-11-27",
        close=100.0,
        pct_change=1.8,
        volume_lots=3000,
        vol_ma5_lots=2500,
        ma5=98.0,
        ma10=96.0,
        ma20=94.0,
        ma60=90.0,
        kd_k=65.0,
        kd_d=58.0,
        rsi14=60.0,
        macd_hist=0.45,
        atr14=2.0,
        atr_pct=2.0,
        bias_ma5_pct=2.0,
        bias_ma20_pct=6.0,
        support_20d=92.0,
        resistance_20d=108.0,
        ma_bull_aligned=True,
        volume_ratio=1.2,
        tech_score=3,
        tech_reasons=[],
    )
    base_factors = FactorScores(
        momentum=74.0,
        stability=70.0,
        chips=72.0,
        value=68.0,
        composite_score=71.0,
        volatility_20d_pct=22.0,
        overhead_supply_pct=15.0,
        ref_buy_low=96.0,
        ref_buy_high=99.0,
        ref_stop_loss=91.0,
        ref_target_price=112.0,
    )
    low_risk = RiskAssessment(
        risk_score=12.0,
        risk_level="low",
        risk_penalty=2.0,
        red_flags=[],
        risk_flags=[],
        red_flag_capped=False,
        adjusted_score=69.0,
    )
    bull_chips = ChipsSnapshot(
        code="2330",
        market="TW",
        latest_date="2026-11-27",
        days_collected=5,
        foreign_1d_lots=500,
        trust_1d_lots=150,
        dealer_1d_lots=20,
        total_1d_lots=670,
        foreign_5d_lots=2500,
        trust_5d_lots=600,
        dealer_5d_lots=80,
        total_5d_lots=3180,
        foreign_streak_days=4,
        trust_streak_days=3,
    )
    good_val = ValuationSnapshot(code="2330", pe_ratio=16.5, pb_ratio=2.2, dividend_yield_pct=4.1)
    good_rev = MonthlyRevenueSnapshot(code="2330", company_name="台積電", market="TW", year_month="2026-10", revenue_k=1000000, yoy_pct=24.5, cum_yoy_pct=18.2)

    # 1. Strong healthy bull stock -> triggers 5加, 周上, 長投 (and NOT 三逃)
    tags_bull = compute_constitution_signals(
        tech=TechSnapshot(**base_tech),
        factors=base_factors,
        risk=low_risk,
        chips=bull_chips,
        valuation=good_val,
        revenue=good_rev,
        tf_metrics={"3d": {"pct_change": 2.4}, "5d": {"pct_change": 4.2}},
        code="2330",
    )
    shorts_bull = [t["short"] for t in tags_bull]
    assert "5加" in shorts_bull
    assert "周上" in shorts_bull
    assert "長投" in shorts_bull
    assert "三逃" not in shorts_bull

    # 2. Steady weekly climber without institutional buy -> triggers 周上 (and NOT 5加 if only 1 confirm, NOT 三逃)
    weak_chips = bull_chips.model_copy(update={"foreign_5d_lots": -500, "trust_5d_lots": -100, "total_5d_lots": -600})
    mid_factors = base_factors.model_copy(update={"overhead_supply_pct": 60.0, "stability": 45.0, "value": 48.0})
    mid_risk = low_risk.model_copy(update={"risk_level": "medium", "adjusted_score": 52.0})
    tags_wk = compute_constitution_signals(
        tech=TechSnapshot(**{**base_tech, "macd_hist": 0.2, "ma_bull_aligned": False}),
        factors=mid_factors,
        risk=mid_risk,
        chips=weak_chips,
        tf_metrics={"3d": {"pct_change": 0.9}, "5d": {"pct_change": 1.6}},
        code="2317",
    )
    assert [t["short"] for t in tags_wk] == ["周上"]

    # 3. Sharp 3-day breakdown -> strictly triggers ONLY 三逃 (mutually exclusive with 5加/周上/長投)
    bear_tech = TechSnapshot(
        **{
            **base_tech,
            "close": 86.0,
            "pct_change": -3.4,
            "ma5": 92.0,
            "ma10": 94.0,
            "ma20": 95.0,
            "macd_hist": -0.8,
            "ma_bull_aligned": False,
        }
    )
    high_risk = low_risk.model_copy(update={"risk_level": "high", "risk_score": 72.0, "adjusted_score": 34.0})
    tags_esc = compute_constitution_signals(
        tech=bear_tech,
        factors=base_factors.model_copy(update={"overhead_supply_pct": 80.0}),
        risk=high_risk,
        chips=weak_chips,
        valuation=good_val,
        revenue=good_rev,
        tf_metrics={"3d": {"pct_change": -6.8}, "5d": {"pct_change": -8.2}},
        code="2454",
    )
    assert [t["short"] for t in tags_esc] == ["三逃"]

    # 4. Low-risk ETF with no PE/revenue -> qualifies cleanly for 長投
    tags_etf = compute_constitution_signals(
        tech=TechSnapshot(**{**base_tech, "pct_change": 0.2, "close": 95.0, "ma5": 95.5, "ma10": 95.2, "ma20": 94.0, "ma60": 91.0, "macd_hist": -0.05}),
        factors=base_factors,
        risk=low_risk,
        chips=None,
        valuation=None,
        revenue=None,
        tf_metrics={"3d": {"pct_change": -0.3}, "5d": {"pct_change": 0.1}},
        code="0050",
    )
    assert [t["short"] for t in tags_etf] == ["長投"]

    # 5. HTML report renders all 4 badge classes cleanly
    df = _make_df(260)
    rec = _make_record(df).model_copy(update={"constitution_tags": tags_bull + tags_esc})
    html_text = render_html_report(records=[rec], generated_at="2026-11-30 10:35:00", model_id="test", elapsed_sec=1.0)
    assert 'class="badge sig-5add"' in html_text
    assert 'class="badge sig-wkup"' in html_text
    assert 'class="badge sig-3esc"' in html_text
    assert 'class="badge sig-long"' in html_text
    assert "5日短線加抱" in html_text
    assert "1周往上" in html_text
    assert "三日快逃" in html_text
    assert "長期投資" in html_text


def test_spacex_accuracy_red_flag_intraday_volume_and_live_quote_engine() -> None:
    from radar.engines.scoring import scan_adverse_red_flags
    from radar.engines.technicals import compute_technicals
    from radar.schemas import NewsItem

    # 1. Non-official news roundup mentioning "處置股票" must NOT falsely convict a non-disposal blue chip (e.g. 2454)
    rss_roundup = NewsItem(
        news_id="NEWS_TW_04",
        title="台積電、聯發科領軍大漲，這3檔處置股票卻逆勢重挫",
        published_at="2026-11-30 10:00",
        source="news_rss",
        is_official=False,
    )
    assert scan_adverse_red_flags([rss_roundup]) == []

    # Official MOPS announcement mentioning "處置股票" MUST still trigger red flag
    mops_disposal = NewsItem(
        news_id="MOPS_01",
        title="公告本公司股票列為處置股票事宜",
        published_at="2026-11-30 09:00",
        source="mops",
        is_official=True,
    )
    assert len(scan_adverse_red_flags([mops_disposal])) == 1

    # 2. Intraday partial volume (e.g., 10:42 AM = 38% elapsed, 15,000 lots vs 30,000 5d avg -> projected ~39,500 lots)
    #    must NOT falsely penalize "-1 價漲量縮" or falsely emit "量縮價不跌"
    df = _make_df(65).copy()
    df["Volume"] = 30_000_000  # 30,000 lots full-day baseline
    df.iloc[-1, df.columns.get_loc("Open")] = float(df["Close"].iloc[-2]) * 1.005
    df.iloc[-1, df.columns.get_loc("Close")] = float(df["Close"].iloc[-2]) * 1.025
    df.iloc[-1, df.columns.get_loc("High")] = float(df["Close"].iloc[-1]) * 1.005
    df.iloc[-1, df.columns.get_loc("Low")] = float(df["Open"].iloc[-1]) * 0.995
    df.iloc[-1, df.columns.get_loc("Volume")] = 15_000_000  # 50% of daily avg at 38% elapsed -> pace > 130%!

    tech_eod = compute_technicals(df, intraday_elapsed_ratio=None)
    tech_intra = compute_technicals(df, intraday_elapsed_ratio=0.38)
    assert any("價漲量縮" in r for r in tech_eod.tech_reasons)
    assert not any("價漲量縮" in r for r in tech_intra.tech_reasons)
    assert "量縮價不跌" not in tech_intra.best_four_buy
    assert "量大收紅" in tech_intra.best_four_buy
    assert tech_intra.tech_score > tech_eod.tech_score

    # 3. HTML report embeds today-chg sub-line, live quote badge/buttons, and CNYES live sync engine
    rec = _make_record(df)
    html_text = render_html_report(records=[rec], generated_at="2026-11-30 11:05:00", model_id="test", elapsed_sec=1.0)
    assert 'class="today-chg"' in html_text
    assert 'id="live-quote-badge"' in html_text
    assert 'id="live-quote-refresh-btn"' in html_text
    assert 'id="ov-live-quote-btn"' in html_text
    assert "ws.api.cnyes.com/ws/api/v1/quote/quotes/" in html_text
    assert "function refreshLiveRealtimeQuotes(" in html_text
    assert "function updateMarketCardWithLiveQuote(" in html_text
    assert "function updatePackWithLiveQuote(" in html_text
    assert 'class="wl-stock-link"' in html_text
    assert 'data-stock-code="2330"' in html_text
    assert 'e.target.closest("a.wl-stock-link[data-stock-code]")' in html_text
    assert "rallyShield" in html_text
    assert "\x08" not in html_text

    # 4. Limit-up / rallying stock (+9.96% today, >=0% over 3d) must NEVER be mislabeled 三逃 even if close < ma20
    from radar.engines.scoring import compute_constitution_signals

    rally_tech = TechSnapshot(
        date="2026-11-30",
        close=149.0,
        pct_change=9.96,
        volume_lots=5000,
        vol_ma5_lots=4000,
        ma5=138.0,
        ma10=140.0,
        ma20=152.0,
        ma60=155.0,
        kd_k=60.0,
        kd_d=50.0,
        rsi14=55.0,
        macd_hist=0.2,
        atr14=5.0,
        atr_pct=3.3,
        bias_ma5_pct=7.9,
        bias_ma20_pct=-2.0,
        support_20d=120.0,
        resistance_20d=160.0,
        ma_bull_aligned=False,
        volume_ratio=1.25,
        tech_score=1,
        tech_reasons=[],
    )
    rally_factors = FactorScores(
        momentum=68.0,
        stability=55.0,
        chips=60.0,
        value=62.0,
        composite_score=62.0,
        overhead_supply_pct=70.0,
        ref_buy_low=140.0,
        ref_buy_high=148.0,
        ref_stop_loss=130.0,
        ref_target_price=165.0,
    )
    high_r = RiskAssessment(
        risk_score=65.0,
        risk_level="high",
        risk_penalty=10.0,
        red_flags=[],
        risk_flags=[],
        red_flag_capped=False,
        adjusted_score=52.0,
    )
    tags_rally = compute_constitution_signals(
        tech=rally_tech,
        factors=rally_factors,
        risk=high_r,
        tf_metrics={"3d": {"pct_change": 8.3}, "5d": {"pct_change": 12.0}},
        code="2472",
    )
    assert "三逃" not in [t["short"] for t in tags_rally]


def test_light_theme_persistence_portfolio_risk_back_btn_and_pro_wl_sorter() -> None:
    df = _make_df(260)
    rec = _make_record(df)
    html_text = render_html_report(
        records=[rec],
        generated_at="2026-11-30 12:45:00",
        model_id="test",
        elapsed_sec=1.0,
    )
    # 1. Default light theme + early localStorage persistence
    assert '<html lang="zh-Hant" data-theme="light">' in html_text
    assert 'localStorage.getItem("tw_stock_radar_theme_v1")' in html_text
    assert 'localStorage.setItem(LS_THEME_KEY, cur)' in html_text
    assert 'id="theme-btn">切換暗色</button>' in html_text

    # 2. Section 03 holdings table has 風險值 column + risk/signal renderer
    assert "<th>淨報酬%</th><th>風險值</th>" in html_text
    assert "function renderHoldingRiskCellHtml(" in html_text

    # 3. Stock detail card close/return button + floating back button + scroll-Y restoration
    assert 'class="btn back-to-wl-btn no-print"' in html_text
    assert 'id="floating-back-wl-btn"' in html_text
    assert "function returnToWatchlistView()" in html_text
    assert "lastWlScrollY" in html_text

    # 4. Broker-grade watchlist editor & custom order persistence
    assert 'id="wl-modal-group-tabs"' in html_text
    assert 'id="wl-quick-sort-bar"' in html_text
    assert 'id="wl-check-all"' in html_text
    assert 'id="wl-batch-copy-btn"' in html_text
    assert 'id="wl-batch-move-btn"' in html_text
    assert 'id="wl-batch-del-btn"' in html_text
    assert 'id="wl-apply-order-btn"' in html_text
    assert 'data-wl-move="top"' in html_text
    assert 'data-wl-move="bottom"' in html_text
    assert 'draggable="true"' in html_text
    assert "tw_stock_radar_wl_order_v1" in html_text
    assert "function saveCustomWatchlistOrder()" in html_text
    assert "function applySavedWatchlistOrder()" in html_text
    assert "\x08" not in html_text






