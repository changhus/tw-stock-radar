from __future__ import annotations
import datetime
import re
from typing import Any, Optional
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session
from radar.schemas import MarketType, RegulatoryAlertItem

TWSE_RWD_PUNISH_URL = "https://www.twse.com.tw/rwd/zh/announcement/punish"
TWSE_OPENAPI_PUNISH_URL = "https://openapi.twse.com.tw/v1/announcement/punish"
TWSE_RWD_NOTICE_URL = "https://www.twse.com.tw/rwd/zh/announcement/notice"
TPEX_DISPOSAL_URL = "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information"
TPEX_WARNING_URL = "https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information"

# 排除 6 碼權證（如 030852、053761），保留 4 碼個股與 ETF（如 0050、00981A）
_NON_WARRANT_RE = re.compile(r"^(?:[1-9]\d{3}|00\d{2,4}[A-Z]?)$")


def parse_roc_date(raw: str) -> Optional[datetime.date]:
    """解析民國日期（1151127、115/11/24、115.11.27）或西元日期（20261127、2026-11-27）。"""
    txt = str(raw or "").strip()
    if not txt:
        return None
    m_roc = re.match(r"^(\d{3})[./-]?(\d{1,2})[./-]?(\d{1,2})$", txt)
    if m_roc:
        try:
            return datetime.date(int(m_roc.group(1)) + 1911, int(m_roc.group(2)), int(m_roc.group(3)))
        except ValueError:
            return None
    m_ad = re.match(r"^(\d{4})[./-]?(\d{1,2})[./-]?(\d{1,2})$", txt)
    if m_ad:
        try:
            return datetime.date(int(m_ad.group(1)), int(m_ad.group(2)), int(m_ad.group(3)))
        except ValueError:
            return None
    return None


def parse_disposal_period(raw_period: str) -> tuple[Optional[datetime.date], Optional[datetime.date]]:
    """解析處置起迄期間（例：115/11/24～115/11/30 或 1151127~1151203）。"""
    txt = str(raw_period or "").strip()
    parts = re.split(r"[～~\-－至]+", txt)
    if len(parts) >= 2:
        d1 = parse_roc_date(parts[0].strip())
        d2 = parse_roc_date(parts[1].strip())
        return d1, d2
    return None, None


def is_security_non_warrant(code: str) -> bool:
    return bool(_NON_WARRANT_RE.match(str(code or "").strip().upper()))


def _strip_html(val: Any) -> str:
    txt = str(val or "")
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = re.sub(r"\s+", " ", txt)
    return txt.strip()


def _to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if s in ("", "-", "--", "-----", "N/A", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _to_int(val: Any, default: int = 1) -> int:
    f = _to_float(val)
    return int(round(f)) if f is not None else default


def normalize_twse_rwd_punish(
    rows: list[list[Any]],
    ref_date: datetime.date,
) -> list[RegulatoryAlertItem]:
    """解析證交所 RWD 處置股清單，嚴格驗證處置迄日 >= ref_date 才標為現行有效處置股。"""
    items: list[RegulatoryAlertItem] = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 8:
            continue
        ann_d = parse_roc_date(str(row[1]))
        code = str(row[2] or "").strip().upper()
        name = str(row[3] or code).strip()
        cnt = _to_int(row[4], default=1)
        reason = _strip_html(row[5])
        period_raw = _strip_html(row[6])
        measures = _strip_html(row[7])
        if not code:
            continue
        d_start, d_end = parse_disposal_period(period_raw)
        is_active = (d_end is None) or (d_end >= ref_date)
        period_fmt = (
            f"{d_start.isoformat()} ~ {d_end.isoformat()}"
            if (d_start and d_end)
            else period_raw
        )
        items.append(
            RegulatoryAlertItem(
                code=code,
                name=name,
                market="TW",
                alert_type="disposal",
                announce_date=ann_d.isoformat() if ann_d else "",
                period=period_fmt,
                measures=measures,
                reason=reason,
                count=cnt,
                is_active=is_active,
            )
        )
    return items


def normalize_twse_openapi_punish(
    rows: list[dict[str, Any]],
    ref_date: datetime.date,
) -> list[RegulatoryAlertItem]:
    items: list[RegulatoryAlertItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("Code") or "").strip().upper()
        name = str(row.get("Name") or code).strip()
        if not code:
            continue
        ann_d = parse_roc_date(str(row.get("Date") or ""))
        period_raw = str(row.get("DispositionPeriod") or "").strip()
        d_start, d_end = parse_disposal_period(period_raw)
        is_active = (d_end is None) or (d_end >= ref_date)
        period_fmt = (
            f"{d_start.isoformat()} ~ {d_end.isoformat()}"
            if (d_start and d_end)
            else period_raw
        )
        items.append(
            RegulatoryAlertItem(
                code=code,
                name=name,
                market="TW",
                alert_type="disposal",
                announce_date=ann_d.isoformat() if ann_d else "",
                period=period_fmt,
                measures=str(row.get("DispositionMeasures") or "").strip(),
                reason=str(row.get("ReasonsOfDisposition") or "").strip(),
                count=_to_int(row.get("NumberOfAnnouncement"), default=1),
                is_active=is_active,
            )
        )
    return items


def normalize_tpex_disposal(
    rows: list[dict[str, Any]],
    ref_date: datetime.date,
) -> list[RegulatoryAlertItem]:
    items: list[RegulatoryAlertItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("SecuritiesCompanyCode") or "").strip().upper()
        name = str(row.get("CompanyName") or code).strip()
        if not code:
            continue
        ann_d = parse_roc_date(str(row.get("Date") or ""))
        period_raw = str(row.get("DispositionPeriod") or "").strip()
        d_start, d_end = parse_disposal_period(period_raw)
        is_active = (d_end is None) or (d_end >= ref_date)
        period_fmt = (
            f"{d_start.isoformat()} ~ {d_end.isoformat()}"
            if (d_start and d_end)
            else period_raw
        )
        cond_txt = str(row.get("DisposalCondition") or "")
        measures = "20分盤處置" if "二十分鐘" in cond_txt else ("5分盤處置" if "五分鐘" in cond_txt else "上櫃處置")
        items.append(
            RegulatoryAlertItem(
                code=code,
                name=name,
                market="TWO",
                alert_type="disposal",
                announce_date=ann_d.isoformat() if ann_d else "",
                period=period_fmt,
                measures=measures,
                reason=str(row.get("DispositionReasons") or "").strip(),
                count=1,
                is_active=is_active,
            )
        )
    return items


def normalize_twse_rwd_notice(rows: list[list[Any]]) -> list[RegulatoryAlertItem]:
    """解析證交所 RWD 注意股清單，僅保留最新一個公告交易日之紀錄。"""
    parsed: list[tuple[datetime.date, RegulatoryAlertItem]] = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 7:
            continue
        code = str(row[1] or "").strip().upper()
        name = str(row[2] or code).strip()
        ann_d = parse_roc_date(str(row[5] or ""))
        if not code or ann_d is None:
            continue
        parsed.append(
            (
                ann_d,
                RegulatoryAlertItem(
                    code=code,
                    name=name,
                    market="TW",
                    alert_type="notice",
                    announce_date=ann_d.isoformat(),
                    reason=_strip_html(row[4]),
                    count=_to_int(row[3], default=1),
                    close=_to_float(row[6]),
                    is_active=True,
                ),
            )
        )
    if not parsed:
        return []
    latest_d = max(d for d, _ in parsed)
    return [item for d, item in parsed if d == latest_d]


def normalize_tpex_warning(rows: list[dict[str, Any]]) -> list[RegulatoryAlertItem]:
    """解析櫃買中心官方注意股清單，僅保留最新公告交易日。"""
    parsed: list[tuple[datetime.date, RegulatoryAlertItem]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("SecuritiesCompanyCode") or "").strip().upper()
        name = str(row.get("CompanyName") or code).strip()
        ann_d = parse_roc_date(str(row.get("Date") or ""))
        if not code or ann_d is None:
            continue
        parsed.append(
            (
                ann_d,
                RegulatoryAlertItem(
                    code=code,
                    name=name,
                    market="TWO",
                    alert_type="notice",
                    announce_date=ann_d.isoformat(),
                    reason=_strip_html(row.get("TradingInformation")),
                    count=1,
                    close=_to_float(row.get("ClosePrice")),
                    is_active=True,
                ),
            )
        )
    if not parsed:
        return []
    latest_d = max(d for d, _ in parsed)
    return [item for d, item in parsed if d == latest_d]


class RegulatoryAlertFetcher:
    """台股官方「處置股 / 注意股」雙市場同步抓取器（100% TWSE & TPEx 官方公開資料）。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        timeout_sec: int = 15,
        ttl_minutes: int = 60,
    ) -> None:
        self.cache = cache
        self.timeout_sec = timeout_sec
        self.ttl_minutes = ttl_minutes
        self._loaded = False
        self._disposal_all: list[RegulatoryAlertItem] = []
        self._notice_all: list[RegulatoryAlertItem] = []
        self._by_code: dict[str, list[RegulatoryAlertItem]] = {}

    def _get_cached_json(self, key: str, url: str, params: Optional[dict[str, str]] = None) -> Any:
        if self.cache is not None:
            cached = self.cache.get(key, ttl_minutes=self.ttl_minutes)
            if cached is not None:
                return cached
        session = create_tw_session()
        try:
            resp = session.get(url, params=params, timeout=self.timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            if self.cache is not None:
                self.cache.set(key, data)
            return data
        except Exception:
            return None

    def ensure_loaded(self, ref_date: Optional[datetime.date] = None) -> None:
        if self._loaded:
            return
        self._loaded = True
        today = ref_date or datetime.date.today()
        # 週末時以週五作為處置有效基準日，確保剛生效的處置區間正確判讀
        effective_ref = today
        if effective_ref.weekday() == 5:
            effective_ref = today - datetime.timedelta(days=1)
        elif effective_ref.weekday() == 6:
            effective_ref = today - datetime.timedelta(days=2)

        end_str = today.strftime("%Y%m%d")
        punish_start = (today - datetime.timedelta(days=20)).strftime("%Y%m%d")
        notice_start = (today - datetime.timedelta(days=8)).strftime("%Y%m%d")

        disposals: list[RegulatoryAlertItem] = []
        notices: list[RegulatoryAlertItem] = []

        # 1. TWSE 處置股（優先 RWD 區間，失敗回退 OpenAPI）
        twse_p = self._get_cached_json(
            f"reg_twse_punish_{end_str}",
            TWSE_RWD_PUNISH_URL,
            params={"startDate": punish_start, "endDate": end_str, "response": "json"},
        )
        if isinstance(twse_p, dict) and isinstance(twse_p.get("data"), list) and twse_p.get("data"):
            disposals.extend(normalize_twse_rwd_punish(twse_p["data"], effective_ref))
        else:
            twse_p_fb = self._get_cached_json(f"reg_twse_punish_open_{end_str}", TWSE_OPENAPI_PUNISH_URL)
            if isinstance(twse_p_fb, list):
                disposals.extend(normalize_twse_openapi_punish(twse_p_fb, effective_ref))

        # 2. TPEx 處置股
        tpex_p = self._get_cached_json(f"reg_tpex_disposal_{end_str}", TPEX_DISPOSAL_URL)
        if isinstance(tpex_p, list):
            disposals.extend(normalize_tpex_disposal(tpex_p, effective_ref))

        # 3. TWSE 注意股
        twse_n = self._get_cached_json(
            f"reg_twse_notice_{end_str}",
            TWSE_RWD_NOTICE_URL,
            params={"startDate": notice_start, "endDate": end_str, "response": "json"},
        )
        if isinstance(twse_n, dict) and isinstance(twse_n.get("data"), list):
            notices.extend(normalize_twse_rwd_notice(twse_n["data"]))

        # 4. TPEx 注意股
        tpex_n = self._get_cached_json(f"reg_tpex_warning_{end_str}", TPEX_WARNING_URL)
        if isinstance(tpex_n, list):
            notices.extend(normalize_tpex_warning(tpex_n))

        # 僅保留現行有效處置股，並依代號去重（保留公告日最新者）
        active_disp_map: dict[str, RegulatoryAlertItem] = {}
        for item in sorted(disposals, key=lambda x: x.announce_date):
            if item.is_active:
                active_disp_map[item.code] = item

        notice_map: dict[str, RegulatoryAlertItem] = {}
        for item in sorted(notices, key=lambda x: x.announce_date):
            notice_map[item.code] = item

        self._disposal_all = sorted(
            active_disp_map.values(),
            key=lambda x: (x.announce_date, x.code),
            reverse=True,
        )
        self._notice_all = sorted(
            notice_map.values(),
            key=lambda x: (x.announce_date, -x.count, x.code),
            reverse=True,
        )

        by_code: dict[str, list[RegulatoryAlertItem]] = {}
        for it in self._disposal_all + self._notice_all:
            by_code.setdefault(it.code, []).append(it)
        self._by_code = by_code

    def get_for_code(self, code: str) -> list[RegulatoryAlertItem]:
        self.ensure_loaded()
        return list(self._by_code.get(str(code or "").strip().upper(), []))

    def get_stock_disposals(self) -> list[RegulatoryAlertItem]:
        """回傳不含權證的現行處置個股／ETF 清單。"""
        self.ensure_loaded()
        return [x for x in self._disposal_all if is_security_non_warrant(x.code)]

    def get_stock_notices(self) -> list[RegulatoryAlertItem]:
        """回傳不含權證的最新交易日注意個股／ETF 清單。"""
        self.ensure_loaded()
        return [x for x in self._notice_all if is_security_non_warrant(x.code)]
