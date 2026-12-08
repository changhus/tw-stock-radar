"""全市場融資融券總量抓取器（馬克羊心法「波波操」市場閘門的資料來源）。

資料源：FinMind ``TaiwanStockTotalMarginPurchaseShortSale``（免費層級，無需 token），
以 ``date`` 區分三列：``MarginPurchaseMoney``（上市融資餘額「金額」，元）、
``MarginPurchase``（上市融資餘額，張）、``ShortSale``（上市融券餘額，張）。
2026-12-07 驗證：MarginPurchaseMoney TodayBalance=427,640,528,000 元，
與公開報導之上市融資餘額 4,276.4 億元一致。

注意：本資料源只有總量，沒有「大盤融資維持率」——證交所未每日公布全市場
整戶維持率，FinMind 的 ``TaiwanTotalExchangeMarginMaintenance`` 需付費層級
（免費呼叫回 400）。維持率改由 engines/ma_xinfa.py 以公開資料估算
（TWSE MI_MARGN 每檔融資餘額張數 × 收盤價 ÷ 本表融資餘額金額），
並在程式與顯示上明確標示為估算值。

快取策略：與 options_pcr.py 相同，本機增量快取（``LocalDiskCache``，
key=``margin_market_total_v1``），只存已解析的日彙總，每次只補抓缺口區間；
抓取失敗時回傳既有快取（若有）並在 health 註明，絕不編數字。
"""
from __future__ import annotations

import datetime
from typing import Any, Optional

import requests

from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session
from radar.schemas import MarketMarginDaily, SourceHealth

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
FINMIND_DATASET = "TaiwanStockTotalMarginPurchaseShortSale"
CACHE_KEY = "margin_market_total_v1"
# 單次 FinMind 查詢的日期跨度上限（總量表每天僅 3 列，180 天綽綽有餘）。
FETCH_CHUNK_DAYS = 180

# FinMind name 欄位 → MarketMarginDaily 欄位
_NAME_FIELD_MAP = {
    "MarginPurchaseMoney": "margin_money_balance",
    "MarginPurchase": "margin_lots_balance",
    "ShortSale": "short_lots_balance",
}


def _to_int(val: Any) -> Optional[int]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(float(str(val).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None


def parse_total_margin_rows(rows: list[dict[str, Any]]) -> dict[str, MarketMarginDaily]:
    """將 FinMind 總量表原始列彙總為 {date: MarketMarginDaily}。"""
    out: dict[str, MarketMarginDaily] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        date = str(row.get("date") or "")[:10]
        field = _NAME_FIELD_MAP.get(str(row.get("name") or "").strip())
        if not date or field is None:
            continue
        val = _to_int(row.get("TodayBalance"))
        if val is None:
            continue
        rec = out.setdefault(date, MarketMarginDaily(date=date))
        setattr(rec, field, val)
    return out


def _fetch_window(
    session: requests.Session,
    start_date: datetime.date,
    end_date: datetime.date,
) -> list[dict[str, Any]]:
    """單一區間的 FinMind 查詢（內部使用；呼叫端負責切窗）。"""
    params = {
        "dataset": FINMIND_DATASET,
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


def fetch_total_margin_money(
    cache: LocalDiskCache,
    start_date: datetime.date,
    end_date: datetime.date,
    session: Optional[requests.Session] = None,
    force_refresh: bool = False,
) -> tuple[list[MarketMarginDaily], SourceHealth]:
    """抓取全市場融資融券總量日資料（增量快取；回傳依日期排序的紀錄與來源健康度）。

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
                for date, rec in parse_total_margin_rows(rows).items():
                    cached[date] = rec.model_dump()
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
    records: list[MarketMarginDaily] = []
    for date in sorted(in_range):
        try:
            records.append(MarketMarginDaily(**in_range[date]))
        except Exception:
            continue
    if records:
        return records, SourceHealth(
            source_name="margin_market:finmind-total",
            ok=not errors,
            record_count=len(records),
            error="；".join(errors) if errors else None,
        )
    return records, SourceHealth(
        source_name="margin_market:finmind-total",
        ok=False,
        record_count=0,
        error="；".join(errors) if errors else "FinMind 全市場融資融券總量資料為空",
    )
