from __future__ import annotations

import datetime
from radar.engines.anti_trap import (
    WATCHLIST_BRANCHES_DEFAULT,
    evaluate_anti_trap_risk,
)
from radar.engines.dsa_bridge import build_dsa_bridge_export
from radar.fetchers.anti_trap_data import (
    analyze_finmind_broker_rows,
    parse_pledge_openapi_rows,
)
from radar.fetchers.margin_tdcc import parse_tpex_margin_rows
from radar.fetchers.regulatory import compute_notice_counts_5d, extract_notice_clauses
from radar.reporters.html_report import render_html_report
from radar.schemas import MarketScreenerResult, ScreenerPick


def test_rule_a_notice_5d_never_uses_twse_cumulative_count():
    today = datetime.date(2026, 12, 10)
    # Row 3 reports cumulative count = 99 from TWSE, but only 1 distinct date in 5d window!
    twse_rows = [
        ["1", "2379", "瑞昱", "1", "第一款 漲幅異常", "115.12.08", "700"],
        ["2", "2379", "瑞昱", "2", "第四款 週轉率異常", "115.12.09", "710"],
        ["3", "2330", "台積電", "99", "單次一般注意", "115.12.09", "1000"],
    ]
    cnts = compute_notice_counts_5d(twse_rows, ref_date=today)
    assert cnts["2379"] == 2
    assert cnts["2330"] == 1  # MUST NOT use cumulative count 99!
    assert extract_notice_clauses("第四款 週轉率 93.84%、第十三款 當沖比 62%") == ["第四款", "第十三款"]

    # Hit case: notice_count_5d >= 2 -> BLOCK
    ev_hit = evaluate_anti_trap_risk(code="2379", notice_count_5d=2, risk_data_date="2026-12-09")
    assert ev_hit.severity == "block"
    assert "REGULATORY_ALERT" in ev_hit.risk_tags
    # Miss case: not disposal, 0 notices -> none
    ev_miss = evaluate_anti_trap_risk(code="2330", is_disposal=False, notice_count_5d=0)
    assert ev_miss.severity == "none"
    assert ev_miss.risk_tags == []


def test_rule_b_tpex_percent_unit_and_small_base_guard():
    # TPEx MarginPurchaseUtilizationRate is percentage (20.08 = 20.08%), NOT 0.2008
    parsed = parse_tpex_margin_rows(
        [
            {
                "Date": "1151209",
                "SecuritiesCompanyCode": "00411A",
                "MarginPurchaseBalance": "2008",
                "MarginPurchaseBalancePreviousDay": "1950",
                "MarginPurchaseUtilizationRate": "20.08",
                "ShortSaleBalance": "0",
                "ShortSaleBalancePreviousDay": "0",
                "Offsetting": "0",
            },
            {
                "Date": "1151209",
                "SecuritiesCompanyCode": "6782",
                "MarginPurchaseBalance": "311",
                "MarginPurchaseBalancePreviousDay": "310",
                "MarginPurchaseUtilizationRate": "0.49",
                "ShortSaleBalance": "0",
                "ShortSaleBalancePreviousDay": "0",
                "Offsetting": "0",
            },
        ]
    )
    assert parsed["00411A"].margin_utilization_pct == 20.08
    assert parsed["6782"].margin_utilization_pct == 0.49

    # Acceptance case 00411A (20.08% > 20%) -> HIGH_MARGIN_RISK (WARN, -10)
    ev_411 = evaluate_anti_trap_risk(
        code="00411A",
        risk_data_date="2026-12-09",
        margin_utilization_rate_pct=parsed["00411A"].margin_utilization_pct,
        margin_balance_lots=parsed["00411A"].margin_balance,
        short_balance_lots=0,
    )
    assert "HIGH_MARGIN_RISK" in ev_411.risk_tags
    assert ev_411.severity == "warn"
    assert ev_411.score_penalty == 10.0
    assert ev_411.margin_short_ratio is None  # short == 0 -> null, never 0

    # Small base guard (< 100 lots): 10 -> 12 lots (+20%) MUST NOT trigger HIGH_MARGIN_RISK
    ev_small = evaluate_anti_trap_risk(
        code="9999",
        margin_utilization_rate_pct=1.0,
        margin_5d_change_pct=20.0,
        margin_balance_lots=12,
    )
    assert "HIGH_MARGIN_RISK" not in ev_small.risk_tags


def test_rule_c_and_acceptance_cases_6199_6782_3529_6245_6590():
    # Acceptance Case 1: 6199 天品 -> REGULATORY_ALERT + HIGH_PLEDGE_RISK (not HIGH_MARGIN_RISK)
    ev_6199 = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-09",
        is_disposal=False,
        is_notice=True,
        notice_count_5d=1,
        notice_reasons=["第四款"],
        margin_utilization_rate_pct=5.40,
        margin_5d_change_pct=12.3,
        margin_balance_lots=3338,
        short_balance_lots=419,
        director_pledge_ratio=0.25,
        related_pledge_ratio=None,
        pledge_data_date="2026-11",
    )
    assert "REGULATORY_ALERT" in ev_6199.risk_tags
    assert "HIGH_PLEDGE_RISK" in ev_6199.risk_tags
    assert "HIGH_MARGIN_RISK" not in ev_6199.risk_tags
    assert ev_6199.severity == "block"
    assert ev_6199.pledge_data_date == "2026-11"
    assert ev_6199.related_pledge_ratio is None

    # Acceptance Case 2: 6782 視陽 -> NOT HIGH_MARGIN_RISK, NOT HIGH_PLEDGE_RISK, YES RELATED_PLEDGE_RISK
    ev_6782 = evaluate_anti_trap_risk(
        code="6782",
        risk_data_date="2026-12-09",
        margin_utilization_rate_pct=0.49,
        margin_balance_lots=311,
        director_pledge_ratio=0.0,
        related_pledge_ratio=0.4307,
        pledge_data_date="2026-11",
    )
    assert "HIGH_MARGIN_RISK" not in ev_6782.risk_tags
    assert "HIGH_PLEDGE_RISK" not in ev_6782.risk_tags
    assert ev_6782.risk_tags == ["RELATED_PLEDGE_RISK"]
    assert ev_6782.severity == "warn"
    assert ev_6782.score_penalty == 5.0

    # Acceptance Cases 3–5: 3529 力旺, 6245 立端, 6590 普鴻 -> all hit REGULATORY_ALERT
    for c, clauses in (
        ("3529", ["第一款"]),
        ("6245", ["第一款", "第十三款"]),
        ("6590", ["第一款", "第五款"]),
    ):
        ev = evaluate_anti_trap_risk(
            code=c,
            risk_data_date="2026-12-09",
            is_notice=True,
            notice_count_5d=1,
            notice_reasons=clauses,
        )
        assert "REGULATORY_ALERT" in ev.risk_tags, f"{c} should hit REGULATORY_ALERT"
        assert ev.severity == "block"


def test_rule_d1_suspected_fake_foreign_and_d2_exact_branch_matching():
    # D1 Hit: foreign 5d > 0 & (trust+dealer) <= 0 AND foreign 1d / vol > 30%
    ev_ff_hit = evaluate_anti_trap_risk(
        code="2498",
        risk_data_date="2026-12-09",
        foreign_5d_lots=2000,
        trust_5d_lots=0,
        dealer_5d_lots=-150,
        foreign_1d_lots=1200,
        volume_lots=3000,  # 40% > 30%
    )
    assert "SUSPECTED_FAKE_FOREIGN" in ev_ff_hit.risk_tags
    assert ev_ff_hit.fake_foreign_suspected is True
    assert ev_ff_hit.severity == "warn"
    assert any("疑似假外資拉抬" in r for r in ev_ff_hit.reasons)

    # D1 Miss: trust + dealer positive -> NOT fake foreign
    ev_ff_miss = evaluate_anti_trap_risk(
        code="2330",
        foreign_5d_lots=2000,
        trust_5d_lots=500,
        dealer_5d_lots=100,
        foreign_1d_lots=1200,
        volume_lots=3000,
    )
    assert "SUSPECTED_FAKE_FOREIGN" not in ev_ff_miss.risk_tags
    assert ev_ff_miss.fake_foreign_suspected is False

    # D2 Strict Exact Matching (==): "群益金鼎" MUST NOT match "群益金鼎-大安", and "美林" excluded!
    broker_rows = [
        {"date": "2026-12-08", "securities_trader": "群益金鼎", "buy": 1500000, "sell": 0},
        {"date": "2026-12-09", "securities_trader": "群益金鼎", "buy": 0, "sell": 1202000},
        {"date": "2026-12-08", "securities_trader": "美林", "buy": 800000, "sell": 0},
        {"date": "2026-12-09", "securities_trader": "美林", "buy": 0, "sell": 700000},
    ]
    res_no_false = analyze_finmind_broker_rows(broker_rows, blacklist_brokers=WATCHLIST_BRANCHES_DEFAULT)
    assert res_no_false["brokers_hit"] == []
    assert res_no_false["traces"] == []

    # Exact match "凱基-台北" with T-1 top-2 buy -> T dump >= 50%
    dump_rows = [
        {"date": "2026-12-08", "securities_trader": "凱基-台北", "buy": 600000, "sell": 0},
        {"date": "2026-12-09", "securities_trader": "凱基-台北", "buy": 10000, "sell": 450000},
    ]
    res_dump = analyze_finmind_broker_rows(dump_rows, blacklist_brokers=WATCHLIST_BRANCHES_DEFAULT)
    assert res_dump["traces"][0]["is_t1_dump"] is True
    ev_d2 = evaluate_anti_trap_risk(
        code="6199",
        blacklist_brokers_hit=res_dump["brokers_hit"],
        blacklist_broker_traces=res_dump["traces"],
    )
    assert "BLACKLIST_BRANCH_SIGNAL" in ev_d2.risk_tags
    assert ev_d2.blacklist_branch_signal is True


def test_section4_bridge_schema_and_section51_html_state_separation():
    pmap, ym = parse_pledge_openapi_rows(
        [{"公司代號": "6199", "資料年月": "11511", "全體董監設質比例": "25.0"}]
    )
    assert pmap["6199"] == 25.0
    assert ym == "2026-11"

    at = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-09",
        is_notice=True,
        notice_count_5d=1,
        notice_reasons=["第四款"],
        director_pledge_ratio=0.25,
        pledge_data_date="2026-11",
    )
    pick = ScreenerPick(
        code="6199",
        name="天品",
        market="TWO",
        industry="其他",
        close=181.5,
        pct_change=0.28,
        turnover_m=1116.0,
        score=89.0,
        recommendation="建議加碼",
        anti_trap=at,
    )
    scr = MarketScreenerResult(generated_at="2026-12-10 14:30", add_picks=[pick])
    bridge = build_dsa_bridge_export(scr, trade_date="2026-12-09")
    bp = bridge.picks[0]
    assert bp.risk_tags == ["REGULATORY_ALERT", "HIGH_PLEDGE_RISK"]
    assert bp.risk_data_date == "2026-12-09"
    assert bp.notice_reasons == ["第四款"]
    assert bp.director_pledge_ratio == 0.25
    assert bp.related_pledge_ratio is None  # missing -> null, never 0
    assert bp.pledge_data_date == "2026-11"
    assert bp.blacklist_branch_signal is False

    html = render_html_report(records=[], generated_at="2026-12-10", model_id="test", elapsed_sec=0.1, screener=scr)
    assert "STATIC_RISK_BADGES_BY_CODE" in html
    assert "risk-badge-container" in html
    assert "sig-trap-block" in html
