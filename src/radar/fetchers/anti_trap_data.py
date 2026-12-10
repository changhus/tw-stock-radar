from __future__ import annotations

"""Official TWSE / TPEx / OpenData / Optional Manual Sanzhu CSV data fetchers (v2.0).

Verified live in Step 2 (2026-12-10):
- Director & Related-Party Pledge (full market 1,986 companies in ~3.3s, zero WAF blocking):
    TWSE: https://openapi.twse.com.tw/v1/opendata/t187ap11_L
    TPEx: https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap11_O
  Computes deduplicated `director_pledge_ratio`, `related_pledge_ratio`, and
  `chairman_related_pledge_ratio` (all 0.0–1.0 decimals) + explicit `pledge_month` (YYYY-MM or None).
- Paid-In Capital (full market 1,998 companies in ~1.3s for D1 Condition 3: < 2B NTD):
    TWSE: https://openapi.twse.com.tw/v1/opendata/t187ap03_L
    TPEx: https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O
- D3 Day-Trading Volume (full market TWSE + TPEx):
    TWSE: https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U?date=YYYYMMDD&response=json (tables[1] col[3])
    TPEx: POST https://www.tpex.org.tw/www/zh-tw/intraday/stat (type=Daily, date=YYYY/MM/DD, tables[1] col[3])
- D2 Manual Sanzhu Broker CSV (`data/manual_brokers/{YYYYMMDD}_{code}.csv`):
    Strict exact branch match `==` (pure domestic 5 branches; NO foreign brokers);
    Path (a) T-1 full-market top-2 buy -> T sell >= 50%;
    Path (b) T-1 top-5 buy -> T sell >= 50% OR 2+ days in 3d both top-5 buy & top-5 sell.
    Malformed CSV or missing CSV never crashes batch.
"""

import csv
import datetime
import io
import logging
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional, Sequence
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session

logger = logging.getLogger(__name__)

# Verified Step 2 Bulk Official OpenData Endpoints
TWSE_PLEDGE_BULK_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap11_L"
TPEX_PLEDGE_BULK_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap11_O"
TWSE_COMPANY_INFO_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
TPEX_COMPANY_INFO_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"
TWSE_DAYTRADE_RWD_URL = "https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U"
TPEX_DAYTRADE_STAT_URL = "https://www.tpex.org.tw/www/zh-tw/intraday/stat"
FINMIND_DATA_URL = "https://api.finmindtrade.com/api/v4/data"


def _to_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace(",", "").replace("%", "")
    if s in ("", "-", "--", "-----", "N/A", "nan", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _norm_broker_exact(name: str) -> str:
    """Normalize punctuation/whitespace for STRICT exact broker branch matching (`==`)."""
    txt = str(name or "").strip()
    txt = txt.replace("－", "-").replace("—", "-").replace("–", "-").replace(" ", "").replace("\u3000", "")
    return txt


def _parse_roc_ym(raw: str) -> Optional[str]:
    """Convert ROC year-month like '11510' / '115/11' or AD '2026-11' to 'YYYY-MM' (None if invalid)."""
    s = str(raw or "").strip()
    if not s:
        return None
    m_ad = re.match(r"^(20\d{2})[-/.]?(\d{1,2})", s)
    if m_ad:
        return f"{int(m_ad.group(1)):04d}-{int(m_ad.group(2)):02d}"
    m_roc5 = re.match(r"^(\d{3})(\d{2})$", s)
    if m_roc5:
        return f"{int(m_roc5.group(1)) + 1911:04d}-{int(m_roc5.group(2)):02d}"
    m_roc_sep = re.match(r"^(\d{3})[-/.](\d{1,2})", s)
    if m_roc_sep:
        return f"{int(m_roc_sep.group(1)) + 1911:04d}-{int(m_roc_sep.group(2)):02d}"
    return None


def parse_pledge_t187ap11_rows(rows: Any) -> tuple[dict[str, dict[str, Any]], Optional[str]]:
    """Parse TWSE/TPEx t187ap11 bulk director insider pledge rows -> 0.0–1.0 ratios per company.

    Filters strictly to director/supervisor rows (`職稱` containing 董 or 監, excluding 大股東),
    deduplicates repeated person rows by `(name, self_hold, self_pledge)`, and outputs:
      - `director_pledge_ratio` (Optional[float], 0.0–1.0; None when denominator == 0)
      - `related_pledge_ratio` (Optional[float], 0.0–1.0; None when denominator == 0)
      - `chairman_related_pledge_ratio` (Optional[float], 0.0–1.0; max chairman related ratio)
      - `pledge_month` (Optional[str], YYYY-MM)
    """
    if not isinstance(rows, list):
        return {}, None

    by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)
    months_seen: list[str] = []

    for row in rows:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): v for k, v in row.items()}
        code = str(cleaned.get("公司代號") or cleaned.get("SecuritiesCompanyCode") or "").strip().upper()
        if not code or not re.match(r"^[1-9]\d{3}$", code):
            continue
        ym = _parse_roc_ym(str(cleaned.get("資料年月") or ""))
        if ym:
            months_seen.append(ym)
        cleaned["_ym"] = ym
        by_code[code].append(cleaned)

    out: dict[str, dict[str, Any]] = {}
    for code, items in by_code.items():
        dir_rows = [
            r for r in items
            if ("董" in str(r.get("職稱") or "") or "監" in str(r.get("職稱") or ""))
            and "大股東" not in str(r.get("職稱") or "")
        ]
        if not dir_rows:
            continue
        seen_keys: set[str] = set()
        dh = dp = rh = rp = 0.0
        max_chair_rel: Optional[float] = None
        c_ym: Optional[str] = None
        for r in dir_rows:
            if r.get("_ym"):
                c_ym = str(r["_ym"])
            nm = str(r.get("姓名") or "").strip()
            title = str(r.get("職稱") or "").strip()
            sh = _to_float(r.get("目前持股")) or 0.0
            sp = _to_float(r.get("設質股數")) or 0.0
            r_h = _to_float(r.get("內部人關係人目前持股合計")) or 0.0
            r_p = _to_float(r.get("內部人關係人設質股數")) or 0.0

            if "董事長" in title and r_h > 0:
                cr = round(min(1.0, max(0.0, r_p / r_h)), 4)
                if max_chair_rel is None or cr > max_chair_rel:
                    max_chair_rel = cr

            dedup_k = f"{nm}|{int(round(sh))}|{int(round(sp))}"
            if dedup_k in seen_keys:
                continue
            seen_keys.add(dedup_k)
            dh += max(0.0, sh)
            dp += max(0.0, sp)
            rh += max(0.0, r_h)
            rp += max(0.0, r_p)

        dir_ratio = round(min(1.0, dp / dh), 4) if dh > 0 else None
        rel_ratio = round(min(1.0, rp / rh), 4) if rh > 0 else None
        out[code] = {
            "director_pledge_ratio": dir_ratio,
            "related_pledge_ratio": rel_ratio,
            "chairman_related_pledge_ratio": max_chair_rel,
            "pledge_month": c_ym,
        }

    eff_ym = max(months_seen) if months_seen else None
    return out, eff_ym


def fetch_director_pledge_map(
    cache: Optional[LocalDiskCache] = None,
    *,
    ref_date: Optional[datetime.date] = None,
    timeout_sec: int = 25,
) -> tuple[dict[str, dict[str, Any]], Optional[str], str]:
    """Fetch full-market TWSE + TPEx director & related-party pledge ratios (v2.0 bulk OpenData).

    Refreshes on the 15th–20th monthly publication window (never hardcodes "16th only"),
    and falls back cleanly to previous month cache if upstream is unavailable.
    Returns `(pledge_map, pledge_month_or_None, source_status)`.
    """
    today = ref_date or datetime.date.today()
    # Window-aware cache key: check fresh daily during 15–20th publication window, otherwise bi-monthly
    if 15 <= today.day <= 20:
        cycle_tag = today.strftime("%Y-%m-%d")
        ttl_min = 60 * 18
    else:
        cycle_tag = f"{today.year:04d}-{today.month:02d}-{'H2' if today.day > 20 else 'H1'}"
        ttl_min = 60 * 24 * 14
    cache_key = f"anti_trap_pledge_v3_{cycle_tag}"
    last_good_key = "anti_trap_pledge_v3_last_good"

    if cache is not None:
        cached = cache.get(cache_key, ttl_minutes=ttl_min)
        if isinstance(cached, dict) and isinstance(cached.get("map"), dict) and cached["map"]:
            return cached["map"], (str(cached.get("month")).strip() or None if cached.get("month") else None), "cached"

    session = create_tw_session()
    merged: dict[str, dict[str, Any]] = {}
    months_seen: list[str] = []
    sources_ok: list[str] = []

    for label, url in (("TWSE", TWSE_PLEDGE_BULK_URL), ("TPEx", TPEX_PLEDGE_BULK_URL)):
        try:
            resp = session.get(url, timeout=timeout_sec)
            if resp.status_code == 200:
                parsed, ym = parse_pledge_t187ap11_rows(resp.json())
                if parsed:
                    merged.update(parsed)
                    if ym:
                        months_seen.append(ym)
                    sources_ok.append(f"{label}:{len(parsed)}")
        except Exception as exc:
            logger.warning("Failed fetching %s bulk pledge: %s", label, exc)
            continue

    eff_ym: Optional[str] = max(months_seen) if months_seen else None
    if merged:
        if cache is not None:
            payload = {"map": merged, "month": eff_ym}
            cache.set(cache_key, payload)
            cache.set(last_good_key, payload)
        return merged, eff_ym, f"live({','.join(sources_ok)})"

    if cache is not None:
        prev_good = cache.get(last_good_key, ttl_minutes=60 * 24 * 60)
        if isinstance(prev_good, dict) and isinstance(prev_good.get("map"), dict) and prev_good["map"]:
            return (
                prev_good["map"],
                (str(prev_good.get("month")).strip() or None if prev_good.get("month") else None),
                "stale_cache",
            )

    return {}, None, "unavailable"


def parse_company_capital_rows(rows: Any, *, market: str) -> dict[str, dict[str, Optional[int]]]:
    """Parse TWSE t187ap03_L / TPEx mopsfin_t187ap03_O -> {code: {paid_in_ntd, issued_lots}}."""
    if not isinstance(rows, list):
        return {}
    out: dict[str, dict[str, Optional[int]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): v for k, v in row.items()}
        code = str(
            cleaned.get("公司代號") or cleaned.get("SecuritiesCompanyCode") or ""
        ).strip().upper()
        if not code or not re.match(r"^[1-9]\d{3}$", code):
            continue
        paid_in = _to_float(
            cleaned.get("實收資本額") if market == "TW" else cleaned.get("Paidin.Capital.NTDollars")
        )
        shares = _to_float(
            cleaned.get("已發行普通股數或TDR原股發行股數") if market == "TW" else cleaned.get("IssueShares")
        )
        paid_int = int(round(paid_in)) if (paid_in is not None and paid_in > 0) else None
        lots_int = (
            int(shares // 1000)
            if (shares is not None and shares > 0)
            else (int(paid_int // 10_000) if paid_int else None)
        )
        out[code] = {"paid_in_ntd": paid_int, "issued_lots": lots_int}
    return out


def fetch_paid_in_capital_map(
    cache: Optional[LocalDiskCache] = None,
    *,
    timeout_sec: int = 20,
) -> dict[str, dict[str, Optional[int]]]:
    """Fetch full-market TWSE + TPEx paid-in capital (cached 7 days, for D1 < 2B NTD check)."""
    cache_key = "anti_trap_capital_v1"
    if cache is not None:
        cached = cache.get(cache_key, ttl_minutes=60 * 24 * 7)
        if isinstance(cached, dict) and cached:
            return cached

    session = create_tw_session()
    merged: dict[str, dict[str, Optional[int]]] = {}
    for market, url in (("TW", TWSE_COMPANY_INFO_URL), ("TWO", TPEX_COMPANY_INFO_URL)):
        try:
            resp = session.get(url, timeout=timeout_sec)
            if resp.status_code == 200:
                merged.update(parse_company_capital_rows(resp.json(), market=market))
        except Exception as exc:
            logger.warning("Failed fetching %s paid-in capital: %s", market, exc)
            continue

    if merged and cache is not None:
        cache.set(cache_key, merged)
    return merged


def parse_twse_daytrade_rwd(payload: Any) -> dict[str, int]:
    """Parse TWSE RWD `dayTrading/TWTB4U?date=...` -> {code: daytrade_shares}."""
    out: dict[str, int] = {}
    if isinstance(payload, dict):
        tables = payload.get("tables")
        rows = None
        if isinstance(tables, list):
            for tbl in tables:
                if isinstance(tbl, dict) and isinstance(tbl.get("data"), list) and len(tbl["data"]) > 5:
                    rows = tbl["data"]
                    break
        if rows is None and isinstance(payload.get("data"), list):
            rows = payload["data"]
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, list) or len(row) < 4:
                    continue
                code = str(row[0] or "").strip().upper()
                if not code or not re.match(r"^(?:[1-9]\d{3}|00\d{2,4}[A-Z]?)$", code):
                    continue
                dt_shares = _to_float(row[3])
                if dt_shares is not None and dt_shares >= 0:
                    out[code] = int(round(dt_shares))
    return out


def parse_tpex_daytrade_stat(payload: Any) -> dict[str, int]:
    """Parse TPEx `POST www/zh-tw/intraday/stat` (`type=Daily`) -> {code: daytrade_shares}."""
    out: dict[str, int] = {}
    if isinstance(payload, dict) and isinstance(payload.get("tables"), list):
        for tbl in payload["tables"]:
            if isinstance(tbl, dict) and isinstance(tbl.get("data"), list) and len(tbl["data"]) > 5:
                for row in tbl["data"]:
                    if not isinstance(row, list) or len(row) < 4:
                        continue
                    code = str(row[0] or "").strip().upper()
                    if not code or not re.match(r"^(?:[1-9]\d{3}|00\d{2,4}[A-Z]?)$", code):
                        continue
                    dt_shares = _to_float(row[3])
                    if dt_shares is not None and dt_shares >= 0:
                        out[code] = int(round(dt_shares))
                break
    return out


def fetch_daytrade_shares_map(
    cache: Optional[LocalDiskCache] = None,
    *,
    ref_date: Optional[datetime.date] = None,
    timeout_sec: int = 18,
) -> dict[str, int]:
    """Fetch full-market TWSE + TPEx daily day-trade shares (`當日沖銷交易成交股數`) with fallback to prior trading days."""
    today = ref_date or datetime.date.today()
    cache_key = f"anti_trap_daytrade_v2_{today.strftime('%Y%m%d')}"
    if cache is not None:
        cached = cache.get(cache_key, ttl_minutes=90)
        if isinstance(cached, dict) and cached:
            return {str(k): int(v) for k, v in cached.items()}

    session = create_tw_session()
    merged: dict[str, int] = {}

    # Try ref_date and up to 4 prior calendar days (handles weekends / holidays cleanly)
    candidate_dates = [today - datetime.timedelta(days=offset) for offset in range(5)]

    for dt_cand in candidate_dates:
        if dt_cand.weekday() >= 5:
            continue
        try:
            r_tw = session.get(
                TWSE_DAYTRADE_RWD_URL,
                params={"date": dt_cand.strftime("%Y%m%d"), "response": "json"},
                headers={"Referer": "https://www.twse.com.tw/"},
                timeout=timeout_sec,
            )
            if r_tw.status_code == 200:
                parsed_tw = parse_twse_daytrade_rwd(r_tw.json())
                if parsed_tw:
                    merged.update(parsed_tw)
                    break
        except Exception:
            continue

    for dt_cand in candidate_dates:
        if dt_cand.weekday() >= 5:
            continue
        try:
            r_tp = session.post(
                TPEX_DAYTRADE_STAT_URL,
                data={"type": "Daily", "date": dt_cand.strftime("%Y/%m/%d"), "response": "json"},
                headers={"Referer": "https://www.tpex.org.tw/"},
                timeout=timeout_sec,
            )
            if r_tp.status_code == 200:
                parsed_tp = parse_tpex_daytrade_stat(r_tp.json())
                if parsed_tp:
                    merged.update(parsed_tp)
                    break
        except Exception:
            continue

    if merged and cache is not None:
        cache.set(cache_key, merged)
    return merged


def analyze_broker_rows_v2(
    rows: Sequence[dict[str, Any]],
    *,
    watchlist_branches: Sequence[str],
    total_volume_shares: Optional[float] = None,
) -> dict[str, Any]:
    """Evaluate v2.0 D2 `BLACKLIST_BROKER_DUMP` with STRICT exact branch match (`==`).

    Triggered if ANY watchlist branch satisfies either path:
      - Path (a): T-1 net buy in full-market top 2 AND T net sell (`|net|` when `net < 0`) >= 50% of T-1 net buy.
      - Path (b): T-1 net buy in full-market top 5 AND T net sell >= 50% of T-1 net buy;
                  OR within last 3 trading days, appears in BOTH top-5 buy and top-5 sell on >= 2 days.
    Foreign institutional brokers are NEVER included in `watchlist_branches`.
    """
    if not rows:
        return {"is_broker_dump": False, "brokers_hit": [], "traces": []}

    dates_sorted = sorted({str(r.get("date") or "")[:10] for r in rows if isinstance(r, dict) and r.get("date")})
    if not dates_sorted:
        return {"is_broker_dump": False, "brokers_hit": [], "traces": []}

    def _agg_day(dt_str: str) -> dict[str, float]:
        net_m: dict[str, float] = {}
        for r in rows:
            if not isinstance(r, dict) or str(r.get("date") or "")[:10] != dt_str:
                continue
            b_name = str(r.get("branch") or r.get("securities_trader") or r.get("broker") or "").strip()
            if not b_name:
                continue
            if r.get("net_lots") is not None:
                net_sh = (_to_float(r.get("net_lots")) or 0.0) * 1000.0
            elif r.get("buy_lots") is not None or r.get("sell_lots") is not None:
                net_sh = ((_to_float(r.get("buy_lots")) or 0.0) - (_to_float(r.get("sell_lots")) or 0.0)) * 1000.0
            else:
                net_sh = (_to_float(r.get("buy")) or 0.0) - (_to_float(r.get("sell")) or 0.0)
            net_m[b_name] = net_m.get(b_name, 0.0) + net_sh
        return net_m

    exact_wl: dict[str, str] = {
        _norm_broker_exact(b): str(b).strip()
        for b in watchlist_branches
        if str(b).strip()
    }
    if not exact_wl:
        return {"is_broker_dump": False, "brokers_hit": [], "traces": []}

    latest_date = dates_sorted[-1]
    prev_date = dates_sorted[-2] if len(dates_sorted) >= 2 else ""
    day_nets: dict[str, dict[str, float]] = {d: _agg_day(d) for d in dates_sorted[-3:]}

    traces: list[dict[str, Any]] = []
    dumped_brokers: list[str] = []

    # Path (a) [T-1 full-market top 2 -> T dump >= 50%] & Path (b1) [T-1 top 5 -> T dump >= 50%]
    if prev_date:
        net_prev = day_nets.get(prev_date, {})
        net_t = day_nets.get(latest_date, {})
        prev_ranked = sorted(((b, sh) for b, sh in net_prev.items() if sh > 0), key=lambda x: x[1], reverse=True)
        for rank_idx, (raw_name, prev_buy_sh) in enumerate(prev_ranked[:5], start=1):
            norm_n = _norm_broker_exact(raw_name)
            disp = exact_wl.get(norm_n)
            if disp is None:
                continue
            t_net = sum(sh_t for raw_t, sh_t in net_t.items() if _norm_broker_exact(raw_t) == norm_n)
            if t_net < 0 and abs(t_net) >= (prev_buy_sh * 0.50):
                path_lbl = "path_a_top2_dump" if rank_idx <= 2 else "path_b_top5_dump"
                if disp not in dumped_brokers:
                    dumped_brokers.append(disp)
                traces.append({
                    "date": latest_date,
                    "prev_date": prev_date,
                    "rank": rank_idx,
                    "broker": disp,
                    "path": path_lbl,
                    "net_buy_lots": int(round(prev_buy_sh / 1000.0)),
                    "t_sell_lots": int(round(abs(t_net) / 1000.0)),
                    "is_t1_dump": True,
                    "is_broker_dump": True,
                })

    # Path (b2): Within last 3 trading days, watchlist branch appears in BOTH top-5 buy and top-5 sell on >= 2 days
    if len(dates_sorted) >= 2:
        win3 = dates_sorted[-3:]
        top5_buy_days: dict[str, int] = defaultdict(int)
        top5_sell_days: dict[str, int] = defaultdict(int)
        for d_str in win3:
            nm = day_nets.get(d_str, {})
            buys = sorted(((b, sh) for b, sh in nm.items() if sh > 0), key=lambda x: x[1], reverse=True)[:5]
            sells = sorted(((b, sh) for b, sh in nm.items() if sh < 0), key=lambda x: x[1])[:5]
            seen_b: set[str] = set()
            seen_s: set[str] = set()
            for raw_n, _ in buys:
                disp = exact_wl.get(_norm_broker_exact(raw_n))
                if disp and disp not in seen_b:
                    seen_b.add(disp)
                    top5_buy_days[disp] += 1
            for raw_n, _ in sells:
                disp = exact_wl.get(_norm_broker_exact(raw_n))
                if disp and disp not in seen_s:
                    seen_s.add(disp)
                    top5_sell_days[disp] += 1
        for disp in set(top5_buy_days) & set(top5_sell_days):
            if top5_buy_days[disp] >= 2 and top5_sell_days[disp] >= 2:
                if disp not in dumped_brokers:
                    dumped_brokers.append(disp)
                traces.append({
                    "date": latest_date,
                    "broker": disp,
                    "path": "path_b_3d_churn",
                    "buy_days": top5_buy_days[disp],
                    "sell_days": top5_sell_days[disp],
                    "is_t1_dump": True,
                    "is_broker_dump": True,
                })

    return {
        "date": latest_date,
        "is_broker_dump": bool(dumped_brokers),
        "brokers_hit": dumped_brokers,
        "traces": traces[:6],
    }


# Compatibility alias for callers using previous helper name
def analyze_finmind_broker_rows(
    rows: Sequence[dict[str, Any]],
    *,
    blacklist_brokers: Sequence[str],
    total_volume_shares: Optional[float] = None,
) -> dict[str, Any]:
    return analyze_broker_rows_v2(
        rows,
        watchlist_branches=blacklist_brokers,
        total_volume_shares=total_volume_shares,
    )


def load_manual_broker_csv_rows(
    manual_dir: Path,
    code: str,
    *,
    ref_date: Optional[datetime.date] = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Read optional user-exported Sanzhu CSVs `data/manual_brokers/{YYYYMMDD}_{code}.csv`.

    Returns `(rows, t_day_loaded)`. Requires T and T-1 files for dump detection; malformed
    files are logged and skipped without ever crashing the batch (§3.D2, §8).
    """
    if not manual_dir.exists() or not manual_dir.is_dir():
        return [], False
    cu = str(code or "").strip().upper().split(".")[0]
    pat = re.compile(rf"^(\d{{8}})_{re.escape(cu)}\.csv$", re.IGNORECASE)
    matched: list[tuple[str, Path]] = []
    for p in manual_dir.iterdir():
        if not p.is_file():
            continue
        m = pat.match(p.name)
        if m:
            matched.append((m.group(1), p))
    if not matched:
        return [], False
    matched.sort(key=lambda x: x[0])

    # Load up to latest 3 trading days (T-2, T-1, T)
    rows_out: list[dict[str, Any]] = []
    loaded_days = 0
    for ymd, path in matched[-3:]:
        dt_iso = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
        try:
            text = path.read_text(encoding="utf-8-sig")
            if not text.strip():
                logger.warning("Empty manual broker CSV skipped: %s", path.name)
                continue
            reader = csv.DictReader(io.StringIO(text))
            day_rows: list[dict[str, Any]] = []
            for raw in reader:
                if not isinstance(raw, dict):
                    continue
                cleaned = {str(k or "").strip(): v for k, v in raw.items()}
                broker = str(
                    cleaned.get("branch")
                    or cleaned.get("券商分點")
                    or cleaned.get("分點")
                    or cleaned.get("securities_trader")
                    or cleaned.get("broker")
                    or ""
                ).strip()
                if not broker:
                    continue
                net_lots = _to_float(cleaned.get("net_lots") or cleaned.get("買賣超") or cleaned.get("淨買超"))
                buy_lots = _to_float(cleaned.get("buy_lots") or cleaned.get("買進張數") or cleaned.get("買進"))
                sell_lots = _to_float(cleaned.get("sell_lots") or cleaned.get("賣出張數") or cleaned.get("賣出"))
                buy_sh = _to_float(cleaned.get("買進股數") or cleaned.get("buy"))
                sell_sh = _to_float(cleaned.get("賣出股數") or cleaned.get("sell"))

                if net_lots is None and buy_lots is None and sell_lots is None and buy_sh is None and sell_sh is None:
                    continue
                row_date = str(cleaned.get("date") or dt_iso).strip()[:10]
                if net_lots is not None:
                    day_rows.append({"date": row_date, "branch": broker, "net_lots": net_lots})
                elif buy_lots is not None or sell_lots is not None:
                    day_rows.append({
                        "date": row_date,
                        "branch": broker,
                        "buy_lots": buy_lots or 0.0,
                        "sell_lots": sell_lots or 0.0,
                    })
                else:
                    day_rows.append({
                        "date": row_date,
                        "branch": broker,
                        "buy": buy_sh or 0.0,
                        "sell": sell_sh or 0.0,
                    })
            if day_rows:
                rows_out.extend(day_rows)
                loaded_days += 1
            else:
                logger.warning("Malformed/no-valid-rows manual broker CSV skipped: %s", path.name)
        except Exception as exc:
            logger.warning("Failed parsing manual broker CSV %s: %s", path.name, exc)
            continue

    return rows_out, loaded_days > 0


def fetch_blacklist_broker_hits_map(
    codes: Sequence[str],
    *,
    blacklist_brokers: Sequence[str],
    volume_lots_by_code: Optional[dict[str, int]] = None,
    manual_brokers_dir: Optional[Path] = None,
    cache: Optional[LocalDiskCache] = None,
    ref_date: Optional[datetime.date] = None,
    max_queries: int = 45,
    timeout_sec: int = 10,
) -> tuple[dict[str, dict[str, Any]], str]:
    """Read optional manual Sanzhu broker CSVs (`data/manual_brokers/{YYYYMMDD}_{code}.csv`).

    Per v2.0 §3.D2: no free official broker endpoint exists; D2 runs strictly off optional
    manual CSVs. When no CSV exists for a stock, D2 skips silently with `broker_csv_loaded=False`.
    """
    today = ref_date or datetime.date.today()
    dedup_codes: list[str] = []
    seen: set[str] = set()
    for c in codes:
        cu = str(c or "").strip().upper().split(".")[0]
        if cu and cu not in seen and re.match(r"^[1-9]\d{3}$", cu):
            seen.add(cu)
            dedup_codes.append(cu)
    targets = dedup_codes[: max(0, int(max_queries))]
    if not targets or manual_brokers_dir is None:
        return {}, "manual_csv_idle"

    results: dict[str, dict[str, Any]] = {}
    csv_hits = 0
    for cu in targets:
        vol_lots = (volume_lots_by_code or {}).get(cu)
        vol_shares = float(vol_lots) * 1000.0 if (vol_lots and vol_lots > 0) else None
        csv_rows, loaded = load_manual_broker_csv_rows(manual_brokers_dir, cu, ref_date=today)
        if loaded and csv_rows:
            parsed = analyze_broker_rows_v2(
                csv_rows,
                watchlist_branches=blacklist_brokers,
                total_volume_shares=vol_shares,
            )
            parsed["broker_csv_loaded"] = True
            results[cu] = parsed
            csv_hits += 1

    return results, f"manual_csv({csv_hits}/{len(targets)})"
