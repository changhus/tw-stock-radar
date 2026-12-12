"""STK-04 Phase 1 accuracy + Pusen P0 residual fail-open regression tests (R-03..R-13)."""
from __future__ import annotations

import datetime
from pathlib import Path

import pandas as pd

from radar.engines.dsa_bridge import build_dsa_bridge_export
from radar.fetchers.anti_trap_data import (
    load_manual_broker_csv_rows,
    parse_pledge_t187ap11_rows,
)
from radar.fetchers.chips import build_chips_snapshot
from radar.fetchers.margin_tdcc import parse_tpex_margin_rows, parse_twse_margin_rows
from radar.fetchers.regulatory import (
    compute_notice_counts_5d,
    normalize_twse_rwd_punish,
    parse_disposal_period,
)
from radar.fetchers.tw_calendar import (
    count_tw_trading_days_between,
    is_tw_trading_day,
    latest_tw_trading_day,
    subtract_tw_trading_days,
)
from radar.schemas import DailyChipsRecord, MarketScreenerResult, ScreenerPick, WatchlistItem
from radar.verifiers.data_gate import verify_input_data


def test_r03_tw_trading_calendar_skips_lunar_new_year_2026() -> None:
    """R-03: 5-trading-day notice window across 2026 Lunar New Year must skip market holidays."""
    # 2026 Lunar New Year closures: Feb 12-13, 16-20. First trading day back: Mon Feb 23.
    assert is_tw_trading_day(datetime.date(2026, 2, 16)) is False
    assert latest_tw_trading_day(datetime.date(2026, 2, 18)) == datetime.date(2026, 2, 11)
    # 5 trading days ending Mon 2026-02-23 -> Feb 23, Feb 11, Feb 10, Feb 9, Feb 6
    start_5d = subtract_tw_trading_days(datetime.date(2026, 2, 23), 5)
    assert start_5d == datetime.date(2026, 2, 6)

    twse_rows = [
        [1, "2330", "台積電", "1", "第一款", "115.02.09", "1000", "10"],
        [2, "2330", "台積電", "2", "第一款", "115.02.23", "1020", "10"],
    ]
    c5 = compute_notice_counts_5d(twse_rows, ref_date=datetime.date(2026, 2, 23))
    assert c5["2330"] == 2


def test_r04_disposal_period_iso_future_and_unparseable() -> None:
    """R-04: ISO period parses cleanly; future-dated & unparseable periods must NOT be active."""
    d1, d2 = parse_disposal_period("2026-11-24~2026-11-30")
    assert d1 == datetime.date(2026, 11, 24)
    assert d2 == datetime.date(2026, 11, 30)

    d3, d4 = parse_disposal_period("115/11/24～115/11/30")
    assert d3 == datetime.date(2026, 11, 24)
    assert d4 == datetime.date(2026, 11, 30)

    rows = [
        # Active on 2026-11-25
        [1, "115/11/23", "1111", "現行股", "1", "原因", "2026-11-24~2026-11-30", "每5分鐘撮合"],
        # Future-dated (starts 2026-11-28, ref=2026-11-25) -> NOT active yet
        [2, "115/11/25", "2222", "未來股", "1", "原因", "2026-11-28~2026-12-05", "每5分鐘撮合"],
        # Expired (ended 2026-11-20) -> NOT active
        [3, "115/11/10", "3333", "已結束", "1", "原因", "115/11/12～115/11/20", "每5分鐘撮合"],
        # Unparseable period -> NOT active + fail-visible note
        [4, "115/11/25", "4444", "異常期", "1", "原因", "INVALID_PERIOD", "每5分鐘撮合"],
    ]
    items = {it.code: it for it in normalize_twse_rwd_punish(rows, ref_date=datetime.date(2026, 11, 25))}
    assert items["1111"].is_active is True
    assert items["2222"].is_active is False
    assert items["3333"].is_active is False
    assert items["4444"].is_active is False
    assert "期間解析失敗" in items["4444"].measures


def test_r05_chips_has_full_5d_flag() -> None:
    """R-05: ChipsSnapshot flags incomplete (<5 trading days) 5d aggregates honestly."""
    short_recs = [
        DailyChipsRecord(date=f"2026-12-0{i}", foreign_lots=100, trust_lots=0, dealer_lots=0, total_lots=100)
        for i in (1, 2, 3)
    ]
    snap_short = build_chips_snapshot("2330", "TW", short_recs)
    assert snap_short is not None
    assert snap_short.has_full_5d is False

    full_recs = [
        DailyChipsRecord(date=f"2026-12-0{i}", foreign_lots=100, trust_lots=0, dealer_lots=0, total_lots=100)
        for i in (1, 2, 3, 4, 5)
    ]
    snap_full = build_chips_snapshot("2330", "TW", full_recs)
    assert snap_full is not None
    assert snap_full.has_full_5d is True


def test_r07_official_margin_snapshot_does_not_fabricate_5d_from_1d() -> None:
    """R-07: Single-day TWSE/TPEx official margin snapshots must leave margin_change_5d=None (not 1d delta)."""
    tw = parse_twse_margin_rows(
        [{"股票代號": "2330", "融資今日餘額": "1000", "融資前日餘額": "900", "融資限額": "10000", "融券今日餘額": "50", "融券前日餘額": "40", "資券互抵": "0"}],
        default_date="2026-12-11",
    )
    assert tw["2330"].margin_change_1d == 100
    assert tw["2330"].margin_change_5d is None
    assert tw["2330"].short_change_5d is None

    tp = parse_tpex_margin_rows(
        [{"SecuritiesCompanyCode": "6199", "Date": "115/12/11", "MarginPurchaseBalance": "500", "MarginPurchaseBalancePreviousDay": "450", "ShortSaleBalance": "10", "ShortSaleBalancePreviousDay": "5", "Offsetting": "0", "MarginPurchaseUtilizationRate": "20.08"}]
    )
    assert tp["6199"].margin_change_1d == 50
    assert tp["6199"].margin_change_5d is None


def test_r08_manual_broker_csv_freshness_and_t_t1_enforcement(tmp_path: Path) -> None:
    """R-08: Stale (30d old) CSVs and missing T-day CSVs must NOT load when anchored on ref_date."""
    # 30-day stale CSV
    (tmp_path / "20261101_2330.csv").write_text("branch,net_lots\n凱基-台北,-500\n", encoding="utf-8")
    (tmp_path / "20261102_2330.csv").write_text("branch,net_lots\n凱基-台北,600\n", encoding="utf-8")
    rows_stale, loaded_stale = load_manual_broker_csv_rows(tmp_path, "2330", ref_date=datetime.date(2026, 12, 11))
    assert loaded_stale is False
    assert rows_stale == []

    # Only T-1 (20261210), missing T (20261211) -> must NOT load
    (tmp_path / "20261210_2330.csv").write_text("branch,net_lots\n凱基-台北,600\n", encoding="utf-8")
    rows_t1_only, loaded_t1_only = load_manual_broker_csv_rows(tmp_path, "2330", ref_date=datetime.date(2026, 12, 11))
    assert loaded_t1_only is False

    # Add T (20261211) with mismatched code row filtered out -> loads cleanly
    (tmp_path / "20261211_2330.csv").write_text(
        "code,branch,net_lots\n2330,凱基-台北,-500\n9999,凱基-台北,-999\n",
        encoding="utf-8",
    )
    rows_ok, loaded_ok = load_manual_broker_csv_rows(tmp_path, "2330", ref_date=datetime.date(2026, 12, 11))
    assert loaded_ok is True
    assert len(rows_ok) == 2


def test_r10_pledge_dedup_related_party_etf_and_anomaly_note() -> None:
    """R-10: Multi-title chairman rows must not double-count related-party pledge; ETF accepted; pledge>holding noted."""
    rows = [
        # Same chairman listed twice with slightly different personal shares but identical related-party shares
        {
            "公司代號": "2330",
            "資料年月": "11510",
            "職稱": "董事長",
            "姓名": "張三",
            "目前持股": "1000",
            "設質股數": "100",
            "內部人關係人目前持股合計": "5000",
            "內部人關係人設質股數": "2500",
        },
        {
            "公司代號": "2330",
            "資料年月": "11510",
            "職稱": "董事長兼總經理",
            "姓名": "張三",
            "目前持股": "2000",
            "設質股數": "200",
            "內部人關係人目前持股合計": "5000",
            "內部人關係人設質股數": "2500",
        },
        # Anomaly: pledge > holding -> recorded in pledge_anomaly_notes
        {
            "公司代號": "0050",
            "資料年月": "11510",
            "職稱": "董事",
            "姓名": "李四",
            "目前持股": "100",
            "設質股數": "150",
            "內部人關係人目前持股合計": "",
            "內部人關係人設質股數": "",
        },
    ]
    parsed, ym = parse_pledge_t187ap11_rows(rows)
    assert ym == "2026-10"
    assert parsed["2330"]["related_pledge_ratio"] == 0.5
    assert parsed["2330"]["chairman_related_pledge_ratio"] == 0.5
    assert "0050" in parsed
    assert parsed["0050"]["pledge_anomaly_notes"]


def test_r12_data_gate_rejects_future_date_and_allows_long_holiday_gap() -> None:
    """R-12: DataGate must block future dates (lag<0) and accept first day after Lunar New Year."""
    item = WatchlistItem(code="2330", name="台積電", market="TW")
    # Future bar: 2026-12-20 when ref_date is 2026-12-11
    dates_fut = pd.bdate_range(end="2026-12-20", periods=25)
    df_fut = pd.DataFrame(
        {"Open": 100.0, "High": 102.0, "Low": 99.0, "Close": 101.0, "Volume": 1000000.0},
        index=dates_fut,
    )
    res_fut = verify_input_data(item, df_fut, [], reference_date=datetime.date(2026, 12, 11))
    assert res_fut.passed is False
    assert any("未來日期" in e for e in res_fut.blocking_errors)

    # First day after 2026 Lunar New Year: last bar 2026-02-11, ref_date 2026-02-23 (12 calendar days, only 1 trading day!)
    dates_lny = pd.bdate_range(end="2026-02-11", periods=25)
    df_lny = pd.DataFrame(
        {"Open": 100.0, "High": 102.0, "Low": 99.0, "Close": 101.0, "Volume": 1000000.0},
        index=dates_lny,
    )
    res_lny = verify_input_data(item, df_lny, [], reference_date=datetime.date(2026, 2, 23))
    assert res_lny.passed is True
    assert count_tw_trading_days_between(datetime.date(2026, 2, 11), datetime.date(2026, 2, 23)) == 1


def test_pusen_residue3_bridge_accepts_disabled_status() -> None:
    """Pusen P0 residue #3: bridge export must propagate anti_trap_status='disabled' (never coerce to 'ok')."""
    scr = MarketScreenerResult(
        generated_at="2026-12-11 16:30:00",
        universe_scanned=10,
        passed_liquidity=1,
        red_flag_excluded=0,
        add_picks=[
            ScreenerPick(
                code="2330",
                name="台積電",
                market="TW",
                industry="半導體業",
                recommendation="建議加碼",
                score=80.0,
                close=1000.0,
                pct_change=1.0,
                turnover_m=5000.0,
                volume_lots=5000,
            )
        ],
    )
    bridge = build_dsa_bridge_export(scr, trade_date="2026-12-11", anti_trap_status="disabled")
    assert bridge.anti_trap_status == "disabled"
    bridge_empty = build_dsa_bridge_export(scr, trade_date="2026-12-11", anti_trap_status="")
    assert bridge_empty.anti_trap_status == "unavailable"
