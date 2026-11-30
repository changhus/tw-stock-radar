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

