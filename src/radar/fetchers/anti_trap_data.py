from __future__ import annotations

"""Official TWSE / TPEx / MOPS / Optional Manual Broker CSV data fetchers (v2.0).

Strict data-integrity & calibration rules:
- Exact broker branch matching (`==` after dash/space normalization) — prevents
  substring false positives like matching "群益金鼎" against "群益金鼎-大安".
- Pure local day-trade brokers only; foreign institutional brokers excluded.
- Behavioral T-1 buy top-2 (>= 100 lots) -> T sell (> 50% of T-1 buy) verification.
- Explicit `pledge_month` (e.g. "2026-11") tracked for monthly director pledge data.
- Optional manual 三竹 broker CSV hook at `data/manual_brokers/{YYYYMMDD}_{code}.csv`.
"""

import csv
import datetime
import io
import os
import re
from pathlib import Path
from typing import Any, Optional, Sequence
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.http_client import create_tw_session

TWSE_PLEDGE_OPENAPI_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap09_L"
TPEX_PLEDGE_OPENAPI_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap09_O"
TWSE_DAYTRADE_RWD_URL = "https://www.twse.com.tw/rwd/zh/dayTrading/TWTB4U"
TWSE_DAYTRADE_OPENAPI_URL = "https://openapi.twse.com.tw/v1/exchangeReport/TWTB4U"
TPEX_DAYTRADE_OPENAPI_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_day_trading"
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


def _parse_roc_ym(raw: str) -> str:
    """Convert ROC year-month like '11511' / '115/11' or AD '2026-11' to 'YYYY-MM'."""
    s = str(raw or "").strip()
    m_ad = re.match(r"^(20\d{2})[-/.]?(\d{1,2})", s)
    if m_ad:
        return f"{int(m_ad.group(1)):04d}-{int(m_ad.group(2)):02d}"
    m_roc = re.match(r"^(\d{3})[-/.]?(\d{1,2})", s)
    if m_roc:
        return f"{int(m_roc.group(1)) + 1911:04d}-{int(m_roc.group(2)):02d}"
    return ""


def parse_pledge_openapi_rows(rows: Any) -> tuple[dict[str, float], str]:
    """Parse TWSE/TPEx t187ap09 director + related-party pledge OpenAPI rows.

    Returns `({code: pledge_pct}, pledge_data_month)`.
    """
    if not isinstance(rows, list):
        return {}, ""
    out: dict[str, float] = {}
    months: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): v for k, v in row.items()}
        code = str(
            cleaned.get("公司代號")
            or cleaned.get("證券代號")
            or cleaned.get("SecuritiesCompanyCode")
            or ""
        ).strip().upper()
        if not code or not re.match(r"^[1-9]\d{3}$", code):
            continue
        for mk in ("資料年月", "年月", "出表日期", "Date"):
            if mk in cleaned and cleaned[mk]:
                ym = _parse_roc_ym(str(cleaned[mk]))
                if ym:
                    months.append(ym)
                    break

        ratio_direct = None
        for rk in ("全體董監設質比例", "設質比率", "董監事設質比率", "質押比率", "設質比例"):
            if rk in cleaned:
                ratio_direct = _to_float(cleaned.get(rk))
                if ratio_direct is not None:
                    break
        if ratio_direct is not None and 0.0 <= ratio_direct <= 100.0:
            out[code] = round(ratio_direct, 2)
            continue

        # Sum directors + related parties if separate columns exist
        pledged_total = 0.0
        held_total = 0.0
        found_p = False
        found_h = False
        for pk in ("全體董監設質股數", "董監事設質股數", "設質股數", "全體董事設質股數", "關係人設質股數", "利用他人名義設質股數"):
            if pk in cleaned:
                v = _to_float(cleaned.get(pk))
                if v is not None and v >= 0:
                    pledged_total += v
                    found_p = True
        for hk in ("全體董監持股", "全體董監持股數", "董監事持股數", "全體董事持股數", "持股股數", "關係人持股數", "利用他人名義持股數"):
            if hk in cleaned:
                v = _to_float(cleaned.get(hk))
                if v is not None and v >= 0:
                    held_total += v
                    found_h = True
        if found_p and found_h and held_total > 0:
            out[code] = round(min(100.0, (pledged_total / held_total) * 100.0), 2)

    pledge_month = max(months) if months else ""
    return out, pledge_month


def fetch_director_pledge_map(
    cache: Optional[LocalDiskCache] = None,
    *,
    ref_date: Optional[datetime.date] = None,
    timeout_sec: int = 18,
) -> tuple[dict[str, float], str, str]:
    """Fetch TWSE + TPEx director pledge ratios with monthly cache.

    Returns `(pledge_map, pledge_month, source_status)`.
    """
    today = ref_date or datetime.date.today()
    prev_month_dt = today.replace(day=1) - datetime.timedelta(days=1)
    default_ym = f"{prev_month_dt.year:04d}-{prev_month_dt.month:02d}"
    cycle_tag = f"{today.year:04d}-{today.month:02d}-{'H2' if today.day >= 16 else 'H1'}"
    cache_key = f"anti_trap_pledge_v2_{cycle_tag}"
    if cache is not None:
        cached = cache.get(cache_key, ttl_minutes=60 * 24 * 20)
        if isinstance(cached, dict) and isinstance(cached.get("map"), dict) and cached["map"]:
            return (
                {str(k): float(v) for k, v in cached["map"].items()},
                str(cached.get("month") or default_ym),
                "cached",
            )

    session = create_tw_session()
    merged: dict[str, float] = {}
    months_seen: list[str] = []
    sources_ok: list[str] = []

    for label, url in (("TWSE", TWSE_PLEDGE_OPENAPI_URL), ("TPEx", TPEX_PLEDGE_OPENAPI_URL)):
        try:
            resp = session.get(url, timeout=timeout_sec)
            if resp.status_code == 200:
                parsed, ym = parse_pledge_openapi_rows(resp.json())
                if parsed:
                    merged.update(parsed)
                    if ym:
                        months_seen.append(ym)
                    sources_ok.append(f"{label}:{len(parsed)}")
        except Exception:
            continue

    eff_ym = max(months_seen) if months_seen else default_ym
    if merged and cache is not None:
        cache.set(cache_key, {"map": merged, "month": eff_ym})
        return merged, eff_ym, f"live({','.join(sources_ok)})"

    if cache is not None:
        prev_day = today - datetime.timedelta(days=16)
        prev_tag = f"{prev_day.year:04d}-{prev_day.month:02d}-{'H2' if prev_day.day >= 16 else 'H1'}"
        prev_cached = cache.get(f"anti_trap_pledge_v2_{prev_tag}", ttl_minutes=60 * 24 * 45)
        if isinstance(prev_cached, dict) and isinstance(prev_cached.get("map"), dict) and prev_cached["map"]:
            return (
                {str(k): float(v) for k, v in prev_cached["map"].items()},
                str(prev_cached.get("month") or default_ym),
                f"stale_cache({prev_tag})",
            )

    return {}, "", "unavailable"


def parse_twse_daytrade_rwd(payload: Any) -> dict[str, float]:
    """Parse TWSE TWTB4U JSON -> {code: daytrade_shares}."""
    out: dict[str, float] = {}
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
                    out[code] = dt_shares
    elif isinstance(payload, list):
        for row in payload:
            if not isinstance(row, dict):
                continue
            cleaned = {str(k).strip(): v for k, v in row.items()}
            code = str(cleaned.get("Code") or cleaned.get("證券代號") or "").strip().upper()
            if not code or not re.match(r"^(?:[1-9]\d{3}|00\d{2,4}[A-Z]?)$", code):
                continue
            dt_shares = _to_float(
                cleaned.get("Volume")
                or cleaned.get("當日沖銷交易成交股數")
                or cleaned.get("DayTradingVolume")
            )
            if dt_shares is not None and dt_shares >= 0:
                out[code] = dt_shares
    return out


def parse_tpex_daytrade_openapi(rows: Any) -> dict[str, float]:
    """Parse TPEx daily day-trading OpenAPI rows -> {code: daytrade_shares}."""
    if not isinstance(rows, list):
        return {}
    out: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        cleaned = {str(k).strip(): v for k, v in row.items()}
        code = str(
            cleaned.get("SecuritiesCompanyCode")
            or cleaned.get("證券代號")
            or cleaned.get("Code")
            or ""
        ).strip().upper()
        if not code or not re.match(r"^(?:[1-9]\d{3}|00\d{2,4}[A-Z]?)$", code):
            continue
        dt_shares = _to_float(
            cleaned.get("DayTradingVolume")
            or cleaned.get("當日沖銷交易成交股數")
            or cleaned.get("Volume")
        )
        if dt_shares is not None and dt_shares >= 0:
            out[code] = dt_shares
    return out


def fetch_daytrade_shares_map(
    cache: Optional[LocalDiskCache] = None,
    *,
    ref_date: Optional[datetime.date] = None,
    timeout_sec: int = 15,
) -> dict[str, float]:
    """Fetch full-market TWSE + TPEx daily day-trade shares (`當日沖銷交易成交股數`)."""
    today = ref_date or datetime.date.today()
    cache_key = f"anti_trap_daytrade_shares_{today.strftime('%Y%m%d')}"
    if cache is not None:
        cached = cache.get(cache_key, ttl_minutes=90)
        if isinstance(cached, dict) and cached:
            return {str(k): float(v) for k, v in cached.items()}

    session = create_tw_session()
    merged: dict[str, float] = {}

    try:
        r_open = session.get(TWSE_DAYTRADE_OPENAPI_URL, timeout=timeout_sec)
        if r_open.status_code == 200:
            merged.update(parse_twse_daytrade_rwd(r_open.json()))
    except Exception:
        pass
    if not merged:
        try:
            r_rwd = session.get(
                TWSE_DAYTRADE_RWD_URL,
                params={"response": "json"},
                timeout=timeout_sec,
            )
            if r_rwd.status_code == 200:
                merged.update(parse_twse_daytrade_rwd(r_rwd.json()))
        except Exception:
            pass

    try:
        r_tpex = session.get(TPEX_DAYTRADE_OPENAPI_URL, timeout=timeout_sec)
        if r_tpex.status_code == 200:
            merged.update(parse_tpex_daytrade_openapi(r_tpex.json()))
    except Exception:
        pass

    if merged and cache is not None:
        cache.set(cache_key, merged)
    return merged


def analyze_finmind_broker_rows(
    rows: Sequence[dict[str, Any]],
    *,
    blacklist_brokers: Sequence[str],
    total_volume_shares: Optional[float] = None,
) -> dict[str, Any]:
    """Aggregate broker daily rows using STRICT exact branch matching (`==`) + T-1 -> T dump verification."""
    if not rows:
        return {"brokers_hit": [], "net_buy_shares": 0.0, "share_of_volume_pct": None, "traces": []}

    dates_sorted = sorted({str(r.get("date") or "")[:10] for r in rows if isinstance(r, dict) and r.get("date")})
    if not dates_sorted:
        return {"brokers_hit": [], "net_buy_shares": 0.0, "share_of_volume_pct": None, "traces": []}

    latest_date = dates_sorted[-1]
    prev_date = dates_sorted[-2] if len(dates_sorted) >= 2 else ""

    def _agg_day(dt: str) -> tuple[dict[str, float], float]:
        net_m: dict[str, float] = {}
        gross = 0.0
        for r in rows:
            if not isinstance(r, dict) or str(r.get("date") or "")[:10] != dt:
                continue
            b_name = str(r.get("securities_trader") or r.get("broker") or "").strip()
            if not b_name:
                continue
            buy_sh = _to_float(r.get("buy")) or 0.0
            sell_sh = _to_float(r.get("sell")) or 0.0
            gross += buy_sh
            net_m[b_name] = net_m.get(b_name, 0.0) + (buy_sh - sell_sh)
        return net_m, gross

    net_t, gross_t = _agg_day(latest_date)
    net_prev, _ = _agg_day(prev_date) if prev_date else ({}, 0.0)

    # STRICT EXACT match dictionary: normalized_name -> display_name
    exact_bl: dict[str, str] = {
        _norm_broker_exact(b): str(b).strip()
        for b in blacklist_brokers
        if str(b).strip()
    }

    denom = float(total_volume_shares) if (total_volume_shares and total_volume_shares > 0) else gross_t
    traces: list[dict[str, Any]] = []
    hit_sum: dict[str, float] = {}

    # 1. Check T-1 Top-2 Buy (>= 100 lots) -> T Dump (> 50% sold) behavioral rule first
    if prev_date and net_prev:
        prev_ranked = sorted(((b, sh) for b, sh in net_prev.items() if sh > 0), key=lambda x: x[1], reverse=True)
        for rank_idx, (raw_name, prev_buy_sh) in enumerate(prev_ranked[:5], start=1):
            norm_n = _norm_broker_exact(raw_name)
            disp = exact_bl.get(norm_n)
            if disp is None or rank_idx > 2 or prev_buy_sh < 100_000:
                continue
            # Check T net sell for same exact broker
            t_net = 0.0
            for raw_t, sh_t in net_t.items():
                if _norm_broker_exact(raw_t) == norm_n:
                    t_net += sh_t
            if t_net < 0 and abs(t_net) > (prev_buy_sh * 0.5):
                hit_sum[disp] = hit_sum.get(disp, 0.0) + prev_buy_sh
                traces.append(
                    {
                        "date": latest_date,
                        "prev_date": prev_date,
                        "rank": rank_idx,
                        "broker": disp,
                        "net_buy_lots": int(round(prev_buy_sh / 1000.0)),
                        "net_buy_shares": int(round(prev_buy_sh)),
                        "t_sell_lots": int(round(abs(t_net) / 1000.0)),
                        "vol_ratio_pct": round((prev_buy_sh / denom) * 100.0, 2) if denom > 0 else None,
                        "is_t1_dump": True,
                    }
                )

    # 2. Check today's exact blacklist top-buyers (warning of potential next-day open dump)
    t_ranked = sorted(((b, sh) for b, sh in net_t.items() if sh > 0), key=lambda x: x[1], reverse=True)
    for rank_idx, (raw_name, net_sh) in enumerate(t_ranked, start=1):
        norm_n = _norm_broker_exact(raw_name)
        disp = exact_bl.get(norm_n)
        if disp is None:
            continue
        net_lots = int(round(net_sh / 1000.0))
        vol_ratio = round((net_sh / denom) * 100.0, 2) if denom > 0 else None
        hit_sum[disp] = hit_sum.get(disp, 0.0) + net_sh
        if rank_idx <= 5 or net_lots >= 100 or (vol_ratio is not None and vol_ratio >= 2.0):
            traces.append(
                {
                    "date": latest_date,
                    "rank": rank_idx,
                    "broker": disp,
                    "net_buy_lots": net_lots,
                    "net_buy_shares": int(round(net_sh)),
                    "vol_ratio_pct": vol_ratio,
                    "is_t1_dump": False,
                }
            )

    ordered_hits = sorted(hit_sum.items(), key=lambda x: x[1], reverse=True)
    tot_hit_net = sum(v for _, v in ordered_hits)
    share_pct = round((tot_hit_net / denom) * 100.0, 2) if denom > 0 and tot_hit_net > 0 else None

    return {
        "date": latest_date,
        "brokers_hit": [k for k, v in ordered_hits if v >= 50_000 or (denom > 0 and (v / denom) >= 0.02)],
        "net_buy_shares": tot_hit_net,
        "share_of_volume_pct": share_pct,
        "traces": traces[:5],
    }


def load_manual_broker_csv_rows(
    manual_dir: Path,
    code: str,
    *,
    ref_date: Optional[datetime.date] = None,
) -> list[dict[str, Any]]:
    """Optional Hook (Rule D3): read user-exported 三竹/券商分點 CSVs `{YYYYMMDD}_{code}.csv` (up to 2 latest days)."""
    if not manual_dir.exists() or not manual_dir.is_dir():
        return []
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
        return []
    matched.sort(key=lambda x: x[0])
    rows_out: list[dict[str, Any]] = []
    for ymd, path in matched[-2:]:
        dt_iso = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
        try:
            text = path.read_text(encoding="utf-8-sig")
        except Exception:
            continue
        reader = csv.DictReader(io.StringIO(text))
        for raw in reader:
            cleaned = {str(k or "").strip(): v for k, v in raw.items()}
            broker = str(cleaned.get("券商分點") or cleaned.get("分點") or cleaned.get("securities_trader") or cleaned.get("broker") or "").strip()
            if not broker:
                continue
            buy_v = _to_float(cleaned.get("買進股數") or cleaned.get("buy"))
            sell_v = _to_float(cleaned.get("賣出股數") or cleaned.get("sell"))
            if buy_v is None and ("買進張數" in cleaned or "買超張數" in cleaned):
                buy_v = (_to_float(cleaned.get("買進張數") or cleaned.get("買超張數")) or 0.0) * 1000.0
            if sell_v is None and ("賣出張數" in cleaned or "賣超張數" in cleaned):
                sell_v = (_to_float(cleaned.get("賣出張數") or cleaned.get("賣超張數")) or 0.0) * 1000.0
            rows_out.append({"date": dt_iso, "securities_trader": broker, "buy": buy_v or 0.0, "sell": sell_v or 0.0})
    return rows_out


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
    """Query optional local manual broker CSV first, then FinMind broker report for prioritized codes."""
    today = ref_date or datetime.date.today()
    start_str = (today - datetime.timedelta(days=5)).isoformat()
    end_str = today.isoformat()
    token = str(os.getenv("FINMIND_TOKEN") or os.getenv("FINMIND_API_TOKEN") or "").strip()

    dedup_codes: list[str] = []
    seen: set[str] = set()
    for c in codes:
        cu = str(c or "").strip().upper().split(".")[0]
        if cu and cu not in seen and re.match(r"^[1-9]\d{3}$", cu):
            seen.add(cu)
            dedup_codes.append(cu)
    targets = dedup_codes[: max(0, int(max_queries))]
    if not targets:
        return {}, "empty"

    session = create_tw_session()
    results: dict[str, dict[str, Any]] = {}
    live_calls = 0
    csv_hits = 0
    quota_stopped = False

    for cu in targets:
        vol_lots = (volume_lots_by_code or {}).get(cu)
        vol_shares = float(vol_lots) * 1000.0 if (vol_lots and vol_lots > 0) else None

        # Priority 1: Optional Manual Broker CSV hook (`data/manual_brokers/{YYYYMMDD}_{code}.csv`)
        if manual_brokers_dir is not None:
            csv_rows = load_manual_broker_csv_rows(manual_brokers_dir, cu, ref_date=today)
            if csv_rows:
                parsed = analyze_finmind_broker_rows(
                    csv_rows,
                    blacklist_brokers=blacklist_brokers,
                    total_volume_shares=vol_shares,
                )
                parsed["broker_csv_loaded"] = True
                results[cu] = parsed
                csv_hits += 1
                continue

        # Priority 2: FinMind broker trading daily report (cached 6h, graceful stop on quota)
        ckey = f"anti_trap_broker_v2_{cu}_{today.strftime('%Y%m%d')}"
        rows: Any = None
        if cache is not None:
            rows = cache.get(ckey, ttl_minutes=360)
        if rows is None:
            if quota_stopped:
                continue
            params: dict[str, str] = {
                "dataset": "TaiwanStockTradingDailyReport",
                "data_id": cu,
                "start_date": start_str,
                "end_date": end_str,
            }
            if token:
                params["token"] = token
            try:
                resp = session.get(FINMIND_DATA_URL, params=params, timeout=timeout_sec)
                live_calls += 1
                if resp.status_code in (402, 429):
                    quota_stopped = True
                    continue
                if resp.status_code == 200:
                    js = resp.json()
                    if isinstance(js, dict) and js.get("status") == 200 and isinstance(js.get("data"), list):
                        rows = js["data"]
                        if cache is not None:
                            cache.set(ckey, rows)
                    elif isinstance(js, dict) and js.get("status") in (402, 429):
                        quota_stopped = True
                        continue
            except Exception:
                continue

        if isinstance(rows, list) and rows:
            parsed = analyze_finmind_broker_rows(
                rows,
                blacklist_brokers=blacklist_brokers,
                total_volume_shares=vol_shares,
            )
            parsed["broker_csv_loaded"] = False
            results[cu] = parsed

    status = f"ok({len(results)}/{len(targets)}, csv={csv_hits}, calls={live_calls}" + (", quota_limited)" if quota_stopped else ")")
    return results, status
