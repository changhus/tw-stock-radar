from __future__ import annotations
from typing import Any, Optional
import requests
from radar.fetchers.cache import LocalDiskCache
from radar.schemas import MarketType, MopsRecord, NewsItem, SourceHealth

TWSE_MOPS_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap04_L"
TPEX_MOPS_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O"


def normalize_mops_row(raw: dict[str, Any], market: MarketType, seq: int = 1) -> Optional[MopsRecord]:
    """強制去除欄位名頭尾空白（修正證交所 '主旨 ' 地雷）並統一上市／上櫃欄位。"""
    cleaned = {
        str(k).strip(): (str(v).strip() if v is not None else "")
        for k, v in raw.items()
    }
    code = cleaned.get("公司代號") or cleaned.get("SecuritiesCompanyCode") or ""
    name = cleaned.get("公司名稱") or cleaned.get("CompanyName") or ""
    subject = cleaned.get("主旨") or cleaned.get("Subject") or ""
    announce_date = cleaned.get("發言日期") or cleaned.get("Date") or cleaned.get("出表日期") or ""
    announce_time = cleaned.get("發言時間") or ""

    if not code or not subject:
        return None

    return MopsRecord(
        news_id=f"MOPS_{seq:02d}",
        code=code,
        company_name=name,
        market=market,
        announce_date=announce_date,
        announce_time=announce_time,
        subject=subject,
    )


def mops_to_news_items(records: list[MopsRecord]) -> list[NewsItem]:
    items: list[NewsItem] = []
    for idx, rec in enumerate(records, start=1):
        ts = f"{rec.announce_date} {rec.announce_time}".strip()
        items.append(
            NewsItem(
                news_id=f"MOPS_{idx:02d}",
                source=f"官方重訊({rec.market})",
                published_at=ts,
                title=rec.subject,
                is_official=True,
            )
        )
    return items


class MopsFetcher:
    """上市與上櫃官方重大訊息批次抓取器（實作 D06 單次抓取記憶體索引與本機快取）。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        timeout_sec: int = 15,
        ttl_minutes: int = 60,
    ) -> None:
        self.cache = cache
        self.timeout_sec = timeout_sec
        self.ttl_minutes = ttl_minutes
        self._market_index: dict[MarketType, dict[str, list[MopsRecord]]] = {}
        self._market_health: dict[MarketType, SourceHealth] = {}

    def _load_market(self, market: MarketType) -> None:
        if market in self._market_index:
            return

        url = TWSE_MOPS_URL if market == "TW" else TPEX_MOPS_URL
        cache_key = f"mops_{market}"
        source_name = f"mops:{market}"

        raw_list: Optional[list[dict[str, Any]]] = None
        from_cache = False

        if self.cache is not None:
            cached = self.cache.get(cache_key, ttl_minutes=self.ttl_minutes)
            if isinstance(cached, list):
                raw_list = cached
                from_cache = True

        if raw_list is None:
            try:
                resp = requests.get(
                    url,
                    timeout=self.timeout_sec,
                    headers={"User-Agent": "Mozilla/5.0 TWStockRadar/2.0"},
                )
                resp.raise_for_status()
                data = resp.json()
                if not isinstance(data, list):
                    raise ValueError(f"非預期回應格式: {type(data).__name__}")
                raw_list = data
                if self.cache is not None:
                    self.cache.set(cache_key, raw_list)
            except Exception as exc:
                self._market_index[market] = {}
                self._market_health[market] = SourceHealth(
                    source_name=source_name,
                    ok=False,
                    record_count=0,
                    from_cache=False,
                    error=str(exc),
                )
                return

        grouped: dict[str, list[MopsRecord]] = {}
        valid_count = 0
        for row in raw_list:
            if not isinstance(row, dict):
                continue
            rec = normalize_mops_row(row, market=market)
            if rec is None:
                continue
            valid_count += 1
            grouped.setdefault(rec.code, []).append(rec)

        self._market_index[market] = grouped
        self._market_health[market] = SourceHealth(
            source_name=source_name,
            ok=True,
            record_count=valid_count,
            from_cache=from_cache,
        )

    def get_for_stock(
        self,
        code: str,
        market: MarketType,
        limit: int = 5,
    ) -> tuple[list[MopsRecord], SourceHealth]:
        self._load_market(market)
        records = self._market_index.get(market, {}).get(code, [])[:limit]
        renumbered = [
            rec.model_copy(update={"news_id": f"MOPS_{idx:02d}"})
            for idx, rec in enumerate(records, start=1)
        ]
        return renumbered, self._market_health[market]
