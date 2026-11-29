import datetime
import re
import pandas as pd

from radar.engines.market_board import (
    calc_tw_limit_prices,
    compute_hot_rankings,
    compute_market_breadth,
    detect_tw_limit_status,
)
from radar.engines.scoring import (
    RED_FLAG_SCORE_CAP,
    assess_deterministic_risk,
    compute_factor_scores,
    extract_full_series_1y,
)
from radar.engines.screener import screen_quality_trend_stocks
from radar.engines.technicals import compute_technicals
from radar.fetchers.market_overview import parse_finmind_tx_insti, parse_finmind_tx_quotes
from radar.fetchers.regulatory import (
    is_security_non_warrant,
    normalize_tpex_disposal,
    normalize_twse_rwd_notice,
    normalize_twse_rwd_punish,
    parse_disposal_period,
    parse_roc_date,
)
from radar.notify import format_action_grouped_summary
from radar.reporters.html_report import render_html_report
from radar.schemas import (
    ChipsSnapshot,
    DailyChipsRecord,
    DataGateResult,
    GateResult,
    MarketCandidateRow,
    MarketDashboardData,
    MarketIndexQuote,
    RegulatoryAlertItem,
    StockReportRecord,
    WatchlistItem,
)


def test_tw_official_tick_limit_prices_and_breadth_conservation() -> None:
    # 驗證台股官方 6 級升降單位 ±10% 漲跌停精算
    assert calc_tw_limit_prices(100.0) == (110.0, 90.0)
    assert calc_tw_limit_prices(100.5) == (110.5, 90.5)
    assert calc_tw_limit_prices(99.5) == (109.0, 89.6)
    assert calc_tw_limit_prices(2000.0) == (2200.0, 1800.0)

    assert detect_tw_limit_status(110.0, 10.0) == (True, False)
    assert detect_tw_limit_status(90.0, -10.0) == (False, True)
    assert detect_tw_limit_status(105.0, 5.0) == (False, False)

    rows = [
        MarketCandidateRow(code="1101", name="甲股", market="TW", industry="水泥業", close=110.0, change=10.0, pct_change=10.0, volume_lots=5000, turnover_m=550.0, is_limit_up=True),
        MarketCandidateRow(code="1102", name="乙股", market="TW", industry="水泥業", close=52.0, change=2.0, pct_change=4.0, volume_lots=3000, turnover_m=156.0),
        MarketCandidateRow(code="1103", name="丙股", market="TW", industry="食品業", close=20.0, change=0.0, pct_change=0.0, volume_lots=2000, turnover_m=40.0),
        MarketCandidateRow(code="1104", name="丁股", market="TWO", industry="光電業", close=90.0, change=-10.0, pct_change=-10.0, volume_lots=4000, turnover_m=360.0, is_limit_down=True),
        MarketCandidateRow(code="1105", name="戊股", market="TWO", industry="半導體業", close=98.0, change=-2.0, pct_change=-2.0, volume_lots=1500, turnover_m=147.0),
    ]
    br = compute_market_breadth(rows, trade_date="2026-11-27")
    assert br.total_stocks == 5
    assert br.up_count == 2
    assert br.flat_count == 1
    assert br.down_count == 2
    assert br.limit_up_count == 1
    assert br.limit_down_count == 1
    assert sum(b.count for b in br.buckets) == br.total_stocks

    ranks = compute_hot_rankings(rows, top_n=10)
    assert [x.code for x in ranks["strong"]] == ["1101", "1102"]
    assert [x.code for x in ranks["weak"]] == ["1104", "1105"]
    assert ranks["volume"][0].code == "1101"
    assert ranks["turnover"][0].code == "1101"
    assert [x.code for x in ranks["limit_up"]] == ["1101"]
    assert [x.code for x in ranks["limit_down"]] == ["1104"]


def test_finmind_tx_front_month_selection_and_oi_delta() -> None:
    tx_raw = [
        {"date": "2026-11-27", "contract_date": "202612/202703", "close": 50.0, "spread": 1.0, "spread_per": 2.0, "volume": 999999, "open_interest": 0, "trading_session": "position"},
        {"date": "2026-11-27", "contract_date": "202709", "close": 39967.0, "spread": 0.0, "spread_per": 0.0, "volume": 3, "open_interest": 88, "trading_session": "position"},
        {"date": "2026-11-27", "contract_date": "202612", "close": 39363.0, "spread": -129.0, "spread_per": -0.33, "volume": 59337, "open_interest": 65000, "trading_session": "position"},
        {"date": "2026-11-30", "contract_date": "202612", "close": 39153.0, "spread": -197.0, "spread_per": -0.50, "volume": 45928, "open_interest": 0, "trading_session": "after_market"},
    ]
    quotes = parse_finmind_tx_quotes(tx_raw)
    assert len(quotes) == 2
    assert quotes[0].symbol == "TX_position" and quotes[0].close == 39363.0 and "202612" in quotes[0].note
    assert quotes[1].symbol == "TX_after_market" and quotes[1].close == 39153.0

    inst_raw = [
        {"date": "2026-11-26", "institutional_investors": "外資", "long_open_interest_balance_volume": 9083, "short_open_interest_balance_volume": 115358},
        {"date": "2026-11-27", "institutional_investors": "外資", "long_open_interest_balance_volume": 7862, "short_open_interest_balance_volume": 115365},
        {"date": "2026-11-27", "institutional_investors": "投信", "long_open_interest_balance_volume": 107671, "short_open_interest_balance_volume": 3316},
        {"date": "2026-11-27", "institutional_investors": "自營商", "long_open_interest_balance_volume": 2076, "short_open_interest_balance_volume": 5642},
    ]
    fc = parse_finmind_tx_insti(inst_raw)
    assert fc is not None
    assert fc.foreign_net_oi == -107503
    assert fc.foreign_daily_net == -1228  # (-107503) - (-106275)
    assert fc.trust_net_oi == 104355
    assert fc.dealer_net_oi == -3566


def test_regulatory_roc_dates_active_disposal_and_latest_notice() -> None:
    assert parse_roc_date("1151127") == datetime.date(2026, 11, 27)
    assert parse_roc_date("115/11/24") == datetime.date(2026, 11, 24)
    assert parse_roc_date("115.11.27") == datetime.date(2026, 11, 27)
    assert parse_disposal_period("115/11/24～115/11/30") == (datetime.date(2026, 11, 24), datetime.date(2026, 11, 30))
    assert parse_disposal_period("1151127~1151203") == (datetime.date(2026, 11, 27), datetime.date(2026, 12, 3))

    assert is_security_non_warrant("2330") is True
    assert is_security_non_warrant("0050") is True
    assert is_security_non_warrant("00981A") is True
    assert is_security_non_warrant("030852") is False
    assert is_security_non_warrant("053761") is False

    ref_d = datetime.date(2026, 11, 27)
    twse_punish = normalize_twse_rwd_punish(
        [
            [1, "115/11/23", "8996", "高力", 1, "連續三次", "115/11/24～115/11/30", "第一次處置"],
            [2, "115/11/10", "9999", "已解禁股", 1, "連續三次", "115/11/11～115/11/20", "第一次處置"],
        ],
        ref_date=ref_d,
    )
    assert twse_punish[0].is_active is True
    assert twse_punish[1].is_active is False

    tpex_disp = normalize_tpex_disposal(
        [{"Date": "1151126", "SecuritiesCompanyCode": "3259", "CompanyName": "鑫創", "DispositionPeriod": "1151127~1151203", "DispositionReasons": "連續3個營業日", "DisposalCondition": "每五分鐘撮合一次"}],
        ref_date=ref_d,
    )
    assert tpex_disp[0].is_active is True
    assert tpex_disp[0].measures == "5分盤處置"

    notices = normalize_twse_rwd_notice(
        [
            [1, "2330", "舊日股", "1", "舊資訊", "115.11.24", "100.0", "15.0"],
            [2, "6274", "台燿", "2", "<font color='#FF0000'>當沖比過高</font>（第十三款）", "115.11.27", "180.0", "22.0"],
        ]
    )
    assert len(notices) == 1 and notices[0].code == "6274"
    assert "<font" not in notices[0].reason and "當沖比過高" in notices[0].reason


def test_disposal_risk_cap_and_full_m1_m2_m3_html_render() -> None:
    dates = pd.bdate_range("2026-06-01", periods=70)
    closes = [100.0 + i * 0.4 for i in range(70)]
    df = pd.DataFrame(
        {
            "Open": [c - 0.5 for c in closes],
            "High": [c + 1.0 for c in closes],
            "Low": [c - 1.0 for c in closes],
            "Close": closes,
            "Volume": [6_000_000.0] * 70,
        },
        index=dates,
    )
    ohlc, macd, dts, vols = extract_full_series_1y(df)
    assert len(ohlc) == len(macd) == len(dts) == len(vols) == 70
    assert vols[-1] == 6000

    tech = compute_technicals(df)
    factors = compute_factor_scores(df, tech)
    disp_alert = RegulatoryAlertItem(
        code="2330", name="台積電", market="TW", alert_type="disposal",
        announce_date="2026-11-27", period="2026-11-27 ~ 2026-12-03", measures="第一次處置", reason="連續三次", is_active=True,
    )
    risk = assess_deterministic_risk(tech, factors, [], regulatory_alerts=[disp_alert])
    assert risk.red_flag_capped is True
    assert risk.adjusted_score <= RED_FLAG_SCORE_CAP
    assert any("官方處置股" in f for f in risk.red_flags)

    chips = ChipsSnapshot(
        code="2330", market="TW", latest_date=dts[-1], days_collected=2,
        foreign_1d_lots=500, trust_1d_lots=200, dealer_1d_lots=50, total_1d_lots=750,
        foreign_5d_lots=1200, trust_5d_lots=400, dealer_5d_lots=100, total_5d_lots=1700,
        foreign_streak_days=3, trust_streak_days=2,
        daily_records=[
            DailyChipsRecord(date=dts[-2], foreign_lots=700, trust_lots=200, dealer_lots=50, total_lots=950),
            DailyChipsRecord(date=dts[-1], foreign_lots=500, trust_lots=200, dealer_lots=50, total_lots=750),
        ],
    )
    rec = StockReportRecord(
        item=WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"]),
        data_gate=DataGateResult(passed=True),
        tech=tech,
        chips=chips,
        ohlc_1y=ohlc,
        ohlc_dates_1y=dts,
        volumes_1y=vols,
        macd_1y=macd,
        intraday_5m=[["09:00", 126.0, 300], ["11:00", 127.0, 200], ["13:30", 127.6, 0]],
        prev_close=127.2,
        day_open=127.1,
        day_high=128.6,
        day_low=126.6,
        prev_volume_lots=6000,
        regulatory_alerts=[disp_alert],
        factors=factors,
        risk=risk,
        signal_gate=GateResult(passed=True, final_action="避開", computed_rr=1.8),
    )

    cand_rows = [
        MarketCandidateRow(
            code="2330", name="台積電", market="TW", industry="半導體業",
            close=127.6, change=0.4, pct_change=0.31, volume_lots=6000, turnover_m=765.6,
            pe_ratio=16.5, pb_ratio=4.2, dividend_yield_pct=2.2, rev_yoy_pct=28.0, rev_cum_yoy_pct=25.0,
            foreign_5d_lots=1200, trust_5d_lots=400, total_5d_lots=1600, foreign_streak_days=3, trust_streak_days=3,
            is_disposal=True, has_red_flag=True,
        ),
        MarketCandidateRow(
            code="2881", name="富邦金", market="TW", industry="金融保險業",
            close=90.0, change=1.0, pct_change=1.12, volume_lots=15000, turnover_m=1350.0,
            pe_ratio=10.5, pb_ratio=1.3, dividend_yield_pct=5.2, rev_yoy_pct=12.0, rev_cum_yoy_pct=14.0,
            foreign_5d_lots=2000, trust_5d_lots=500, total_5d_lots=2500, foreign_streak_days=4, trust_streak_days=3,
        ),
    ]
    scr = screen_quality_trend_stocks(cand_rows, disposal_list=[disp_alert], notice_list=[])
    dash = MarketDashboardData(
        generated_at="2026-11-29 21:30:00",
        trade_date="2026-11-27",
        major_indices=[MarketIndexQuote(symbol="TAIEX", name="加權指數", category="tw_index", trade_date="2026-11-27", close=39308.08, change=156.27, pct_change=0.4, turnover_b=6946.6, sparkline=[39000.0, 39308.08])],
        breadth=compute_market_breadth(cand_rows, "2026-11-27"),
        hot_rankings=compute_hot_rankings(cand_rows),
    )

    notify_txt = format_action_grouped_summary([rec], market_dashboard=dash)
    assert "🇹🇼 台股大盤：" in notify_txt
    assert "🚫處置" in notify_txt

    html_out = render_html_report(
        records=[rec],
        generated_at="2026-11-29 21:35:00",
        model_id="qwen/qwen3.8-27b",
        elapsed_sec=2.5,
        screener=scr,
        market_dashboard=dash,
    )
    # 確認 M1 / M2 / M3 關鍵 DOM 與 JS 函式齊全
    for token in (
        'id="market-dashboard"',
        'id="mkt-breadth-box"',
        'id="hot-rank-tabs"',
        'id="bottom-ticker-bar"',
        'id="wl-view-tabs"',
        'id="wl-view-split"',
        'id="wl-view-wall"',
        'id="split-main-chart"',
        'id="split-intraday-box"',
        'id="split-chips-tbody"',
        'id="scr-mode-tabs"',
        'id="scr-pane-builder"',
        'id="scr-pane-alerts"',
        "var HOT_RANKINGS =",
        "var ALL_MARKET_CANDIDATES =",
        "function switchWlView(",
        "function renderSplitRightPane(",
        "function runCustomScreener(",
        "🚫處置",
    ):
        assert token in html_out, f"Missing expected HTML token: {token}"

    # 嚴防 f-string 雙大括號外洩至 <script> 造成 SyntaxError
    script_m = re.search(r"<script>(.*)</script>", html_out, re.DOTALL)
    assert script_m is not None
    script_body = script_m.group(1)
    assert "function escHtml(" in script_body
    assert "HOT_RANKINGS" in script_body
    assert "max-width: 1740px" in html_out
    assert "Top 35" in html_out


def test_groq_429_retry_after_parser() -> None:
    from radar.ai.strata_client import parse_retry_after_seconds

    assert parse_retry_after_seconds({"Retry-After": "12"}, attempt_idx=0) == 13.0
    assert parse_retry_after_seconds({"x-ratelimit-reset-tokens": "9.5s"}, attempt_idx=0) == 10.5
    assert parse_retry_after_seconds({"x-ratelimit-reset-tokens": "1m5s"}, attempt_idx=0) == 45.0  # capped at 45s
    assert parse_retry_after_seconds({}, attempt_idx=0) == 8.0
    assert parse_retry_after_seconds({}, attempt_idx=2) == 24.0
