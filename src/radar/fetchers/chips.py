from __future__ import annotations
import datetime
import time
from typing import Any, Optional
import requests
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.tw_calendar import is_tw_trading_day
from radar.schemas import ChipsSnapshot, DailyChipsRecord, MarketType, SourceHealth

_TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))
INSTITUTIONAL_RELEASE_HOUR_TPE = 17

TWSE_T86_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"
TPEX_OPENAPI_CHIPS_URL = "https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading"
TPEX_RWD_CHIPS_URL = "https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade"
FINMIND_DATA_URL = "https://api.finmindtrade.com/api/v4/data"


def _taipei_now() -> datetime.datetime:
    return datetime.datetime.now(_TAIPEI_TZ)


def _institutional_release_min_mtime(now_tpe: Optional[datetime.datetime] = None) -> Optional[float]:
    """開盤日台北時間 17:00 起，強制失效 17:00 前寫入的當日／最新三大法人快取以抓取官方最新買賣超。"""
    now = now_tpe or _taipei_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=_TAIPEI_TZ)
    else:
        now = now.astimezone(_TAIPEI_TZ)
    if is_tw_trading_day(now.date()) and now.hour >= INSTITUTIONAL_RELEASE_HOUR_TPE:
        release_dt = datetime.datetime(
            now.year,
            now.month,
            now.day,
            INSTITUTIONAL_RELEASE_HOUR_TPE,
            0,
            0,
            tzinfo=_TAIPEI_TZ,
        )
        return release_dt.timestamp()
    return None


def _parse_int_shares(val: Any) -> int:
    if val is None:
        return 0
    text = str(val).strip().replace(",", "")
    if text in ("", "-", "--", "N/A", "nan", "None"):
        return 0
    try:
        return int(round(float(text)))
    except ValueError:
        return 0


def _shares_to_lots(shares: int) -> int:
    return int(round(shares / 1000.0))


def _normalize_date_str(raw: str, fallback: str) -> str:
    text = (raw or "").strip()
    if not text:
        return fallback
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) == 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    if len(digits) == 7:
        year = int(digits[:3]) + 1911
        return f"{year:04d}-{digits[3:5]}-{digits[5:7]}"
    return fallback


def parse_twse_t86_payload(payload: dict[str, Any], date_str: str) -> dict[str, DailyChipsRecord]:
    """純函式解析證交所 T86 三大法人買賣超 JSON（動態比對表頭名稱，不寫死欄位索引）。"""
    if not isinstance(payload, dict) or payload.get("stat") != "OK":
        return {}

    fields = [str(f).strip() for f in payload.get("fields", [])]
    rows = payload.get("data", [])
    if not fields or not isinstance(rows, list):
        return {}

    code_idx = next((i for i, f in enumerate(fields) if "證券代號" in f), None)
    if code_idx is None:
        return {}

    foreign_ex_idx = next(
        (i for i, f in enumerate(fields) if "外陸資買賣超股數" in f),
        None,
    )
    foreign_dealer_idx = next(
        (i for i, f in enumerate(fields) if "外資自營商買賣超股數" in f),
        None,
    )
    trust_idx = next((i for i, f in enumerate(fields) if "投信買賣超股數" in f), None)
    dealer_total_idx = next((i for i, f in enumerate(fields) if f == "自營商買賣超股數"), None)
    dealer_sub_indices = [
        i for i, f in enumerate(fields)
        if f.startswith("自營商買賣超股數(")
    ]
    total_idx = next((i for i, f in enumerate(fields) if "三大法人買賣超股數" in f), None)

    resolved_date = _normalize_date_str(str(payload.get("date", "")), date_str)
    result: dict[str, DailyChipsRecord] = {}

    for row in rows:
        if not isinstance(row, list) or len(row) <= code_idx:
            continue
        code = str(row[code_idx]).strip()
        if not code:
            continue

        f_shares = 0
        if foreign_ex_idx is not None and len(row) > foreign_ex_idx:
            f_shares += _parse_int_shares(row[foreign_ex_idx])
        if foreign_dealer_idx is not None and len(row) > foreign_dealer_idx:
            f_shares += _parse_int_shares(row[foreign_dealer_idx])

        t_shares = _parse_int_shares(row[trust_idx]) if (trust_idx is not None and len(row) > trust_idx) else 0

        if dealer_total_idx is not None and len(row) > dealer_total_idx:
            d_shares = _parse_int_shares(row[dealer_total_idx])
        else:
            d_shares = sum(_parse_int_shares(row[i]) for i in dealer_sub_indices if len(row) > i)

        if total_idx is not None and len(row) > total_idx:
            tot_shares = _parse_int_shares(row[total_idx])
        else:
            tot_shares = f_shares + t_shares + d_shares

        result[code] = DailyChipsRecord(
            date=resolved_date,
            foreign_lots=_shares_to_lots(f_shares),
            trust_lots=_shares_to_lots(t_shares),
            dealer_lots=_shares_to_lots(d_shares),
            total_lots=_shares_to_lots(tot_shares),
        )

    return result


def _is_tpex_24col_repeating_layout(fields: list[str]) -> bool:
    """偵測櫃買中心 RWD 24 欄無前綴表頭：代號, 名稱, 7 組 (買進股數/賣出股數/買賣超股數), 三大法人合計。"""
    if len(fields) != 24:
        return False
    if "代號" not in fields[0] or "三大法人" not in fields[23]:
        return False
    expected_triplet = ["買進股數", "賣出股數", "買賣超股數"]
    for group_idx in range(7):
        start = 2 + group_idx * 3
        if fields[start : start + 3] != expected_triplet:
            return False
    return True


def _detect_tpex_24col_indices(rows: list[Any]) -> tuple[int, int, int, int]:
    """透過數學加總不變量驗證櫃買 24 欄索引（預設: 外資合計=10, 投信=13, 自營商合計=22, 總計=23）。"""
    # 櫃買標準 24 欄：
    # 0:代號, 1:名稱
    # 2-4:外資及陸資(不含自營商), 5-7:外資自營商, 8-10:外資及陸資合計
    # 11-13:投信
    # 14-16:自營商(自行), 17-19:自營商(避險), 20-22:自營商合計
    # 23:三大法人買賣超股數合計
    sample_checked = 0
    invariant_ok = 0
    for row in rows[:50]:
        if not isinstance(row, list) or len(row) < 24:
            continue
        f_tot = _parse_int_shares(row[10])
        t_tot = _parse_int_shares(row[13])
        d_tot = _parse_int_shares(row[22])
        g_tot = _parse_int_shares(row[23])
        if g_tot == 0 and f_tot == 0 and t_tot == 0 and d_tot == 0:
            continue
        sample_checked += 1
        if abs((f_tot + t_tot + d_tot) - g_tot) <= 5:
            invariant_ok += 1
    if sample_checked > 0 and invariant_ok == 0:
        raise ValueError("櫃買 24 欄三大法人加總不變量驗證失敗，官方欄位順序可能已更動")
    return 10, 13, 22, 23


def parse_tpex_insti_payload(
    payload: Any,
    fallback_date: str,
) -> tuple[str, dict[str, DailyChipsRecord]]:
    """純函式解析櫃買中心三大法人資料，相容 OpenAPI、帶前綴 RWD 與 24 欄無前綴 RWD 格式。"""
    result: dict[str, DailyChipsRecord] = {}
    resolved_date = fallback_date

    # 格式一：TPEx OpenAPI (list of dicts)
    if isinstance(payload, list):
        for raw in payload:
            if not isinstance(raw, dict):
                continue
            cleaned = {str(k).strip(): v for k, v in raw.items()}
            code = str(
                cleaned.get("SecuritiesCompanyCode")
                or cleaned.get("代號")
                or cleaned.get("股票代號")
                or ""
            ).strip()
            if not code:
                continue

            if cleaned.get("Date") or cleaned.get("日期"):
                resolved_date = _normalize_date_str(
                    str(cleaned.get("Date") or cleaned.get("日期")),
                    fallback_date,
                )

            f_shares = _parse_int_shares(
                cleaned.get("ForeignInvestorsTotalDifference")
                or cleaned.get("外資及陸資-買賣超股數")
                or cleaned.get("ForeignInvestorsDifference")
                or cleaned.get("外資及陸資(不含外資自營商)-買賣超股數")
            )
            t_shares = _parse_int_shares(
                cleaned.get("SecuritiesInvestmentTrustDifference")
                or cleaned.get("投信-買賣超股數")
            )
            d_shares = _parse_int_shares(
                cleaned.get("DealersDifference")
                or cleaned.get("自營商-買賣超股數")
            )
            tot_raw = (
                cleaned.get("TotalDifference")
                or cleaned.get("三大法人買賣超股數合計")
                or cleaned.get("三大法人買賣超股數")
            )
            tot_shares = _parse_int_shares(tot_raw) if tot_raw is not None else (f_shares + t_shares + d_shares)

            result[code] = DailyChipsRecord(
                date=resolved_date,
                foreign_lots=_shares_to_lots(f_shares),
                trust_lots=_shares_to_lots(t_shares),
                dealer_lots=_shares_to_lots(d_shares),
                total_lots=_shares_to_lots(tot_shares),
            )
        return resolved_date, result

    # 格式二：TPEx RWD JSON ({"tables": [{"fields": [...], "data": [...], "date": ...}]})
    if isinstance(payload, dict):
        tables = payload.get("tables")
        if isinstance(tables, list) and tables:
            tbl = tables[0]
            fields = [str(f).strip() for f in tbl.get("fields", [])]
            rows = tbl.get("data", [])
            resolved_date = _normalize_date_str(
                str(tbl.get("date") or payload.get("date") or ""),
                fallback_date,
            )
            if fields and isinstance(rows, list):
                code_idx = next((i for i, f in enumerate(fields) if "代號" in f), 0)

                if _is_tpex_24col_repeating_layout(fields):
                    f_idx, t_idx, d_idx, tot_idx = _detect_tpex_24col_indices(rows)
                else:
                    f_idx = next(
                        (i for i, f in enumerate(fields) if "外資及陸資" in f and "買賣超" in f and "不含" not in f),
                        None,
                    )
                    if f_idx is None:
                        f_idx = next(
                            (i for i, f in enumerate(fields) if "外資" in f and "買賣超" in f),
                            None,
                        )
                    t_idx = next((i for i, f in enumerate(fields) if "投信" in f and "買賣超" in f), None)
                    d_idx = next(
                        (i for i, f in enumerate(fields) if "自營商" in f and "買賣超" in f and "自行" not in f and "避險" not in f),
                        None,
                    )
                    tot_idx = next((i for i, f in enumerate(fields) if "三大法人" in f and "買賣超" in f), None)

                for row in rows:
                    if not isinstance(row, list) or len(row) <= code_idx:
                        continue
                    code = str(row[code_idx]).strip()
                    if not code:
                        continue
                    f_shares = _parse_int_shares(row[f_idx]) if (f_idx is not None and len(row) > f_idx) else 0
                    t_shares = _parse_int_shares(row[t_idx]) if (t_idx is not None and len(row) > t_idx) else 0
                    d_shares = _parse_int_shares(row[d_idx]) if (d_idx is not None and len(row) > d_idx) else 0
                    tot_shares = (
                        _parse_int_shares(row[tot_idx])
                        if (tot_idx is not None and len(row) > tot_idx)
                        else (f_shares + t_shares + d_shares)
                    )
                    result[code] = DailyChipsRecord(
                        date=resolved_date,
                        foreign_lots=_shares_to_lots(f_shares),
                        trust_lots=_shares_to_lots(t_shares),
                        dealer_lots=_shares_to_lots(d_shares),
                        total_lots=_shares_to_lots(tot_shares),
                    )
        return resolved_date, result

    return resolved_date, result


def _calc_streak(values: list[int]) -> int:
    if not values or values[-1] == 0:
        return 0
    sign = 1 if values[-1] > 0 else -1
    streak = 0
    for v in reversed(values):
        if (sign > 0 and v > 0) or (sign < 0 and v < 0):
            streak += 1
        else:
            break
    return streak * sign


def parse_finmind_insti_payload(payload: dict[str, Any]) -> list[DailyChipsRecord]:
    """純函式解析 FinMind TaiwanStockInstitutionalInvestorsBuySell，換算為張並與官方口徑一致。"""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return []
    by_date: dict[str, dict[str, int]] = {}
    for row in payload["data"]:
        if not isinstance(row, dict):
            continue
        d = str(row.get("date") or "").strip()[:10]
        if not d:
            continue
        name = str(row.get("name") or "").strip()
        net_shares = _parse_int_shares(row.get("buy")) - _parse_int_shares(row.get("sell"))
        acc = by_date.setdefault(d, {"f": 0, "t": 0, "d": 0})
        if name in ("Foreign_Investor", "Foreign_Dealer_Self"):
            acc["f"] += net_shares
        elif name == "Investment_Trust":
            acc["t"] += net_shares
        elif name in ("Dealer_self", "Dealer_Hedging", "Dealer"):
            acc["d"] += net_shares

    records: list[DailyChipsRecord] = []
    for d in sorted(by_date.keys()):
        acc = by_date[d]
        f_l = _shares_to_lots(acc["f"])
        t_l = _shares_to_lots(acc["t"])
        d_l = _shares_to_lots(acc["d"])
        records.append(
            DailyChipsRecord(
                date=d,
                foreign_lots=f_l,
                trust_lots=t_l,
                dealer_lots=d_l,
                total_lots=f_l + t_l + d_l,
            )
        )
    return records


def merge_chips_records(
    history_records: list[DailyChipsRecord],
    official_records: list[DailyChipsRecord],
) -> list[DailyChipsRecord]:
    """合併 1 年歷史籌碼與官方證交所/櫃買近 5 日籌碼：同日期一律以官方 TWSE/TPEx 數據覆蓋為準。"""
    by_date: dict[str, DailyChipsRecord] = {}
    for rec in history_records:
        by_date[rec.date] = rec
    for rec in official_records:
        by_date[rec.date] = rec
    return [by_date[d] for d in sorted(by_date.keys())]


def build_chips_snapshot(
    code: str,
    market: MarketType,
    daily_records: list[DailyChipsRecord],
) -> Optional[ChipsSnapshot]:
    if not daily_records:
        return None
    ordered = sorted(daily_records, key=lambda r: r.date)
    latest = ordered[-1]
    window_5d = ordered[-5:]
    full_hist = ordered[-260:]

    return ChipsSnapshot(
        code=code,
        market=market,
        latest_date=latest.date,
        days_collected=len(full_hist),
        foreign_1d_lots=latest.foreign_lots,
        trust_1d_lots=latest.trust_lots,
        dealer_1d_lots=latest.dealer_lots,
        total_1d_lots=latest.total_lots,
        foreign_5d_lots=sum(r.foreign_lots for r in window_5d),
        trust_5d_lots=sum(r.trust_lots for r in window_5d),
        dealer_5d_lots=sum(r.dealer_lots for r in window_5d),
        total_5d_lots=sum(r.total_lots for r in window_5d),
        foreign_streak_days=_calc_streak([r.foreign_lots for r in full_hist]),
        trust_streak_days=_calc_streak([r.trust_lots for r in full_hist]),
        has_full_5d=len(ordered) >= 5,
        daily_records=full_hist,
    )


class ChipsFetcher:
    """上市與上櫃三大法人買賣超批次抓取器（含歷史交易日永久本機快取）。"""

    def __init__(
        self,
        cache: Optional[LocalDiskCache] = None,
        timeout_sec: int = 15,
        target_days: int = 5,
        max_lookback_days: int = 14,
    ) -> None:
        self.cache = cache
        self.timeout_sec = timeout_sec
        self.target_days = target_days
        self.max_lookback_days = max_lookback_days
        self._market_days: dict[MarketType, list[dict[str, DailyChipsRecord]]] = {}
        self._market_health: dict[MarketType, SourceHealth] = {}
        self._finmind_rate_limited: bool = False

    def _fetch_twse_day(self, day: datetime.date) -> tuple[dict[str, DailyChipsRecord], bool]:
        ymd = day.strftime("%Y%m%d")
        iso = day.strftime("%Y-%m-%d")
        cache_key = f"chips_TW_{ymd}"
        now_tpe = _taipei_now()
        today = now_tpe.date()

        if self.cache is not None:
            ttl = 60 if day >= today else None
            min_mtime = _institutional_release_min_mtime(now_tpe) if day >= today else None
            cached = self.cache.get(cache_key, ttl_minutes=ttl, min_mtime=min_mtime)
            if isinstance(cached, dict):
                return parse_twse_t86_payload(cached, iso), True

        resp = requests.get(
            TWSE_T86_URL,
            params={"date": ymd, "selectType": "ALLBUT0999", "response": "json"},
            timeout=self.timeout_sec,
            headers={"User-Agent": "Mozilla/5.0 TWStockRadar/3.0"},
        )
        resp.raise_for_status()
        payload = resp.json()
        parsed = parse_twse_t86_payload(payload, iso)
        if parsed and self.cache is not None:
            self.cache.set(cache_key, payload)
        return parsed, False

    def _fetch_tpex_day_rwd(self, day: datetime.date) -> tuple[dict[str, DailyChipsRecord], bool]:
        ymd = day.strftime("%Y%m%d")
        iso = day.strftime("%Y-%m-%d")
        slash = day.strftime("%Y/%m/%d")
        cache_key = f"chips_TWO_rwd_{ymd}"
        now_tpe = _taipei_now()
        today = now_tpe.date()

        if self.cache is not None:
            ttl = 60 if day >= today else None
            min_mtime = _institutional_release_min_mtime(now_tpe) if day >= today else None
            cached = self.cache.get(cache_key, ttl_minutes=ttl, min_mtime=min_mtime)
            if isinstance(cached, (dict, list)):
                _, parsed = parse_tpex_insti_payload(cached, iso)
                return parsed, True

        resp = requests.get(
            TPEX_RWD_CHIPS_URL,
            params={"type": "Daily", "sect": "EW", "date": slash, "response": "json"},
            timeout=self.timeout_sec,
            headers={"User-Agent": "Mozilla/5.0 TWStockRadar/3.0"},
        )
        resp.raise_for_status()
        payload = resp.json()
        _, parsed = parse_tpex_insti_payload(payload, iso)
        if parsed and self.cache is not None:
            self.cache.set(cache_key, payload)
        return parsed, False

    def _fetch_tpex_openapi_latest(self) -> tuple[dict[str, DailyChipsRecord], bool]:
        now_tpe = _taipei_now()
        iso = now_tpe.date().strftime("%Y-%m-%d")
        cache_key = "chips_TWO_openapi_latest"
        if self.cache is not None:
            cached = self.cache.get(
                cache_key,
                ttl_minutes=60,
                min_mtime=_institutional_release_min_mtime(now_tpe),
            )
            if isinstance(cached, list):
                _, parsed = parse_tpex_insti_payload(cached, iso)
                return parsed, True

        resp = requests.get(
            TPEX_OPENAPI_CHIPS_URL,
            timeout=self.timeout_sec,
            headers={"User-Agent": "Mozilla/5.0 TWStockRadar/3.0"},
        )
        resp.raise_for_status()
        payload = resp.json()
        _, parsed = parse_tpex_insti_payload(payload, iso)
        if parsed and self.cache is not None:
            self.cache.set(cache_key, payload)
        return parsed, False

    def _load_market(self, market: MarketType) -> None:
        if market in self._market_days:
            return

        collected: list[dict[str, DailyChipsRecord]] = []
        errors: list[str] = []
        any_cache = False
        today = _taipei_now().date()

        for offset in range(self.max_lookback_days):
            if len(collected) >= self.target_days:
                break
            day = today - datetime.timedelta(days=offset)
            if not is_tw_trading_day(day):
                continue
            try:
                if market == "TW":
                    day_map, from_cache = self._fetch_twse_day(day)
                else:
                    day_map, from_cache = self._fetch_tpex_day_rwd(day)
                any_cache = any_cache or from_cache
                if day_map:
                    collected.append(day_map)
                if not from_cache:
                    time.sleep(0.35)
            except Exception as exc:
                errors.append(f"{day}: {exc}")

        if market == "TWO" and not collected:
            try:
                day_map, from_cache = self._fetch_tpex_openapi_latest()
                any_cache = any_cache or from_cache
                if day_map:
                    collected.append(day_map)
            except Exception as exc:
                errors.append(f"TPEx OpenAPI: {exc}")

        self._market_days[market] = collected
        if collected:
            self._market_health[market] = SourceHealth(
                source_name=f"chips:{market}",
                ok=True,
                record_count=len(collected),
                from_cache=any_cache,
            )
        else:
            self._market_health[market] = SourceHealth(
                source_name=f"chips:{market}",
                ok=False,
                record_count=0,
                from_cache=False,
                error="; ".join(errors[:3]) or "查無近期三大法人資料",
            )

    def _fetch_finmind_history(self, code: str, lookback_calendar_days: int = 430) -> list[DailyChipsRecord]:
        now_tpe = _taipei_now()
        today = now_tpe.date()
        min_mtime = _institutional_release_min_mtime(now_tpe)
        # 優先重用當日已快取的 1 年籌碼（零重複 HTTP 請求；開盤日 17:00 後若快取早於 17:00 則強制刷新）
        if self.cache is not None:
            cached_1y = self.cache.get(
                f"chips_finmind_1y_{code}_{today.isoformat()}",
                ttl_minutes=360,
                min_mtime=min_mtime,
            )
            if isinstance(cached_1y, dict):
                return parse_finmind_insti_payload(cached_1y)
            if lookback_calendar_days < 385:
                cached_short = self.cache.get(
                    f"chips_finmind_{lookback_calendar_days}d_{code}_{today.isoformat()}",
                    ttl_minutes=360,
                    min_mtime=min_mtime,
                )
                if isinstance(cached_short, dict):
                    return parse_finmind_insti_payload(cached_short)
        if self._finmind_rate_limited:
            return []
        start = (today - datetime.timedelta(days=lookback_calendar_days)).isoformat()
        cache_key = (
            f"chips_finmind_1y_{code}_{today.isoformat()}"
            if lookback_calendar_days >= 385
            else f"chips_finmind_{lookback_calendar_days}d_{code}_{today.isoformat()}"
        )
        try:
            resp = requests.get(
                FINMIND_DATA_URL,
                params={
                    "dataset": "TaiwanStockInstitutionalInvestorsBuySell",
                    "data_id": code,
                    "start_date": start,
                },
                timeout=self.timeout_sec,
                headers={"User-Agent": "Mozilla/5.0 TWStockRadar/3.0"},
            )
            if resp.status_code in (402, 429):
                self._finmind_rate_limited = True
                return []
            resp.raise_for_status()
            payload = resp.json()
            parsed = parse_finmind_insti_payload(payload)
            if parsed and self.cache is not None:
                self.cache.set(cache_key, payload)
            return parsed
        except Exception:
            return []

    def _fetch_finmind_1y(self, code: str) -> list[DailyChipsRecord]:
        return self._fetch_finmind_history(code, lookback_calendar_days=430)

    def get_chips_detail_for_stock(
        self,
        code: str,
        market: MarketType,
        lookback_calendar_days: int = 125,
    ) -> tuple[dict[str, list[int]], int, list[list[object]], dict[str, object]]:
        """合併官方近 5 日 TWSE/TPEx 與 FinMind 近 125 日曆日籌碼，一次回傳多週期視窗、可用日數、近 60 日每日明細與最新摘要。"""
        from radar.engines.screener import compute_chips_windows, extract_chips_daily_60d

        self._load_market(market)
        official_records: list[DailyChipsRecord] = []
        for day_map in self._market_days.get(market, []):
            rec = day_map.get(code)
            if rec is not None:
                official_records.append(rec)
        history_records = self._fetch_finmind_history(code, lookback_calendar_days=lookback_calendar_days)
        merged = merge_chips_records(history_records, official_records) if history_records else official_records
        windows, avail = compute_chips_windows(merged)
        daily_60d, meta = extract_chips_daily_60d(merged, max_days=60)
        return windows, avail, daily_60d, meta

    def get_chips_windows_for_stock(
        self,
        code: str,
        market: MarketType,
        lookback_calendar_days: int = 125,
    ) -> tuple[dict[str, list[int]], int]:
        """合併官方近 5 日 TWSE/TPEx 與 FinMind 近 125 日曆日（涵蓋 >=60 交易日）籌碼，精算 13 種交易日視窗。"""
        windows, avail, _, _ = self.get_chips_detail_for_stock(
            code, market, lookback_calendar_days=lookback_calendar_days
        )
        return windows, avail

    def get_for_stock(
        self,
        code: str,
        market: MarketType,
        include_1y_history: bool = False,
    ) -> tuple[Optional[ChipsSnapshot], SourceHealth]:
        self._load_market(market)
        official_records: list[DailyChipsRecord] = []
        for day_map in self._market_days.get(market, []):
            rec = day_map.get(code)
            if rec is not None:
                official_records.append(rec)

        history_records = self._fetch_finmind_1y(code) if include_1y_history else []
        merged = merge_chips_records(history_records, official_records) if history_records else official_records
        return build_chips_snapshot(code, market, merged), self._market_health[market]
