from __future__ import annotations

import datetime
from pathlib import Path
from radar.engines.anti_trap import (
    WATCHLIST_BRANCHES_DEFAULT,
    compute_amplitude,
    compute_upper_shadow_ratio,
    evaluate_anti_trap_risk,
    normalize_tpex_margin_utilization,
)
from radar.engines.dsa_bridge import build_dsa_bridge_export
from radar.fetchers.anti_trap_data import (
    analyze_broker_rows_v2,
    load_manual_broker_csv_rows,
    parse_insider_transfer_t187ap12_rows,
    parse_pledge_t187ap11_rows,
    parse_tpex_daytrade_stat,
    parse_tpex_sbl_rwd,
    parse_twse_daytrade_rwd,
    parse_twse_sbl_twt93u,
)
from radar.fetchers.regulatory import compute_notice_counts_5d, compute_notice_counts_10d, extract_notice_clauses
from radar.schemas import MarketScreenerResult, ScreenerPick


def test_tpex_margin_unit_regression_decimal_conversion() -> None:
    """§7.3 Unit regression: TPEx 20.08 (%) MUST ingest as 0.2008 decimal, NEVER compared raw to 0.20."""
    assert normalize_tpex_margin_utilization(20.08) == 0.2008
    assert normalize_tpex_margin_utilization(0.0) == 0.0
    assert normalize_tpex_margin_utilization(None) is None

    # 00411A boundary case: 0.2008 > 0.20 -> HIGH_MARGIN_RISK
    res_hit = evaluate_anti_trap_risk(
        code="00411A",
        risk_data_date="2026-12-09",
        margin_utilization_rate=normalize_tpex_margin_utilization(20.08),
        margin_5d_change=0.0378,
        margin_balance_lots=23857,
        short_balance_lots=1,
    )
    assert "HIGH_MARGIN_RISK" in res_hit.risk_tags
    assert res_hit.margin_utilization_rate == 0.2008
    assert res_hit.margin_short_ratio == 23857.0
    assert res_hit.severity == "warn"
    assert res_hit.score_penalty == 10.0

    # Below threshold: 0.199 -> MUST NOT trigger
    res_miss = evaluate_anti_trap_risk(
        code="2330",
        risk_data_date="2026-12-09",
        margin_utilization_rate=normalize_tpex_margin_utilization(19.9),
        margin_balance_lots=12000,
        short_balance_lots=0,
    )
    assert "HIGH_MARGIN_RISK" not in res_miss.risk_tags
    assert res_miss.margin_short_ratio is None  # short == 0 -> None, NEVER 0


def test_rule_a_regulatory_alert_5d_10d_and_no_single_day_overblock() -> None:
    """§0.3 Micro-Calibration 3 (Option B): is_disposal OR n5>=2 OR n10>=2 -> BLOCK; single-day never blocks."""
    # Single-day notice (even with empty clauses) MUST NOT BLOCK!
    single = evaluate_anti_trap_risk(
        code="2308",
        risk_data_date="2026-12-09",
        is_notice=True,
        notice_count_5d=1,
        notice_count_10d=1,
        notice_reasons=[],
    )
    assert "REGULATORY_ALERT" not in single.risk_tags
    assert single.severity == "none"

    # 10d notice >= 2 (e.g. 6199: 12/01 + 12/08) -> BLOCK
    ten_day = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-09",
        is_notice=False,
        notice_count_5d=1,
        notice_count_10d=2,
        notice_reasons=["第十款"],
    )
    assert "REGULATORY_ALERT" in ten_day.risk_tags
    assert ten_day.severity == "block"
    assert ten_day.notice_count_10d == 2

    # Rolling 5d/10d counter NEVER reuses TWSE cumulative count column (col 3 = '99')
    twse_rows = [
        [1, "6199", "天品", "99", "週轉率過高(第十款)", "115.12.01", "174.50", "15"],
        [2, "6199", "天品", "99", "週轉率過高(第十款)", "115.12.08", "181.00", "15"],
    ]
    c5 = compute_notice_counts_5d(twse_rows, ref_date=datetime.date(2026, 12, 9))
    c10 = compute_notice_counts_10d(twse_rows, ref_date=datetime.date(2026, 12, 9))
    assert c5["6199"] == 1
    assert c10["6199"] == 2
    assert extract_notice_clauses("漲幅達33.85%(第一款)且當沖達62.05%（第十三款）") == ["第一款", "第十三款"]


def test_rule_b_section4_fail_visible_null_and_6782_small_balance_exclusion() -> None:
    """Micro-Calibration 1 + §4 fail-visible ruling: bal >= 500 AND (util is None or util >= 0.05)."""
    # 6782 real 12/09 data: util=1.97%, chg=+16.04%, bal=311 -> MUST NOT hit HIGH_MARGIN_RISK
    r6782 = evaluate_anti_trap_risk(
        code="6782",
        risk_data_date="2026-12-09",
        margin_utilization_rate=0.0197,
        margin_5d_change=0.1604,
        margin_balance_lots=311,
        short_balance_lots=2,
    )
    assert "HIGH_MARGIN_RISK" not in r6782.risk_tags

    # §4 fail-visible ruling (2026-12-10 17:25): util is None treated as pass -> 5d surge STILL triggers when bal >= 500
    r_null_util = evaluate_anti_trap_risk(
        code="9999",
        risk_data_date="2026-12-09",
        margin_utilization_rate=None,
        margin_5d_change=0.35,
        margin_balance_lots=800,
    )
    assert "HIGH_MARGIN_RISK" in r_null_util.risk_tags
    assert r_null_util.margin_utilization_rate is None
    assert "使用率缺值" in r_null_util.reasons[0]

    # margin_balance_lots=None cannot verify >= 500 lots -> does NOT trigger
    r_null_bal = evaluate_anti_trap_risk(
        code="9998",
        risk_data_date="2026-12-09",
        margin_utilization_rate=0.12,
        margin_5d_change=0.35,
        margin_balance_lots=None,
    )
    assert "HIGH_MARGIN_RISK" not in r_null_bal.risk_tags

    # Genuine surge (6590): chg=+260.8%, bal=902 >= 500, util=0.1257 >= 0.05 -> HITS
    r6590 = evaluate_anti_trap_risk(
        code="6590",
        risk_data_date="2026-12-09",
        margin_utilization_rate=0.1257,
        margin_5d_change=2.608,
        margin_balance_lots=902,
        short_balance_lots=67,
    )
    assert "HIGH_MARGIN_RISK" in r6590.risk_tags


def test_rule_c_pledge_chairman_related_and_null_month_contract() -> None:
    """§0.3 Micro-Calibration 2 + Strata bug fix: chairman_related > 0.40 triggers; missing month is None (never '')."""
    # Missing pledge_month -> strictly None everywhere (NEVER "")
    r_empty = evaluate_anti_trap_risk(code="2330", risk_data_date="2026-12-09")
    assert r_empty.pledge_month is None
    assert r_empty.pledge_data_month is None
    assert r_empty.data_freshness.pledge_month is None

    # 6782: self=0.0, agg_rel=0.2513, chairman_rel=0.4308 -> RELATED_PLEDGE_RISK with month on badge
    r6782 = evaluate_anti_trap_risk(
        code="6782",
        risk_data_date="2026-12-09",
        director_pledge_ratio=0.0,
        related_pledge_ratio=0.2513,
        chairman_related_pledge_ratio=0.4308,
        pledge_month="2026-10",
    )
    assert "HIGH_PLEDGE_RISK" not in r6782.risk_tags
    assert "RELATED_PLEDGE_RISK" in r6782.risk_tags
    assert r6782.severity == "warn"
    assert r6782.score_penalty == 5.0
    assert any("(2026-10)" in b["label"] for b in r6782.badges)

    # Bulk t187ap11 parser deduplication & chairman extraction
    sample_rows = [
        {
            "資料年月": "11510",
            "公司代號": "6782",
            "職稱": "董事長本人",
            "姓名": "張董",
            "目前持股": "5000000",
            "設質股數": "0",
            "內部人關係人目前持股合計": "1625000",
            "內部人關係人設質股數": "700000",
        },
        {
            "資料年月": "11510",
            "公司代號": "6782",
            "職稱": "董事本人",
            "姓名": "李董",
            "目前持股": "5000000",
            "設質股數": "0",
            "內部人關係人目前持股合計": "1160000",
            "內部人關係人設質股數": "0",
        },
        {
            "資料年月": "11510",
            "公司代號": "6782",
            "職稱": "大股東本人",
            "姓名": "大股東A",
            "目前持股": "9000000",
            "設質股數": "9000000",
            "內部人關係人目前持股合計": "0",
            "內部人關係人設質股數": "0",
        },
    ]
    pmap, ym = parse_pledge_t187ap11_rows(sample_rows)
    assert ym == "2026-10"
    assert pmap["6782"]["director_pledge_ratio"] == 0.0  # 大股東 excluded!
    assert round(pmap["6782"]["chairman_related_pledge_ratio"], 4) == round(700000 / 1625000, 4)


def test_rule_d1_fake_foreign_v2_four_and_conditions() -> None:
    """v2.0 D1: f5_share >= 0.10 AND trust5 <= 0 (trust only) AND cap < 2B AND (B or C_self)."""
    # 6199 real 12/09 -> ALL 4 hit
    hit = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-09",
        director_pledge_ratio=0.2532,
        pledge_month="2026-10",
        foreign_5d_lots=5438,
        trust_5d_lots=0,
        volume_5d_lots=45145,
        paid_in_capital_ntd=617_600_180,
    )
    assert "SUSPECTED_FAKE_FOREIGN" in hit.risk_tags
    assert hit.fake_foreign_suspected is True
    assert hit.foreign_5d_buy_share == round(5438 / 45145, 4)
    assert any("疑似假外資拉抬" in b["label"] for b in hit.badges)

    # Large cap (>= 2B NTD) -> MUST NOT hit even if OTC / other 3 conditions hold
    miss_cap = evaluate_anti_trap_risk(
        code="8299",
        risk_data_date="2026-12-09",
        director_pledge_ratio=0.30,
        foreign_5d_lots=5000,
        trust_5d_lots=0,
        volume_5d_lots=20000,
        paid_in_capital_ntd=2_050_000_000,
    )
    assert "SUSPECTED_FAKE_FOREIGN" not in miss_cap.risk_tags

    # Trust net buy > 0 -> MUST NOT hit
    miss_trust = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-09",
        director_pledge_ratio=0.30,
        foreign_5d_lots=5000,
        trust_5d_lots=1,
        volume_5d_lots=20000,
        paid_in_capital_ntd=600_000_000,
    )
    assert "SUSPECTED_FAKE_FOREIGN" not in miss_trust.risk_tags


def test_rule_d2_manual_csv_three_mandatory_cases(tmp_path: Path) -> None:
    """§7.6 D2 CSV tests: (a) Path a T-1 top2 -> T dump >=50% hits; (b) 群益金鼎 exact == no false hit; (c) missing CSV skips."""
    # Verify pure domestic 5-branch list has NO foreign brokers
    assert len(WATCHLIST_BRANCHES_DEFAULT) == 5
    for fb in ("美林", "摩根大通", "摩根士丹利", "高盛"):
        assert fb not in WATCHLIST_BRANCHES_DEFAULT

    # (a) Watchlist branch 凱基-台北 T-1 full-market top-2 buy (+600 lots) -> T sell (-350 lots >= 50%) -> HIT
    (tmp_path / "20261208_6199.csv").write_text(
        "date,code,branch,buy_lots,sell_lots,net_lots\n"
        "2026-12-08,6199,元大-總公司,900,100,800\n"
        "2026-12-08,6199,凱基-台北,650,50,600\n"
        "2026-12-08,6199,群益金鼎,500,100,400\n",
        encoding="utf-8",
    )
    (tmp_path / "20261209_6199.csv").write_text(
        "date,code,branch,buy_lots,sell_lots,net_lots\n"
        "2026-12-09,6199,凱基-台北,50,400,-350\n"
        "2026-12-09,6199,群益金鼎,0,1202,-1202\n",
        encoding="utf-8",
    )
    rows_hit, loaded = load_manual_broker_csv_rows(tmp_path, "6199")
    assert loaded is True
    parsed_hit = analyze_broker_rows_v2(rows_hit, watchlist_branches=WATCHLIST_BRANCHES_DEFAULT)
    assert parsed_hit["is_broker_dump"] is True
    assert parsed_hit["brokers_hit"] == ["凱基-台北"]

    res_d2 = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-09",
        blacklist_broker_dump=parsed_hit["is_broker_dump"],
        blacklist_brokers_hit=parsed_hit["brokers_hit"],
        blacklist_broker_traces=parsed_hit["traces"],
        broker_csv_loaded=loaded,
    )
    assert "BLACKLIST_BROKER_DUMP" in res_d2.risk_tags
    assert res_d2.blacklist_broker_dump is True
    assert res_d2.data_freshness.broker_csv_loaded is True

    # (b) Exact match test: "群益金鼎" (without "-大安") MUST NOT match "群益金鼎-大安"
    rows_exact = [
        {"date": "2026-12-08", "branch": "群益金鼎", "net_lots": 1000},
        {"date": "2026-12-09", "branch": "群益金鼎", "net_lots": -1202},
    ]
    parsed_no = analyze_broker_rows_v2(rows_exact, watchlist_branches=WATCHLIST_BRANCHES_DEFAULT)
    assert parsed_no["is_broker_dump"] is False
    assert parsed_no["brokers_hit"] == []

    # (c) Missing CSV & malformed CSV -> broker_csv_loaded=False, no crash
    rows_missing, loaded_missing = load_manual_broker_csv_rows(tmp_path, "2330")
    assert rows_missing == [] and loaded_missing is False
    (tmp_path / "20261209_9999.csv").write_text("bad_col\nnot_a_number\n", encoding="utf-8")
    rows_bad, loaded_bad = load_manual_broker_csv_rows(tmp_path, "9999")
    assert rows_bad == [] and loaded_bad is False


def test_rule_d3_daytrade_pump_trace_and_limit_lock_zero_div() -> None:
    """v2.0 D3: daytrade>0.50 & upper_shadow>0.50 & amp>0.05; High==Low -> 0.0; None -> skip."""
    assert compute_upper_shadow_ratio(100.0, 100.0, 100.0, 100.0) == 0.0
    assert compute_amplitude(123.5, 110.0, 113.0) == round(13.5 / 113.0, 4)

    # 6245 real 12/09 -> ALL 3 hit
    r6245 = evaluate_anti_trap_risk(
        code="6245",
        risk_data_date="2026-12-09",
        daytrade_shares=31_325_000,
        total_volume_shares=39_509_000,
        open_px=113.5,
        high_px=123.5,
        low_px=110.0,
        close_px=115.0,
        prev_close=113.0,
    )
    assert "DAYTRADE_PUMP_TRACE" in r6245.risk_tags
    assert r6245.daytrade_pump_trace is True
    assert r6245.daytrade_ratio == round(31_325_000 / 39_509_000, 4)
    assert r6245.upper_shadow_ratio == round(8.5 / 13.5, 4)
    assert any("當沖拉抬痕跡" in b["label"] for b in r6245.badges)

    # Missing daytrade_ratio -> skipped cleanly
    r_none = evaluate_anti_trap_risk(
        code="3529",
        risk_data_date="2026-12-09",
        daytrade_ratio=None,
        open_px=2995.0,
        high_px=3235.0,
        low_px=2950.0,
        close_px=3115.0,
        prev_close=2950.0,
    )
    assert "DAYTRADE_PUMP_TRACE" not in r_none.risk_tags
    assert r_none.daytrade_ratio is None

    # Daytrade parsers verified against Step 2 payload structure
    tw_parsed = parse_twse_daytrade_rwd({"tables": [{"data": [["x"]]}, {"data": [["2330", "台積電", "Y", "7,242,000"] * 1] * 6}]})
    assert tw_parsed["2330"] == 7_242_000
    tp_parsed = parse_tpex_daytrade_stat({"tables": [{"data": [["x"]]}, {"data": [["6245", "立端", "", "31,325,000"]] * 6}]})
    assert tp_parsed["6245"] == 31_325_000


def test_six_real_2026_12_09_acceptance_cases_and_v2_bridge_schema_contract() -> None:
    """§7.4 + §4 Schema Drift contract test across all 6 real 2026-12-09 acceptance stocks."""
    c6199 = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-09",
        margin_date="2026-12-09",
        notice_date="2026-12-08",
        notice_count_5d=1,
        notice_count_10d=2,
        notice_reasons=["第十款"],
        margin_utilization_rate=0.2090,
        margin_5d_change=0.1432,
        margin_balance_lots=3338,
        short_balance_lots=419,
        director_pledge_ratio=0.2532,
        pledge_month="2026-10",
        foreign_5d_lots=5438,
        trust_5d_lots=0,
        volume_5d_lots=45145,
        paid_in_capital_ntd=617_600_180,
        daytrade_ratio=0.2208,
        upper_shadow_ratio=0.50,
        amplitude=0.0110,
    )
    assert set(c6199.risk_tags) == {"REGULATORY_ALERT", "HIGH_MARGIN_RISK", "HIGH_PLEDGE_RISK", "SUSPECTED_FAKE_FOREIGN"}
    assert c6199.severity == "block"

    c6782 = evaluate_anti_trap_risk(
        code="6782",
        risk_data_date="2026-12-09",
        margin_utilization_rate=0.0197,
        margin_5d_change=0.1604,
        margin_balance_lots=311,
        short_balance_lots=2,
        director_pledge_ratio=0.0,
        related_pledge_ratio=0.2513,
        chairman_related_pledge_ratio=0.4308,
        pledge_month="2026-10",
        foreign_5d_lots=133,
        trust_5d_lots=2,
        volume_5d_lots=3013,
        paid_in_capital_ntd=630_000_000,
    )
    assert c6782.risk_tags == ["RELATED_PLEDGE_RISK"]
    assert c6782.severity == "warn"

    c3529 = evaluate_anti_trap_risk(code="3529", risk_data_date="2026-12-09", is_disposal=True, notice_count_5d=4, notice_count_10d=4, notice_reasons=["第一款"])
    assert "REGULATORY_ALERT" in c3529.risk_tags and c3529.severity == "block"

    c6245 = evaluate_anti_trap_risk(
        code="6245",
        risk_data_date="2026-12-09",
        notice_count_5d=3,
        notice_count_10d=3,
        notice_reasons=["第一款", "第三款", "第四款", "第十三款"],
        margin_utilization_rate=0.2299,
        margin_5d_change=2.5029,
        margin_balance_lots=8428,
        short_balance_lots=731,
        daytrade_ratio=0.7929,
        upper_shadow_ratio=0.6296,
        amplitude=0.1195,
    )
    assert set(c6245.risk_tags) == {"REGULATORY_ALERT", "HIGH_MARGIN_RISK", "DAYTRADE_PUMP_TRACE"}
    assert c6245.severity == "block"

    c6590 = evaluate_anti_trap_risk(
        code="6590",
        risk_data_date="2026-12-09",
        notice_count_5d=3,
        notice_count_10d=3,
        margin_utilization_rate=0.1257,
        margin_5d_change=2.608,
        margin_balance_lots=902,
        short_balance_lots=67,
        director_pledge_ratio=0.3169,
        pledge_month="2026-10",
    )
    assert set(c6590.risk_tags) == {"REGULATORY_ALERT", "HIGH_MARGIN_RISK", "HIGH_PLEDGE_RISK"}
    assert c6590.severity == "block"

    # Bridge export Section 4 v2.0 contract check (NO legacy _pct / blacklist_branch_signal keys!)
    pick_6199 = ScreenerPick(
        code="6199",
        name="天品",
        market="TWO",
        industry="其他",
        recommendation="建議加碼",
        score=75.0,
        close=181.5,
        pct_change=0.28,
        turnover_m=1116.0,
        anti_trap=c6199,
    )
    export = build_dsa_bridge_export(
        MarketScreenerResult(generated_at="2026-12-09T15:30:00", add_picks=[pick_6199]),
        trade_date="2026-12-09",
        anti_trap_by_code={"6199.TWO": c6199.model_dump()},
    )
    dumped = export.model_dump()
    p0 = dumped["picks"][0]
    assert p0["margin_utilization_rate"] == 0.209
    assert p0["notice_count_10d"] == 2
    assert p0["data_freshness"] == {
        "margin_date": "2026-12-09",
        "notice_date": "2026-12-08",
        "pledge_month": "2026-10",
        "broker_csv_loaded": False,
    }
    assert "margin_utilization_rate_pct" not in p0
    assert "margin_5d_change_pct" not in p0
    assert "blacklist_branch_signal" not in p0
    assert p0["related_pledge_ratio"] is None


def test_official_source_e1_insider_transfer_t187ap12_and_warn_rule() -> None:
    """Official TWSE/TPEx t187ap12 parser + INSIDER_TRANSFER_SELL (WARN, -5; 贈與/空列不誤報)."""
    raw_rows = [
        # TPEx empty-day sentinel row -> ignored cleanly
        {"Date": "1151211", "SecuritiesCompanyCode": "", "CompanyName": "", "預定轉讓方式及股數-轉讓方式": ""},
        # Non-market gift (贈與) -> recorded in filings but market_sell_lots == 0 -> NO alert
        {
            "出表日期": "1151210",
            "公司代號": "6272",
            "公司名稱": "驊陞",
            "申報人身分": "經理人本人",
            "姓名": "胡育瑋",
            "預定轉讓方式及股數-轉讓方式": "贈與",
            "預定轉讓總股數-自有持股": "500000",
            "有效轉讓期間": "115/12/13 ~ 116/01/12",
        },
        # Market selling (一般交易, 450 張) -> triggers INSIDER_TRANSFER_SELL
        {
            "出表日期": "1151211",
            "公司代號": "6199",
            "公司名稱": "天品",
            "申報人身分": "董事本人",
            "姓名": "測試董",
            "預定轉讓方式及股數-轉讓方式": "一般交易",
            "預定轉讓方式及股數-轉讓股數": "450000",
            "預定轉讓總股數-自有持股": "450000",
            "有效轉讓期間": "115/12/14 ~ 116/01/13",
        },
        # Expired window -> excluded when ref_date > valid_end
        {
            "出表日期": "1151001",
            "公司代號": "2330",
            "公司名稱": "台積電",
            "申報人身分": "經理人本人",
            "姓名": "過期人",
            "預定轉讓方式及股數-轉讓方式": "一般交易",
            "預定轉讓總股數-自有持股": "300000",
            "有效轉讓期間": "115/10/05 ~ 115/11/04",
        },
    ]
    imap, latest_dt = parse_insider_transfer_t187ap12_rows(raw_rows, ref_date="2026-12-12")
    assert latest_dt == "2026-12-11"
    assert "2330" not in imap
    assert imap["6272"]["market_sell_lots"] == 0
    assert imap["6199"]["market_sell_lots"] == 450
    assert imap["6199"]["market_sell_methods"] == "一般交易"

    # Non-market gift -> NO INSIDER_TRANSFER_SELL
    res_gift = evaluate_anti_trap_risk(
        code="6272",
        risk_data_date="2026-12-11",
        insider_transfer_sell_lots=imap["6272"]["market_sell_lots"],
        insider_transfer_date=latest_dt,
    )
    assert "INSIDER_TRANSFER_SELL" not in res_gift.risk_tags
    assert res_gift.insider_transfer_alert is False
    assert res_gift.severity == "none"

    # Market sell 450 lots -> WARN (-5), NEVER BLOCK
    res_sell = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-11",
        insider_transfer_sell_lots=imap["6199"]["market_sell_lots"],
        insider_transfer_method=imap["6199"]["market_sell_methods"],
        insider_transfer_period=imap["6199"]["active_period"],
        insider_transfer_filings=imap["6199"]["filings"],
        insider_transfer_date=latest_dt,
    )
    assert "INSIDER_TRANSFER_SELL" in res_sell.risk_tags
    assert res_sell.insider_transfer_alert is True
    assert res_sell.insider_transfer_sell_lots == 450
    assert res_sell.severity == "warn"
    assert res_sell.score_penalty == 5.0
    assert any(b["key"] == "trap_insider" for b in res_sell.badges)


def test_official_source_e2_sbl_twt93u_and_tpex_short_surge() -> None:
    """Official TWSE TWT93U & TPEx margin/sbl parsers (shares->lots ÷1000) + SBL_SHORT_SURGE (WARN, -5)."""
    twse_payload = {
        "stat": "OK",
        "date": "20261211",
        "data": [
            ["2330", "台積電", "100,000", "0", "0", "0", "100,000", "50,000,000", "2,000,000", "650,000", "50,000", "0", "2,600,000", "9,000,000", ""],
            ["2412", "中華電", "10,000", "0", "0", "0", "10,000", "50,000,000", "500,000", "10,000", "20,000", "0", "490,000", "9,000,000", ""],
        ],
    }
    tpex_payload = {
        "stat": "ok",
        "date": "20261211",
        "tables": [
            {
                "data": [
                    ["6199", "天品", "5,000", "0", "0", "0", "5,000", "5,000,000", "1,100,000", "420,000", "20,000", "0", "1,500,000", "2,000,000", ""],
                ]
            }
        ],
    }
    tw_map, tw_dt = parse_twse_sbl_twt93u(twse_payload)
    tp_map, tp_dt = parse_tpex_sbl_rwd(tpex_payload)
    assert tw_dt == "2026-12-11" and tp_dt == "2026-12-11"
    assert tw_map["2330"]["sbl_balance_lots"] == 2600
    assert tw_map["2330"]["sbl_net_change_lots"] == 600
    assert tw_map["2330"]["sbl_balance_change_pct"] == 0.3
    assert tp_map["6199"]["sbl_balance_lots"] == 1500
    assert tp_map["6199"]["sbl_net_change_lots"] == 400

    # Direct surge (2330: +600 lots, +30% balance) -> SBL_SHORT_SURGE WARN (-5)
    r_surge = evaluate_anti_trap_risk(
        code="2330",
        risk_data_date="2026-12-11",
        sbl_sell_lots=tw_map["2330"]["sbl_sell_lots"],
        sbl_return_lots=tw_map["2330"]["sbl_return_lots"],
        sbl_balance_lots=tw_map["2330"]["sbl_balance_lots"],
        sbl_net_change_lots=tw_map["2330"]["sbl_net_change_lots"],
        sbl_balance_change_pct=tw_map["2330"]["sbl_balance_change_pct"],
        sbl_date=tw_dt,
        total_volume_shares=15_000_000,
    )
    assert "SBL_SHORT_SURGE" in r_surge.risk_tags
    assert r_surge.sbl_short_surge is True
    assert r_surge.severity == "warn"
    assert r_surge.score_penalty == 5.0
    assert any(b["key"] == "trap_sbl" for b in r_surge.badges)

    # Divergence surge (6199: foreign_5d > 0 while SBL net +400 lots & bal 1500) -> SBL_SHORT_SURGE WARN
    r_div = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-11",
        foreign_5d_lots=800,
        sbl_sell_lots=tp_map["6199"]["sbl_sell_lots"],
        sbl_return_lots=tp_map["6199"]["sbl_return_lots"],
        sbl_balance_lots=tp_map["6199"]["sbl_balance_lots"],
        sbl_net_change_lots=tp_map["6199"]["sbl_net_change_lots"],
        sbl_balance_change_pct=tp_map["6199"]["sbl_balance_change_pct"],
        sbl_date=tp_dt,
    )
    assert "SBL_SHORT_SURGE" in r_div.risk_tags
    assert "明買暗空" in r_div.reasons[0]

    # Mild SBL reduction (2412: -10 lots) -> NO alert
    r_calm = evaluate_anti_trap_risk(
        code="2412",
        risk_data_date="2026-12-11",
        sbl_sell_lots=tw_map["2412"]["sbl_sell_lots"],
        sbl_return_lots=tw_map["2412"]["sbl_return_lots"],
        sbl_balance_lots=tw_map["2412"]["sbl_balance_lots"],
        sbl_net_change_lots=tw_map["2412"]["sbl_net_change_lots"],
        sbl_balance_change_pct=tw_map["2412"]["sbl_balance_change_pct"],
        sbl_date=tw_dt,
    )
    assert "SBL_SHORT_SURGE" not in r_calm.risk_tags
    assert r_calm.severity == "none"

    # Bridge propagation preserves canonical 4-key data_freshness + exposes new fields
    pick_2330 = ScreenerPick(
        code="2330",
        name="台積電",
        market="TW",
        industry="半導體業",
        recommendation="建議加碼",
        score=82.0,
        close=1050.0,
        pct_change=0.5,
        turnover_m=30000.0,
        anti_trap=r_surge,
    )
    exp = build_dsa_bridge_export(
        MarketScreenerResult(generated_at="2026-12-11T15:30:00", add_picks=[pick_2330]),
        trade_date="2026-12-11",
    )
    p0 = exp.model_dump()["picks"][0]
    assert p0["sbl_balance_lots"] == 2600
    assert p0["sbl_net_change_lots"] == 600
    assert p0["sbl_short_surge"] is True
    assert set(p0["data_freshness"].keys()) == {"margin_date", "notice_date", "pledge_month", "broker_csv_loaded"}


def test_main_run_daily_radar_has_no_undefined_symbols() -> None:
    """回歸防線：防止 Section 2.1d 出現 reg_fetcher / series_map 等未定義變數導致整段風控靜默略過。"""
    import ast
    import builtins
    from pathlib import Path

    main_py = Path(__file__).resolve().parents[1] / "src" / "radar" / "main.py"
    tree = ast.parse(main_py.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_daily_radar")
    assigned = {a.arg for a in fn.args.args}
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for al in n.names:
                assigned.add(al.asname or al.name.split(".")[0])
        elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            assigned.add(n.name)
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            assigned.add(n.id)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            assigned.add(n.name)
        elif isinstance(n, ast.arg):
            assigned.add(n.arg)
    known = assigned | set(dir(builtins))
    missing = sorted(
        {(n.lineno, n.id) for n in ast.walk(fn) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in known}
    )
    assert missing == [], f"run_daily_radar 含未定義符號: {missing}"


def test_dsa_bridge_accepts_blocked_risk_avoid_recommendation() -> None:
    """回歸防線：遭 anti-trap BLOCK 降級為『風控迴避』的選股器標的不可觸發 Pydantic Literal ValidationError。"""
    from radar.engines.dsa_bridge import build_dsa_bridge_export
    from radar.schemas import MarketScreenerResult, ScreenerPick

    at_blk = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-11",
        is_disposal=True,
        margin_utilization_rate=0.5,
        margin_5d_change=0.1,
    )
    assert at_blk.severity == "block"
    pick = ScreenerPick(
        code="6199",
        name="天品",
        market="TWO",
        industry="其他",
        recommendation="風控迴避",
        score=20.0,
        close=100.0,
        pct_change=0.0,
        turnover_m=50.0,
        risk_level="high",
        anti_trap=at_blk,
    )
    sr = MarketScreenerResult(generated_at="2026-12-12 01:15", watch_picks=[pick])
    bridge = build_dsa_bridge_export(
        report_date="2026-12-12",
        generated_at="2026-12-12 01:15",
        screener_res=sr,
    )
    assert len(bridge.picks) == 1
    assert bridge.picks[0].recommendation == "風控迴避"
    assert bridge.picks[0].anti_trap_severity == "block"
