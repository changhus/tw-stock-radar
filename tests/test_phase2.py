import ast
import datetime
from pathlib import Path
import numpy as np
import pandas as pd
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.chips import (
    build_chips_snapshot,
    parse_tpex_insti_payload,
    parse_twse_t86_payload,
)
from radar.fetchers.fundamentals import normalize_revenue_row
from radar.fetchers.mops import mops_to_news_items, normalize_mops_row
from radar.schemas import DailyChipsRecord, SourceHealth, WatchlistItem
from radar.verifiers.data_gate import verify_input_data


def _make_df(periods: int = 70, end_date: str = "2026-11-27") -> pd.DataFrame:
    dates = pd.bdate_range(end=end_date, periods=periods)
    c = np.array([100.0 + i * 0.5 for i in range(periods)], dtype=float)
    return pd.DataFrame(
        {
            "Open": c,
            "High": c + 1.0,
            "Low": c - 1.0,
            "Close": c,
            "Volume": np.full(periods, 5_000_000.0),
        },
        index=dates,
    )


def test_mops_twse_trailing_space_normalization():
    raw = {
        "出表日期": "1151128",
        "發言日期": "1151128",
        "發言時間": "173000",
        "公司代號": "2330",
        "公司名稱": "台積電",
        "主旨 ": "  公告本公司董事會通過資本預算  ",
    }
    rec = normalize_mops_row(raw, market="TW", seq=1)
    assert rec is not None
    assert rec.code == "2330"
    assert rec.subject == "公告本公司董事會通過資本預算"
    news_items = mops_to_news_items([rec])
    assert news_items[0].news_id == "MOPS_01"
    assert news_items[0].is_official is True


def test_mops_tpex_mixed_keys_normalization():
    raw = {
        "Date": "1151128",
        "發言日期": "1151128",
        "發言時間": "160000",
        "SecuritiesCompanyCode": "8069",
        "CompanyName": "元太",
        "主旨": "公告本公司受邀參加法人說明會",
    }
    rec = normalize_mops_row(raw, market="TWO", seq=2)
    assert rec is not None
    assert rec.code == "8069"
    assert rec.company_name == "元太"
    assert rec.market == "TWO"


def test_revenue_normalization_commas_and_blanks():
    raw = {
        "資料年月": "11510",
        "公司代號": "2330",
        "公司名稱": "台積電",
        "營業收入-當月營收": "314,240,000",
        "營業收入-上月比較增減(%)": "24.80",
        "營業收入-去年同月增減(%)": "29.20",
        "累計營業收入-當月累計營收": "2,340,086,000",
        "累計營業收入-前期比較增減(%)": "-",
    }
    snap = normalize_revenue_row(raw, market="TW")
    assert snap is not None
    assert snap.revenue_k == 314240000.0
    assert snap.yoy_pct == 29.2
    assert snap.cum_yoy_pct is None


def test_twse_t86_parser_and_5d_streak():
    payload = {
        "stat": "OK",
        "date": "20261127",
        "fields": [
            "證券代號",
            "證券名稱",
            "外陸資買賣超股數(不含外資自營商)",
            "外資自營商買賣超股數",
            "投信買賣超股數",
            "自營商買賣超股數",
            "三大法人買賣超股數",
        ],
        "data": [
            ["2330", "台積電", "10,000,000", "500,000", "-2,000,000", "1,000,000", "9,500,000"]
        ],
    }
    day_map = parse_twse_t86_payload(payload, "2026-11-27")
    assert "2330" in day_map
    rec = day_map["2330"]
    assert rec.foreign_lots == 10500
    assert rec.trust_lots == -2000
    assert rec.dealer_lots == 1000
    assert rec.total_lots == 9500

    history = [
        DailyChipsRecord(date="2026-11-25", foreign_lots=-500, trust_lots=-100, dealer_lots=0, total_lots=-600),
        DailyChipsRecord(date="2026-11-26", foreign_lots=2000, trust_lots=-300, dealer_lots=100, total_lots=1800),
        rec,
    ]
    snap = build_chips_snapshot("2330", "TW", history)
    assert snap is not None
    assert snap.foreign_5d_lots == 12000
    assert snap.foreign_streak_days == 2
    assert snap.trust_streak_days == -3


def test_tpex_openapi_and_rwd_chips_parsers():
    openapi_sample = [
        {
            "Date": "1151127",
            "SecuritiesCompanyCode": "8069",
            "ForeignInvestorsTotalDifference": "1,200,000",
            "SecuritiesInvestmentTrustDifference": "300,000",
            "DealersDifference": "-100,000",
            "TotalDifference": "1,400,000",
        }
    ]
    dt, parsed_oa = parse_tpex_insti_payload(openapi_sample, "2026-11-27")
    assert dt == "2026-11-27"
    assert parsed_oa["8069"].foreign_lots == 1200
    assert parsed_oa["8069"].total_lots == 1400

    rwd_sample = {
        "tables": [
            {
                "date": "2026/11/27",
                "fields": ["代號", "名稱", "外資及陸資-買賣超股數", "投信-買賣超股數", "自營商-買賣超股數", "三大法人買賣超股數合計"],
                "data": [["8069", "元太", "-500,000", "200,000", "50,000", "-250,000"]],
            }
        ]
    }
    dt2, parsed_rwd = parse_tpex_insti_payload(rwd_sample, "2026-11-27")
    assert dt2 == "2026-11-27"
    assert parsed_rwd["8069"].foreign_lots == -500
    assert parsed_rwd["8069"].total_lots == -250


def test_data_gate_blocks_stale_price_d01():
    item = WatchlistItem(code="2330", name="台積電", market="TW")
    stale_df = _make_df(periods=70, end_date="2026-11-01")
    res = verify_input_data(
        item=item,
        price_df=stale_df,
        source_healths=[SourceHealth(source_name="price:2330.TW", ok=True, record_count=70)],
        reference_date=datetime.date(2026, 11, 29),
        max_lag_calendar_days=6,
    )
    assert res.passed is False
    assert any("D01" in e for e in res.blocking_errors)


def test_data_gate_blocks_invalid_ohlcv_d02():
    item = WatchlistItem(code="2330", name="台積電", market="TW")
    bad_df = _make_df(periods=70, end_date="2026-11-27")
    bad_df.iloc[-1, bad_df.columns.get_loc("High")] = 50.0
    res = verify_input_data(
        item=item,
        price_df=bad_df,
        source_healths=[SourceHealth(source_name="price:2330.TW", ok=True, record_count=70)],
        reference_date=datetime.date(2026, 11, 29),
    )
    assert res.passed is False
    assert any("D02" in e for e in res.blocking_errors)


def test_data_gate_warns_young_stock_d03_and_source_failure_d05():
    item = WatchlistItem(code="8069", name="元太", market="TWO")
    young_df = _make_df(periods=35, end_date="2026-11-27")
    res = verify_input_data(
        item=item,
        price_df=young_df,
        source_healths=[
            SourceHealth(source_name="price:8069.TWO", ok=True, record_count=35),
            SourceHealth(source_name="mops:TWO", ok=False, error="HTTP 503"),
        ],
        reference_date=datetime.date(2026, 11, 29),
    )
    assert res.passed is True
    assert any("D03" in w for w in res.warnings)
    assert any("D05" in w for w in res.warnings)


def test_architecture_c01_engines_have_no_network_imports():
    forbidden = {"requests", "yfinance", "openai", "feedparser", "urllib"}
    engines_dir = Path(__file__).resolve().parents[1] / "src" / "radar" / "engines"
    for py_file in engines_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in forbidden, f"C01 違規：{py_file.name} 禁止匯入 {top}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in forbidden, f"C01 違規：{py_file.name} 禁止匯入 {top}"


def test_local_disk_cache_roundtrip(tmp_path):
    cache = LocalDiskCache(tmp_path)
    cache.set("sample_key", {"a": 1, "b": "台積電"})
    assert cache.get("sample_key", ttl_minutes=60) == {"a": 1, "b": "台積電"}
