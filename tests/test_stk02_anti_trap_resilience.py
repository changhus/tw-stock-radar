"""STK-02 P0 regression tests: anti-trap per-source resilience, partial-market cache protection, and fail-visible bridge/HTML status."""
from __future__ import annotations

import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from radar.engines.anti_trap import evaluate_anti_trap_risk
from radar.engines.dsa_bridge import build_dsa_bridge_export
from radar.fetchers.anti_trap_data import (
    fetch_daytrade_shares_map_with_status,
    fetch_director_pledge_map,
    fetch_paid_in_capital_map_with_status,
    fetch_sbl_short_sales_map,
)
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.margin_tdcc import MarginFetcher
from radar.fetchers.regulatory import RegulatoryAlertFetcher
from radar.reporters.html_report import render_html_report
from radar.schemas import MarketScreenerResult, ScreenerPick


def test_stk02_r02_pledge_partial_market_does_not_overwrite_last_good(tmp_path: Path) -> None:
    """R-02: TWSE 成功、TPEx 500 失敗時，必須回傳 partial 且不可覆寫 last_good 或寫入 14 天快取。"""
    cache = LocalDiskCache(tmp_path)
    original_last_good = {"map": {"6782": {"director_pledge_ratio": 0.12}}, "month": "2026-09"}
    cache.set("anti_trap_pledge_v3_last_good", original_last_good)

    twse_resp = MagicMock()
    twse_resp.status_code = 200
    twse_resp.json.return_value = [
        {
            "出表日期": "1151116",
            "公司代號": "3704",
            "職稱": "董事長",
            "姓名": "朱順一",
            "本人選任時持股": "1000000",
            "本人目前持股": "1000000",
            "本人設質股數": "420000",
            "關係人目前持股": "0",
            "關係人設質股數": "0",
        }
    ]
    tpex_resp = MagicMock()
    tpex_resp.status_code = 500
    tpex_resp.json.side_effect = ValueError("HTTP 500")

    mock_sess = MagicMock()
    mock_sess.get.side_effect = [twse_resp, tpex_resp]

    with patch("radar.fetchers.anti_trap_data.create_tw_session", return_value=mock_sess):
        pmap, ym, status = fetch_director_pledge_map(cache=cache, ref_date=datetime.date(2026, 12, 11))

    assert "3704" in pmap
    assert status.startswith("partial(")
    assert "missing=TPEx" in status
    # last_good MUST remain untouched (not overwritten by TWSE-only partial map)
    stored_lg = cache.get("anti_trap_pledge_v3_last_good", ttl_minutes=60 * 24 * 60)
    assert stored_lg == original_last_good
    # 14-day cycle cache MUST NOT be written on partial success
    assert cache.get("anti_trap_pledge_v3_2026-12-H1", ttl_minutes=60 * 24 * 14) is None


def test_stk02_r02_capital_daytrade_sbl_partial_not_cached(tmp_path: Path) -> None:
    """R-02: 股本／當沖／借券單邊市場失敗時，必須回傳 partial 且不寫入長 TTL 快取。"""
    cache = LocalDiskCache(tmp_path)

    # 1. Paid-in capital: TWSE ok, TPEx fails
    tw_cap = MagicMock(status_code=200)
    tw_cap.json.return_value = [{"公司代號": "2330", "實收資本額": "259327332420", "已發行普通股數或TDR原股發行股數": "25932733242"}]
    tp_cap = MagicMock(status_code=503)
    sess_cap = MagicMock()
    sess_cap.get.side_effect = [tw_cap, tp_cap]
    with patch("radar.fetchers.anti_trap_data.create_tw_session", return_value=sess_cap):
        cmap, c_st = fetch_paid_in_capital_map_with_status(cache=cache)
    assert "2330" in cmap
    assert c_st.startswith("partial(") and "missing=TPEx" in c_st
    assert cache.get("anti_trap_capital_v1", ttl_minutes=60 * 24 * 7) is None

    # 2. SBL short sales: TWSE ok, TPEx fails
    tw_sbl = MagicMock(status_code=200)
    tw_sbl.json.return_value = {
        "stat": "OK",
        "date": "20261211",
        "data": [["2330", "台積電", "0", "0", "0", "0", "0", "0", "1000000", "500000", "100000", "0", "1400000", "5000000", ""]],
    }
    tp_sbl = MagicMock(status_code=500)
    sess_sbl = MagicMock()
    sess_sbl.get.side_effect = [tw_sbl, tp_sbl]
    with patch("radar.fetchers.anti_trap_data.create_tw_session", return_value=sess_sbl):
        smap, sdt, s_st = fetch_sbl_short_sales_map(cache=cache)
    assert "2330" in smap and sdt == "2026-12-11"
    assert s_st.startswith("partial(") and "missing=TPEx" in s_st
    assert cache.get("anti_trap_sbl_short_sales_v1", ttl_minutes=240) is None

    # 3. Daytrade: TWSE ok, TPEx fails
    tw_dt = MagicMock(status_code=200)
    tw_dt.json.return_value = {
        "tables": [{"data": [[f"{2300 + i}", "測試", "0", "100000"] for i in range(8)]}]
    }
    tp_dt = MagicMock(status_code=500)
    sess_dt = MagicMock()
    sess_dt.get.return_value = tw_dt
    sess_dt.post.return_value = tp_dt
    with patch("radar.fetchers.anti_trap_data.create_tw_session", return_value=sess_dt):
        dmap, d_st = fetch_daytrade_shares_map_with_status(cache=cache, ref_date=datetime.date(2026, 12, 11))
    assert "2300" in dmap
    assert d_st == "partial(missing=TPEx)"
    assert cache.get("anti_trap_daytrade_v2_20261211", ttl_minutes=90) is None


def test_stk02_r02_margin_fetcher_does_not_lock_on_failure_and_recovers(tmp_path: Path) -> None:
    """R-02: MarginFetcher 抓取失敗不可鎖死 _tw_map={}，下次呼叫應允許重試並更新健康狀態。"""
    fetcher = MarginFetcher(cache=LocalDiskCache(tmp_path))
    with patch.object(fetcher, "_get_json", return_value=None):
        first = fetcher.get_full_market_margin_map(ref_date="2026-12-11")
    assert first == {}
    assert fetcher._tw_map is None and fetcher._two_map is None
    assert fetcher.get_health_status() == "unavailable"

    # Second call recovers TWSE only -> partial
    tw_rows = [{"股票代號": "2330", "股票名稱": "台積電", "融資前日餘額": "1000", "融資今日餘額": "1100", "融資限額": "10000", "融券今日餘額": "50"}]
    with patch.object(fetcher, "_get_json", side_effect=[None, tw_rows]):
        second = fetcher.get_full_market_margin_map(ref_date="2026-12-11")
    assert "2330" in second
    assert fetcher._two_map is None
    assert fetcher.get_health_status() == "partial(missing=TPEx)"


def test_stk02_r02_regulatory_fetcher_reports_partial_and_allows_retry(tmp_path: Path) -> None:
    """R-02: RegulatoryAlertFetcher 不可在抓取前鎖死 _loaded=True，須正確回報 partial/unavailable 並允許重試。"""
    reg = RegulatoryAlertFetcher(cache=LocalDiskCache(tmp_path))
    with patch.object(reg, "_get_cached_json", return_value=None):
        reg.ensure_loaded(ref_date=datetime.date(2026, 12, 11))
    assert reg._loaded is False
    h1 = reg.get_health_status()
    assert h1["status"] == "unavailable"
    assert len(h1["missing"]) == 4

    # Retry succeeds on TWSE + TPEx disposal/notice
    def _ok_resp(key: str, url: str, params=None):
        if "punish" in key and "open" not in key:
            return {"stat": "OK", "data": []}
        if "notice" in key:
            return {"stat": "OK", "data": []}
        return []

    with patch.object(reg, "_get_cached_json", side_effect=_ok_resp):
        reg.ensure_loaded(ref_date=datetime.date(2026, 12, 11))
    assert reg._loaded is True
    assert reg.get_health_status()["status"] == "ok"


def test_stk02_r01_bridge_and_html_expose_anti_trap_status_fail_visible() -> None:
    """R-01 / X-02: Bridge JSON 與 HTML 報表必須明確暴露 anti_trap_status（partial/unavailable），不可與 ok 同形。"""
    at_blk = evaluate_anti_trap_risk(
        code="6199",
        risk_data_date="2026-12-11",
        is_disposal=True,
        margin_utilization_rate=0.5,
        margin_5d_change=0.1,
    )
    pk = ScreenerPick(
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
    sr = MarketScreenerResult(
        generated_at="2026-12-12 01:35",
        watch_picks=[],
        industry_top_picks={"其他": [pk]},
    )
    bridge = build_dsa_bridge_export(
        sr,
        trade_date="2026-12-11",
        anti_trap_status="partial",
        anti_trap_source_status={"pledge": {"status": "partial", "detail": "partial(TWSE:1088;missing=TPEx)"}},
    )
    assert bridge.anti_trap_status == "partial"
    assert bridge.anti_trap_source_status["pledge"]["status"] == "partial"
    # Industry-only pick anti_trap must also be merged into anti_trap_by_code
    assert "6199.TWO" in bridge.anti_trap_by_code

    html_unavail = render_html_report(
        records=[],
        generated_at="2026-12-12 01:35:00",
        model_id="rule-only",
        elapsed_sec=1.0,
        screener=sr,
        anti_trap_status="unavailable",
        anti_trap_source_status={"regulatory": {"status": "unavailable", "error": "timeout"}},
    )
    assert 'data-anti-trap-status="unavailable"' in html_unavail
    assert "反養套殺關鍵風控資料不足" in html_unavail
    assert '"anti_trap_status": "unavailable"' in html_unavail
