from __future__ import annotations

"""Pure offline deterministic exporter for the tw_stock_radar -> DSA bridge contract.

Strict red line compliance: NO network imports, NO fabrication of missing numbers,
atomic file writes only.
"""

import json
import os
from pathlib import Path
from typing import Iterable

from radar.schemas import (
    DataFreshness,
    MarketScreenerResult,
    RadarDsaBridgeExportV1,
    RadarDsaBridgePick,
    ScreenerPick,
    WatchlistItem,
)


def _canonical_tw_code(code: str, market: str) -> str:
    clean = str(code or "").strip().upper()
    if clean.endswith((".TW", ".TWO")):
        return clean
    suffix = "TWO" if str(market or "").strip().upper() == "TWO" else "TW"
    return f"{clean}.{suffix}"


def _convert_picks(
    picks: Iterable[ScreenerPick],
    *,
    disposal_set: set[str],
    notice_set: set[str],
) -> list[RadarDsaBridgePick]:
    seen: set[str] = set()
    rows: list[RadarDsaBridgePick] = []
    for raw in picks:
        code = str(raw.code or "").strip().upper()
        if not code:
            continue
        stock_code = _canonical_tw_code(code, raw.market)
        if stock_code in seen:
            continue
        seen.add(stock_code)
        rows.append(
            RadarDsaBridgePick(
                rank=len(rows) + 1,
                stock_code=stock_code,
                code=code,
                name=raw.name,
                market=raw.market,
                industry=raw.industry,
                recommendation=raw.recommendation,
                score=round(float(raw.score), 2),
                close=raw.close,
                pct_change=raw.pct_change,
                turnover_m=raw.turnover_m,
                volume_lots=int(raw.volume_lots or 0),
                pe_ratio=raw.pe_ratio,
                pb_ratio=raw.pb_ratio,
                dividend_yield_pct=raw.dividend_yield_pct,
                rev_yoy_pct=raw.rev_yoy_pct,
                rev_cum_yoy_pct=raw.rev_cum_yoy_pct,
                foreign_5d_lots=int(raw.foreign_5d_lots or 0),
                trust_5d_lots=int(raw.trust_5d_lots or 0),
                dealer_5d_lots=int(getattr(raw, "dealer_5d_lots", 0) or 0),
                total_5d_lots=int(raw.total_5d_lots or 0),
                foreign_1d_lots=int(getattr(raw, "foreign_1d_lots", 0) or 0),
                trust_1d_lots=int(getattr(raw, "trust_1d_lots", 0) or 0),
                dealer_1d_lots=int(getattr(raw, "dealer_1d_lots", 0) or 0),
                total_1d_lots=int(getattr(raw, "total_1d_lots", 0) or 0),
                chips_latest_date=str(getattr(raw, "chips_latest_date", "") or ""),
                chips_windows=dict(getattr(raw, "chips_windows", {}) or {}),
                chips_days=int(getattr(raw, "chips_days", 0) or 0),
                chips_daily_60d=list(getattr(raw, "chips_daily_60d", []) or []),
                blade_formation=getattr(raw, "blade_formation", None),
                blade_reclaimed_ma240=bool(getattr(raw, "blade_reclaimed_ma240", False)),
                blade_broke_ma60=bool(getattr(raw, "blade_broke_ma60", False)),
                is_cyclical=bool(raw.is_cyclical),
                is_inst_liquid=bool(raw.is_inst_liquid),
                risk_level=raw.risk_level,
                sig_tags=list(raw.sig_tags or []),
                theme_tags=list(raw.theme_tags or []),
                reasons=list(raw.reasons or []),
                is_disposal=(code in disposal_set or stock_code in disposal_set),
                is_notice=(code in notice_set or stock_code in notice_set),
                fundamental_score=(
                    round(float(raw.fundamental_score), 2)
                    if raw.fundamental_score is not None
                    else round(float(raw.score), 2)
                ),
                tech_adjustment=round(float(raw.tech_adjustment or 0.0), 2),
                tech_status=raw.tech_status,
                pct_5d=raw.pct_5d,
                pct_20d=raw.pct_20d,
                close_vs_ma20_pct=raw.close_vs_ma20_pct,
                close_vs_ma60_pct=raw.close_vs_ma60_pct,
                down_streak_days=int(raw.down_streak_days or 0),
                chips_conflict=bool(raw.chips_conflict),
                chips_consensus=str(raw.chips_consensus or "neutral"),
                foreign_streak_days=int(raw.foreign_streak_days or 0),
                trust_streak_days=int(raw.trust_streak_days or 0),
                risk_tags=list(raw.anti_trap.risk_tags) if raw.anti_trap else [],
                risk_data_date=raw.anti_trap.risk_data_date if raw.anti_trap else None,
                data_freshness=raw.anti_trap.data_freshness if raw.anti_trap else DataFreshness(),
                notice_count_5d=int(raw.anti_trap.notice_count_5d or 0) if raw.anti_trap else 0,
                notice_count_10d=int(raw.anti_trap.notice_count_10d or 0) if raw.anti_trap else 0,
                notice_reasons=list(raw.anti_trap.notice_reasons) if raw.anti_trap else [],
                margin_utilization_rate=raw.anti_trap.margin_utilization_rate if raw.anti_trap else None,
                margin_5d_change=raw.anti_trap.margin_5d_change if raw.anti_trap else None,
                margin_balance_lots=raw.anti_trap.margin_balance_lots if raw.anti_trap else None,
                short_balance_lots=raw.anti_trap.short_balance_lots if raw.anti_trap else None,
                margin_short_ratio=raw.anti_trap.margin_short_ratio if raw.anti_trap else None,
                director_pledge_ratio=raw.anti_trap.director_pledge_ratio if raw.anti_trap else None,
                related_pledge_ratio=raw.anti_trap.related_pledge_ratio if raw.anti_trap else None,
                chairman_related_pledge_ratio=raw.anti_trap.chairman_related_pledge_ratio if raw.anti_trap else None,
                foreign_5d_buy_share=raw.anti_trap.foreign_5d_buy_share if raw.anti_trap else None,
                daytrade_ratio=raw.anti_trap.daytrade_ratio if raw.anti_trap else None,
                upper_shadow_ratio=raw.anti_trap.upper_shadow_ratio if raw.anti_trap else None,
                amplitude=raw.anti_trap.amplitude if raw.anti_trap else None,
                fake_foreign_suspected=bool(raw.anti_trap.fake_foreign_suspected) if raw.anti_trap else False,
                blacklist_broker_dump=bool(raw.anti_trap.blacklist_broker_dump) if raw.anti_trap else False,
                daytrade_pump_trace=bool(raw.anti_trap.daytrade_pump_trace) if raw.anti_trap else False,
                insider_transfer_sell_lots=raw.anti_trap.insider_transfer_sell_lots if raw.anti_trap else None,
                insider_transfer_alert=bool(raw.anti_trap.insider_transfer_alert) if raw.anti_trap else False,
                sbl_balance_lots=raw.anti_trap.sbl_balance_lots if raw.anti_trap else None,
                sbl_net_change_lots=raw.anti_trap.sbl_net_change_lots if raw.anti_trap else None,
                sbl_short_surge=bool(raw.anti_trap.sbl_short_surge) if raw.anti_trap else False,
                anti_trap=raw.anti_trap,
                anti_pump_dump=dict(raw.anti_trap.anti_pump_dump) if raw.anti_trap else {},
            )
        )
    return rows


def build_dsa_bridge_export(
    screener: MarketScreenerResult,
    *,
    trade_date: str = "",
    scope: str = "all",
    watchlist: list[WatchlistItem] | None = None,
    watchlist_chips_60d: dict[str, dict[str, object]] | None = None,
    watchlist_ai_notes: dict[str, dict[str, object]] | None = None,
    anti_trap_by_code: dict[str, dict[str, object]] | None = None,
    anti_trap_status: str = "ok",
    anti_trap_source_status: dict[str, dict[str, object]] | None = None,
) -> RadarDsaBridgeExportV1:
    """Build deterministic v1 bridge payload from a MarketScreenerResult.

    ``watchlist``（自選股清單，config/watchlist.yaml，已公開在 repo）可一併匯出，
    供 DSA 端對齊自選股。持股（config/holdings.yaml）絕對不要傳入——
    此 JSON 會發布到公開 Pages。
    """
    disposal_codes = sorted(
        {
            _canonical_tw_code(a.code, a.market)
            for a in (screener.disposal_list or [])
            if getattr(a, "is_active", True) and a.code
        }
    )
    notice_codes = sorted(
        {
            _canonical_tw_code(a.code, a.market)
            for a in (screener.notice_list or [])
            if getattr(a, "is_active", True) and a.code
        }
    )
    disposal_set = set(disposal_codes) | {c.rsplit(".", 1)[0] for c in disposal_codes}
    notice_set = set(notice_codes) | {c.rsplit(".", 1)[0] for c in notice_codes}

    curated_all = list(screener.add_picks or []) + list(screener.hold_picks or []) + list(screener.watch_picks or [])
    picks = _convert_picks(curated_all, disposal_set=disposal_set, notice_set=notice_set)

    industry_top: dict[str, list[RadarDsaBridgePick]] = {}
    for ind_name, ind_list in (screener.industry_top_picks or {}).items():
        if ind_name and ind_list:
            industry_top[ind_name] = _convert_picks(
                ind_list,
                disposal_set=disposal_set,
                notice_set=notice_set,
            )

    inferred_date = trade_date or (str(screener.generated_at or "")[:10])
    notes = list(screener.notes or [])
    if watchlist:
        notes.append(
            f"watchlist：自選股 {len(watchlist)} 檔（config/watchlist.yaml；持股未匯出）"
        )
    merged_anti_trap: dict[str, dict[str, object]] = dict(anti_trap_by_code or {})
    for pk in picks:
        if pk.anti_trap is not None and pk.stock_code not in merged_anti_trap:
            merged_anti_trap[pk.stock_code] = pk.anti_trap.model_dump()
    for ind_list in industry_top.values():
        for pk in ind_list:
            if pk.anti_trap is not None and pk.stock_code not in merged_anti_trap:
                merged_anti_trap[pk.stock_code] = pk.anti_trap.model_dump()

    norm_at_status = str(anti_trap_status or "unavailable").strip().lower()
    if norm_at_status not in {"ok", "partial", "unavailable", "disabled"}:
        norm_at_status = "unavailable"

    return RadarDsaBridgeExportV1(
        generated_at=screener.generated_at,
        trade_date=inferred_date,
        scope=scope,
        universe_scanned=int(screener.universe_scanned or 0),
        passed_liquidity=int(screener.passed_liquidity or 0),
        red_flag_excluded=int(screener.red_flag_excluded or 0),
        picks=picks,
        industry_top_picks=industry_top,
        disposal_codes=disposal_codes,
        notice_codes=notice_codes,
        watchlist=list(watchlist or []),
        watchlist_chips_60d=dict(watchlist_chips_60d or {}),
        watchlist_ai_notes=dict(watchlist_ai_notes or {}),
        anti_trap_by_code=merged_anti_trap,
        anti_trap_status=norm_at_status,  # type: ignore[arg-type]
        anti_trap_source_status=dict(anti_trap_source_status or {}),
        notes=notes,
    )


def write_dsa_bridge_export(export_path: Path, payload: RadarDsaBridgeExportV1) -> Path:
    """Atomically write the bridge JSON snapshot to disk."""
    export_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = export_path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps(payload.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp_path, export_path)
    return export_path
