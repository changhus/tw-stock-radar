"""Tests for Taiwan 17:00 institutional (三大法人) release schedule & cache invalidation."""
from __future__ import annotations

import datetime
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.chips import (
    ChipsFetcher,
    _TAIPEI_TZ,
    _institutional_release_min_mtime,
)


def _set_mtime(path: Path, dt: datetime.datetime) -> None:
    ts = dt.timestamp()
    os.utime(path, (ts, ts))


def test_release_min_mtime_respects_trading_day_1700_boundary() -> None:
    # Trading day (Mon 2026-12-14) before 17:00 -> None
    t_before = datetime.datetime(2026, 12, 14, 16, 59, tzinfo=_TAIPEI_TZ)
    assert _institutional_release_min_mtime(t_before) is None

    # Trading day at/after 17:00 -> exact 17:00:00 +08:00 timestamp
    t_after = datetime.datetime(2026, 12, 14, 17, 17, tzinfo=_TAIPEI_TZ)
    expected = datetime.datetime(2026, 12, 14, 17, 0, 0, tzinfo=_TAIPEI_TZ).timestamp()
    assert _institutional_release_min_mtime(t_after) == expected

    # Weekend (Sun 2026-12-13 18:00) -> None
    t_weekend = datetime.datetime(2026, 12, 13, 18, 0, tzinfo=_TAIPEI_TZ)
    assert _institutional_release_min_mtime(t_weekend) is None

    # Holiday (2026-05-01 Labor Day 18:00) -> None
    t_holiday = datetime.datetime(2026, 5, 1, 18, 0, tzinfo=_TAIPEI_TZ)
    assert _institutional_release_min_mtime(t_holiday) is None


def test_chips_fetcher_invalidates_pre_1700_caches_after_1700(tmp_path: Path) -> None:
    cache = LocalDiskCache(tmp_path)
    day = datetime.date(2026, 12, 14)  # Monday trading day
    t_1630 = datetime.datetime(2026, 12, 14, 16, 30, tzinfo=_TAIPEI_TZ)
    t_1705 = datetime.datetime(2026, 12, 14, 17, 5, tzinfo=_TAIPEI_TZ)
    t_1717 = datetime.datetime(2026, 12, 14, 17, 17, tzinfo=_TAIPEI_TZ)

    # Seed pre-17:00 cache for TWSE T86 and FinMind 1y
    old_t86 = {
        "stat": "OK",
        "date": "20261214",
        "fields": ["證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "自營商買賣超股數", "三大法人買賣超股數"],
        "data": [["2330", "1,000", "0", "0", "1,000"]],
    }
    p_tw = cache.set("chips_TW_20261214", old_t86)
    _set_mtime(p_tw, t_1630)

    old_fm = {
        "data": [{"date": "2026-12-11", "name": "Foreign_Investor", "buy": 2000, "sell": 0}]
    }
    p_fm = cache.set("chips_finmind_1y_2330_2026-12-14", old_fm)
    _set_mtime(p_fm, t_1630)

    fresh_t86 = {
        "stat": "OK",
        "date": "20261214",
        "fields": ["證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "自營商買賣超股數", "三大法人買賣超股數"],
        "data": [["2330", "50,000", "10,000", "5,000", "65,000"]],
    }
    fresh_fm = {
        "data": [
            {"date": "2026-12-11", "name": "Foreign_Investor", "buy": 2000, "sell": 0},
            {"date": "2026-12-14", "name": "Foreign_Investor", "buy": 50000, "sell": 0},
        ]
    }

    fetcher = ChipsFetcher(cache=cache)
    resp_tw = MagicMock()
    resp_tw.json.return_value = fresh_t86
    resp_tw.raise_for_status.return_value = None

    resp_fm = MagicMock()
    resp_fm.status_code = 200
    resp_fm.json.return_value = fresh_fm
    resp_fm.raise_for_status.return_value = None

    with (
        patch("radar.fetchers.chips._taipei_now", return_value=t_1717),
        patch("radar.fetchers.cache.time.time", return_value=t_1717.timestamp()),
        patch("radar.fetchers.chips.requests.get", side_effect=[resp_tw, resp_fm]) as mock_get,
    ):
        parsed_tw, from_cache = fetcher._fetch_twse_day(day)
        assert from_cache is False
        assert parsed_tw["2330"].total_lots == 65

        fm_recs = fetcher._fetch_finmind_1y("2330")
        assert fm_recs[-1].date == "2026-12-14"
        assert fm_recs[-1].foreign_lots == 50
        assert mock_get.call_count == 2

    # Post-17:00 cache written at 17:05 MUST be reused at 17:17 (no extra HTTP calls)
    _set_mtime(p_tw, t_1705)
    with (
        patch("radar.fetchers.chips._taipei_now", return_value=t_1717),
        patch("radar.fetchers.cache.time.time", return_value=t_1717.timestamp()),
        patch("radar.fetchers.chips.requests.get") as mock_get_hit,
    ):
        parsed_hit, from_cache_hit = fetcher._fetch_twse_day(day)
        assert from_cache_hit is True
        assert parsed_hit["2330"].total_lots == 65
        mock_get_hit.assert_not_called()
