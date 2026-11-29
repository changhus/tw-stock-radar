from __future__ import annotations
import re
from typing import Any, Optional
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session
from radar.schemas import MarketType, SecurityCategoryType, SecurityInfo, WatchlistItem

TWSE_DAILY_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TWSE_COMPANIES_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
TPEX_DAILY_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
TPEX_COMPANIES_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"

TW_INDUSTRY_CODE_MAP: dict[str, str] = {
    "01": "水泥工業",
    "02": "食品工業",
    "03": "塑膠工業",
    "04": "紡織纖維",
    "05": "電機機械",
    "06": "電器電纜",
    "08": "玻璃陶瓷",
    "09": "造紙工業",
    "10": "鋼鐵工業",
    "11": "橡膠工業",
    "12": "汽車工業",
    "14": "建材營造",
    "15": "航運業",
    "16": "觀光餐旅",
    "17": "金融保險業",
    "18": "貿易百貨",
    "20": "其他業",
    "21": "化學工業",
    "22": "生技醫療業",
    "23": "油電燃氣業",
    "24": "半導體業",
    "25": "電腦及週邊設備業",
    "26": "光電業",
    "27": "通信網路業",
    "28": "電子零組件業",
    "29": "電子通路業",
    "30": "資訊服務業",
    "31": "其他電子業",
    "32": "文化創意業",
    "33": "農業科技業",
    "34": "電子商務",
    "35": "綠能環保",
    "36": "數位雲端",
    "37": "運動休閒",
    "38": "居家生活",
}

BUILTIN_FALLBACK_REGISTRY: dict[str, dict[str, str]] = {
    "2330": {"name": "台積電", "market": "TW", "industry": "半導體業"},
    "0050": {"name": "元大台灣50", "market": "TW", "industry": "ETF"},
    "0051": {"name": "元大中型100", "market": "TW", "industry": "ETF"},
    "0056": {"name": "元大高股息", "market": "TW", "industry": "ETF"},
    "00878": {"name": "國泰永續高股息", "market": "TW", "industry": "ETF"},
    "00919": {"name": "群益台灣精選高息", "market": "TW", "industry": "ETF"},
    "00981A": {"name": "主動統一台股增長", "market": "TW", "industry": "ETF"},
    "2308": {"name": "台達電", "market": "TW", "industry": "電子零組件業"},
    "2317": {"name": "鴻海", "market": "TW", "industry": "其他電子業"},
    "2303": {"name": "聯電", "market": "TW", "industry": "半導體業"},
    "2412": {"name": "中華電", "market": "TW", "industry": "通信網路業"},
    "2454": {"name": "聯發科", "market": "TW", "industry": "半導體業"},
    "2603": {"name": "長榮", "market": "TW", "industry": "航運業"},
    "6669": {"name": "緯穎", "market": "TW", "industry": "電腦及週邊設備業"},
    "8069": {"name": "元太", "market": "TWO", "industry": "光電業"},
    "6263": {"name": "普萊德", "market": "TWO", "industry": "通信網路業"},
    "7717": {"name": "萊德光電-KY", "market": "TWO", "industry": "光電業"},
}

_BOND_ETF_RE = re.compile(r"^00\d+B$", re.IGNORECASE)
_LEGAL_NAME_RE = re.compile(r"(股份有限公司|\(股\)公司|（股）公司|有限公司)$")
_FOREIGN_PREFIX_RE = re.compile(r"^(英屬開曼群島商|開曼群島商|英屬維京群島商|薩摩亞商|百慕達商|美商|日商|新加坡商)")


def infer_security_type(code: str) -> SecurityCategoryType:
    c = (code or "").strip().upper()
    if _BOND_ETF_RE.match(c):
        return "bond_etf"
    if c.startswith("00"):
        return "etf"
    return "stock"


def is_verbose_legal_name(name: str) -> bool:
    return bool(_LEGAL_NAME_RE.search((name or "").strip()))


def clean_short_name(name: str) -> str:
    text = (name or "").strip()
    if not text:
        return ""
    if is_verbose_legal_name(text):
        text = _FOREIGN_PREFIX_RE.sub("", text)
        text = _LEGAL_NAME_RE.sub("", text)
    return text.strip()


def resolve_industry_name(raw_industry: str, code: str) -> str:
    val = (raw_industry or "").strip()
    if not val:
        return "ETF" if code.startswith("00") else ""
    if val in TW_INDUSTRY_CODE_MAP:
        return TW_INDUSTRY_CODE_MAP[val]
    if val.isdigit() and val.zfill(2) in TW_INDUSTRY_CODE_MAP:
        return TW_INDUSTRY_CODE_MAP[val.zfill(2)]
    return val


def _pick_best_short_name(existing_name: str, candidate_short: str, candidate_legal: str, code: str) -> str:
    """永遠優先保留官方簡稱（絕不用冗長法人全銜覆蓋簡稱）。"""
    c_short = (candidate_short or "").strip()
    if c_short and c_short.upper() != code and not is_verbose_legal_name(c_short):
        return c_short
    ex = (existing_name or "").strip()
    if ex and ex.upper() != code and not is_verbose_legal_name(ex):
        return ex
    cleaned_legal = clean_short_name(candidate_legal or c_short)
    if cleaned_legal and cleaned_legal.upper() != code:
        return cleaned_legal
    return ex or code


def parse_registry_payloads(
    twse_daily: list[dict[str, Any]],
    twse_companies: list[dict[str, Any]],
    tpex_daily: list[dict[str, Any]],
    tpex_companies: list[dict[str, Any]],
) -> dict[str, SecurityInfo]:
    """純函式合併上市＋上櫃每日行情與公司基本資料，確保輸出簡潔官方簡稱與正確市場別。"""
    entries: dict[str, SecurityInfo] = {}

    for code, meta in BUILTIN_FALLBACK_REGISTRY.items():
        entries[code] = SecurityInfo(
            code=code,
            name=meta["name"],
            market="TWO" if meta["market"] == "TWO" else "TW",
            industry=meta.get("industry", ""),
            security_type=infer_security_type(code),
        )

    # 1. 上市每日行情（Name 為官方簡稱，涵蓋股票 + 全上市 ETF）
    for row in twse_daily:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): str(v).strip() for k, v in row.items() if v is not None}
        code = (cleaned.get("Code") or cleaned.get("證券代號") or "").upper()
        name = cleaned.get("Name") or cleaned.get("證券名稱") or ""
        if not code or not name:
            continue
        existing = entries.get(code)
        entries[code] = SecurityInfo(
            code=code,
            name=_pick_best_short_name(existing.name if existing else "", name, "", code),
            market="TW",
            industry=(existing.industry if existing else "") or ("ETF" if code.startswith("00") else ""),
            security_type=infer_security_type(code),
        )

    # 2. 上市公司基本資料（主要補齊官方中文產業別；僅在有「公司簡稱」時更新簡稱）
    for row in twse_companies:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): str(v).strip() for k, v in row.items() if v is not None}
        code = (cleaned.get("公司代號") or "").upper()
        if not code:
            continue
        short_name = cleaned.get("公司簡稱") or ""
        legal_name = cleaned.get("公司名稱") or ""
        ind = resolve_industry_name(cleaned.get("產業別") or "", code)
        existing = entries.get(code)
        entries[code] = SecurityInfo(
            code=code,
            name=_pick_best_short_name(existing.name if existing else "", short_name, legal_name, code),
            market="TW",
            industry=ind or (existing.industry if existing else ""),
            security_type=infer_security_type(code),
        )

    # 3. 上櫃每日行情（CompanyName 為官方簡稱，如 普萊德、萊德光電-KY、元太）
    for row in tpex_daily:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): str(v).strip() for k, v in row.items() if v is not None}
        code = (cleaned.get("SecuritiesCompanyCode") or cleaned.get("代號") or "").upper()
        name = cleaned.get("CompanyName") or cleaned.get("名稱") or ""
        if not code or not name:
            continue
        existing = entries.get(code)
        entries[code] = SecurityInfo(
            code=code,
            name=_pick_best_short_name(existing.name if existing else "", name, "", code),
            market="TWO",
            industry=(existing.industry if existing else "") or ("ETF" if code.startswith("00") else ""),
            security_type=infer_security_type(code),
        )

    # 4. 上櫃公司基本資料（補齊產業別；嚴禁以冗長公司全名蓋掉步驟 3 的簡稱）
    for row in tpex_companies:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): str(v).strip() for k, v in row.items() if v is not None}
        code = (cleaned.get("公司代號") or cleaned.get("SecuritiesCompanyCode") or "").upper()
        if not code:
            continue
        short_name = cleaned.get("公司簡稱") or ""
        legal_name = cleaned.get("公司名稱") or cleaned.get("CompanyName") or ""
        ind = resolve_industry_name(cleaned.get("產業別") or "", code)
        existing = entries.get(code)
        entries[code] = SecurityInfo(
            code=code,
            name=_pick_best_short_name(existing.name if existing else "", short_name, legal_name, code),
            market="TWO",
            industry=ind or (existing.industry if existing else ""),
            security_type=infer_security_type(code),
        )

    return entries


class SecurityRegistry:
    """全台股官方代碼、簡稱、市場別 (TW/TWO) 與中文產業主檔（24 小時本機快取）。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        timeout_sec: int = 15,
        ttl_minutes: int = 1440,
    ) -> None:
        self.cache = cache
        self.timeout_sec = timeout_sec
        self.ttl_minutes = ttl_minutes
        self._entries: Optional[dict[str, SecurityInfo]] = None

    def _safe_get_json_list(self, session, url: str) -> list[dict[str, Any]]:
        try:
            resp = session.get(url, timeout=self.timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def ensure_loaded(self, force_refresh: bool = False) -> dict[str, SecurityInfo]:
        if self._entries is not None and not force_refresh:
            return self._entries

        # v2 cache key：自動淘汰舊版含冗長公司全名的快取
        cache_key = "tw_security_registry_v2"
        if not force_refresh and self.cache is not None:
            cached = self.cache.get(cache_key, ttl_minutes=self.ttl_minutes)
            if isinstance(cached, dict) and len(cached) > 50:
                self._entries = {k: SecurityInfo(**v) for k, v in cached.items()}
                return self._entries

        session = create_tw_session()
        twse_daily = self._safe_get_json_list(session, TWSE_DAILY_URL)
        twse_comp = self._safe_get_json_list(session, TWSE_COMPANIES_URL)
        tpex_daily = self._safe_get_json_list(session, TPEX_DAILY_URL)
        tpex_comp = self._safe_get_json_list(session, TPEX_COMPANIES_URL)

        entries = parse_registry_payloads(twse_daily, twse_comp, tpex_daily, tpex_comp)
        self._entries = entries

        if self.cache is not None and len(entries) > 50:
            self.cache.set(cache_key, {k: v.model_dump() for k, v in entries.items()})
        return entries

    def lookup(self, code: str) -> Optional[SecurityInfo]:
        clean_code = (code or "").strip().upper().removesuffix(".TWO").removesuffix(".TW")
        return self.ensure_loaded().get(clean_code)

    def name_map(self) -> dict[str, str]:
        return {code: info.name for code, info in self.ensure_loaded().items()}

    def compact_directory(self) -> dict[str, list[str]]:
        """供 HTML 內嵌之輕量全台股字典 {code: [簡稱, 市場, 稅別]}，離線靜態頁也能自動查名稱。"""
        return {
            code: [info.name, info.market, info.security_type]
            for code, info in self.ensure_loaded().items()
        }

    def reconcile_watchlist(
        self,
        items: list[WatchlistItem],
    ) -> tuple[list[WatchlistItem], list[str]]:
        entries = self.ensure_loaded()
        fixed: list[WatchlistItem] = []
        notes: list[str] = []

        for it in items:
            code = it.code.strip().upper()
            info = entries.get(code)
            if info is None:
                fixed.append(it)
                continue

            new_name = it.name
            new_market: MarketType = it.market
            changes: list[str] = []

            if (
                not it.name.strip()
                or it.name.strip().upper() == code
                or is_verbose_legal_name(it.name)
                or it.name.strip() != info.name
            ):
                new_name = info.name
                changes.append(f"名稱 {it.name!r} -> {info.name!r}")

            if it.market != info.market:
                new_market = info.market
                changes.append(f"市場 {it.market} -> {info.market}")

            if changes:
                notes.append(f"{code} 自動校正：{', '.join(changes)}")
                fixed.append(it.model_copy(update={"name": new_name, "market": new_market}))
            else:
                fixed.append(it)

        return fixed, notes
