from pathlib import Path
import numpy as np
import pandas as pd
from radar.backtest import evaluate_signal_on_bars, is_locked_limit_up, summarize_horizon
from radar.engines.scoring import compute_sector_concentration
from radar.notify import dispatch_notifications, parse_notify_urls, redact_secrets
from radar.reporters.html_report import render_html_report
from radar.schemas import (
    BacktestReport,
    DataGateResult,
    StockReportRecord,
    ValuationSnapshot,
    WatchlistItem,
)
from radar.watchlist_store import (
    export_watchlist_csv,
    export_watchlist_yaml,
    load_watchlist,
    parse_imported_watchlist,
    save_watchlist,
)


def _make_bars(dates: list[str], opens: list[float], highs: list[float], lows: list[float], closes: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": [10_000_000] * len(dates)},
        index=pd.to_datetime(dates),
    )


def test_watchlist_crud_import_export_roundtrip(tmp_path):
    wl_path = tmp_path / "watchlist.yaml"
    items = [
        WatchlistItem(code="2330", name="台積電", market="TW", en_keywords="TSMC"),
        WatchlistItem(code="8069", name="元太", market="TWO", en_keywords="E Ink"),
    ]
    save_watchlist(wl_path, items)
    loaded = load_watchlist(wl_path)
    assert len(loaded) == 2
    assert loaded[1].market == "TWO"

    csv_text = export_watchlist_csv(loaded)
    reimported_csv = parse_imported_watchlist(csv_text, "my.csv")
    assert [x.code for x in reimported_csv] == ["2330", "8069"]

    yaml_text = export_watchlist_yaml(loaded)
    reimported_yaml = parse_imported_watchlist(yaml_text, "watchlist.yaml")
    assert [x.code for x in reimported_yaml] == ["2330", "8069"]

    # 測試純文字與 .TWO 後綴自動清洗與去重
    raw_txt = "2330.TW,台積電\n2330,重複\n8069.TWO,元太,TWO"
    parsed_txt = parse_imported_watchlist(raw_txt, "list.txt")
    assert len(parsed_txt) == 2
    assert parsed_txt[1].market == "TWO"


def test_backtest_next_open_cost_and_benchmark_excess():
    dates = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-23"]
    # 訊號日 11-16 收盤 100；次日 11-17 開盤 102 進場；第 5 個交易日 11-23 收盤 112.2 -> 毛報酬 +10.0%
    stock_df = _make_bars(
        dates,
        opens=[100, 102, 103, 105, 108, 110],
        highs=[101, 104, 106, 108, 110, 113],
        lows=[99, 101, 102, 104, 107, 109],
        closes=[100, 103, 105, 107, 109, 112.2],
    )
    # 同期大盤 11-17 開盤 20000 -> 11-23 收盤 20400 (+2.0%)
    bench_df = _make_bars(
        dates,
        opens=[19900, 20000, 20100, 20200, 20300, 20350],
        highs=[20000, 20150, 20200, 20300, 20400, 20450],
        lows=[19850, 19950, 20050, 20150, 20250, 20300],
        closes=[19950, 20100, 20200, 20250, 20350, 20400],
    )
    sig = {"trade_date": "2026-11-16", "code": "2330", "name": "台積電", "market": "TW", "final_action": "分批低接", "close": 100.0}
    ev = evaluate_signal_on_bars(sig, stock_df, bench_df, horizon=5, cost_bps_stock=45)
    assert ev.status == "evaluated"
    assert ev.entry_date == "2026-11-17"
    assert ev.exit_date == "2026-11-23"
    assert ev.gross_return_pct == 10.0
    assert ev.net_return_pct == 9.55
    assert ev.benchmark_return_pct == 2.0
    assert ev.excess_return_pct == 7.55

    summ = summarize_horizon(5, [ev])
    assert summ.evaluated_count == 1
    assert summ.win_rate_pct == 100.0
    assert summ.beat_benchmark_rate_pct == 100.0


def test_backtest_detects_locked_limit_up_untradable():
    assert is_locked_limit_up(110.0, 110.0, 110.0, 110.0, prev_close=100.0) is True
    assert is_locked_limit_up(105.0, 110.0, 104.0, 110.0, prev_close=100.0) is False

    dates = ["2026-11-16", "2026-11-17", "2026-11-18"]
    stock_df = _make_bars(dates, opens=[100, 110, 115], highs=[100, 110, 116], lows=[100, 110, 114], closes=[100, 110, 115])
    sig = {"trade_date": "2026-11-16", "code": "8069", "name": "元太", "market": "TWO", "final_action": "分批低接", "close": 100.0}
    ev = evaluate_signal_on_bars(sig, stock_df, None, horizon=5)
    assert ev.status == "untradable_limit_up"


def test_backtest_marks_pending_when_not_matured():
    dates = ["2026-11-25", "2026-11-26", "2026-11-27"]
    stock_df = _make_bars(dates, opens=[100, 101, 102], highs=[102, 103, 104], lows=[99, 100, 101], closes=[101, 102, 103])
    sig = {"trade_date": "2026-11-25", "code": "2308", "name": "台達電", "market": "TW", "final_action": "觀望", "close": 101.0}
    ev = evaluate_signal_on_bars(sig, stock_df, None, horizon=5)
    assert ev.status == "pending"
    assert ev.remaining_trading_days == 3


def test_sector_concentration_flags_overcrowded_bucket():
    recs = [
        StockReportRecord(item=WatchlistItem(code="2330", name="台積電", market="TW"), data_gate=DataGateResult(passed=True), valuation=ValuationSnapshot(code="2330", industry="Semiconductors")),
        StockReportRecord(item=WatchlistItem(code="2454", name="聯發科", market="TW"), data_gate=DataGateResult(passed=True), valuation=ValuationSnapshot(code="2454", industry="Semiconductors")),
        StockReportRecord(item=WatchlistItem(code="2603", name="長榮", market="TW"), data_gate=DataGateResult(passed=True), valuation=ValuationSnapshot(code="2603", industry="Marine Shipping")),
    ]
    exp = compute_sector_concentration(recs)
    semi = next(e for e in exp if e.bucket == "半導體")
    assert semi.count == 2
    assert semi.overconcentrated is True


def test_notify_url_parsing_redaction_and_empty_noop(tmp_path):
    assert parse_notify_urls("ntfy://abc, tgram://bot123:xyz/999\nbark://k") == ["ntfy://abc", "tgram://bot123:xyz/999", "bark://k"]
    redacted = redact_secrets("failed https://discord.com/api/webhooks/12345/secretTOKEN999 and ?token=abc123")
    assert "secretTOKEN999" not in redacted
    assert "abc123" not in redacted
    assert dispatch_notifications("", "2026-11-29", "t", "b", tmp_path) == []


def test_html_includes_watchlist_manager_and_backtest_panel():
    wl = [WatchlistItem(code="2330", name="台積電", market="TW", en_keywords="TSMC")]
    bt = BacktestReport(generated_at="2026-11-29 12:00:00", ledger_records_total=1, unique_signal_days=1, horizons={"5": summarize_horizon(5, [])})
    html_out = render_html_report([], "2026-11-29 12:00:00", "unsloth-ud-q4_k_xl", 1.2, watchlist_items=wl, backtest=bt)
    assert 'id="wl-modal"' in html_out
    assert 'id="wl-import-btn"' in html_out
    assert 'id="wl-export-yaml-btn"' in html_out
    assert 'id="backtest"' in html_out
    assert "INITIAL_WATCHLIST" in html_out
