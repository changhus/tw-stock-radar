from __future__ import annotations
import datetime
import re
from typing import Any, Optional, Sequence
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session
from radar.fetchers.tw_calendar import latest_tw_trading_day, subtract_tw_trading_days
from radar.schemas import MarketType, RegulatoryAlertItem

TWSE_RWD_PUNISH_URL = "https://www.twse.com.tw/rwd/zh/announcement/punish"
TWSE_OPENAPI_PUNISH_URL = "https://openapi.twse.com.tw/v1/announcement/punish"
TWSE_RWD_NOTICE_URL = "https://www.twse.com.tw/rwd/zh/announcement/notice"
TPEX_DISPOSAL_URL = "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information"
TPEX_WARNING_URL = "https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information"
TPEX_BULLETIN_ATTENTION_URL = "https://www.tpex.org.tw/www/zh-tw/bulletin/attention"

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
    """解析處置起迄期間（支援 ROC 115/11/24～115/11/30、1151127~1151203 及 ISO 2026-11-24~2026-11-30）。"""
    txt = str(raw_period or "").strip()
    if not txt:
        return None, None
    # STK-04 R-04: split on explicit range separators first so ISO hyphens (2026-11-24) are never shredded
    parts = re.split(r"\s*[～~－至]+\s*|\s+-\s+", txt)
    if len(parts) < 2 and not re.search(r"\d{4}-\d{1,2}-\d{1,2}", txt):
        parts = re.split(r"\s*-\s*", txt)
    if len(parts) >= 2:
        d1 = parse_roc_date(parts[0].strip())
        d2 = parse_roc_date(parts[1].strip())
        return d1, d2
    return None, None


def _is_disposal_active_on(
    d_start: Optional[datetime.date],
    d_end: Optional[datetime.date],
    ref_date: datetime.date,
) -> tuple[bool, bool]:
    """Return `(is_active, parse_unknown)` strictly enforcing `d_start <= ref_date <= d_end` (STK-04 R-04)."""
    if d_start is not None and d_end is not None:
        return (d_start <= ref_date <= d_end), False
    if d_end is not None:
        return (ref_date <= d_end), False
    if d_start is not None:
        return (d_start <= ref_date), False
    # Unparseable period: never silently mark active forever; surface parse_unknown for visibility
    return False, True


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
        is_active, parse_unknown = _is_disposal_active_on(d_start, d_end, ref_date)
        if parse_unknown:
            measures = f"{measures}（處置期間解析失敗）".strip()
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
        is_active, parse_unknown = _is_disposal_active_on(d_start, d_end, ref_date)
        if parse_unknown:
            measures = f"{measures}（處置期間解析失敗）".strip()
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
        is_active, parse_unknown = _is_disposal_active_on(d_start, d_end, ref_date)
        if parse_unknown:
            measures = f"{measures}（處置期間解析失敗）".strip()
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


_CLAUSE_RE = re.compile(r"第[一二三四五六七八九十\d]+款")


def extract_notice_clauses(reason_text: str) -> list[str]:
    """解析注意股公告文字中之款項編號（例如「第一款」「第四款」「第十三款」）。"""
    txt = str(reason_text or "")
    found = _CLAUSE_RE.findall(txt)
    dedup: list[str] = []
    for c in found:
        if c not in dedup:
            dedup.append(c)
    return dedup


def _subtract_weekdays(ref: datetime.date, trading_days: int) -> datetime.date:
    """Count back `trading_days - 1` Taiwan trading days from `ref` (skipping weekends & TW market holidays, STK-04 R-03)."""
    return subtract_tw_trading_days(ref, trading_days)


def compute_notice_counts_window(
    twse_rows: Any = None,
    tpex_rows: Any = None,
    *,
    ref_date: Optional[datetime.date] = None,
    trading_days: int = 5,
    history_dates_by_code: Optional[dict[str, Sequence[str]]] = None,
    tpex_bulletin_rows: Any = None,
) -> dict[str, int]:
    """依精確交易日視窗（排除週六日：5 交易日／10 交易日）合併 TWSE/TPEx 與本地快照去重計次。

    嚴禁挪用 TWSE「累計次數」欄（該欄為交易所長期累計值，非視窗計數）。
    """
    today = ref_date or datetime.date.today()
    cutoff = _subtract_weekdays(today, trading_days)
    dates_by_code: dict[str, set[str]] = {}

    if history_dates_by_code:
        for raw_c, d_list in history_dates_by_code.items():
            c_up = str(raw_c or "").strip().upper()
            for ds in d_list or []:
                try:
                    dt = datetime.date.fromisoformat(str(ds)[:10])
                    if cutoff <= dt <= today:
                        dates_by_code.setdefault(c_up, set()).add(dt.isoformat())
                except ValueError:
                    continue

    if isinstance(twse_rows, list):
        for row in twse_rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            code = str(row[1] or "").strip().upper()
            ann_d = parse_roc_date(str(row[5] or ""))
            if not code or ann_d is None or ann_d < cutoff or ann_d > today:
                continue
            dates_by_code.setdefault(code, set()).add(ann_d.isoformat())

    if isinstance(tpex_rows, list):
        for row in tpex_rows:
            if not isinstance(row, dict):
                continue
            code = str(row.get("SecuritiesCompanyCode") or "").strip().upper()
            ann_d = parse_roc_date(str(row.get("Date") or ""))
            if not code or ann_d is None or ann_d < cutoff or ann_d > today:
                continue
            dates_by_code.setdefault(code, set()).add(ann_d.isoformat())

    if isinstance(tpex_bulletin_rows, list):
        for row in tpex_bulletin_rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            code = str(row[1] or "").strip().upper()
            ann_d = parse_roc_date(str(row[5] or ""))
            if not code or ann_d is None or ann_d < cutoff or ann_d > today:
                continue
            dates_by_code.setdefault(code, set()).add(ann_d.isoformat())

    return {code: len(dset) for code, dset in dates_by_code.items()}


def compute_notice_counts_5d(
    twse_rows: Any = None,
    tpex_rows: Any = None,
    *,
    ref_date: Optional[datetime.date] = None,
    history_dates_by_code: Optional[dict[str, Sequence[str]]] = None,
    tpex_bulletin_rows: Any = None,
) -> dict[str, int]:
    """依近 5 個交易日視窗＋本地每日快照表計算 notice_count_5d。"""
    return compute_notice_counts_window(
        twse_rows,
        tpex_rows,
        ref_date=ref_date,
        trading_days=5,
        history_dates_by_code=history_dates_by_code,
        tpex_bulletin_rows=tpex_bulletin_rows,
    )


def compute_notice_counts_10d(
    twse_rows: Any = None,
    tpex_rows: Any = None,
    *,
    ref_date: Optional[datetime.date] = None,
    history_dates_by_code: Optional[dict[str, Sequence[str]]] = None,
    tpex_bulletin_rows: Any = None,
) -> dict[str, int]:
    """依近 10 個交易日視窗＋本地每日快照表計算 notice_count_10d（v2.0 §0.3 定稿）。"""
    return compute_notice_counts_window(
        twse_rows,
        tpex_rows,
        ref_date=ref_date,
        trading_days=10,
        history_dates_by_code=history_dates_by_code,
        tpex_bulletin_rows=tpex_bulletin_rows,
    )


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
        self._load_attempts = 0
        self._source_ok: dict[str, bool] = {}
        self._disposal_all: list[RegulatoryAlertItem] = []
        self._notice_all: list[RegulatoryAlertItem] = []
        self._by_code: dict[str, list[RegulatoryAlertItem]] = {}
        self._notice_counts_5d: dict[str, int] = {}
        self._notice_counts_10d: dict[str, int] = {}
        self._notice_latest_date: Optional[str] = None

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

    def ensure_loaded(self, ref_date: Optional[datetime.date] = None, *, force_retry: bool = False) -> None:
        req_ref = ref_date
        if self._loaded and not force_retry:
            # STK-04 R-03: if caller now provides an explicit ref_date different from the earlier auto-loaded date, reload
            if req_ref is None or getattr(self, "_loaded_ref_date", None) == req_ref:
                return
        if not force_retry and self._load_attempts >= 2 and (req_ref is None or getattr(self, "_loaded_ref_date", None) == req_ref):
            return
        self._load_attempts += 1
        today = req_ref or datetime.date.today()
        self._loaded_ref_date = today
        # 以最近台股交易日作為處置有效基準日（同時避開週末與國定假日，STK-04 R-03）
        effective_ref = latest_tw_trading_day(today)

        end_str = today.strftime("%Y%m%d")
        punish_start = (today - datetime.timedelta(days=20)).strftime("%Y%m%d")
        notice_start = (today - datetime.timedelta(days=16)).strftime("%Y%m%d")
        tpex_start_slash = (today - datetime.timedelta(days=16)).strftime("%Y/%m/%d")
        tpex_end_slash = today.strftime("%Y/%m/%d")

        disposals: list[RegulatoryAlertItem] = []
        notices: list[RegulatoryAlertItem] = []
        twse_disp_ok = False
        tpex_disp_ok = False
        twse_not_ok = False
        tpex_not_ok = False

        # 1. TWSE 處置股（優先 RWD 區間，失敗回退 OpenAPI）
        twse_p = self._get_cached_json(
            f"reg_twse_punish_{end_str}",
            TWSE_RWD_PUNISH_URL,
            params={"startDate": punish_start, "endDate": end_str, "response": "json"},
        )
        if isinstance(twse_p, dict) and isinstance(twse_p.get("data"), list) and twse_p.get("data"):
            disposals.extend(normalize_twse_rwd_punish(twse_p["data"], effective_ref))
            twse_disp_ok = True
        else:
            if isinstance(twse_p, dict) and str(twse_p.get("stat") or "").upper() == "OK":
                twse_disp_ok = True
            twse_p_fb = self._get_cached_json(f"reg_twse_punish_open_{end_str}", TWSE_OPENAPI_PUNISH_URL)
            if isinstance(twse_p_fb, list):
                disposals.extend(normalize_twse_openapi_punish(twse_p_fb, effective_ref))
                twse_disp_ok = True

        # 2. TPEx 處置股
        tpex_p = self._get_cached_json(f"reg_tpex_disposal_{end_str}", TPEX_DISPOSAL_URL)
        if isinstance(tpex_p, list):
            disposals.extend(normalize_tpex_disposal(tpex_p, effective_ref))
            tpex_disp_ok = True

        # 3. TWSE 注意股
        twse_n = self._get_cached_json(
            f"reg_twse_notice_{end_str}",
            TWSE_RWD_NOTICE_URL,
            params={"startDate": notice_start, "endDate": end_str, "response": "json"},
        )
        if isinstance(twse_n, dict) and isinstance(twse_n.get("data"), list):
            twse_not_ok = True
            twse_n_rows = twse_n.get("data") or []
        else:
            twse_n_rows = []
        if twse_n_rows:
            notices.extend(normalize_twse_rwd_notice(twse_n_rows))

        # 4. TPEx 注意股（當日 OpenAPI + 近 16 日曆天官方區間 POST 回填 10 日計數）
        tpex_n = self._get_cached_json(f"reg_tpex_warning_{end_str}", TPEX_WARNING_URL)
        if isinstance(tpex_n, list):
            tpex_not_ok = True
            tpex_n_rows = tpex_n
        else:
            tpex_n_rows = []
        if tpex_n_rows:
            notices.extend(normalize_tpex_warning(tpex_n_rows))

        self._source_ok = {
            "twse_disposal": twse_disp_ok,
            "tpex_disposal": tpex_disp_ok,
            "twse_notice": twse_not_ok,
            "tpex_notice": tpex_not_ok,
        }
        self._loaded = all(self._source_ok.values())

        tpex_hist_rows: list[Any] = []
        tpex_hist_key = f"reg_tpex_attention_10d_{end_str}"
        cached_th = self.cache.get(tpex_hist_key, ttl_minutes=self.ttl_minutes) if self.cache is not None else None
        if isinstance(cached_th, list):
            tpex_hist_rows = cached_th
        else:
            try:
                sess = create_tw_session()
                resp_th = sess.post(
                    TPEX_BULLETIN_ATTENTION_URL,
                    data={"startDate": tpex_start_slash, "endDate": tpex_end_slash, "code": "", "response": "json"},
                    headers={"Referer": "https://www.tpex.org.tw/"},
                    timeout=self.timeout_sec,
                )
                if resp_th.status_code == 200:
                    j_th = resp_th.json()
                    if isinstance(j_th, dict) and isinstance(j_th.get("tables"), list) and j_th["tables"]:
                        raw_rows = j_th["tables"][0].get("data")
                        if isinstance(raw_rows, list):
                            tpex_hist_rows = raw_rows
                            if self.cache is not None:
                                self.cache.set(tpex_hist_key, tpex_hist_rows)
            except Exception:
                tpex_hist_rows = []

        # 合併本地每日快照表 notice_history（累積近 16 日曆天去重日期，供 5 日與 10 日計數）
        hist_key = "notice_history_dates_v1"
        hist_dates: dict[str, list[str]] = {}
        if self.cache is not None:
            raw_hist = self.cache.get(hist_key, ttl_minutes=60 * 24 * 30)
            if isinstance(raw_hist, dict):
                hist_dates = {str(k): list(v) for k, v in raw_hist.items() if isinstance(v, list)}
        cutoff_iso = (today - datetime.timedelta(days=16)).isoformat()
        for it_n in notices:
            if it_n.code and it_n.announce_date:
                cur_l = [d for d in hist_dates.get(it_n.code, []) if str(d) >= cutoff_iso]
                if it_n.announce_date not in cur_l:
                    cur_l.append(it_n.announce_date)
                hist_dates[it_n.code] = sorted(set(cur_l))
        if self.cache is not None and hist_dates:
            self.cache.set(hist_key, hist_dates)

        self._notice_counts_5d = compute_notice_counts_5d(
            twse_n_rows,
            tpex_n_rows,
            ref_date=today,
            history_dates_by_code=hist_dates,
            tpex_bulletin_rows=tpex_hist_rows,
        )
        self._notice_counts_10d = compute_notice_counts_10d(
            twse_n_rows,
            tpex_n_rows,
            ref_date=today,
            history_dates_by_code=hist_dates,
            tpex_bulletin_rows=tpex_hist_rows,
        )
        self._notice_latest_date = max((it_n.announce_date for it_n in notices if it_n.announce_date), default=None)
        self._notice_reasons_map: dict[str, list[str]] = {}
        for it_n in notices:
            clauses = extract_notice_clauses(it_n.reason)
            if clauses:
                self._notice_reasons_map[it_n.code] = clauses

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

    def get_notice_count_5d(self, code: str) -> int:
        """回傳該標的近 5 個交易日列入注意股次數（0 表示未列入）。"""
        self.ensure_loaded()
        return int(self._notice_counts_5d.get(str(code or "").strip().upper(), 0))

    def get_all_notice_counts_5d(self) -> dict[str, int]:
        """回傳全市場近 5 日注意股次數對照表（排除權證）。"""
        self.ensure_loaded()
        return {k: v for k, v in self._notice_counts_5d.items() if is_security_non_warrant(k)}

    def get_notice_count_10d(self, code: str) -> int:
        """回傳該標的近 10 個交易日列入注意股次數（v2.0 §0.3 定稿）。"""
        self.ensure_loaded()
        return int(self._notice_counts_10d.get(str(code or "").strip().upper(), 0))

    def get_all_notice_counts_10d(self) -> dict[str, int]:
        """回傳全市場近 10 日注意股次數對照表（排除權證）。"""
        self.ensure_loaded()
        return {k: v for k, v in self._notice_counts_10d.items() if is_security_non_warrant(k)}

    def get_notice_latest_date(self) -> Optional[str]:
        """回傳最新官方注意股資料日期（YYYY-MM-DD 或 None）。"""
        self.ensure_loaded()
        return self._notice_latest_date

    def get_notice_reasons(self, code: str) -> list[str]:
        """回傳該標的最近一次注意股之官方款項編號（例如 ['第四款']）。"""
        self.ensure_loaded()
        return list(getattr(self, "_notice_reasons_map", {}).get(str(code or "").strip().upper(), []))

    def get_all_notice_reasons(self) -> dict[str, list[str]]:
        """回傳全市場注意股原因款項對照表（排除權證）。"""
        self.ensure_loaded()
        return {k: list(v) for k, v in getattr(self, "_notice_reasons_map", {}).items() if is_security_non_warrant(k)}

    def get_health_status(self) -> dict[str, Any]:
        """Return per-endpoint regulatory completeness status (STK-02 R-02)."""
        src_ok = dict(getattr(self, "_source_ok", {}) or {})
        if not src_ok:
            return {
                "status": "unavailable",
                "missing": ["twse_disposal", "tpex_disposal", "twse_notice", "tpex_notice"],
                "sources": src_ok,
            }
        missing = [k for k, ok in src_ok.items() if not ok]
        if not missing:
            st = "ok"
        elif len(missing) == len(src_ok):
            st = "unavailable"
        else:
            st = "partial"
        return {"status": st, "missing": missing, "sources": src_ok}
