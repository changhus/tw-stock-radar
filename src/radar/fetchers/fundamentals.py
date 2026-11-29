from __future__ import annotations
from typing import Any, Optional
import requests
from radar.fetchers.cache import LocalDiskCache
from radar.schemas import MarketType, MonthlyRevenueSnapshot, SourceHealth

TWSE_REV_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap05_L"
TPEX_REV_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"


def _parse_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    text = str(val).strip().replace(",", "").replace("%", "")
    if text in ("", "-", "--", "N/A", "nan", "NaN", "null", "None"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def normalize_revenue_row(raw: dict[str, Any], market: MarketType) -> Optional[MonthlyRevenueSnapshot]:
    cleaned = {
        str(k).strip(): (str(v).strip() if v is not None else "")
        for k, v in raw.items()
    }
    code = cleaned.get("公司代號") or cleaned.get("SecuritiesCompanyCode") or ""
    if not code:
        return None

    name = cleaned.get("公司名稱") or cleaned.get("CompanyName") or ""
    year_month = cleaned.get("資料年月") or cleaned.get("YearMonth") or ""

    rev_k = _parse_float(cleaned.get("營業收入-當月營收"))
    mom_pct = _parse_float(cleaned.get("營業收入-上月比較增減(%)"))
    yoy_pct = _parse_float(cleaned.get("營業收入-去年同月增減(%)"))
    cum_rev_k = _parse_float(cleaned.get("累計營業收入-當月累計營收"))
    cum_yoy_pct = _parse_float(cleaned.get("累計營業收入-前期比較增減(%)"))

    return MonthlyRevenueSnapshot(
        code=code,
        company_name=name,
        market=market,
        year_month=year_month,
        revenue_k=round(rev_k, 2) if rev_k is not None else None,
        mom_pct=round(mom_pct, 2) if mom_pct is not None else None,
        yoy_pct=round(yoy_pct, 2) if yoy_pct is not None else None,
        cum_revenue_k=round(cum_rev_k, 2) if cum_rev_k is not None else None,
        cum_yoy_pct=round(cum_yoy_pct, 2) if cum_yoy_pct is not None else None,
    )


class RevenueFetcher:
    """上市與上櫃月營收批次抓取器（單次抓取 + 本機快取）。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        timeout_sec: int = 15,
        ttl_minutes: int = 180,
    ) -> None:
        self.cache = cache
        self.timeout_sec = timeout_sec
        self.ttl_minutes = ttl_minutes
        self._market_index: dict[MarketType, dict[str, MonthlyRevenueSnapshot]] = {}
        self._market_health: dict[MarketType, SourceHealth] = {}

    def _load_market(self, market: MarketType) -> None:
        if market in self._market_index:
            return

        url = TWSE_REV_URL if market == "TW" else TPEX_REV_URL
        cache_key = f"monthly_rev_{market}"
        source_name = f"revenue:{market}"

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

        indexed: dict[str, MonthlyRevenueSnapshot] = {}
        for row in raw_list:
            if not isinstance(row, dict):
                continue
            snap = normalize_revenue_row(row, market=market)
            if snap is not None:
                indexed[snap.code] = snap

        self._market_index[market] = indexed
        self._market_health[market] = SourceHealth(
            source_name=source_name,
            ok=True,
            record_count=len(indexed),
            from_cache=from_cache,
        )

    def get_for_stock(
        self,
        code: str,
        market: MarketType,
    ) -> tuple[Optional[MonthlyRevenueSnapshot], SourceHealth]:
        self._load_market(market)
        return self._market_index.get(market, {}).get(code), self._market_health[market]
