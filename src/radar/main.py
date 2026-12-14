from __future__ import annotations
import argparse
import datetime
import json
import os
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any, Mapping, Optional
import yaml
from radar.ai.strata_client import StrataAnalyst, build_ai_cache_key
from radar.backtest import run_ledger_backtest
from radar.engines.action_lists import build_buy_list, build_sell_list
from radar.engines.anti_trap import (
    anti_trap_config_from_settings,
    detect_foreign_flip_flop,
    evaluate_anti_trap_risk,
    normalize_tpex_margin_utilization,
)
from radar.engines.low_zone import compute_low_zone, low_zone_thresholds_from_settings
from radar.engines.mustbuy_alert import compute_mustbuy_alert
from radar.engines.ma_xinfa import (
    build_ma_tui_tui_card,
    compute_market_margin_state,
    evaluate_bobo_cao,
    ma_xinfa_thresholds_from_settings,
)
from radar.engines.market_board import compute_hot_rankings, compute_market_breadth
from radar.engines.portfolio import compute_portfolio_summary
from radar.engines.scoring import (
    assess_deterministic_risk,
    compute_constitution_signals,
    compute_factor_scores,
    compute_timeframe_metrics,
    extract_full_series_1y,
    extract_kline_20d,
    extract_series_1y,
)
from radar.engines.screener import apply_technical_audit_to_screener, screen_quality_trend_stocks
from radar.engines.time_machine import build_stock_time_machine_pack
from radar.engines.dsa_bridge import build_dsa_bridge_export, write_dsa_bridge_export
from radar.engines.technicals import build_60m_chart, compute_technicals, compute_technicals_60m
from radar.fetchers.anti_trap_data import (
    fetch_blacklist_broker_hits_map,
    fetch_daytrade_shares_map,
    fetch_daytrade_shares_map_with_dates,
    fetch_daytrade_shares_map_with_status,
    fetch_director_pledge_map,
    fetch_insider_transfer_map,
    fetch_paid_in_capital_map,
    fetch_paid_in_capital_map_with_status,
    fetch_sbl_short_sales_map,
)
from radar.fetchers.tw_calendar import latest_tw_trading_day
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.chips import ChipsFetcher
from radar.fetchers.fundamentals import RevenueFetcher
from radar.fetchers.global_markets import fetch_global_market_quotes, fetch_us_close_series_1y
from radar.fetchers.margin_market import fetch_total_margin_money
from radar.fetchers.margin_tdcc import MarginFetcher, TdccFetcher
from radar.fetchers.market_overview import MarketOverviewFetcher
from radar.fetchers.market_snapshot import FullMarketSnapshotFetcher
from radar.fetchers.mops import MopsFetcher, mops_to_news_items
from radar.fetchers.news import fetch_stock_news
from radar.fetchers.options_pcr import fetch_pcr_daily
from radar.fetchers.price import (
    fetch_60m_history_map,
    fetch_intraday_5m_map,
    fetch_latest_close_map,
    fetch_price_history,
)
from radar.fetchers.registry import SecurityRegistry
from radar.fetchers.regulatory import RegulatoryAlertFetcher
from radar.fetchers.valuation import fetch_valuation_snapshot
from radar.ledger import append_signals_ledger
from radar.notify import dispatch_notifications, format_action_grouped_summary, get_taipei_now, is_within_notify_window
from radar.portfolio_store import load_holdings, load_portfolio_book, save_holdings, save_portfolio_book
from radar.reporters.html_report import render_html_report, write_html_report
from radar.reporters.llms_txt import write_llms_txt_files
from radar.reporters.markdown_report import render_markdown_report, write_markdown_report
from radar.schemas import (
    AISignalDraft,
    BacktestReport,
    GateResult,
    LowZoneState,
    MarketDashboardData,
    MarketMarginState,
    MarketScreenerResult,
    MaTuiTuiCard,
    PortfolioSummary,
    StockReportRecord,
)
from radar.timer import LiveSpinnerTimer, format_duration
from radar.verifiers.data_gate import verify_input_data, verify_pcr_records
from radar.verifiers.signal_gate import verify_ai_signal
from radar.watchlist_store import load_watchlist, save_watchlist


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
GROQ_OPENAI_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"


def _try_load_cached_ai_draft(
    cache: LocalDiskCache,
    cache_key: str,
    *,
    tech: Any,
    valid_news_ids: set[str],
    min_rr: float,
    cred_weights: Optional[dict[str, float]],
    red_flags: list[str],
) -> tuple[Optional[AISignalDraft], Optional[GateResult]]:
    """讀取同交易日已通過守門員之 AI 評語快取，並以最新行情與紅旗重新驗證。"""
    cached = cache.get(cache_key, ttl_minutes=720)
    if not isinstance(cached, dict):
        return None, None
    try:
        payload = dict(cached)
        if isinstance(payload.get("news_verdicts"), list):
            payload["news_verdicts"] = [
                nv
                for nv in payload["news_verdicts"]
                if isinstance(nv, dict) and str(nv.get("news_id") or "") in valid_news_ids
            ]
        draft = AISignalDraft(**payload)
        gate = verify_ai_signal(
            draft=draft,
            tech=tech,
            valid_news_ids=valid_news_ids,
            min_rr=min_rr,
            credibility_weights=cred_weights,
            red_flags=red_flags,
        )
        if gate.passed:
            return draft, gate
    except Exception:
        return None, None
    return None, None


def _save_cached_ai_draft(cache: LocalDiskCache, cache_key: str, draft: AISignalDraft) -> None:
    """持久化通過守門員的 AI 評語至磁碟快取（供同交易日重跑秒速複用）。"""
    try:
        cache.set(cache_key, draft.model_dump(mode="json"))
    except Exception:
        pass


def resolve_runtime_config(
    settings: Mapping[str, Any],
    project_root: Path,
    environ: Optional[Mapping[str, str]] = None,
    platform_name: Optional[str] = None,
) -> dict[str, Any]:
    """依環境變數與執行平台決定 LLM 端點、模型、金鑰與快取目錄（支援本機 Strata、Groq 與 Gemini API）。"""
    env = os.environ if environ is None else environ
    plat = os.name if platform_name is None else platform_name
    strata_cfg = settings.get("strata", {}) or {}
    paths_cfg = settings.get("paths", {}) or {}

    groq_key = (env.get("GROQ_API_KEY") or "").lstrip("\ufeff").strip()
    groq_key_2 = (env.get("GROQ_API_KEY_2") or "").lstrip("\ufeff").strip()
    gemini_key = (env.get("GEMINI_API_KEY") or "").lstrip("\ufeff").strip()
    custom_key = (env.get("RADAR_LLM_API_KEY") or "").lstrip("\ufeff").strip()
    custom_base = (env.get("RADAR_LLM_BASE_URL") or "").lstrip("\ufeff").strip()
    custom_model = (env.get("RADAR_LLM_MODEL") or "").lstrip("\ufeff").strip()

    # Groq 雙 key：第一組缺失／為空時直接用第二組；兩組皆有時第二組為備援。
    # 備援金鑰一律來自環境變數（本機 .env／雲端 GitHub Secret），絕不寫入設定檔。
    groq_active = groq_key or groq_key_2 or ""
    groq_fallback = groq_key_2 if (groq_key and groq_key_2 and groq_key_2 != groq_key) else None
    groq_slot = 1 if groq_key else (2 if groq_key_2 else 0)

    api_key = custom_key or groq_active or gemini_key or None
    if custom_base:
        base_url = custom_base.rstrip("/")
        provider = "cloud_openai"
    elif groq_active or (custom_key.startswith("gsk_")):
        base_url = GROQ_OPENAI_BASE_URL
        provider = "groq"
    elif gemini_key:
        base_url = GEMINI_OPENAI_BASE_URL
        provider = "gemini"
    else:
        base_url = str(strata_cfg.get("base_url", "http://127.0.0.1:47831/v1")).rstrip("/")
        provider = "strata"

    if custom_model:
        model_id = custom_model
    elif provider == "groq":
        model_id = DEFAULT_GROQ_MODEL
    elif provider == "gemini":
        model_id = DEFAULT_GEMINI_MODEL
    else:
        model_id = str(strata_cfg.get("model_id", "unsloth-ud-q4_k_xl"))

    env_cache = (env.get("RADAR_CACHE_DIR") or "").strip()
    if env_cache:
        cache_dir = env_cache
    elif plat != "nt":
        cache_dir = str(project_root / ".cache" / "tw_stock_radar")
    else:
        cache_dir = str(paths_cfg.get("local_cache_dir", r"D:\strata_cache\tw_stock_radar"))

    is_ci = str(env.get("CI") or "").strip().lower() in ("1", "true", "yes")
    is_cloud = provider != "strata"
    delay_env = (env.get("RADAR_LLM_DELAY_SEC") or "").strip()
    if delay_env:
        request_delay_sec = float(delay_env)
    elif provider == "groq":
        request_delay_sec = 4.5
    elif provider == "gemini":
        request_delay_sec = 2.0
    else:
        request_delay_sec = 0.0

    # 備援僅在目前使用的 key 來自 GROQ_API_KEY／GROQ_API_KEY_2 時有效；
    # 自訂 RADAR_LLM_API_KEY 覆寫時不啟用，避免掩蓋設定錯誤。
    groq_pair_active = provider == "groq" and groq_active != "" and api_key == groq_active

    return {
        "provider": provider,
        "base_url": base_url,
        "model_id": model_id,
        "api_key": api_key,
        # Groq 第二組 key（備援）：第一組回 401／403／429 時改用，重試一次。
        # 未設定第二組時為 None，行為與舊版完全相同。
        "api_key_fallback": groq_fallback if groq_pair_active else None,
        # 目前使用的 Groq key 是第幾組（1／2；未使用 GROQ pair 時為 0），只寫代號。
        "api_key_slot": groq_slot if groq_pair_active else 0,
        "use_stream": False if is_cloud else bool(strata_cfg.get("use_stream", True)),
        "request_delay_sec": request_delay_sec,
        "cache_dir": cache_dir,
        "show_live_timer": (not is_ci) and sys.stdout.isatty(),
        "report_url": (env.get("RADAR_REPORT_URL") or "").strip(),
        "run_label": (env.get("RADAR_RUN_LABEL") or "").strip(),
    }


def _rule_fallback_gate(factors_rr: float, red_flags: list[str], adjusted_score: float, min_rr: float) -> GateResult:
    if red_flags:
        return GateResult(
            passed=True,
            final_action="避開",
            override_reason=f"純規則排雷紅旗：{'; '.join(red_flags[:2])}",
            computed_rr=factors_rr,
            computed_news_score=-2.0,
        )
    if adjusted_score >= 68.0 and factors_rr >= min_rr:
        act = "分批低接"
    elif adjusted_score >= 55.0:
        act = "續抱"
    elif adjusted_score <= 38.0:
        act = "減碼"
    else:
        act = "觀望"
    return GateResult(passed=True, final_action=act, computed_rr=factors_rr, computed_news_score=0.0)


def run_daily_radar(
    project_root: Path,
    use_ai: bool = True,
    open_browser: bool = True,
    skip_backtest: bool = False,
    skip_screener: bool = False,
    force_notify: bool = False,
) -> tuple[Path, Path]:
    t0 = time.time()
    settings = yaml.safe_load((project_root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    weights_cfg = yaml.safe_load((project_root / "config" / "scoring_weights.yaml").read_text(encoding="utf-8"))

    f_cfg = settings.get("fetchers", {})
    dg_cfg = settings.get("data_gate", {})
    strata_cfg = settings.get("strata", {})
    bt_cfg = settings.get("backtest", {})
    scr_cfg = settings.get("screener", {})
    pf_cfg = settings.get("portfolio", {})
    notify_cfg = settings.get("notify", {})
    risk_cfg = weights_cfg.get("risk", {})
    cred_weights = weights_cfg.get("news_credibility", {})
    min_rr = float(risk_cfg.get("min_risk_reward_ratio", 1.5))

    runtime = resolve_runtime_config(settings=settings, project_root=project_root)
    cache = LocalDiskCache(runtime["cache_dir"])

    registry = SecurityRegistry(
        cache=cache,
        timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
        ttl_minutes=int(f_cfg.get("registry_ttl_minutes", 1440)),
    )
    mops_fetcher = MopsFetcher(
        cache=cache,
        timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
        ttl_minutes=int(f_cfg.get("cache_ttl_minutes", 60)),
    )
    rev_fetcher = RevenueFetcher(
        cache=cache,
        timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
        ttl_minutes=180,
    )
    chips_fetcher = ChipsFetcher(
        cache=cache,
        timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
        target_days=int(f_cfg.get("chips_target_days", 5)),
        max_lookback_days=int(f_cfg.get("chips_max_lookback_days", 14)),
    )
    regulatory_fetcher = RegulatoryAlertFetcher(
        cache=cache,
        timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
        ttl_minutes=int(f_cfg.get("cache_ttl_minutes", 60)),
    )
    out_base_early = project_root / settings.get("paths", {}).get("output_dir", "outputs")
    margin_fetcher = MarginFetcher(
        cache=cache,
        timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
        ttl_minutes=int(f_cfg.get("cache_ttl_minutes", 60)),
    )
    tdcc_fetcher = TdccFetcher(
        cache=cache,
        history_path=out_base_early / "ledger" / "tdcc_history.jsonl",
        timeout_sec=30,
        ttl_minutes=240,
    )

    model_id = str(runtime["model_id"]) if use_ai else "純量化規則模式(無AI)"
    use_round_robin = bool(
        runtime["provider"] == "groq" and runtime.get("api_key") and runtime.get("api_key_fallback")
    )
    analyst = (
        StrataAnalyst(
            base_url=str(runtime["base_url"]),
            model_id=model_id,
            api_key=runtime["api_key"],
            api_key_fallback=runtime.get("api_key_fallback"),
            timeout_sec=int(strata_cfg.get("total_timeout_sec", strata_cfg.get("timeout_sec", 180))),
            connect_timeout_sec=int(strata_cfg.get("connect_timeout_sec", 15)),
            token_timeout_sec=int(strata_cfg.get("token_timeout_sec", 90)),
            temperature=float(strata_cfg.get("temperature", 0.1)),
            max_tokens=int(strata_cfg.get("max_tokens", 1400)),
            reasoning_effort=strata_cfg.get("reasoning_effort", "low"),
            enable_thinking=bool(strata_cfg.get("enable_thinking", False)),
            use_stream=bool(runtime["use_stream"]),
            max_retries=int(strata_cfg.get("max_retries", 1)),
            request_delay_sec=float(runtime["request_delay_sec"]),
            min_rr=min_rr,
            credibility_weights=cred_weights,
            show_live_timer=bool(runtime["show_live_timer"]),
            round_robin_keys=use_round_robin,
        )
        if use_ai
        else None
    )
    if analyst is not None and runtime["provider"] == "groq":
        if use_round_robin:
            print("  [LLM] Groq（雙 key 輪流負載平衡：第 1/2 組交替；5 檔批次＋同日 AI 快取加速）")
        else:
            print(
                f"  [LLM] Groq（使用第 {runtime['api_key_slot']} 組 key；"
                f"第二組備援：{'已設定' if runtime.get('api_key_fallback') else '未設定'}；5 檔批次＋同日 AI 快取加速）"
            )

    # 1. 載入自選股並以官方台股主檔自動校正簡稱與上市/上櫃別
    wl_path = project_root / "config" / "watchlist.yaml"
    raw_items = load_watchlist(wl_path)
    items, reconcile_notes = registry.reconcile_watchlist(raw_items)
    if reconcile_notes:
        save_watchlist(wl_path, items)

    records_by_idx: dict[int, StockReportRecord] = {}
    prepared_entries: list[dict[str, Any]] = []
    known_price_map: dict[str, tuple[float, str]] = {}

    start_clock = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"=== 台股本地 AI 雷達啟動 [{start_clock}]（模式：{'Strata 批次極速驗證' if use_ai else '快速純量化'}）===")
    print(f"自選股共 {len(items)} 檔 ｜ 本機快取：{cache.cache_dir}")
    for note in reconcile_notes:
        print(f"  [主檔自動校正] {note}")
    print()

    # Phase 1A：抓取各檔行情、官方籌碼、估值與新聞並計算確定性技術／因子／風控
    for idx, item in enumerate(items, start=1):
        stock_t0 = time.time()
        now_clock = datetime.datetime.now().strftime("%H:%M:%S")
        total_so_far = format_duration(stock_t0 - t0)
        print(f"[{idx}/{len(items)}] {item.code} {item.name} ({item.market})  [開始 {now_clock} | 累計 {total_so_far}]")

        with LiveSpinnerTimer(label=f"{item.code} 抓取行情、重訊、營收、籌碼、估值與新聞...", enabled=True) as fetch_timer:
            tp = time.time()
            price_df, h_price = fetch_price_history(item.code, item.market, period="2y")
            if not h_price.ok:
                alt_market = "TWO" if item.market == "TW" else "TW"
                alt_df, alt_health = fetch_price_history(item.code, alt_market, period="2y")
                if alt_health.ok:
                    price_df, h_price = alt_df, alt_health
                    item = item.model_copy(update={"market": alt_market})
                    reconcile_notes.append(f"{item.code} 行情自動切換市場 -> {alt_market}")
            dt_price = time.time() - tp

            tm = time.time()
            mops_list, h_mops = mops_fetcher.get_for_stock(item.code, item.market)
            rev_snap, h_rev = rev_fetcher.get_for_stock(item.code, item.market)
            chips_snap, h_chips = chips_fetcher.get_for_stock(item.code, item.market, include_1y_history=True)
            dt_official = time.time() - tm

            tv = time.time()
            val_snap, h_val = fetch_valuation_snapshot(item.code, item.market, cache=cache)
            sec_info = registry.lookup(item.code)
            if val_snap is not None and sec_info is not None and sec_info.industry:
                val_snap = val_snap.model_copy(update={"industry": sec_info.industry})
            dt_val = time.time() - tv

            tn = time.time()
            rss_news, h_news = fetch_stock_news(
                item,
                max_tw=int(f_cfg.get("max_tw_news", 4)),
                max_intl=int(f_cfg.get("max_intl_news", 2)),
                timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
            )
            dt_news = time.time() - tn

        print(
            f"  -> 資料抓取完成 ({fetch_timer.elapsed_sec:.1f}s：行情 {dt_price:.1f}s / 官方 {dt_official:.1f}s / 估值 {dt_val:.1f}s / 新聞 {dt_news:.1f}s)"
        )

        gate = verify_input_data(
            item=item,
            price_df=price_df,
            source_healths=[h_price, h_mops, h_rev, h_chips, h_val, h_news],
            max_lag_calendar_days=int(dg_cfg.get("max_price_lag_calendar_days", 6)),
        )
        combined_news = mops_to_news_items(mops_list) + rss_news

        if not gate.passed:
            print(f"  -> DataGate 阻斷：{'; '.join(gate.blocking_errors)}\n")
            records_by_idx[idx] = StockReportRecord(item=item, data_gate=gate, news=combined_news, ai_mode="blocked")
            continue

        # 盤中時段（台灣週一～週五 09:05~13:29）若最後一根日K為當日未收盤資料，改以盤中估量避免誤判「價漲量縮」
        tw_now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
        intraday_ratio: Optional[float] = None
        if tw_now.weekday() < 5:
            mins_open = (tw_now.hour - 9) * 60 + tw_now.minute
            if 5 <= mins_open < 270:
                last_idx = price_df.index[-1]
                last_bar_iso = str(last_idx.date()) if hasattr(last_idx, "date") else str(last_idx)[:10]
                if last_bar_iso == tw_now.date().isoformat():
                    intraday_ratio = round(max(0.08, min(0.98, mins_open / 270.0)), 4)

        tech = compute_technicals(price_df, intraday_elapsed_ratio=intraday_ratio)
        known_price_map[item.code.upper()] = (tech.close, tech.date)
        kline_20d = extract_kline_20d(price_df)
        reg_alerts = regulatory_fetcher.get_for_code(item.code)
        margin_snap = margin_fetcher.get_for_stock(item.code, item.market, include_1y_history=True, ref_date=tech.date)
        tdcc_snap = tdcc_fetcher.get_for_stock(item.code)
        factors = compute_factor_scores(
            price_df,
            tech,
            valuation=val_snap,
            revenue=rev_snap,
            chips=chips_snap,
            industry=(val_snap.industry if val_snap and val_snap.industry else ""),
            name=item.name,
        )
        risk = assess_deterministic_risk(
            tech,
            factors,
            combined_news,
            valuation=val_snap,
            chips=chips_snap,
            regulatory_alerts=reg_alerts,
            margin=margin_snap,
            tdcc=tdcc_snap,
            industry=(val_snap.industry if val_snap and val_snap.industry else ""),
            name=item.name,
            code=item.code,
        )
        ref_rr = round((factors.ref_target_price - tech.close) / max(tech.close - factors.ref_stop_loss, 0.01), 2)
        official_ids = [n.news_id for n in combined_news if n.is_official]
        ai_cache_key = build_ai_cache_key(
            code=item.code,
            trade_date=tech.date,
            close=tech.close,
            chips_date=(chips_snap.latest_date if chips_snap else None),
            model_id=model_id,
            official_news_ids=official_ids,
        )
        prepared_entries.append(
            {
                "idx": idx,
                "item": item,
                "price_df": price_df,
                "gate": gate,
                "tech": tech,
                "kline_20d": kline_20d,
                "reg_alerts": reg_alerts,
                "valuation": val_snap,
                "revenue": rev_snap,
                "chips": chips_snap,
                "margin": margin_snap,
                "tdcc": tdcc_snap,
                "news": combined_news,
                "factors": factors,
                "risk": risk,
                "ref_rr": ref_rr,
                "ai_cache_key": ai_cache_key,
            }
        )

    # Phase 1B：同日 AI 評語快取查詢 ＋ 雲端 5 檔批次（雙 key 輪流）／本機單檔推論
    ai_outcomes: dict[str, tuple[Optional[AISignalDraft], Optional[GateResult], int, float, Optional[str], bool]] = {}
    if analyst is not None and prepared_entries:
        uncached_entries: list[dict[str, Any]] = []
        cache_hits = 0
        for pe in prepared_entries:
            code_u = str(pe["item"].code).upper()
            valid_ids = {n.news_id for n in pe["news"]}
            c_draft, c_gate = _try_load_cached_ai_draft(
                cache,
                pe["ai_cache_key"],
                tech=pe["tech"],
                valid_news_ids=valid_ids,
                min_rr=min_rr,
                cred_weights=cred_weights,
                red_flags=pe["risk"].red_flags,
            )
            if c_draft is not None and c_gate is not None:
                ai_outcomes[code_u] = (c_draft, c_gate, 0, 0.0, None, True)
                cache_hits += 1
            else:
                uncached_entries.append(pe)

        print(
            f"\n[AI 推論階段] 同日快取命中 {cache_hits}/{len(prepared_entries)} 檔 ｜ "
            f"待推論 {len(uncached_entries)} 檔（累計 {format_duration(time.time() - t0)}）"
        )
        if uncached_entries:
            t_ai_phase = time.time()
            if analyst.supports_batch and len(uncached_entries) > 1:
                batch_out = analyst.analyze_stocks_batch(uncached_entries, batch_size=5)
                for pe in uncached_entries:
                    code_u = str(pe["item"].code).upper()
                    d_b, g_b, att_b, sec_b, err_b = batch_out.get(code_u, (None, None, 0, 0.0, "批次未回傳"))
                    ai_outcomes[code_u] = (d_b, g_b, att_b, sec_b, err_b, False)
                    if d_b is not None and g_b is not None and g_b.passed:
                        _save_cached_ai_draft(cache, pe["ai_cache_key"], d_b)
            else:
                for pe in uncached_entries:
                    code_u = str(pe["item"].code).upper()
                    d_s, g_s, att_s, sec_s, err_s = analyst.analyze_stock(
                        item=pe["item"],
                        tech=pe["tech"],
                        factors=pe["factors"],
                        risk=pe["risk"],
                        valuation=pe["valuation"],
                        revenue=pe["revenue"],
                        chips=pe["chips"],
                        margin=pe["margin"],
                        tdcc=pe["tdcc"],
                        news=pe["news"],
                    )
                    ai_outcomes[code_u] = (d_s, g_s, att_s, sec_s, err_s, False)
                    if d_s is not None and g_s is not None and g_s.passed:
                        _save_cached_ai_draft(cache, pe["ai_cache_key"], d_s)
            print(f"[AI 推論階段完成] 耗時 {time.time() - t_ai_phase:.1f}s ｜ 累計 {format_duration(time.time() - t0)}\n")

    # Phase 1C：組裝多週期指標、體質標籤、時光機與 StockReportRecord（嚴格保留原自選股順序）
    for pe in prepared_entries:
        idx = pe["idx"]
        item = pe["item"]
        price_df = pe["price_df"]
        gate = pe["gate"]
        tech = pe["tech"]
        kline_20d = pe["kline_20d"]
        reg_alerts = pe["reg_alerts"]
        val_snap = pe["valuation"]
        rev_snap = pe["revenue"]
        chips_snap = pe["chips"]
        margin_snap = pe["margin"]
        tdcc_snap = pe["tdcc"]
        combined_news = pe["news"]
        factors = pe["factors"]
        risk = pe["risk"]
        ref_rr = pe["ref_rr"]

        ai_draft = None
        sig_gate = None
        ai_mode = "rule_fallback"
        attempts = 0
        ai_sec = 0.0
        ai_err = None

        if analyst is not None:
            code_u = str(item.code).upper()
            ai_draft, sig_gate, attempts, ai_sec, ai_err, from_ai_cache = ai_outcomes.get(
                code_u, (None, None, 0, 0.0, "無 AI 結果", False)
            )
            if ai_draft is not None and sig_gate is not None and sig_gate.passed:
                ai_mode = "strata_verified"
                tag_src = "AI快取" if from_ai_cache else f"Strata PASS ({ai_sec:.1f}s, {attempts}次)"
                print(
                    f"  -> [{item.code}] {tag_src} ｜ 建議：{sig_gate.final_action} ｜ 風報比：{sig_gate.computed_rr}x ｜ 綜合分：{risk.adjusted_score}"
                )
            else:
                print(f"  -> [{item.code}] Strata 降級為規則模式 ({ai_sec:.1f}s，原因：{ai_err})")
                ai_draft = None
                sig_gate = _rule_fallback_gate(ref_rr, risk.red_flags, risk.adjusted_score, min_rr)
        else:
            sig_gate = _rule_fallback_gate(ref_rr, risk.red_flags, risk.adjusted_score, min_rr)
            print(
                f"  -> [{item.code}] 規則完成 ｜ 建議：{sig_gate.final_action} ｜ 風報比：{ref_rr}x ｜ 綜合分：{risk.adjusted_score}"
            )

        ohlc_1y, macd_1y, dates_1y, vols_1y = extract_full_series_1y(price_df)
        prev_close_v = round(float(ohlc_1y[-2][3]), 2) if len(ohlc_1y) >= 2 else None
        day_open_v = round(float(ohlc_1y[-1][0]), 2) if ohlc_1y else None
        day_high_v = round(float(ohlc_1y[-1][1]), 2) if ohlc_1y else None
        day_low_v = round(float(ohlc_1y[-1][2]), 2) if ohlc_1y else None
        prev_vol_v = int(vols_1y[-2]) if len(vols_1y) >= 2 else None
        tf_metrics = compute_timeframe_metrics(
            df=price_df,
            tech=tech,
            factors=factors,
            risk=risk,
            chips=chips_snap,
            base_action=sig_gate.final_action if sig_gate else "觀望",
            base_rr=sig_gate.computed_rr if sig_gate else None,
        )
        constitution_tags = compute_constitution_signals(
            tech=tech,
            factors=factors,
            risk=risk,
            chips=chips_snap,
            valuation=val_snap,
            revenue=rev_snap,
            tf_metrics=tf_metrics,
            code=item.code,
            rr=(sig_gate.computed_rr if (sig_gate and sig_gate.computed_rr is not None) else ref_rr),
            industry=(val_snap.industry if val_snap and val_snap.industry else ""),
            name=item.name,
        )
        tm_stop = ai_draft.stop_loss if (ai_draft and ai_draft.stop_loss) else factors.ref_stop_loss
        tm_target = ai_draft.target_price if (ai_draft and ai_draft.target_price) else factors.ref_target_price
        is_etf_tm = item.code.upper().startswith("00")
        is_disp_tm = any(a.alert_type == "disposal" and a.is_active for a in (reg_alerts or []))
        is_not_tm = any(a.alert_type == "notice" for a in (reg_alerts or []))
        tm_pack = build_stock_time_machine_pack(
            ohlc_1y=ohlc_1y,
            dates_1y=dates_1y,
            entry=tech.close,
            stop=tm_stop,
            target=tm_target,
            support_20d=tech.support_20d,
            atr14=tech.atr14,
            is_etf=is_etf_tm,
            is_disposal=is_disp_tm,
            is_notice=is_not_tm,
            has_red_flag=bool(risk.red_flags),
        )
        records_by_idx[idx] = StockReportRecord(
            item=item,
            data_gate=gate,
            tech=tech,
            valuation=val_snap,
            revenue=rev_snap,
            chips=chips_snap,
            margin=margin_snap,
            tdcc=tdcc_snap,
            news=combined_news,
            kline_20d=kline_20d,
            ohlc_1y=ohlc_1y,
            ohlc_dates_1y=dates_1y,
            volumes_1y=vols_1y,
            macd_1y=macd_1y,
            prev_close=prev_close_v,
            day_open=day_open_v,
            day_high=day_high_v,
            day_low=day_low_v,
            prev_volume_lots=prev_vol_v,
            regulatory_alerts=reg_alerts,
            tf_metrics=tf_metrics,
            constitution_tags=constitution_tags,
            time_machine=tm_pack,
            factors=factors,
            risk=risk,
            ai_draft=ai_draft,
            signal_gate=sig_gate,
            ai_mode=ai_mode,
            ai_attempts=attempts,
            ai_elapsed_sec=ai_sec,
            ai_error=ai_err,
        )

    records: list[StockReportRecord] = [records_by_idx[i] for i in sorted(records_by_idx.keys())]

    # 1.5 批次抓取自選股最新交易日 5 分 K 走勢 + 持久化每週集保大戶歷史
    try:
        tdcc_fetcher.persist_watchlist_snapshots([r.item.code for r in records])
    except Exception:
        pass
    try:
        wl_targets = [(r.item.code, r.item.market) for r in records if r.tech is not None]
        if wl_targets:
            intraday_map = fetch_intraday_5m_map(wl_targets, official_close_map=known_price_map)
            for idx_r, rec in enumerate(records):
                bars_5m = intraday_map.get(rec.item.code.upper())
                if bars_5m:
                    records[idx_r] = rec.model_copy(update={"intraday_5m": bars_5m})
            print(f"  -> 自選股當日 5 分 K 走勢抓取完成（命中 {len(intraday_map)} / {len(wl_targets)} 檔）")
    except Exception as exc:
        print(f"  -> 自選股當日 5 分 K 走勢略過（{exc}）")

    # 1.6 批次抓取自選股 60 分 K 並計算三刀流（張飛 20MA／關羽 60MA／劉備 240MA）
    try:
        wl_targets_60m = [(r.item.code, r.item.market) for r in records if r.tech is not None]
        if wl_targets_60m:
            bars_60m_map = fetch_60m_history_map(wl_targets_60m, cache=cache)
            hit_60m = 0
            for idx_r, rec in enumerate(records):
                bars_60m = bars_60m_map.get(rec.item.code.upper())
                if bars_60m is not None and not bars_60m.empty:
                    try:
                        tech_60m = compute_technicals_60m(bars_60m, rec.item.code)
                        chart_60m = build_60m_chart(bars_60m, rec.item.code)
                        records[idx_r] = rec.model_copy(update={"tech_60m": tech_60m, "chart_60m": chart_60m})
                        hit_60m += 1
                    except Exception:
                        continue
            print(f"  -> 自選股 60 分 K 三刀流完成（命中 {hit_60m} / {len(wl_targets_60m)} 檔）")
    except Exception as exc:
        print(f"  -> 自選股 60 分 K 三刀流略過（{exc}）")

    # 2. 全市場趨勢績優股初篩 + 官方處置/注意排雷 + M1 大盤籌碼與 6 大熱股排行
    screener_res: Optional[MarketScreenerResult] = None
    market_dashboard: Optional[MarketDashboardData] = None
    low_zone_state: Optional[LowZoneState] = None
    market_margin_state: Optional[MarketMarginState] = None
    ma_tui_tui_card: Optional[MaTuiTuiCard] = None
    vix_value: Optional[float] = None
    all_market_rows = []
    twse_all_closes: dict[str, float] = {}
    market_price_map: dict[str, float] = {k: v[0] for k, v in known_price_map.items()}
    # STK-04 R-12: pick modal valid trade date (<= today) so a single outlier/future bar never hijacks global trade_date
    today_iso_guard = datetime.date.today().isoformat()
    trade_dates = [r.tech.date for r in records if r.tech is not None and r.tech.date and r.tech.date <= today_iso_guard]
    if trade_dates:
        from collections import Counter

        _td_counts = Counter(trade_dates)
        latest_tdate = max(_td_counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
    else:
        latest_tdate = latest_tw_trading_day(datetime.date.today()).isoformat()

    if not skip_screener and bool(scr_cfg.get("enabled", True)):
        try:
            with LiveSpinnerTimer(label="掃描全台股上市櫃 1,800+ 檔績優趨勢股（估值＋營收＋5日法人＋處置/注意排雷）...", enabled=True) as scr_t:
                mkt_fetcher = FullMarketSnapshotFetcher(
                    cache=cache,
                    registry=registry,
                    mops_fetcher=mops_fetcher,
                    rev_fetcher=rev_fetcher,
                    chips_fetcher=chips_fetcher,
                    regulatory_fetcher=regulatory_fetcher,
                    margin_fetcher=margin_fetcher,
                    tdcc_fetcher=tdcc_fetcher,
                    timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
                )
                all_market_rows = mkt_fetcher.fetch_all_common_stocks()
                twse_all_closes = mkt_fetcher.get_twse_all_closes()
                for row in all_market_rows:
                    if row.close > 0:
                        market_price_map.setdefault(row.code.upper(), row.close)
                        known_price_map.setdefault(row.code.upper(), (row.close, latest_tdate))
                disposal_stocks = regulatory_fetcher.get_stock_disposals()
                notice_stocks = regulatory_fetcher.get_stock_notices()
                screener_res = screen_quality_trend_stocks(
                    all_market_rows,
                    min_turnover_m=float(scr_cfg.get("min_turnover_m", 50.0)),
                    max_pe=float(scr_cfg.get("max_pe", 35.0)),
                    max_per_sector=int(scr_cfg.get("max_per_sector", 20)),
                    top_n_add=int(scr_cfg.get("top_n_add", 50)),
                    top_n_hold=int(scr_cfg.get("top_n_hold", 50)),
                    top_n_industry=int(scr_cfg.get("top_n_industry", 35)),
                    disposal_list=disposal_stocks,
                    notice_list=notice_stocks,
                )
                # 為精選 Top 100 標的精算 1/2/3/4/5/7/10/14/15/20/30/40/60 交易日三大法人（外資/投信/自營/合計）買賣超與每日明細（優先復用自選股 1 年籌碼）
                from concurrent.futures import ThreadPoolExecutor
                from radar.engines.screener import compute_chips_windows, extract_chips_daily_60d

                enriched_cw: dict[str, tuple[dict[str, list[int]], int, list[list[object]], dict[str, object]]] = {}
                for rec_w in records:
                    if rec_w.chips and rec_w.chips.daily_records:
                        cw_w, cd_w = compute_chips_windows(rec_w.chips.daily_records)
                        d60_w, meta_w = extract_chips_daily_60d(rec_w.chips.daily_records, max_days=60)
                        if cw_w or d60_w:
                            enriched_cw[rec_w.item.code.upper()] = (cw_w, cd_w, d60_w, meta_w)
                curated_picks_all = list(screener_res.add_picks) + list(screener_res.hold_picks) + list(screener_res.watch_picks)
                to_enrich: list[tuple[str, str]] = []
                seen_enr: set[str] = set()
                for pk in curated_picks_all:
                    cu = pk.code.upper()
                    if cu in seen_enr:
                        continue
                    seen_enr.add(cu)
                    if cu in enriched_cw and enriched_cw[cu][1] >= 60:
                        continue
                    to_enrich.append((pk.code, pk.market))

                if to_enrich:
                    def _fetch_one_cw(pair: tuple[str, str]) -> tuple[str, dict[str, list[int]], int, list[list[object]], dict[str, object]]:
                        c_code, c_mkt = pair
                        w_map, w_days, d60, meta = chips_fetcher.get_chips_detail_for_stock(
                            c_code, c_mkt, lookback_calendar_days=125
                        )
                        return c_code.upper(), w_map, w_days, d60, meta

                    with ThreadPoolExecutor(max_workers=4) as pool_cw:
                        for cu, w_map, w_days, d60, meta in pool_cw.map(_fetch_one_cw, to_enrich):
                            if (w_map or d60) and (cu not in enriched_cw or w_days > enriched_cw[cu][1]):
                                enriched_cw[cu] = (w_map, w_days, d60, meta)

                def _apply_cw(picks_list: list) -> list:
                    out_p = []
                    for pk in picks_list:
                        cu = pk.code.upper()
                        hit = enriched_cw.get(cu)
                        if hit:
                            w_map, w_days, d60, meta = hit
                            upd: dict[str, object] = {}
                            if w_days > pk.chips_days:
                                upd["chips_windows"] = w_map
                                upd["chips_days"] = w_days
                            if d60:
                                upd["chips_daily_60d"] = d60
                            if meta:
                                upd["chips_latest_date"] = str(meta.get("latest_date") or "")
                                upd["foreign_1d_lots"] = int(meta.get("foreign_1d_lots") or 0)
                                upd["trust_1d_lots"] = int(meta.get("trust_1d_lots") or 0)
                                upd["dealer_1d_lots"] = int(meta.get("dealer_1d_lots") or 0)
                                upd["total_1d_lots"] = int(meta.get("total_1d_lots") or 0)
                                upd["dealer_5d_lots"] = int(meta.get("dealer_5d_lots") or 0)
                            out_p.append(pk.model_copy(update=upd) if upd else pk)
                        else:
                            out_p.append(pk)
                    return out_p

                screener_res = screener_res.model_copy(
                    update={
                        "add_picks": _apply_cw(screener_res.add_picks),
                        "hold_picks": _apply_cw(screener_res.hold_picks),
                        "watch_picks": _apply_cw(screener_res.watch_picks),
                        "industry_top_picks": {
                            k_ind: _apply_cw(v_list)
                            for k_ind, v_list in (screener_res.industry_top_picks or {}).items()
                        },
                    }
                )

                # 多日技術面複合校正（MA5/MA20/MA60、連跌天數與 5/20 日漲跌）＋ 02 迷你 K 線／MACD：零額外 API 請求
                from radar.fetchers.price import fetch_batch_ohlc_history

                price_hist_map: dict[str, list[float]] = {}
                scr_kline_map: dict[str, list[list[float]]] = {}
                scr_macd_map: dict[str, list[list[float]]] = {}
                for rec_w in records:
                    cu_w = rec_w.item.code.upper()
                    if rec_w.ohlc_1y and len(rec_w.ohlc_1y) >= 6:
                        closes_w = [
                            float(bar[3])
                            for bar in rec_w.ohlc_1y
                            if isinstance(bar, (list, tuple)) and len(bar) >= 4 and float(bar[3]) > 0
                        ]
                        if len(closes_w) >= 6:
                            price_hist_map[cu_w] = closes_w
                        scr_kline_map[cu_w] = [list(bar[:4]) for bar in rec_w.ohlc_1y[-20:]]
                    if rec_w.macd_1y and len(rec_w.macd_1y) >= 6:
                        scr_macd_map[cu_w] = [list(m[:3]) for m in rec_w.macd_1y[-20:]]

                tech_targets: list[tuple[str, str]] = []
                seen_tech: set[str] = set()
                for pk in (
                    list(screener_res.add_picks)
                    + list(screener_res.hold_picks)
                    + list(screener_res.watch_picks)
                ):
                    cu = pk.code.upper()
                    if cu in seen_tech or cu in price_hist_map:
                        continue
                    seen_tech.add(cu)
                    tech_targets.append((pk.code, pk.market))

                scr_vol5_map: dict[str, int] = {}
                if tech_targets:
                    batch_ohlc = fetch_batch_ohlc_history(
                        tech_targets,
                        cache=cache,
                        period="4mo",
                        official_close_map=known_price_map,
                        chunk_size=50,
                    )
                    for cu_b, pack_b in batch_ohlc.items():
                        cls_b = pack_b.get("closes")
                        if isinstance(cls_b, list) and len(cls_b) >= 6:
                            price_hist_map[cu_b] = cls_b
                        kl_b = pack_b.get("ohlc_20d")
                        if isinstance(kl_b, list) and kl_b:
                            scr_kline_map[cu_b] = kl_b
                        mc_b = pack_b.get("macd_20d")
                        if isinstance(mc_b, list) and mc_b:
                            scr_macd_map[cu_b] = mc_b
                        v5_b = pack_b.get("volume_5d_lots")
                        if isinstance(v5_b, (int, float)) and int(v5_b) > 0:
                            scr_vol5_map[cu_b] = int(v5_b)

                if price_hist_map:
                    screener_res = apply_technical_audit_to_screener(
                        screener_res,
                        price_hist_map,
                        max_per_sector=int(scr_cfg.get("max_per_sector", 20)),
                    )
                # 三刀流判讀全市場覆蓋：先沿用自選股的 TechSnapshot60m，再對精選 100 檔
                # 尚未計算 60 分 K 的標的批次抓取（附 LocalDiskCache 快取），確保全市場
                # 精選清單皆有三刀流（20/60/240MA）真實判斷；不足 240 根者誠實標示資料不足。
                blade_map = {
                    rec.item.code.upper(): rec.tech_60m
                    for rec in records
                    if rec.tech_60m is not None
                }
                scr_60m_targets: list[tuple[str, str]] = []
                seen_scr_60m: set[str] = set()
                for pk in (
                    list(screener_res.add_picks)
                    + list(screener_res.hold_picks)
                    + list(screener_res.watch_picks)
                ):
                    cu = pk.code.upper()
                    if cu in blade_map or cu in seen_scr_60m:
                        continue
                    seen_scr_60m.add(cu)
                    scr_60m_targets.append((pk.code, pk.market))

                if scr_60m_targets:
                    try:
                        scr_bars_60m = fetch_60m_history_map(
                            scr_60m_targets,
                            cache=cache,
                            chunk_size=45,
                        )
                        for c_code, _ in scr_60m_targets:
                            cu = c_code.upper()
                            b_df = scr_bars_60m.get(cu)
                            if b_df is not None and not b_df.empty:
                                try:
                                    blade_map[cu] = compute_technicals_60m(b_df, cu)
                                except Exception:
                                    continue
                    except Exception:
                        pass

                def _apply_blade(picks_list: list) -> list:
                    out_b = []
                    for pk in picks_list:
                        cu_p = pk.code.upper()
                        t60 = blade_map.get(cu_p)
                        upd: dict[str, object] = {}
                        if t60 is not None:
                            upd.update({
                                "blade_formation": t60.formation,
                                "blade_reclaimed_ma240": bool(t60.reclaimed_ma240),
                                "blade_broke_ma60": bool(t60.broke_ma60),
                            })
                        if cu_p in scr_kline_map:
                            upd["kline_20d"] = scr_kline_map[cu_p]
                        if cu_p in scr_macd_map:
                            upd["macd_20d"] = scr_macd_map[cu_p]
                        if cu_p in scr_vol5_map:
                            upd["volume_5d_lots"] = scr_vol5_map[cu_p]
                        out_b.append(pk.model_copy(update=upd) if upd else pk)
                    return out_b

                screener_res = screener_res.model_copy(
                    update={
                        "add_picks": _apply_blade(screener_res.add_picks),
                        "hold_picks": _apply_blade(screener_res.hold_picks),
                        "watch_picks": _apply_blade(screener_res.watch_picks),
                        "industry_top_picks": {
                            k_ind: _apply_blade(v_list)
                            for k_ind, v_list in (screener_res.industry_top_picks or {}).items()
                        },
                    }
                )
            curated_total = len(screener_res.add_picks) + len(screener_res.hold_picks) + len(screener_res.watch_picks)
            full_60d_cnt = sum(
                1 for pk in (list(screener_res.add_picks) + list(screener_res.hold_picks) + list(screener_res.watch_picks))
                if pk.chips_days >= 60
            )
            print(
                f"  -> 全市場初篩完成 ({scr_t.elapsed_sec:.1f}s)：掃描 {screener_res.universe_scanned} 檔，"
                f"精選 {curated_total} 檔（加碼 {len(screener_res.add_picks)} / 續抱 {len(screener_res.hold_picks)} / 觀察 {len(screener_res.watch_picks)}，"
                f"60日完整籌碼 {full_60d_cnt} 檔）｜ 現行處置 {len(screener_res.disposal_list)} / 注意 {len(screener_res.notice_list)} 檔"
            )
        except Exception as exc:
            print(f"  -> 全市場初篩略過（{exc}）")

    # 2.1c 馬克羊心法：市場層融資閘門（波波操）＋個股「波波操」標籤
    # 抓取全市場融資融券總量（FinMind）＋上市每檔融資餘額（TWSE MI_MARGN），
    # 以 engines/ma_xinfa.py 確定性計算市場閘門；任一資料缺失時閘門不通過，
    # 標籤顯示「資料不足」，絕不編數字。初篩略過時仍嘗試計算（僅缺全市場收盤
    # 價時維持率估算為 None，融資餘額 5 日變化仍可由總量表算出）。
    try:
        mx_th = ma_xinfa_thresholds_from_settings(settings)
        mx_cfg = settings.get("ma_xinfa", {}) or {}
        mx_end = datetime.date.today()
        mx_start = mx_end - datetime.timedelta(days=int(mx_cfg.get("history_days", 21)))
        mm_records, mm_health = fetch_total_margin_money(cache, mx_start, mx_end)
        if not mm_records:
            print(f"  -> 全市場融資總量抓取為空（{mm_health.error or '無資料'}），波波操市場閘門顯示資料不足")
        tw_lots = margin_fetcher.get_tw_margin_lots(ref_date=latest_tdate)
        close_map = dict(twse_all_closes)
        for row in (all_market_rows or []):
            if getattr(row, "market", "") == "TW" and getattr(row, "close", 0) and row.close > 0:
                close_map.setdefault(row.code.upper(), row.close)
        for rec_c in records:
            if rec_c.item.market == "TW" and rec_c.tech is not None and rec_c.tech.close > 0:
                close_map.setdefault(rec_c.item.code.upper(), rec_c.tech.close)
        market_margin_state = compute_market_margin_state(
            mm_records,
            tw_lots,
            close_map,
            trade_date=latest_tdate,
            maintenance_ratio_gate_pct=float(mx_th["maintenance_ratio_gate_pct"]),
            margin_money_drop_5d_pct=float(mx_th["margin_money_drop_5d_pct"]),
        )
        print(
            f"  -> 波波操市場閘門完成（{market_margin_state.trade_date}："
            f"維持率估算 {market_margin_state.maintenance_ratio_estimate}%／"
            f"融資餘額 5 日 {market_margin_state.margin_money_5d_change_pct}%／"
            f"{'通過' if market_margin_state.market_gate_passed else '未通過'}"
            f"／{market_margin_state.data_status}）"
        )

        def _apply_bobo_to_pick(pk):  # type: ignore[no-untyped-def]
            return pk.model_copy(update={
                "bobo_cao": evaluate_bobo_cao(
                    code=pk.code,
                    name=pk.name,
                    industry=pk.industry or "",
                    close=pk.close,
                    forward_eps=None,
                    trailing_pe=pk.pe_ratio,
                    revenue_yoy_pct=pk.rev_yoy_pct,
                    revenue_cum_yoy_pct=pk.rev_cum_yoy_pct,
                    market_state=market_margin_state,
                    trade_date=latest_tdate,
                    thresholds=mx_th,
                ),
            })

        if screener_res is not None:
            screener_res = screener_res.model_copy(update={
                "add_picks": [_apply_bobo_to_pick(p) for p in screener_res.add_picks],
                "hold_picks": [_apply_bobo_to_pick(p) for p in screener_res.hold_picks],
                "watch_picks": [_apply_bobo_to_pick(p) for p in screener_res.watch_picks],
                "industry_top_picks": {
                    k_ind: [_apply_bobo_to_pick(p) for p in v_list]
                    for k_ind, v_list in (screener_res.industry_top_picks or {}).items()
                },
            })
        bobo_tagged = 0
        for idx_r, rec in enumerate(records):
            if rec.tech is None:
                continue
            info = registry.lookup(rec.item.code) if registry is not None else None
            ind = ""
            if info is not None and info.industry:
                ind = info.industry
            elif rec.valuation is not None and rec.valuation.industry:
                ind = rec.valuation.industry
            tag = evaluate_bobo_cao(
                code=rec.item.code,
                name=rec.item.name,
                industry=ind,
                close=rec.tech.close,
                forward_eps=rec.valuation.forward_eps if rec.valuation else None,
                trailing_pe=rec.valuation.pe_ratio if rec.valuation else None,
                revenue_yoy_pct=rec.revenue.yoy_pct if rec.revenue else None,
                revenue_cum_yoy_pct=rec.revenue.cum_yoy_pct if rec.revenue else None,
                market_state=market_margin_state,
                trade_date=latest_tdate,
                thresholds=mx_th,
            )
            if tag.tagged:
                bobo_tagged += 1
            records[idx_r] = rec.model_copy(update={"bobo_cao": tag})
        print(f"  -> 波波操標籤完成（自選股 {bobo_tagged} 檔符合三層閘門）")
    except Exception as exc:
        print(f"  -> 波波操標籤略過（{exc}）")

    # 2.1d 反養套殺籌碼風控（v2.0＋STK-02/04 分段 try 與來源健康狀態，禁 fail-open）
    anti_trap_by_code: dict[str, dict[str, object]] = {}
    anti_trap_status: str = "disabled"
    anti_trap_source_status: dict[str, dict[str, object]] = {}
    anti_trap_cfg = anti_trap_config_from_settings(settings)
    try:
        latest_tdate_obj: Optional[datetime.date] = datetime.date.fromisoformat(latest_tdate[:10]) if latest_tdate else None
    except ValueError:
        latest_tdate_obj = None
    if not bool(anti_trap_cfg.get("enabled", True)):
        # Pusen P0 residue #3: disabled risk engine MUST be fail-visible ("disabled"), NEVER "ok"
        anti_trap_status = "disabled"
        anti_trap_source_status["config"] = {"status": "disabled", "reason": "anti_trap disabled by config"}
        print("  -> [STK-04] 反養套殺風控已由設定停用（anti_trap_status=disabled，fail-visible）")
    else:
        anti_trap_status = "ok"
        # --- 逐源獨立抓取（單一子來源例外絕不跳過其餘風控規則）---
        notice_5d_map: dict[str, int] = {}
        notice_10d_map: dict[str, int] = {}
        notice_reasons_map: dict[str, list[str]] = {}
        notice_latest_dt: Optional[str] = None
        disposal_set_at: set[str] = set()
        notice_set_at: set[str] = set()
        try:
            # STK-04 R-03: align regulatory window to data latest_tdate (not system today)
            if latest_tdate_obj is not None:
                regulatory_fetcher.ensure_loaded(ref_date=latest_tdate_obj)
            notice_5d_map = regulatory_fetcher.get_all_notice_counts_5d()
            notice_10d_map = regulatory_fetcher.get_all_notice_counts_10d()
            notice_reasons_map = regulatory_fetcher.get_all_notice_reasons()
            notice_latest_dt = regulatory_fetcher.get_notice_latest_date()
            disposal_set_at = {a.code.upper() for a in regulatory_fetcher.get_stock_disposals()}
            notice_set_at = {a.code.upper() for a in regulatory_fetcher.get_stock_notices()}
            reg_health = regulatory_fetcher.get_health_status() if hasattr(regulatory_fetcher, "get_health_status") else {"status": "ok", "missing": []}
            anti_trap_source_status["regulatory"] = {
                "status": str(reg_health.get("status") or "ok"),
                "missing": list(reg_health.get("missing") or []),
                "date": notice_latest_dt,
                "disposal_count": len(disposal_set_at),
                "notice_count": len(notice_set_at),
            }
        except Exception as exc:
            print(f"  -> [STK-02] 處置/注意股來源異常（{exc}），標記 regulatory=unavailable")
            anti_trap_source_status["regulatory"] = {"status": "unavailable", "error": str(exc), "date": None}

        full_margin_map: dict[str, object] = {}
        margin_5d_dec_map: dict[str, float] = {}
        margin_latest_dt: Optional[str] = latest_tdate or None
        try:
            full_margin_map = margin_fetcher.get_full_market_margin_map(ref_date=latest_tdate)
            margin_5d_dec_map = margin_fetcher.get_margin_5d_change_decimal_map(ref_date=latest_tdate)
            margin_latest_dt = margin_fetcher.get_margin_latest_date(ref_date=latest_tdate) or latest_tdate
            m_health = margin_fetcher.get_health_status() if hasattr(margin_fetcher, "get_health_status") else ("ok" if full_margin_map else "unavailable")
            anti_trap_source_status["margin"] = {
                "status": "ok" if m_health == "ok" else ("partial" if str(m_health).startswith("partial") else "unavailable"),
                "detail": str(m_health),
                "date": margin_latest_dt,
                "count": len(full_margin_map),
            }
        except Exception as exc:
            print(f"  -> [STK-02] 融資融券來源異常（{exc}），標記 margin=unavailable")
            anti_trap_source_status["margin"] = {"status": "unavailable", "error": str(exc), "date": None}

        pledge_map: dict[str, object] = {}
        pledge_month_opt: Optional[str] = None
        pledge_src = "unavailable"
        try:
            pledge_map, pledge_month_opt, pledge_src = fetch_director_pledge_map(cache=cache)
            p_st = "ok" if (pledge_src.startswith("live(") or pledge_src == "cached") else ("partial" if pledge_src.startswith("partial(") or pledge_src == "stale_cache" else "unavailable")
            anti_trap_source_status["pledge"] = {"status": p_st, "detail": pledge_src, "month": pledge_month_opt, "count": len(pledge_map)}
        except Exception as exc:
            print(f"  -> [STK-02] 董監質押來源異常（{exc}），其餘風控續跑")
            anti_trap_source_status["pledge"] = {"status": "unavailable", "error": str(exc), "month": None}

        capital_map: dict[str, object] = {}
        capital_src = "unavailable"
        try:
            capital_map, capital_src = fetch_paid_in_capital_map_with_status(cache=cache)
            c_st = "ok" if (capital_src.startswith("live(") or capital_src == "cached") else ("partial" if capital_src.startswith("partial(") else "unavailable")
            anti_trap_source_status["capital"] = {"status": c_st, "detail": capital_src, "count": len(capital_map)}
        except Exception as exc:
            print(f"  -> [STK-02] 實收資本額來源異常（{exc}），其餘風控續跑")
            anti_trap_source_status["capital"] = {"status": "unavailable", "error": str(exc)}

        daytrade_shares_map: dict[str, int] = {}
        daytrade_dates_map: dict[str, str] = {}
        daytrade_src = "unavailable"
        try:
            daytrade_shares_map, daytrade_dates_map, daytrade_src = fetch_daytrade_shares_map_with_dates(
                cache=cache,
                ref_date=latest_tdate_obj,
            )
            dt_st = "ok" if (daytrade_src.startswith("live(") or daytrade_src == "cached") else ("partial" if daytrade_src.startswith("partial(") else "unavailable")
            anti_trap_source_status["daytrade"] = {"status": dt_st, "detail": daytrade_src, "count": len(daytrade_shares_map)}
        except Exception as exc:
            print(f"  -> [STK-02] 當沖股數來源異常（{exc}），其餘風控續跑")
            anti_trap_source_status["daytrade"] = {"status": "unavailable", "error": str(exc)}

        insider_transfer_map: dict[str, object] = {}
        insider_latest_dt: Optional[str] = None
        insider_src = "unavailable"
        try:
            insider_transfer_map, insider_latest_dt, insider_src = fetch_insider_transfer_map(
                cache=cache, ref_date=latest_tdate or None
            )
            ins_st = "ok" if ("twse_t187ap12_L" in insider_src and "tpex_t187ap12_O" in insider_src) or insider_src == "cache" else ("partial" if insider_src != "unavailable" else "unavailable")
            anti_trap_source_status["insider_transfer"] = {"status": ins_st, "detail": insider_src, "date": insider_latest_dt, "count": len(insider_transfer_map)}
        except Exception as exc:
            print(f"  -> [STK-02] 內部人申讓來源異常（{exc}），其餘風控續跑")
            anti_trap_source_status["insider_transfer"] = {"status": "unavailable", "error": str(exc)}

        sbl_map: dict[str, object] = {}
        sbl_latest_dt: Optional[str] = None
        sbl_src = "unavailable"
        try:
            sbl_map, sbl_latest_dt, sbl_src = fetch_sbl_short_sales_map(cache=cache)
            sbl_st = "ok" if (not sbl_src.startswith("partial(") and sbl_src != "unavailable") else ("partial" if sbl_src.startswith("partial(") else "unavailable")
            anti_trap_source_status["sbl"] = {"status": sbl_st, "detail": sbl_src, "date": sbl_latest_dt, "count": len(sbl_map)}
        except Exception as exc:
            print(f"  -> [STK-02] 借券賣出來源異常（{exc}），其餘風控續跑")
            anti_trap_source_status["sbl"] = {"status": "unavailable", "error": str(exc)}

        manual_dir = Path(str(anti_trap_cfg.get("manual_brokers_dir") or "data/manual_brokers"))
        broker_hits_map: dict[str, dict[str, object]] = {}
        broker_src = "manual_csv_idle"
        try:
            if manual_dir.exists() and manual_dir.is_dir():
                vol_lots_map = {
                    rec_v.item.code.upper(): int(rec_v.tech.volume_lots)
                    for rec_v in records
                    if rec_v.tech is not None and rec_v.tech.volume_lots > 0
                }
                all_chk_codes = [rec_v.item.code.upper() for rec_v in records]
                if screener_res is not None:
                    # STK-04 R-08: include industry_top_picks in D2 manual CSV target list too
                    ind_picks_all = [pk_i for v_i in (screener_res.industry_top_picks or {}).values() for pk_i in v_i]
                    for pk_v in list(screener_res.add_picks) + list(screener_res.hold_picks) + list(screener_res.watch_picks) + ind_picks_all:
                        all_chk_codes.append(pk_v.code.upper())
                        if pk_v.volume_lots > 0:
                            vol_lots_map.setdefault(pk_v.code.upper(), int(pk_v.volume_lots))
                broker_hits_map, broker_src = fetch_blacklist_broker_hits_map(
                    all_chk_codes,
                    blacklist_brokers=list(anti_trap_cfg.get("watchlist_branches") or []),
                    volume_lots_by_code=vol_lots_map,
                    manual_brokers_dir=manual_dir,
                    cache=cache,
                    ref_date=latest_tdate_obj,
                    max_queries=len(all_chk_codes),
                )
            anti_trap_source_status["manual_brokers"] = {"status": "ok", "detail": broker_src, "count": len(broker_hits_map)}
        except Exception as exc:
            print(f"  -> [STK-02] 分點 CSV 來源異常（{exc}），其餘風控續跑")
            anti_trap_source_status["manual_brokers"] = {"status": "unavailable", "error": str(exc)}

        # 彙整 anti_trap_status（處置/注意為關鍵否決源；任一輔助源異常含 manual_brokers 則為 partial，Pusen P0 residue #4）
        reg_status_val = str((anti_trap_source_status.get("regulatory") or {}).get("status") or "unavailable")
        if reg_status_val == "unavailable":
            anti_trap_status = "unavailable"
        elif reg_status_val == "partial" or any(
            str((anti_trap_source_status.get(k) or {}).get("status") or "ok") != "ok"
            for k in ("margin", "pledge", "capital", "daytrade", "insider_transfer", "sbl", "manual_brokers")
        ):
            anti_trap_status = "partial"
        else:
            anti_trap_status = "ok"

        try:
            at_obj_by_code: dict[str, object] = {}
            wl_trap_warn = 0
            wl_trap_block = 0
            for idx_r, rec in enumerate(records):
                try:
                    cu = rec.item.code.upper()
                    m_snap = rec.margin or full_margin_map.get(cu)
                    m_util_dec = normalize_tpex_margin_utilization(m_snap.margin_utilization_pct) if m_snap is not None else None
                    m_bal = m_snap.margin_balance if m_snap is not None else None
                    s_bal = m_snap.short_balance if m_snap is not None else None
                    m_5d_dec: Optional[float] = None
                    if m_snap is not None and len(m_snap.daily_records) >= 6:
                        bal_now = m_snap.daily_records[-1].margin_balance
                        bal_5d = m_snap.daily_records[-6].margin_balance
                        if bal_5d > 0:
                            m_5d_dec = round((bal_now - bal_5d) / bal_5d, 4)
                    if m_5d_dec is None:
                        m_5d_dec = margin_5d_dec_map.get(cu)

                    pl_info = pledge_map.get(cu) if isinstance(pledge_map.get(cu), dict) else {}
                    cap_info = capital_map.get(cu) if isinstance(capital_map.get(cu), dict) else {}
                    v_lots = int(rec.tech.volume_lots) if (rec.tech is not None and rec.tech.volume_lots > 0) else 0
                    vol_5d_lots: Optional[int] = None
                    o_px = h_px = l_px = c_px = prev_c_px = None
                    if rec.tech is not None:
                        # STK-04 R-05: never fabricate 5-day volume from today*5; only accept real 5-day volume/ma5
                        if rec.tech.vol_ma5_lots and rec.tech.vol_ma5_lots > 0:
                            vol_5d_lots = int(round(rec.tech.vol_ma5_lots * 5))
                        c_px = rec.tech.close
                        if rec.tech.pct_change is not None and rec.tech.close > 0:
                            denom_pc = 1.0 + (rec.tech.pct_change / 100.0)
                            if denom_pc > 0:
                                prev_c_px = round(rec.tech.close / denom_pc, 4)
                    ohlc_arr = rec.ohlc_1y or rec.kline_20d
                    if isinstance(ohlc_arr, list) and ohlc_arr:
                        last_bar = ohlc_arr[-1]
                        if isinstance(last_bar, (list, tuple)) and len(last_bar) >= 4:
                            o_px, h_px, l_px, c_px = float(last_bar[0]), float(last_bar[1]), float(last_bar[2]), float(last_bar[3])
                        if len(ohlc_arr) >= 2 and isinstance(ohlc_arr[-2], (list, tuple)) and len(ohlc_arr[-2]) >= 4:
                            prev_c_px = float(ohlc_arr[-2][3])
                    vols_arr = rec.volumes_1y
                    if isinstance(vols_arr, list) and len(vols_arr) >= 5:
                        v5_sum = sum(int(x or 0) for x in vols_arr[-5:])
                        if v5_sum > 0:
                            vol_5d_lots = v5_sum

                    # STK-04 R-06: only evaluate D3 when daytrade date matches stock bar date (no cross-day mixing)
                    rec_bar_date = (rec.tech.date[:10] if (rec.tech is not None and rec.tech.date) else latest_tdate)
                    dt_code_date = daytrade_dates_map.get(cu)
                    dt_sh = daytrade_shares_map.get(cu) if (not dt_code_date or not rec_bar_date or dt_code_date == rec_bar_date) else None
                    bh = broker_hits_map.get(cu) or {}
                    ins_info = insider_transfer_map.get(cu) if isinstance(insider_transfer_map.get(cu), dict) else {}
                    sbl_info = sbl_map.get(cu) if isinstance(sbl_map.get(cu), dict) else {}
                    rec_is_disp = (cu in disposal_set_at) or any(a.alert_type == "disposal" and a.is_active for a in (rec.regulatory_alerts or []))
                    rec_is_not = (cu in notice_set_at) or any(a.alert_type == "notice" for a in (rec.regulatory_alerts or []))
                    n5_val = notice_5d_map.get(cu, 1 if rec_is_not else 0)
                    n10_val = max(n5_val, notice_10d_map.get(cu, n5_val))
                    at_eval = evaluate_anti_trap_risk(
                        code=cu,
                        risk_data_date=latest_tdate or None,
                        margin_date=margin_latest_dt or None,
                        notice_date=notice_latest_dt or None,
                        is_disposal=rec_is_disp,
                        is_notice=rec_is_not,
                        notice_count_5d=n5_val,
                        notice_count_10d=n10_val,
                        notice_reasons=notice_reasons_map.get(cu) or [],
                        margin_utilization_rate=m_util_dec,
                        margin_5d_change=m_5d_dec,
                        margin_balance_lots=m_bal,
                        short_balance_lots=s_bal,
                        director_pledge_ratio=pl_info.get("director_pledge_ratio"),
                        related_pledge_ratio=pl_info.get("related_pledge_ratio"),
                        chairman_related_pledge_ratio=pl_info.get("chairman_related_pledge_ratio"),
                        pledge_month=pl_info.get("pledge_month") or (pledge_month_opt if pl_info else None),
                        foreign_5d_lots=(int(rec.chips.foreign_5d_lots) if (rec.chips and getattr(rec.chips, "has_full_5d", True)) else None),
                        trust_5d_lots=(int(rec.chips.trust_5d_lots) if (rec.chips and getattr(rec.chips, "has_full_5d", True)) else None),
                        volume_5d_lots=vol_5d_lots,
                        paid_in_capital_ntd=cap_info.get("paid_in_ntd"),
                        issued_lots=cap_info.get("issued_lots"),
                        blacklist_broker_dump=bool(bh.get("is_broker_dump")),
                        blacklist_brokers_hit=bh.get("brokers_hit") or [],
                        blacklist_broker_traces=bh.get("traces") or [],
                        broker_csv_loaded=bool(bh.get("broker_csv_loaded")),
                        daytrade_shares=dt_sh,
                        total_volume_shares=(v_lots * 1000) if v_lots > 0 else None,
                        open_px=o_px,
                        high_px=h_px,
                        low_px=l_px,
                        close_px=c_px,
                        prev_close=prev_c_px,
                        insider_transfer_sell_lots=ins_info.get("market_sell_lots"),
                        insider_transfer_method=ins_info.get("market_sell_methods"),
                        insider_transfer_period=ins_info.get("active_period"),
                        insider_transfer_filings=ins_info.get("filings") or [],
                        insider_transfer_date=insider_latest_dt,
                        sbl_sell_lots=sbl_info.get("sbl_sell_lots"),
                        sbl_return_lots=sbl_info.get("sbl_return_lots"),
                        sbl_balance_lots=sbl_info.get("sbl_balance_lots"),
                        sbl_net_change_lots=sbl_info.get("sbl_net_change_lots"),
                        sbl_balance_change_pct=sbl_info.get("sbl_balance_change_pct"),
                        sbl_date=sbl_latest_dt,
                        config=anti_trap_cfg,
                    )
                    at_obj_by_code[cu] = at_eval
                    sc_key = f"{cu}.{rec.item.market}"
                    anti_trap_by_code[sc_key] = at_eval.model_dump()
                    if at_eval.severity == "block":
                        wl_trap_block += 1
                    elif at_eval.severity == "warn":
                        wl_trap_warn += 1

                    upd_rec: dict[str, object] = {"anti_trap": at_eval}
                    # STK-09 強勢警示（未回測）: same definitions as DSA, side-by-side
                    # with anti_trap, never overriding it. ohlc_1y/volumes_1y are
                    # unadjusted (R-11) so the engine caps the level at 觀察.
                    try:
                        _mb_bars = [
                            {"date": (rec.ohlc_dates_1y[i] if i < len(rec.ohlc_dates_1y) else f"bar{i:04d}"),
                             "o": float(b[0]), "h": float(b[1]), "l": float(b[2]), "c": float(b[3]),
                             "v": float(rec.volumes_1y[i]) if i < len(rec.volumes_1y) else 0.0}
                            for i, b in enumerate(rec.ohlc_1y or [])
                            if isinstance(b, (list, tuple)) and len(b) >= 4
                        ]
                        from radar.schemas import MustbuyAlert as _MustbuyAlert
                        upd_rec["mustbuy_alert"] = _MustbuyAlert(**compute_mustbuy_alert(
                            _mb_bars,
                            anti_trap_status=anti_trap_status,
                            anti_trap_severity=at_eval.severity,
                            params={"volume_unit_shares": 1000.0},
                        ))
                    except Exception as _mb_exc:
                        print(f"  -> [STK-09] {cu} 強勢警示計算略過（{_mb_exc}）")
                    if rec.risk is not None and (at_eval.score_penalty > 0 or at_eval.severity == "block"):
                        new_adj = max(0.0, round(rec.risk.adjusted_score - at_eval.score_penalty, 1))
                        new_rlvl = "high" if at_eval.severity == "block" else ("medium" if rec.risk.risk_level == "low" and at_eval.severity == "warn" else rec.risk.risk_level)
                        new_rflags = list(rec.risk.risk_flags)
                        for r_msg in at_eval.reasons:
                            if r_msg not in new_rflags:
                                new_rflags.append(r_msg)
                        upd_rec["risk"] = rec.risk.model_copy(
                            update={
                                "adjusted_score": new_adj,
                                "risk_level": new_rlvl,
                                "risk_penalty": round(rec.risk.risk_penalty + at_eval.score_penalty, 1),
                                "risk_flags": new_rflags,
                            }
                        )
                    if at_eval.severity == "block" and rec.signal_gate is not None:
                        upd_rec["signal_gate"] = rec.signal_gate.model_copy(
                            update={
                                "passed": False,
                                "final_action": "風控迴避",
                            }
                        )
                    if at_eval.badges:
                        _strip_keys = {"5add", "long", "pullback"} if at_eval.severity == "block" else set()
                        cur_tags = [
                            t for t in (rec.constitution_tags or [])
                            if not (isinstance(t, dict) and t.get("key") in _strip_keys)
                        ]
                        exist_keys = {t.get("key") for t in cur_tags if isinstance(t, dict)}
                        for b_tag in at_eval.badges:
                            if b_tag.get("key") not in exist_keys:
                                cur_tags.append(
                                    {
                                        "key": str(b_tag.get("key") or "trap_warn"),
                                        "short": str(b_tag.get("label") or "⚠️警訊"),
                                        "label": str(b_tag.get("label") or "⚠️警訊"),
                                        "cls": "sig-trap-block" if b_tag.get("tone") == "block" else "sig-trap-warn",
                                        "reason": str(b_tag.get("tip") or ""),
                                        "tip": str(b_tag.get("tip") or ""),
                                    }
                                )
                        upd_rec["constitution_tags"] = cur_tags
                    records[idx_r] = rec.model_copy(update=upd_rec)
                except Exception as rec_exc:
                    print(f"  -> [STK-02] 自選股 {rec.item.code} 反養套殺評估略過（{rec_exc}）")
                    if anti_trap_status == "ok":
                        anti_trap_status = "partial"

            if screener_res is not None:
                scr_trap_warn_codes: set[str] = set()
                scr_trap_block_codes: set[str] = set()

                def _apply_anti_trap_picks(picks_list: list) -> list:
                    out_p = []
                    for pk in picks_list:
                        cu_p = pk.code.upper()
                        at_p = at_obj_by_code.get(cu_p)
                        if at_p is None:
                            m_s = full_margin_map.get(cu_p)
                            m_util_p = normalize_tpex_margin_utilization(m_s.margin_utilization_pct) if m_s is not None else None
                            pl_p = pledge_map.get(cu_p) if isinstance(pledge_map.get(cu_p), dict) else {}
                            cap_p = capital_map.get(cu_p) if isinstance(capital_map.get(cu_p), dict) else {}
                            dt_code_d_p = daytrade_dates_map.get(cu_p)
                            dt_sh_p = daytrade_shares_map.get(cu_p) if (not dt_code_d_p or not latest_tdate or dt_code_d_p == latest_tdate) else None
                            v_p = int(pk.volume_lots or 0)
                            # STK-04 R-05: NEVER fabricate volume_5d_lots as v_p * 5; use real 5-day volume sum or None
                            pk_vol5 = getattr(pk, "volume_5d_lots", None)
                            real_vol5_p = int(pk_vol5) if (pk_vol5 is not None and int(pk_vol5) > 0) else None
                            o_p = h_p = l_p = c_p = prev_c_p = None
                            if pk.kline_20d:
                                lb = pk.kline_20d[-1]
                                if isinstance(lb, (list, tuple)) and len(lb) >= 4:
                                    o_p, h_p, l_p, c_p = float(lb[0]), float(lb[1]), float(lb[2]), float(lb[3])
                                if len(pk.kline_20d) >= 2 and isinstance(pk.kline_20d[-2], (list, tuple)) and len(pk.kline_20d[-2]) >= 4:
                                    prev_c_p = float(pk.kline_20d[-2][3])
                            if prev_c_p is None and pk.close > 0:
                                d_pc = 1.0 + (float(pk.pct_change or 0.0) / 100.0)
                                if d_pc > 0:
                                    prev_c_p = round(pk.close / d_pc, 4)
                            bh_p = broker_hits_map.get(cu_p) or {}
                            ins_p = insider_transfer_map.get(cu_p) if isinstance(insider_transfer_map.get(cu_p), dict) else {}
                            sbl_p = sbl_map.get(cu_p) if isinstance(sbl_map.get(cu_p), dict) else {}
                            pk_is_not = (cu_p in notice_set_at)
                            n5_p = notice_5d_map.get(cu_p, 1 if pk_is_not else 0)
                            n10_p = max(n5_p, notice_10d_map.get(cu_p, n5_p))
                            has_5d_chips_p = (int(getattr(pk, "chips_days", 5) or 0) >= 5) or (getattr(pk, "chips_days", 0) == 0 and (pk.foreign_5d_lots != 0 or pk.trust_5d_lots != 0))
                            at_p = evaluate_anti_trap_risk(
                                code=cu_p,
                                risk_data_date=latest_tdate or None,
                                margin_date=margin_latest_dt or None,
                                notice_date=notice_latest_dt or None,
                                is_disposal=(cu_p in disposal_set_at),
                                is_notice=pk_is_not,
                                notice_count_5d=n5_p,
                                notice_count_10d=n10_p,
                                notice_reasons=notice_reasons_map.get(cu_p) or [],
                                margin_utilization_rate=m_util_p,
                                margin_5d_change=margin_5d_dec_map.get(cu_p),
                                margin_balance_lots=m_s.margin_balance if m_s else None,
                                short_balance_lots=m_s.short_balance if m_s else None,
                                director_pledge_ratio=pl_p.get("director_pledge_ratio"),
                                related_pledge_ratio=pl_p.get("related_pledge_ratio"),
                                chairman_related_pledge_ratio=pl_p.get("chairman_related_pledge_ratio"),
                                pledge_month=pl_p.get("pledge_month") or (pledge_month_opt if pl_p else None),
                                foreign_5d_lots=int(pk.foreign_5d_lots or 0) if has_5d_chips_p else None,
                                trust_5d_lots=int(pk.trust_5d_lots or 0) if has_5d_chips_p else None,
                                volume_5d_lots=real_vol5_p,
                                paid_in_capital_ntd=cap_p.get("paid_in_ntd"),
                                issued_lots=cap_p.get("issued_lots"),
                                blacklist_broker_dump=bool(bh_p.get("is_broker_dump")),
                                blacklist_brokers_hit=bh_p.get("brokers_hit") or [],
                                blacklist_broker_traces=bh_p.get("traces") or [],
                                broker_csv_loaded=bool(bh_p.get("broker_csv_loaded")),
                                daytrade_shares=dt_sh_p,
                                total_volume_shares=(v_p * 1000) if v_p > 0 else None,
                                open_px=o_p,
                                high_px=h_p,
                                low_px=l_p,
                                close_px=c_p,
                                prev_close=prev_c_p,
                                insider_transfer_sell_lots=ins_p.get("market_sell_lots"),
                                insider_transfer_method=ins_p.get("market_sell_methods"),
                                insider_transfer_period=ins_p.get("active_period"),
                                insider_transfer_filings=ins_p.get("filings") or [],
                                insider_transfer_date=insider_latest_dt,
                                sbl_sell_lots=sbl_p.get("sbl_sell_lots"),
                                sbl_return_lots=sbl_p.get("sbl_return_lots"),
                                sbl_balance_lots=sbl_p.get("sbl_balance_lots"),
                                sbl_net_change_lots=sbl_p.get("sbl_net_change_lots"),
                                sbl_balance_change_pct=sbl_p.get("sbl_balance_change_pct"),
                                sbl_date=sbl_latest_dt,
                                config=anti_trap_cfg,
                            )
                            at_obj_by_code[cu_p] = at_p
                        sc_p = f"{cu_p}.{pk.market}"
                        anti_trap_by_code[sc_p] = at_p.model_dump()
                        # STK-04 R-13: deduplicate warn/block counts by code across add/hold/watch/industry
                        if at_p.severity == "block":
                            scr_trap_block_codes.add(cu_p)
                        elif at_p.severity == "warn":
                            scr_trap_warn_codes.add(cu_p)
                        _strip_pk_keys = {"5add", "long", "pullback"} if at_p.severity == "block" else set()
                        new_tags = [
                            t for t in (pk.sig_tags or [])
                            if not (isinstance(t, dict) and t.get("key") in _strip_pk_keys)
                        ]
                        exist_k = {t.get("key") for t in new_tags if isinstance(t, dict)}
                        for b_tag in at_p.badges:
                            if b_tag.get("key") not in exist_k:
                                new_tags.append(
                                    {
                                        "key": str(b_tag.get("key") or "trap_warn"),
                                        "short": str(b_tag.get("label") or "⚠️警訊"),
                                        "label": str(b_tag.get("label") or "⚠️警訊"),
                                        "cls": "sig-trap-block" if b_tag.get("tone") == "block" else "sig-trap-warn",
                                        "reason": str(b_tag.get("tip") or ""),
                                        "tip": str(b_tag.get("tip") or ""),
                                    }
                                )
                        new_score = max(0.0, round(float(pk.score) - float(at_p.score_penalty), 1)) if at_p.score_penalty > 0 else pk.score
                        new_rlvl = "high" if at_p.severity == "block" else ("medium" if pk.risk_level == "low" and at_p.severity == "warn" else pk.risk_level)
                        new_rec_lbl = "風控迴避" if at_p.severity == "block" else pk.recommendation
                        out_p.append(
                            pk.model_copy(
                                update={
                                    "anti_trap": at_p,
                                    "score": new_score,
                                    "risk_level": new_rlvl,
                                    "recommendation": new_rec_lbl,
                                    "sig_tags": new_tags,
                                }
                            )
                        )
                    return out_p

                _add_raw = _apply_anti_trap_picks(screener_res.add_picks)
                _hold_raw = _apply_anti_trap_picks(screener_res.hold_picks)
                _watch_raw = _apply_anti_trap_picks(screener_res.watch_picks)
                _blocked_demoted = [
                    p for p in (_add_raw + _hold_raw)
                    if p.anti_trap is not None and p.anti_trap.severity == "block"
                ]
                _add_clean = sorted(
                    [p for p in _add_raw if not (p.anti_trap is not None and p.anti_trap.severity == "block")],
                    key=lambda x: x.score,
                    reverse=True,
                )
                _hold_clean = sorted(
                    [p for p in _hold_raw if not (p.anti_trap is not None and p.anti_trap.severity == "block")],
                    key=lambda x: x.score,
                    reverse=True,
                )
                _watch_clean = sorted(_watch_raw + _blocked_demoted, key=lambda x: x.score, reverse=True)
                # STK-04 R-13: exclude BLOCK stocks from industry_top_picks consistently with add/hold
                screener_res = screener_res.model_copy(
                    update={
                        "add_picks": _add_clean,
                        "hold_picks": _hold_clean,
                        "watch_picks": _watch_clean,
                        "industry_top_picks": {
                            k_ind: sorted(
                                [
                                    p_ind
                                    for p_ind in _apply_anti_trap_picks(v_list)
                                    if not (p_ind.anti_trap is not None and p_ind.anti_trap.severity == "block")
                                ],
                                key=lambda x: x.score,
                                reverse=True,
                            )
                            for k_ind, v_list in (screener_res.industry_top_picks or {}).items()
                        },
                    }
                )
                scr_trap_warn = len(scr_trap_warn_codes)
                scr_trap_block = len(scr_trap_block_codes)
            print(
                f"  -> 反養套殺風控 v2.0 完成（狀態={anti_trap_status}｜董監質押 {pledge_src} [{pledge_month_opt or '無月'}] / 股本 {len(capital_map)} 家 / "
                f"內部人申讓 {insider_src} ({len(insider_transfer_map)} 家) / 借券賣出 {sbl_src} ({len(sbl_map)} 家) / 分點 {broker_src}"
                f"｜自選股 BLOCK {wl_trap_block} / WARN {wl_trap_warn}）"
            )
        except Exception as exc:
            anti_trap_status = "unavailable"
            anti_trap_source_status["engine"] = {"status": "unavailable", "error": str(exc)}
            print(f"  -> 反養套殺風控異常中止（{exc}，狀態改標 unavailable）")

    # 2.2 組合 M1 大盤籌碼儀表板（加權/櫃買/台指期/類股/美股期貨/VIX與美債/全市場漲跌分布/6大熱股排行）
    try:
        mo_fetcher = MarketOverviewFetcher(
            cache=cache,
            timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
        )
        major_idx, sector_idx, macro_idx, futures_chips, usd_twd_rate = mo_fetcher.fetch_full()
        breadth_snap = compute_market_breadth(all_market_rows, trade_date=latest_tdate) if all_market_rows else None
        hot_ranks = compute_hot_rankings(all_market_rows, top_n=20) if all_market_rows else {}
        # 2.2a 低位區綜合判斷：TAIFEX 台指選 PCR（FinMind TXO）＋美股 VIX（全球恐慌輸入）
        vix_value = next((q.close for q in macro_idx if q.symbol == "^VIX"), None)
        try:
            lz_cfg = settings.get("low_zone", {})
            lz_history_days = int(lz_cfg.get("history_days", 90))
            lz_end = datetime.date.today()
            lz_start = lz_end - datetime.timedelta(days=lz_history_days)
            pcr_records, pcr_health = fetch_pcr_daily(cache, lz_start, lz_end)
            pcr_gate = verify_pcr_records(pcr_records, pcr_health)
            if not pcr_gate.passed:
                print(f"  -> 台指選 PCR 資料守門員未通過：{'; '.join(pcr_gate.blocking_errors)}")
            panic_ma5, cap_day, vix_cap = low_zone_thresholds_from_settings(settings)
            low_zone_state = compute_low_zone(
                pcr_records,
                vix_value,
                panic_ma5=panic_ma5,
                capitulation_day=cap_day,
                vix_capitulation=vix_cap,
            )
            print(
                f"  -> 低位區判斷完成（{low_zone_state.trade_date}：{low_zone_state.state}，"
                f"PCR 5 日均 {low_zone_state.volume_pcr_ma5}，單日 {low_zone_state.volume_pcr}，VIX {vix_value}）"
            )
        except Exception as exc:
            print(f"  -> 低位區判斷略過（{exc}）")
        # 2.2b 馬克羊心法「馬推推」監控卡：兩個招式皆需即時報價（系統未接 feed，
        # 一律顯示「待即時報價」）；日資料只能事後標出「出現過跌停日」
        # （加權指數單日收盤跌幅達 9% 的日期，取自 TAIEX 一年日 K）。
        try:
            mx_th2 = ma_xinfa_thresholds_from_settings(settings)
            taiex_closes: list[tuple[str, float]] = []
            taiex_q = next((q for q in major_idx if q.symbol == "TAIEX"), None)
            if taiex_q is not None and taiex_q.ohlc_1y and taiex_q.dates_1y:
                for d_str, row in zip(taiex_q.dates_1y, taiex_q.ohlc_1y):
                    if row and len(row) >= 4 and row[3]:
                        taiex_closes.append((str(d_str)[:10], float(row[3])))
            ma_tui_tui_card = build_ma_tui_tui_card(
                trade_date=latest_tdate,
                taiex_closes=taiex_closes,
                realtime_feed_available=False,
                limit_down_daily_pct=float(mx_th2["limit_down_daily_pct"]),
            )
            print(
                f"  -> 馬推推監控卡完成（即時報價：{ma_tui_tui_card.realtime_feed_status}；"
                f"事後跌停日：{ma_tui_tui_card.limit_down_dates or '無'}）"
            )
        except Exception as exc:
            print(f"  -> 馬推推監控卡略過（{exc}）")
        if major_idx or macro_idx or breadth_snap or hot_ranks:
            market_dashboard = MarketDashboardData(
                generated_at=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                trade_date=latest_tdate,
                major_indices=major_idx,
                sector_indices=sector_idx,
                macro_indicators=macro_idx,
                futures_chips=futures_chips,
                breadth=breadth_snap,
                hot_rankings=hot_ranks,
                usd_twd_rate=usd_twd_rate,
                low_zone=low_zone_state,
                ma_tui_tui=ma_tui_tui_card,
                market_margin=market_margin_state,
            )
            br_txt = (
                f"漲 {breadth_snap.up_count} / 跌 {breadth_snap.down_count} (漲停 {breadth_snap.limit_up_count} / 跌停 {breadth_snap.limit_down_count})"
                if breadth_snap
                else "無全市場廣度"
            )
            print(f"  -> 大盤籌碼儀表板完成（主指標 {len(major_idx)} / 總經 {len(macro_idx)} / 類股 {len(sector_idx)} ｜ {br_txt}）")
    except Exception as exc:
        print(f"  -> 大盤籌碼儀表板略過（{exc}）")

    # 2.5 抓取前一日重要美股與印度股市收盤總覽 + 美股 1 年收盤序列（供 M5 台美庫存與報酬日曆）
    global_markets = []
    us_series_1y: dict[str, dict[str, object]] = {}
    try:
        global_markets = fetch_global_market_quotes()
        us_series_1y = fetch_us_close_series_1y()
        if global_markets:
            print(f"  -> 國際股市前日收盤完成（美股＋印度共 {len(global_markets)} 項指標 · 美股序列 {len(us_series_1y)} 檔）")
    except Exception as exc:
        print(f"  -> 國際股市抓取略過（{exc}）")

    # 3. 持股成本、已實現賣出、現金股利與即時稅費損益計算（同步校正簡稱與市場別）
    holdings_path = project_root / "config" / "holdings.yaml"
    default_disc = float(pf_cfg.get("default_fee_discount", 0.6))
    lots, realized_trades, dividends = load_portfolio_book(holdings_path, default_fee_discount=default_disc)
    lots_updated = False
    fixed_lots = []
    for lot in lots:
        info = registry.lookup(lot.code)
        if info is not None and (lot.name != info.name or lot.market != info.market):
            fixed_lots.append(lot.model_copy(update={"name": info.name, "market": info.market}))
            lots_updated = True
        else:
            fixed_lots.append(lot)
    lots = fixed_lots
    if lots_updated:
        save_portfolio_book(holdings_path, lots, realized_trades=realized_trades, dividends=dividends)

    portfolio_summary: Optional[PortfolioSummary] = None
    if lots or realized_trades or dividends:
        missing_targets = [
            (l.code, l.market)
            for l in lots
            if l.code.upper() not in known_price_map
        ]
        if missing_targets:
            unique_missing = list(dict.fromkeys(missing_targets))
            fetched_map = fetch_latest_close_map(unique_missing)
            known_price_map.update(fetched_map)
            for c, (p, _) in fetched_map.items():
                market_price_map[c.upper()] = p
        portfolio_summary = compute_portfolio_summary(
            lots=lots,
            price_map=known_price_map,
            min_fee_regular=int(pf_cfg.get("min_fee_regular", 20)),
            min_fee_odd_lot=int(pf_cfg.get("min_fee_odd_lot", 1)),
            realized_trades=realized_trades,
            dividends=dividends,
        )
        print(
            f"  -> 持股損益結算完成（持股 {portfolio_summary.lot_count} / 已實現 {len(portfolio_summary.realized_rows)} / 配息 {len(portfolio_summary.dividends)}）："
            f"未實現 NT${portfolio_summary.total_unrealized_net_pnl:+,} ｜ 已實現 NT${portfolio_summary.total_realized_net_pnl:+,} ｜ 現金股利 NT${portfolio_summary.total_cash_dividends:,}"
        )

    out_base = project_root / settings.get("paths", {}).get("output_dir", "outputs")
    ledger_path = out_base / "ledger" / "signals_ledger.jsonl"
    append_signals_ledger(ledger_path, records)

    # 4. 公開帳本 T+5 / T+10 真實回測（注入官方主檔簡稱表，徹底消除歷史帳本 2412 2412 與冗長全銜）
    entries_all = registry.ensure_loaded()
    official_name_map = {k: v.name for k, v in entries_all.items()}
    official_market_map = {k: v.market for k, v in entries_all.items()}
    bt_report: Optional[BacktestReport] = None
    if not skip_backtest:
        try:
            print("正在執行公開帳本 T+5 / T+10 真實回測...")
            bt_report = run_ledger_backtest(
                project_root=project_root,
                horizons=tuple(int(x) for x in bt_cfg.get("horizons", [5, 10])),
                cost_bps_stock=int(bt_cfg.get("round_trip_cost_bps", 45)),
                cost_bps_etf=int(bt_cfg.get("etf_round_trip_cost_bps", 25)),
                benchmark_symbol=str(bt_cfg.get("benchmark_symbol", "^TWII")),
                benchmark_name=str(bt_cfg.get("benchmark_name", "台灣加權指數")),
                limit_up_threshold_pct=float(bt_cfg.get("limit_up_threshold_pct", 9.5)),
                name_map=official_name_map,
                market_map=official_market_map,
            )
        except Exception as exc:
            print(f"  -> 回測略過（{exc}）")

    # 4.5 一鍵選／一鍵賣清單（市場層低位區＋個股層三刀流＋風險層 R/R；賣出僅限持股）
    if screener_res is not None:
        try:
            records_by_code = {r.item.code.upper(): r for r in records}
            buy_list = build_buy_list(
                screener_res.add_picks,
                records_by_code,
                low_zone_state,
                min_risk_reward=min_rr,
            )
            disposal_codes = {
                str(a.code).strip().upper()
                for a in (screener_res.disposal_list or [])
                if a.code
            }
            notice_codes = {
                str(a.code).strip().upper()
                for a in (screener_res.notice_list or [])
                if a.code
            }
            sell_list = build_sell_list(
                records_by_code,
                portfolio_summary,
                vix_value,
                disposal_codes=disposal_codes,
                notice_codes=notice_codes,
            )
            # Pusen P0 residues #2 & #3 + OPS-02: only explicit anti_trap_status == "ok" allows buy_list
            if anti_trap_status != "ok":
                buy_list = []
                _notes_upd = list(screener_res.notes or [])
                _notes_upd.append(
                    f"⚠️ [STK-04] 反養套殺風控狀態為 {anti_trap_status}（非 ok），已清空一鍵買進清單防 fail-open"
                )
                screener_res = screener_res.model_copy(
                    update={"buy_list": buy_list, "sell_list": sell_list, "notes": _notes_upd}
                )
            else:
                screener_res = screener_res.model_copy(
                    update={"buy_list": buy_list, "sell_list": sell_list}
                )
            print(f"  -> 一鍵選／一鍵賣清單完成（買進 {len(buy_list)} 檔／賣出 {len(sell_list)} 檔）")
        except Exception as exc:
            print(f"  -> 一鍵選／一鍵賣清單略過（{exc}）")

    elapsed = round(time.time() - t0, 2)
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    md_path = out_base / "reports" / f"StockRadar_{today_str}.md"
    html_path = out_base / "reports" / f"StockRadar_{today_str}.html"
    audit_path = out_base / "audits" / f"audit_{today_str}.json"

    write_markdown_report(
        md_path,
        render_markdown_report(
            records,
            generated_at,
            model_id,
            elapsed,
            screener=screener_res,
            portfolio=portfolio_summary,
        ),
    )
    html_content = render_html_report(
        records,
        generated_at,
        model_id,
        elapsed,
        watchlist_items=items,
        backtest=bt_report,
        screener=screener_res,
        portfolio=portfolio_summary,
        holdings_lots=lots,
        realized_trades=realized_trades,
        dividends=dividends,
        default_fee_discount=default_disc,
        reconcile_notes=reconcile_notes,
        security_directory=registry.compact_directory(),
        market_prices=market_price_map,
        global_markets=global_markets,
        market_dashboard=market_dashboard,
        us_series_1y=us_series_1y,
        anti_trap_status=anti_trap_status,
        anti_trap_source_status=anti_trap_source_status,
    )
    write_html_report(html_path, html_content)
    # 同步輸出最新報表為 index.html，方便 GitHub Pages 固定網址直接開啟
    write_html_report(html_path.parent / "index.html", html_content)

    audit_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_audit = audit_path.with_suffix(".tmp")
    tmp_audit.write_text(
        json.dumps(
            {
                "generated_at": generated_at,
                "model_id": model_id,
                "elapsed_sec": elapsed,
                "reconcile_notes": reconcile_notes,
                "records": [r.model_dump() for r in records],
                "screener": screener_res.model_dump() if screener_res else None,
                "portfolio": portfolio_summary.model_dump() if portfolio_summary else None,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    os.replace(tmp_audit, audit_path)

    if screener_res is not None:
        from radar.engines.screener import compute_chips_windows, extract_chips_daily_60d

        wl_chips_60d: dict[str, dict[str, object]] = {}
        for rec_w in records:
            if rec_w.chips and rec_w.chips.daily_records:
                cw_w, cd_w = compute_chips_windows(rec_w.chips.daily_records)
                d60_w, meta_w = extract_chips_daily_60d(rec_w.chips.daily_records, max_days=60)
                sc_w = f"{rec_w.item.code.upper()}.{rec_w.item.market}"
                wl_chips_60d[sc_w] = {
                    "latest_date": str(meta_w.get("latest_date") or rec_w.chips.latest_date or ""),
                    "foreign_1d_lots": int(meta_w.get("foreign_1d_lots", rec_w.chips.foreign_1d_lots)),
                    "trust_1d_lots": int(meta_w.get("trust_1d_lots", rec_w.chips.trust_1d_lots)),
                    "dealer_1d_lots": int(meta_w.get("dealer_1d_lots", rec_w.chips.dealer_1d_lots)),
                    "total_1d_lots": int(meta_w.get("total_1d_lots", rec_w.chips.total_1d_lots)),
                    "foreign_5d_lots": int(meta_w.get("foreign_5d_lots", rec_w.chips.foreign_5d_lots)),
                    "trust_5d_lots": int(meta_w.get("trust_5d_lots", rec_w.chips.trust_5d_lots)),
                    "dealer_5d_lots": int(meta_w.get("dealer_5d_lots", rec_w.chips.dealer_5d_lots)),
                    "total_5d_lots": int(meta_w.get("total_5d_lots", rec_w.chips.total_5d_lots)),
                    "chips_days": cd_w,
                    "chips_windows": cw_w,
                    "chips_daily_60d": d60_w,
                }
        wl_ai_notes: dict[str, dict[str, object]] = {}
        for rec_w in records:
            if rec_w.ai_mode == "strata_verified" and rec_w.ai_draft is not None:
                sc_w = f"{rec_w.item.code.upper()}.{rec_w.item.market}"
                act_w = (rec_w.signal_gate.final_action if rec_w.signal_gate else "") or "觀望"
                score_w = round(float(rec_w.risk.adjusted_score), 1) if rec_w.risk is not None else 55.0
                thesis = str(getattr(rec_w.ai_draft, "core_thesis", "") or getattr(rec_w.ai_draft, "summary", "") or "").strip()
                risk_list = list(getattr(rec_w.ai_draft, "risk_warnings", []) or getattr(rec_w.ai_draft, "risk_notes", []) or [])
                risk_txt = str(risk_list[0]).strip()[:32] if risk_list else "嚴守停損與紀律"
                summary_3pt = f"結論：{thesis[:42] or '雷達AI覆核完成'}｜操作：{act_w}｜風險：{risk_txt}"
                wl_ai_notes[sc_w] = {
                    "trade_date": latest_tdate,
                    "action": act_w,
                    "score": score_w,
                    "summary": summary_3pt,
                    "model_used": f"radar-shared:{model_id}",
                }
        bridge_payload = build_dsa_bridge_export(
            screener_res,
            trade_date=latest_tdate,
            watchlist=items,
            watchlist_chips_60d=wl_chips_60d,
            watchlist_ai_notes=wl_ai_notes,
            anti_trap_by_code=anti_trap_by_code,
            anti_trap_status=anti_trap_status,
            anti_trap_source_status=anti_trap_source_status,
        )
        bridge_latest = out_base / "exports" / "radar_screener_latest.json"
        bridge_dated = out_base / "exports" / f"radar_screener_{today_str}.json"
        write_dsa_bridge_export(bridge_latest, bridge_payload)
        write_dsa_bridge_export(bridge_dated, bridge_payload)

    # llms.txt / llms-full.txt：Agent 閱讀用的專案索引，寫入 outputs/reports/
    # 隨 GitHub Pages 與 index.html 一起發佈；bridge JSON 若存在亦同步複製一份
    # 到 reports/，使 Pages 上的 radar_screener_latest.json 連結有效。
    # 寫出失敗不否決本次掃描（日報與通知照常），只印出略過訊息。
    try:
        llms_thresholds = low_zone_thresholds_from_settings(settings)
        write_llms_txt_files(
            html_path.parent,
            low_zone_thresholds=llms_thresholds,
            bridge_latest_path=bridge_latest if screener_res is not None else None,
        )
        print("  -> llms.txt / llms-full.txt 已寫入 outputs/reports/")
    except Exception as exc:
        print(f"  -> llms.txt 寫出略過（{exc}）")

    notify_body = format_action_grouped_summary(
        records=records,
        global_markets=global_markets,
        report_url=runtime["report_url"],
        market_dashboard=market_dashboard,
    )
    run_label = runtime["run_label"]
    notify_title = (
        f"台股 AI 雷達 [{run_label}] ({latest_tdate})"
        if run_label
        else f"台股 AI 雷達 ({latest_tdate})"
    )
    dedup_key = f"{latest_tdate}_{run_label}" if run_label else latest_tdate
    notify_enabled_env = str(os.getenv("RADAR_NOTIFY_ENABLED", "true")).strip().lower() not in ("0", "false", "no", "off")
    skip_weekend = bool(notify_cfg.get("skip_weekend", True))
    now_tpe = get_taipei_now()
    is_weekend = now_tpe.weekday() >= 5  # 5=週六, 6=週日
    quiet_start_h = int(os.getenv("RADAR_NOTIFY_START_HOUR", str(notify_cfg.get("allow_start_hour", 8))))
    quiet_end_h = int(os.getenv("RADAR_NOTIFY_END_HOUR", str(notify_cfg.get("allow_end_hour", 21))))
    within_quiet_ok = is_within_notify_window(now_tpe, start_hour=quiet_start_h, end_hour=quiet_end_h)
    if not notify_enabled_env:
        notify_logs = ["已由 RADAR_NOTIFY_ENABLED=false 暫停推播"]
    elif skip_weekend and is_weekend and not force_notify:
        notify_logs = ["週末休市自動略過 Discord 推播（skip_weekend=true）"]
    elif not within_quiet_ok and not force_notify:
        notify_logs = [
            f"目前台北時間 {now_tpe.strftime('%H:%M')} 為勿擾時段（僅允許 {quiet_start_h:02d}:00~{quiet_end_h:02d}:00），"
            "已靜音略過 Discord 推播（網頁報表照常更新）"
        ]
    else:
        notify_logs = dispatch_notifications(
            raw_urls=str(notify_cfg.get("urls", "")),
            trade_date=dedup_key,
            title=notify_title,
            body=notify_body,
            lock_dir=cache.cache_dir,
            force=force_notify,
        )
    for nl in notify_logs:
        print(f"  -> 通知：{nl}")

    print(f"\n=== 掃描完成（總耗時 {format_duration(elapsed)} / {elapsed:.1f}s）===")
    print(f"視覺化日報 (HTML)：{html_path}")
    print(f"文字版日報 (MD)  ：{md_path}")
    print(f"驗證證據 (Audit) ：{audit_path}")
    print(f"公開帳本 (Ledger)：{ledger_path}")

    if open_browser:
        try:
            webbrowser.open(html_path.resolve().as_uri())
        except Exception:
            pass
    return html_path, md_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="台股本地 AI 雷達每日掃描")
    parser.add_argument("--no-ai", action="store_true", help="僅執行確定性量化掃描，不呼叫本機 Strata")
    parser.add_argument("--no-open", action="store_true", help="完成後不自動開啟瀏覽器")
    parser.add_argument("--skip-backtest", action="store_true", help="略過 T+N 帳本回測")
    parser.add_argument("--skip-screener", action="store_true", help="略過全市場績優股初篩")
    parser.add_argument("--force-notify", action="store_true", help="忽略同日防重複鎖強制推播")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    run_daily_radar(
        root,
        use_ai=not args.no_ai,
        open_browser=not args.no_open,
        skip_backtest=args.skip_backtest,
        skip_screener=args.skip_screener,
        force_notify=args.force_notify,
    )
