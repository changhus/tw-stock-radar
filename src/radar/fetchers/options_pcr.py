"""TAIFEX 台指選 Put/Call 比抓取器。

資料源：FinMind ``TaiwanOptionDaily``（data_id=``TXO``），免 token 即可呼叫。
以 ``date`` 彙總全部履約價／到期日／交易時段（日盤 position＋夜盤 after_market）
的 Put／Call 成交量與未平倉量，與期交所公布之成交量比一致
（2026-12-01 驗證：1.1584＝115.84%；2026-12-02：0.9732＝97.32%）。

主指標為成交量比（volume PCR）；未平倉量比僅供參考顯示——週三週選結算前後
未平倉量比波動較大，不宜作主判斷。

快取策略：本機增量快取（``LocalDiskCache``，key=``options_pcr_daily_v1``），
只存「已彙總的日資料」（非原始逐筆列），每次只補抓快取缺口的日期區間；
每日排程通常只需補 1–2 個交易日。
"""
from __future__ import annotations

import datetime
from typing import Any, Optional

import requests

from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session
from radar.schemas import PcrDailyRecord, SourceHealth

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
FINMIND_DATASET = "TaiwanOptionDaily"
FINMIND_DATA_ID = "TXO"
CACHE_KEY = "options_pcr_daily_v1"
# 單次 FinMind 查詢的日期跨度上限（避免單一回應過大；6 個月約 40–67 萬列仍可正常回傳）。
FETCH_CHUNK_DAYS = 180


def _aggregate_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """將 FinMind 原始列彙總為 {date: {put_volume, call_volume, put_oi, call_oi}}。"""
    daily: dict[str, dict[str, int]] = {}
    for row in rows:
        date = str(row.get("date") or "")[:10]
        if not date:
            continue
        bucket = daily.setdefault(
            date, {"put_volume": 0, "call_volume": 0, "put_oi": 0, "call_oi": 0}
        )
        try:
            volume = float(row.get("volume") or 0)
            oi = float(row.get("open_interest") or 0)
        except (TypeError, ValueError):
            continue
        if str(row.get("call_put")) == "put":
            bucket["put_volume"] += int(volume)
            bucket["put_oi"] += int(oi)
        elif str(row.get("call_put")) == "call":
            bucket["call_volume"] += int(volume)
            bucket["call_oi"] += int(oi)
    return daily


def _to_records(daily: dict[str, dict[str, int]]) -> list[PcrDailyRecord]:
    """日彙總轉為 PcrDailyRecord 並補算成交量 PCR 5 日均（交易日基準）。"""
    records: list[PcrDailyRecord] = []
    for date in sorted(daily):
        b = daily[date]
        vol_pcr = (
            b["put_volume"] / b["call_volume"] if b["call_volume"] > 0 else None
        )
        oi_pcr = b["put_oi"] / b["call_oi"] if b["call_oi"] > 0 else None
        records.append(
            PcrDailyRecord(
                date=date,
                put_volume=b["put_volume"],
                call_volume=b["call_volume"],
                volume_pcr=round(vol_pcr, 4) if vol_pcr is not None else None,
                put_oi=b["put_oi"],
                call_oi=b["call_oi"],
                oi_pcr=round(oi_pcr, 4) if oi_pcr is not None else None,
            )
        )
    for idx in range(4, len(records)):
        window = [r.volume_pcr for r in records[idx - 4 : idx + 1]]
        if all(v is not None for v in window):
            records[idx].volume_pcr_ma5 = round(
                sum(window) / 5, 4  # type: ignore[arg-type]
            )
    return records


def _fetch_window(
    session: requests.Session,
    start_date: datetime.date,
    end_date: datetime.date,
) -> list[dict[str, Any]]:
    """單一區間的 FinMind 查詢（內部使用；呼叫端負責切窗）。"""
    params = {
        "dataset": FINMIND_DATASET,
        "data_id": FINMIND_DATA_ID,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }
    resp = session.get(FINMIND_URL, params=params, timeout=180)
    resp.raise_for_status()
    payload = resp.json()
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise ValueError(f"FinMind 回應異常：{str(payload)[:200]}")
    return rows


def fetch_pcr_daily(
    cache: LocalDiskCache,
    start_date: datetime.date,
    end_date: datetime.date,
    session: Optional[requests.Session] = None,
    force_refresh: bool = False,
) -> tuple[list[PcrDailyRecord], SourceHealth]:
    """抓取台指選每日 PCR（增量快取；回傳已算好 5 日均的紀錄與來源健康度）。

    - 快取命中時只補抓缺口區間；``force_refresh=True`` 時重抓整個區間。
    - 任一區間抓取失敗時回傳既有快取（若有）並在 health 註明，絕不編數字。
    """
    sess = session or create_tw_session()
    cached = {} if force_refresh else (cache.get(CACHE_KEY, ttl_minutes=None) or {})
    if not isinstance(cached, dict):
        cached = {}
    cached_dates = sorted(cached.keys())

    gaps: list[tuple[datetime.date, datetime.date]] = []
    if not cached_dates:
        gaps.append((start_date, end_date))
    else:
        first_cached = datetime.date.fromisoformat(cached_dates[0])
        last_cached = datetime.date.fromisoformat(cached_dates[-1])
        if start_date < first_cached:
            gaps.append((start_date, first_cached - datetime.timedelta(days=1)))
        if end_date > last_cached:
            gaps.append((last_cached + datetime.timedelta(days=1), end_date))

    errors: list[str] = []
    for gap_start, gap_end in gaps:
        cursor = gap_start
        while cursor <= gap_end:
            chunk_end = min(
                cursor + datetime.timedelta(days=FETCH_CHUNK_DAYS - 1), gap_end
            )
            try:
                rows = _fetch_window(sess, cursor, chunk_end)
                for date, bucket in _aggregate_rows(rows).items():
                    cached[date] = bucket
            except Exception as exc:  # noqa: BLE001 - 抓取失敗降級為快取
                errors.append(f"{cursor}..{chunk_end}: {exc}")
                break
            cursor = chunk_end + datetime.timedelta(days=1)

    in_range = {
        d: b
        for d, b in cached.items()
        if start_date.isoformat() <= d <= end_date.isoformat()
    }
    if in_range:
        cache.set(CACHE_KEY, cached)
    records = _to_records(in_range)
    if records:
        return records, SourceHealth(
            source_name="options_pcr:finmind-txo",
            ok=not errors,
            record_count=len(records),
            error="；".join(errors) if errors else None,
        )
    return records, SourceHealth(
        source_name="options_pcr:finmind-txo",
        ok=False,
        record_count=0,
        error="；".join(errors) if errors else "FinMind 台指選資料為空",
    )
