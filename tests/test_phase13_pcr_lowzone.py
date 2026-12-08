"""Phase 13：TAIFEX 台指選 PCR 抓取器＋低位區綜合判斷。"""
from __future__ import annotations

import datetime
from pathlib import Path

import pytest

from radar.engines.low_zone import (
    compute_low_zone,
    low_zone_thresholds_from_settings,
)
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.options_pcr import _aggregate_rows, _to_records, fetch_pcr_daily
from radar.reporters.html_report import render_html_report
from radar.reporters.pro_views import render_market_dashboard_section
from radar.schemas import (
    LowZoneState,
    MarketDashboardData,
    MarketIndexQuote,
    MarketScreenerResult,
    PcrDailyRecord,
    SourceHealth,
)
from radar.verifiers.data_gate import verify_pcr_records


def _rows_for_day(date: str, *, put_vol: int, call_vol: int, put_oi: int = 0, call_oi: int = 0) -> list[dict]:
    """合成 FinMind TaiwanOptionDaily 原始列（日盤＋夜盤各一筆 call／put）。"""
    return [
        {"date": date, "option_id": "TXO", "call_put": "put", "volume": put_vol // 2, "open_interest": put_oi // 2, "trading_session": "position"},
        {"date": date, "option_id": "TXO", "call_put": "call", "volume": call_vol // 2, "open_interest": call_oi // 2, "trading_session": "position"},
        {"date": date, "option_id": "TXO", "call_put": "put", "volume": put_vol - put_vol // 2, "open_interest": put_oi - put_oi // 2, "trading_session": "after_market"},
        {"date": date, "option_id": "TXO", "call_put": "call", "volume": call_vol - call_vol // 2, "open_interest": call_oi - call_oi // 2, "trading_session": "after_market"},
    ]


def _pcr_series(pcr_values: list[float], *, start: str = "2026-11-24") -> list[PcrDailyRecord]:
    base = datetime.date.fromisoformat(start)
    records: list[PcrDailyRecord] = []
    for idx, v in enumerate(pcr_values):
        records.append(
            PcrDailyRecord(
                date=(base + datetime.timedelta(days=idx)).isoformat(),
                put_volume=int(v * 1000),
                call_volume=1000,
                volume_pcr=v,
                put_oi=600,
                call_oi=1000,
                oi_pcr=0.6,
            )
        )
    return _to_records(
        {r.date: {"put_volume": r.put_volume, "call_volume": r.call_volume, "put_oi": r.put_oi, "call_oi": r.call_oi} for r in records}
    )


def test_aggregate_rows_sums_both_sessions() -> None:
    rows = _rows_for_day("2026-12-01", put_vol=115840, call_vol=100000, put_oi=7242, call_oi=10000)
    daily = _aggregate_rows(rows)
    assert daily["2026-12-01"]["put_volume"] == 115840
    assert daily["2026-12-01"]["call_volume"] == 100000
    records = _to_records(daily)
    # 與期交所公布之 2026-12-01 成交量比 115.84%／未平倉量比 72.42% 一致（日盤＋夜盤彙總）
    assert records[0].volume_pcr == pytest.approx(1.1584, abs=1e-4)
    assert records[0].oi_pcr == pytest.approx(0.7242, abs=1e-4)


def test_to_records_computes_ma5_on_fifth_day() -> None:
    records = _pcr_series([1.00, 1.10, 0.90, 1.20, 1.00, 1.30])
    assert records[3].volume_pcr_ma5 is None
    assert records[4].volume_pcr_ma5 == pytest.approx(1.04, abs=1e-4)
    assert records[5].volume_pcr_ma5 == pytest.approx(1.10, abs=1e-4)


def test_low_zone_states() -> None:
    # 正常：單日與 5 日均皆未達門檻
    recs = _pcr_series([1.00, 1.00, 1.00, 1.00, 1.00])
    assert compute_low_zone(recs, 25.0).state == "正常"
    # 恐慌區：5 日均 >= 1.10（單日未達投降門檻）
    recs = _pcr_series([1.10, 1.10, 1.10, 1.10, 1.10])
    assert compute_low_zone(recs, 25.0).state == "恐慌區"
    # 投降日：單日 >= 1.22 且 VIX >= 30
    recs = _pcr_series([1.00, 1.00, 1.00, 1.00, 1.25])
    assert compute_low_zone(recs, 32.0).state == "投降日"
    # 單日達標但 VIX 不足 → 不算投降日（5 日均 1.05 亦未達恐慌區）
    assert compute_low_zone(recs, 25.6).state == "正常"
    # 資料不足：空序列
    assert compute_low_zone([], 25.0).state == "資料不足"
    # 資料不足：最新日 PCR 缺失
    broken = _pcr_series([1.00, 1.00, 1.00, 1.00, 1.00])
    broken[-1].volume_pcr = None
    assert compute_low_zone(broken, 25.0).state == "資料不足"


def test_low_zone_thresholds_from_settings() -> None:
    assert low_zone_thresholds_from_settings(None) == (1.10, 1.22, 30.0)
    assert low_zone_thresholds_from_settings({}) == (1.10, 1.22, 30.0)
    assert low_zone_thresholds_from_settings(
        {"low_zone": {"panic_ma5": 1.15, "capitulation_day": 1.30, "vix_capitulation": 35.0}}
    ) == (1.15, 1.30, 35.0)


def test_verify_pcr_records_gate() -> None:
    today = datetime.date(2026, 12, 7)
    assert verify_pcr_records([], None, reference_date=today).passed is False
    stale = _pcr_series([1.00] * 6)
    assert verify_pcr_records(stale, None, reference_date=today).passed is False  # 落後 > 6 天
    fresh = _pcr_series([1.00] * 6, start="2026-12-02")
    gate = verify_pcr_records(
        fresh,
        SourceHealth(source_name="options_pcr:finmind-txo", ok=True, record_count=6),
        reference_date=today,
    )
    assert gate.passed is True
    short = _pcr_series([1.00] * 3, start="2026-12-05")
    gate_short = verify_pcr_records(short, None, reference_date=today)
    assert gate_short.passed is True
    assert any("5 日均暫缺" in w for w in gate_short.warnings)


class _FakeResponse:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"msg": "success", "status": 200, "data": self._rows}


class _FakeSession:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows
        self.calls = 0

    def get(self, url: str, params: dict | None = None, timeout: int = 0):  # noqa: ANN202
        self.calls += 1
        start = (params or {}).get("start_date", "")
        end = (params or {}).get("end_date", "")
        rows = [r for r in self._rows if start <= str(r.get("date"))[:10] <= end]
        return _FakeResponse(rows)


def test_fetch_pcr_daily_incremental_cache(tmp_path: Path) -> None:
    cache = LocalDiskCache(tmp_path)
    rows = _rows_for_day("2026-12-07", put_vol=120000, call_vol=100000)
    sess = _FakeSession(rows)
    day = datetime.date(2026, 12, 7)
    records, health = fetch_pcr_daily(cache, day, day, session=sess)
    assert health.ok is True
    assert len(records) == 1
    assert records[0].volume_pcr == pytest.approx(1.2, abs=1e-4)
    assert sess.calls == 1
    # 同區間第二次呼叫：快取已完整覆蓋，不再發請求
    records2, health2 = fetch_pcr_daily(cache, day, day, session=sess)
    assert health2.ok is True
    assert len(records2) == 1
    assert sess.calls == 1
    # 擴大區間：只補抓缺口（2026-12-01..06），不重抓已快取的 12-07
    records3, _ = fetch_pcr_daily(cache, datetime.date(2026, 12, 1), day, session=sess)
    assert len(records3) == 1
    assert sess.calls == 2


def test_dashboard_renders_low_zone_without_nan() -> None:
    dashboard = MarketDashboardData(
        generated_at="2026-12-07 17:00:00",
        trade_date="2026-12-07",
        major_indices=[
            MarketIndexQuote(symbol="^TWII", name="加權指數", category="tw_index", trade_date="2026-12-07", close=40000.0, change=100.0, pct_change=0.25)
        ],
        macro_indicators=[
            MarketIndexQuote(symbol="^VIX", name="VIX 恐慌指數", category="macro", trade_date="2026-12-07", close=25.6, change=1.0, pct_change=4.0)
        ],
        low_zone=LowZoneState(
            trade_date="2026-12-07",
            state="恐慌區",
            volume_pcr=1.05,
            volume_pcr_ma5=1.12,
            oi_pcr=0.62,
            vix=25.6,
            history_days=60,
        ),
    )
    html = render_market_dashboard_section(dashboard)
    assert "低位區綜合判斷" in html
    assert "恐慌區" in html
    assert "1.12" in html
    assert "NaN%" not in html


def test_html_report_renders_low_zone_and_action_lists(tmp_path: Path) -> None:
    screener = MarketScreenerResult(generated_at="2026-12-07 17:00:00")
    html = render_html_report(
        records=[],
        generated_at="2026-12-07 17:00:00",
        model_id="test",
        elapsed_sec=0.5,
        screener=screener,
        market_dashboard=MarketDashboardData(
            generated_at="2026-12-07 17:00:00",
            trade_date="2026-12-07",
            major_indices=[
                MarketIndexQuote(symbol="^TWII", name="加權指數", category="tw_index", trade_date="2026-12-07", close=40000.0, change=100.0, pct_change=0.25)
            ],
            low_zone=LowZoneState(trade_date="2026-12-07", state="正常", volume_pcr=0.95, volume_pcr_ma5=0.98, vix=25.6, history_days=60),
        ),
    )
    assert "\x08" not in html
    assert "NaN%" not in html
    assert "低位區綜合判斷" in html
    assert "一鍵選／一鍵賣清單" in html
