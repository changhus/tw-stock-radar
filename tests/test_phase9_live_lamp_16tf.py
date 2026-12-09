from __future__ import annotations

import datetime
from pathlib import Path

import pandas as pd

from radar.ai.strata_client import StrataAnalyst
from radar.engines.scoring import CALENDAR_LOOKBACK_DAYS, TIMEFRAME_WINDOWS, compute_timeframe_metrics
from radar.reporters.html_report import render_html_report
from radar.reporters.pro_views import TF_BUTTONS, TF_SHORT_LABELS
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

EXPECTED_49_KEYS = [
    "1d",
    "2d",
    "3d",
    "4d",
    "5d",
    "6d",
    "7d",
    "8d",
    "9d",
    "10d",
    "11d",
    "12d",
    "13d",
    "2w",
    "15d",
    "16d",
    "17d",
    "18d",
    "19d",
    "20d",
    "3w",
    "22d",
    "23d",
    "24d",
    "25d",
    "26d",
    "27d",
    "4w",
    "29d",
    "1m",
    "1.5m",
    "2m",
    "2.5m",
    "3m",
    "3.5m",
    "4m",
    "4.5m",
    "5m",
    "5.5m",
    "6m",
    "6.5m",
    "7m",
    "8m",
    "9m",
    "10m",
    "11m",
    "1y",
    "13m",
    "14m",
]

EXPECTED_49_LABELS = [
    "1日",
    "近2日",
    "近3日",
    "近4日",
    "近5日",
    "近6日",
    "近7日",
    "近8日",
    "近9日",
    "近10日",
    "近11日",
    "近12日",
    "近13日",
    "近2週",
    "近15日",
    "近16日",
    "近17日",
    "近18日",
    "近19日",
    "近20日",
    "近3週",
    "近22日",
    "近23日",
    "近24日",
    "近25日",
    "近26日",
    "近27日",
    "近4週",
    "近29日",
    "近1個月",
    "近1.5個月",
    "近2個月",
    "近2.5個月",
    "近3個月",
    "近3.5個月",
    "近4個月",
    "近4.5個月",
    "近5個月",
    "近5.5個月",
    "近6個月",
    "近6.5個月",
    "近7個月",
    "近8個月",
    "近9個月",
    "近10個月",
    "近11個月",
    "近1年",
    "近13個月",
    "近14個月",
]

EXPECTED_49_SHORT_LABELS = [
    "1日",
    "2日",
    "3日",
    "4日",
    "5日",
    "6日",
    "7日",
    "8日",
    "9日",
    "10日",
    "11日",
    "12日",
    "13日",
    "2週",
    "15日",
    "16日",
    "17日",
    "18日",
    "19日",
    "20日",
    "3週",
    "22日",
    "23日",
    "24日",
    "25日",
    "26日",
    "27日",
    "4週",
    "29日",
    "1月",
    "1.5月",
    "2月",
    "2.5月",
    "3月",
    "3.5月",
    "4月",
    "4.5月",
    "5月",
    "5.5月",
    "6月",
    "6.5月",
    "7月",
    "8月",
    "9月",
    "10月",
    "11月",
    "1年",
    "13月",
    "14月",
]

EXPECTED_49_BUTTON_BARS = {
    "1d": 1,
    "2d": 2,
    "3d": 3,
    "4d": 4,
    "5d": 5,
    "6d": 6,
    "7d": 7,
    "8d": 8,
    "9d": 9,
    "10d": 10,
    "11d": 11,
    "12d": 12,
    "13d": 13,
    "2w": 11,
    "15d": 15,
    "16d": 16,
    "17d": 17,
    "18d": 18,
    "19d": 19,
    "20d": 20,
    "3w": 16,
    "22d": 22,
    "23d": 23,
    "24d": 24,
    "25d": 25,
    "26d": 26,
    "27d": 27,
    "4w": 21,
    "29d": 29,
    "1m": 22,
    "1.5m": 33,
    "2m": 44,
    "2.5m": 55,
    "3m": 63,
    "3.5m": 74,
    "4m": 84,
    "4.5m": 95,
    "5m": 105,
    "5.5m": 116,
    "6m": 126,
    "6.5m": 137,
    "7m": 147,
    "8m": 168,
    "9m": 189,
    "10m": 210,
    "11m": 231,
    "1y": 250,
    "13m": 272,
    "14m": 294,
}

EXPECTED_49_METRIC_BARS = {
    "1d": 1,
    "2d": 2,
    "3d": 3,
    "4d": 4,
    "5d": 5,
    "6d": 6,
    "7d": 7,
    "8d": 8,
    "9d": 9,
    "10d": 10,
    "11d": 11,
    "12d": 12,
    "13d": 13,
    "2w": 10,
    "15d": 15,
    "16d": 16,
    "17d": 17,
    "18d": 18,
    "19d": 19,
    "20d": 20,
    "3w": 15,
    "22d": 22,
    "23d": 23,
    "24d": 24,
    "25d": 25,
    "26d": 26,
    "27d": 27,
    "4w": 20,
    "29d": 29,
    "1m": 22,
    "1.5m": 33,
    "2m": 44,
    "2.5m": 55,
    "3m": 63,
    "3.5m": 74,
    "4m": 84,
    "4.5m": 95,
    "5m": 105,
    "5.5m": 116,
    "6m": 126,
    "6.5m": 137,
    "7m": 147,
    "8m": 168,
    "9m": 189,
    "10m": 210,
    "11m": 231,
    "1y": 250,
    "13m": 272,
    "14m": 294,
}

EXPECTED_49_CALENDAR_DAYS = {
    "2w": 14,
    "3w": 21,
    "4w": 28,
    "1m": 30,
    "1.5m": 45,
    "2m": 60,
    "2.5m": 75,
    "3m": 90,
    "3.5m": 105,
    "4m": 120,
    "4.5m": 135,
    "5m": 150,
    "5.5m": 165,
    "6m": 180,
    "6.5m": 195,
    "7m": 210,
    "8m": 240,
    "9m": 270,
    "10m": 300,
    "11m": 330,
    "1y": 365,
    "13m": 390,
    "14m": 420,
}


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


def test_forty_nine_timeframes_exact_order_and_metrics() -> None:
    assert [k for k, _, _ in TIMEFRAME_WINDOWS] == EXPECTED_49_KEYS
    assert [lbl for _, lbl, _ in TIMEFRAME_WINDOWS] == EXPECTED_49_LABELS
    assert [(k, lbl) for k, lbl, _, _ in TF_BUTTONS] == list(zip(EXPECTED_49_KEYS, EXPECTED_49_LABELS))

    df = _make_df(260)
    rec = _make_record(df)
    assert set(rec.tf_metrics.keys()) == set(EXPECTED_49_KEYS)
    for key in (
        "1d", "4d", "6d", "7d", "10d", "13d", "2w", "15d", "20d", "3w", "4w",
        "29d", "1m", "1.5m", "2.5m", "4m", "6m", "8m", "1y", "13m", "14m",
    ):
        m = rec.tf_metrics[key]
        assert m["pct_change"] is not None
        assert m["score"] is not None
        assert m["action"] in {"分批低接", "續抱", "觀望", "減碼", "避開"}


def _make_bday_df(n: int = 310, start: str = "2025-10-01") -> pd.DataFrame:
    """Business-day fixture spanning 420+ calendar days (for 13m/14m windows)."""
    bdays = pd.bdate_range(start, periods=n)
    rows = []
    px = 100.0
    for i, ts in enumerate(bdays):
        px = round(px * (1.002 if i % 4 != 0 else 0.997), 2)
        rows.append(
            {"Date": ts, "Open": px, "High": round(px * 1.01, 2),
             "Low": round(px * 0.99, 2), "Close": px, "Volume": 1_000_000}
        )
    return pd.DataFrame(rows).set_index("Date")


def test_forty_nine_timeframe_mapping_tables_are_consistent() -> None:
    # Button bars (week keys: weekdays+1) vs metric bars (week keys: exact weekdays)
    assert [k for k, _, _, _ in TF_BUTTONS] == EXPECTED_49_KEYS
    assert [lbl for _, lbl, _, _ in TF_BUTTONS] == EXPECTED_49_LABELS
    assert {k: b for k, _, b, _ in TF_BUTTONS} == EXPECTED_49_BUTTON_BARS
    assert {k: b for k, _, b in TIMEFRAME_WINDOWS} == EXPECTED_49_METRIC_BARS
    assert TF_SHORT_LABELS == dict(zip(EXPECTED_49_KEYS, EXPECTED_49_SHORT_LABELS))
    assert CALENDAR_LOOKBACK_DAYS == EXPECTED_49_CALENDAR_DAYS
    # Old "半年" label is replaced by "6月"; no "1週" key exists.
    assert "半年" not in TF_SHORT_LABELS.values()
    assert "1w" not in TF_SHORT_LABELS


def test_thirteen_and_fourteen_month_timeframes_use_extended_window() -> None:
    df = _make_bday_df(310)
    assert (df.index[-1] - df.index[0]).days >= 420
    rec = _make_record(df)
    end_dt = df.index[-1].date()
    prev = None
    for key, cal_days in (("13m", 390), ("14m", 420)):
        m = rec.tf_metrics[key]
        cutoff = end_dt - datetime.timedelta(days=cal_days)
        expected_bars = sum(1 for ts in df.index if ts.date() >= cutoff)
        expected_start = min(ts for ts in df.index if ts.date() >= cutoff).date().isoformat()
        assert m["bars"] == expected_bars, f"{key} bars {m['bars']} != {expected_bars}"
        assert m["start_date"] == expected_start
        assert m["pct_change"] is not None
        assert m["score"] is not None
        assert m["action"] in {"分批低接", "續抱", "觀望", "減碼", "避開"}
        if prev is not None:
            assert m["bars"] > prev["bars"]
            assert m["start_date"] < prev["start_date"]
        prev = m


def test_html_contains_live_lamp_timestamps_49tf_and_modal() -> None:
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

    # 2. All 49 period buttons in master table, split view, detail modal, and individual stock card
    for key in EXPECTED_49_KEYS:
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

    # 3. 左右分欄即時詳細資料（取代 77a326e 跳轉）：點股票開右欄詳細資料；
    # 跳轉返回按鈕、浮動返回按鈕與捲動位置還原程式碼已拆；回到頂端保留
    assert 'id="wl-view-split"' in html_text
    assert 'id="split-right-pane"' in html_text
    assert "openStockInSplit" in html_text
    assert 'class="btn back-to-wl-btn no-print"' not in html_text
    assert 'id="floating-back-wl-btn"' not in html_text
    assert "function returnToWatchlistView()" not in html_text
    assert "lastWlScrollY" not in html_text
    assert 'id="back-to-top-btn"' in html_text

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


def test_spacex_tw_tick_breakeven_and_gift_lots() -> None:
    import datetime
    from radar.engines.portfolio import ceil_tw_tick, compute_lot_pnl, compute_tw_breakeven_tick, tw_tick_size
    from radar.schemas import HoldingLot

    # Official TWSE tick ladder checks
    assert tw_tick_size(8.08, "etf") == 0.01
    assert tw_tick_size(55.0, "etf") == 0.05
    assert tw_tick_size(21.25, "stock") == 0.05
    assert tw_tick_size(740.0, "stock") == 1.0
    assert tw_tick_size(1090.0, "stock") == 5.0
    assert ceil_tw_tick(1095.15, "stock") == 1100.0
    assert ceil_tw_tick(743.50, "stock") == 744.0
    assert ceil_tw_tick(21.352, "stock") == 21.40

    # Exact postmortem real-holding verification (0.6 discount): selling at breakeven_tick_price MUST yield net_pnl >= 0
    cases = [
        ("2308", "台達電", "stock", 1090.0, 1000, 1100.0),
        ("2379", "瑞昱", "stock", 740.0, 1000, 744.0),
        ("2501", "國建", "stock", 21.25, 5000, 21.40),
        ("00407A", "主動凱基台灣", "etf", 8.08, 12000, 8.11),
    ]
    for code, name, sec_type, bp, sh, expected_tick in cases:
        lot = HoldingLot(
            lot_id=f"L_{code}",
            code=code,
            name=name,
            market="TW",
            security_type=sec_type,
            buy_date="2026-11-30",
            buy_price=bp,
            shares=sh,
            fee_discount=0.6,
        )
        row = compute_lot_pnl(lot, current_price=expected_tick, as_of_date=datetime.date(2026, 11, 30))
        assert row.breakeven_tick_price == expected_tick, f"{code}: got {row.breakeven_tick_price}"
        assert row.breakeven_tick_net_pnl >= 0
        assert row.unrealized_net_pnl == row.breakeven_tick_net_pnl
        assert row.cash_cost == row.total_cost

        # Also verify standalone helper matches row
        p_tick, pnl_tick = compute_tw_breakeven_tick(row.total_cost, sh, 0.6, sec_type)
        assert p_tick == expected_tick
        assert pnl_tick >= 0

    # Gift lot: broker book cost stays intact, but out-of-pocket cash_cost == 0
    gift_lot = HoldingLot(
        lot_id="L_GIFT",
        code="00407A",
        name="主動凱基台灣",
        market="TW",
        security_type="etf",
        buy_date="2026-10-23",
        buy_price=10.0,
        shares=2000,
        fee_discount=0.6,
        is_gift=True,
        note="朋友贈與",
    )
    gift_row = compute_lot_pnl(gift_lot, current_price=7.68, as_of_date=datetime.date(2026, 11, 30))
    assert gift_row.total_cost == 20020
    assert gift_row.cash_cost == 0
    assert gift_row.breakeven_tick_price >= 10.02


def test_spacex_six_safety_valves_cyclical_screener_and_html() -> None:
    from radar.engines.scoring import (
        compute_constitution_signals,
        compute_factor_scores,
        is_cyclical_industry,
    )
    from radar.engines.screener import screen_quality_trend_stocks
    from radar.schemas import (
        ChipsSnapshot,
        MarketCandidateRow,
        MonthlyRevenueSnapshot,
        PortfolioSummary,
        ValuationSnapshot,
    )

    assert is_cyclical_industry("建材營造業", "國建")
    assert is_cyclical_industry("航運業", "長榮")
    assert not is_cyclical_industry("半導體業", "台積電")

    base_tech = dict(
        date="2026-11-30",
        close=100.0,
        pct_change=1.8,
        volume_lots=8000,
        vol_ma5_lots=7500,
        ma5=97.0,
        ma10=95.0,
        ma20=93.0,
        ma60=88.0,
        kd_k=62.0,
        kd_d=54.0,
        rsi14=58.0,
        macd_hist=0.45,
        atr14=2.2,
        support_20d=91.0,
        resistance_20d=112.0,
        bias_ma5_pct=3.1,
        ma_bull_aligned=True,
        tech_score=4,
        tech_reasons=[],
    )
    good_val = ValuationSnapshot(code="2501", pe_ratio=5.7, pb_ratio=1.1, dividend_yield_pct=3.0)
    wild_rev = MonthlyRevenueSnapshot(
        code="2501", company_name="國建", market="TW", year_month="2026-10",
        revenue_k=5_000_000.0, yoy_pct=350.0, mom_pct=120.0,
    )
    bull_chips = ChipsSnapshot(
        code="2501",
        market="TW",
        latest_date="2026-11-30",
        days_collected=5,
        foreign_1d_lots=500,
        trust_1d_lots=200,
        dealer_1d_lots=50,
        total_1d_lots=750,
        foreign_5d_lots=2000,
        trust_5d_lots=600,
        dealer_5d_lots=100,
        total_5d_lots=2700,
        foreign_streak_days=3,
        trust_streak_days=2,
    )
    df_sample = _make_df(65)

    # 1. Cyclical anti-trap in compute_factor_scores: low PE + 350% YoY gets damped vs non-cyclical
    f_non_cyc = compute_factor_scores(
        df_sample, TechSnapshot(**base_tech), chips=bull_chips, valuation=good_val, revenue=wild_rev,
        industry="半導體業", name="測試科技",
    )
    f_cyc = compute_factor_scores(
        df_sample, TechSnapshot(**base_tech), chips=bull_chips, valuation=good_val, revenue=wild_rev,
        industry="建材營造業", name="國建",
    )
    assert f_cyc.value < f_non_cyc.value

    low_risk = RiskAssessment(
        risk_score=18.0, risk_level="low", risk_penalty=0.0,
        red_flags=[], risk_flags=[], red_flag_capped=False, adjusted_score=74.0,
    )
    low_score_risk = RiskAssessment(
        risk_score=45.0, risk_level="medium", risk_penalty=5.0,
        red_flags=[], risk_flags=[], red_flag_capped=False, adjusted_score=42.0,
    )

    # 2. Three hard safety valves -> 黃金買 (score>=60, rr>=1.5, institutional liquidity)
    tags_gold = compute_constitution_signals(
        tech=TechSnapshot(**base_tech),
        factors=f_non_cyc,
        risk=low_risk,
        chips=bull_chips,
        valuation=good_val,
        revenue=wild_rev,
        tf_metrics={"3d": {"pct_change": 2.5}, "5d": {"pct_change": 4.2}, "1m": {"foreign_lots": 5000, "trust_lots": 1000}},
        code="2330",
        rr=2.1,
        industry="半導體業",
        name="台積電",
        turnover_m=1500.0,
    )
    assert "黃金買" in [t["short"] for t in tags_gold]
    assert "5加" in [t["short"] for t in tags_gold]
    assert "等拉回" not in [t["short"] for t in tags_gold]

    # 3. High score + Low RR (0.90x like 2379 or 0.42x like 2501) -> 等拉回 & NO 5加, NO 黃金買
    tags_wait = compute_constitution_signals(
        tech=TechSnapshot(**{**base_tech, "close": 21.4, "volume_lots": 600, "vol_ma5_lots": 550}),
        factors=f_cyc,
        risk=low_risk,
        chips=bull_chips,
        valuation=good_val,
        revenue=wild_rev,
        tf_metrics={"3d": {"pct_change": 1.0}, "5d": {"pct_change": 3.0}},
        code="2501",
        rr=0.42,
        industry="建材營造業",
        name="國建",
        turnover_m=12.8,
    )
    shorts_wait = [t["short"] for t in tags_wait]
    assert "等拉回" in shorts_wait
    assert "低量" in shorts_wait
    assert "循環" in shorts_wait
    assert "5加" not in shorts_wait
    assert "黃金買" not in shorts_wait
    assert "長投" not in shorts_wait  # cyclical dy=3.0% < 5.0% must NOT get 長投

    # 4. Low score + High RR (4.16x like crashing 3006) -> 接刀警
    tags_knife = compute_constitution_signals(
        tech=TechSnapshot(**{**base_tech, "pct_change": -1.5, "close": 85.0, "ma5": 92.0, "ma20": 98.0, "macd_hist": -1.2}),
        factors=f_non_cyc,
        risk=low_score_risk,
        chips=None,
        valuation=None,
        revenue=None,
        tf_metrics={"3d": {"pct_change": -2.0}, "5d": {"pct_change": -8.0}},
        code="3006",
        rr=4.16,
        industry="半導體業",
        name="晶豪科",
        turnover_m=800.0,
    )
    assert "接刀警" in [t["short"] for t in tags_knife]
    assert "黃金買" not in [t["short"] for t in tags_knife]

    # 5. Chips stalling divergence (1m net > 0 while 5d net < 0) -> 籌弱 & blocks 黃金買
    stall_chips = ChipsSnapshot(
        code="2379",
        market="TW",
        latest_date="2026-11-30",
        days_collected=5,
        foreign_1d_lots=-800,
        trust_1d_lots=0,
        dealer_1d_lots=-50,
        total_1d_lots=-850,
        foreign_5d_lots=-2500,
        trust_5d_lots=200,
        dealer_5d_lots=-100,
        total_5d_lots=-2400,
        foreign_streak_days=-3,
        trust_streak_days=1,
    )
    tags_chweak = compute_constitution_signals(
        tech=TechSnapshot(**base_tech),
        factors=f_non_cyc,
        risk=low_risk,
        chips=stall_chips,
        valuation=good_val,
        revenue=wild_rev,
        tf_metrics={"3d": {"pct_change": 1.0}, "5d": {"pct_change": 2.0}, "1m": {"foreign_lots": 4000, "trust_lots": 500}},
        code="2379",
        rr=1.8,
        industry="半導體業",
        name="瑞昱",
        turnover_m=900.0,
    )
    assert "籌弱" in [t["short"] for t in tags_chweak]
    assert "黃金買" not in [t["short"] for t in tags_chweak]

    # 6. Screener marks cyclical / institutional liquidity and prefers liquid mainstream over sparse construction
    s_rows = [
        MarketCandidateRow(
            code="2501", name="國建", market="TW", industry="建材營造業",
            close=21.4, pct_change=1.2, volume_lots=600, turnover_m=12.8,
            pe_ratio=5.7, pb_ratio=1.1, dividend_yield_pct=3.0, rev_yoy_pct=350.0,
            foreign_5d_lots=100, trust_5d_lots=0, total_5d_lots=100,
        ),
        MarketCandidateRow(
            code="2330", name="台積電", market="TW", industry="半導體業",
            close=1050.0, pct_change=2.1, volume_lots=28000, turnover_m=29400.0,
            pe_ratio=18.0, pb_ratio=4.5, dividend_yield_pct=2.2, rev_yoy_pct=32.0,
            foreign_5d_lots=15000, trust_5d_lots=3200, total_5d_lots=18200,
        ),
    ]
    scr = screen_quality_trend_stocks(s_rows, min_turnover_m=10.0)
    all_scr_picks = list(scr.add_picks) + list(scr.hold_picks)
    for plist in scr.industry_top_picks.values():
        all_scr_picks.extend(plist)
    by_code = {p.code: p for p in all_scr_picks}
    assert by_code["2330"].is_inst_liquid is True
    assert by_code["2330"].is_cyclical is False
    assert by_code["2501"].is_inst_liquid is False
    assert by_code["2501"].is_cyclical is True
    assert by_code["2330"].score > by_code["2501"].score

    # 7. Rendered HTML embeds all 6 SpaceX safety UI controls, labels & JS engines
    df = _make_df(260)
    rec = _make_record(df).model_copy(update={"constitution_tags": tags_gold + tags_wait + tags_knife + tags_chweak})
    pf = PortfolioSummary(as_of_date="2026-11-30", lot_count=0, priced_lot_count=0, total_cost=0, total_market_value=0, total_unrealized_pnl=0, total_roi_pct=None, rows=[])
    html_text = render_html_report(
        records=[rec],
        screener=scr,
        portfolio=pf,
        generated_at="2026-11-30 15:00:00",
        model_id="test",
        elapsed_sec=1.0,
    )
    for token in [
        'id="ov-safety-filter-btn"',
        'id="scr-liq-only-btn"',
        'data-scr-sort="tm"',
        "初篩強勢",
        'id="pf-budget-guard-bar"',
        'id="pf-budget-wan"',
        'id="pf-core-codes"',
        'id="pf-is-gift"',
        "保本掛單",
        "computeTwBreakevenTickJs",
        "formatRrCellHtmlJs",
        "renderBudgetGuardrailBar",
        "rowPassesSafetyValves",
        'class="badge sig-gold"',
        'class="badge sig-wait"',
        'class="badge sig-knife"',
        'class="badge sig-chweak"',
    ]:
        assert token in html_text, f"Missing expected SpaceX safety token: {token}"
    assert "\x08" not in html_text







