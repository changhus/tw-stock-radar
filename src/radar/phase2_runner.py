from __future__ import annotations
import datetime
import json
import os
import time
from pathlib import Path
import yaml
from radar.engines.technicals import compute_technicals
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.chips import ChipsFetcher
from radar.fetchers.fundamentals import RevenueFetcher
from radar.fetchers.mops import MopsFetcher, mops_to_news_items
from radar.fetchers.news import fetch_stock_news
from radar.fetchers.price import fetch_price_history
from radar.schemas import StockDataBundle, WatchlistItem
from radar.verifiers.data_gate import verify_input_data


def run_phase2_live_verification(project_root: Path) -> Path:
    t0 = time.time()
    settings = yaml.safe_load((project_root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    watchlist_cfg = yaml.safe_load((project_root / "config" / "watchlist.yaml").read_text(encoding="utf-8"))

    f_cfg = settings.get("fetchers", {})
    dg_cfg = settings.get("data_gate", {})
    cache_dir = settings.get("paths", {}).get("local_cache_dir", r"D:\strata_cache\tw_stock_radar")

    cache = LocalDiskCache(cache_dir)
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

    items = [WatchlistItem(**row) for row in watchlist_cfg.get("watchlist", [])]
    bundles: list[StockDataBundle] = []

    print("=== 階段二實戰資料抓取與前置守門員驗證 ===")
    print(f"本機快取路徑: {cache.cache_dir}")
    print(f"自選股清單共 {len(items)} 檔\n")

    for item in items:
        print(f"--- [{item.code} {item.name} ({item.market})] ---")
        price_df, h_price = fetch_price_history(item.code, item.market, period="6mo")
        mops_list, h_mops = mops_fetcher.get_for_stock(item.code, item.market)
        rev_snap, h_rev = rev_fetcher.get_for_stock(item.code, item.market)
        chips_snap, h_chips = chips_fetcher.get_for_stock(item.code, item.market)
        rss_news, h_news = fetch_stock_news(
            item,
            max_tw=int(f_cfg.get("max_tw_news", 6)),
            max_intl=int(f_cfg.get("max_intl_news", 3)),
            timeout_sec=int(f_cfg.get("http_timeout_sec", 15)),
        )

        gate = verify_input_data(
            item=item,
            price_df=price_df,
            source_healths=[h_price, h_mops, h_rev, h_chips, h_news],
            max_lag_calendar_days=int(dg_cfg.get("max_price_lag_calendar_days", 6)),
        )

        tech_snap = compute_technicals(price_df) if gate.passed else None
        combined_news = mops_to_news_items(mops_list) + rss_news

        bundle = StockDataBundle(
            item=item,
            tech=tech_snap,
            mops=mops_list,
            revenue=rev_snap,
            chips=chips_snap,
            news=combined_news,
            data_gate=gate,
        )
        bundles.append(bundle)

        status_label = "PASS" if gate.passed else "BLOCKED"
        print(f"  DataGate 狀態 : {status_label}")
        if tech_snap:
            print(
                f"  行情與技術面  : 日期 {tech_snap.date} | 收盤 {tech_snap.close} ({tech_snap.pct_change:+.2f}%) | "
                f"技術分 {tech_snap.tech_score:+d} | RSI {tech_snap.rsi14} | KD({tech_snap.kd_k}/{tech_snap.kd_d})"
            )
        if rev_snap:
            print(
                f"  最新月營收    : {rev_snap.year_month} | YoY {rev_snap.yoy_pct}% | MoM {rev_snap.mom_pct}% | 累計YoY {rev_snap.cum_yoy_pct}%"
            )
        else:
            print("  最新月營收    : 無（ETF 或該月未申報）")
        if chips_snap:
            print(
                f"  三大法人({chips_snap.days_collected}日) : 最新 {chips_snap.latest_date} | "
                f"1日合計 {chips_snap.total_1d_lots:+d}張 (外資 {chips_snap.foreign_1d_lots:+d}, 投信 {chips_snap.trust_1d_lots:+d}) | "
                f"5日外資 {chips_snap.foreign_5d_lots:+d}張 (連{chips_snap.foreign_streak_days:+d}日), 5日投信 {chips_snap.trust_5d_lots:+d}張"
            )
        else:
            print("  三大法人      : 無資料")
        print(f"  情報筆數      : 官方重訊 {len(mops_list)} 則 | 財經+國際新聞 {len(rss_news)} 則")

        for err in gate.blocking_errors:
            print(f"  [阻斷] {err}")
        for warn in gate.warnings:
            print(f"  [警示] {warn}")
        print()

    today_str = datetime.date.today().strftime("%Y-%m-%d")
    out_dir = project_root / settings.get("paths", {}).get("output_dir", "outputs") / "audits"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"phase2_snapshot_{today_str}.json"
    tmp_path = out_path.with_suffix(".tmp")
    payload = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "elapsed_sec": round(time.time() - t0, 2),
        "bundles": [b.model_dump() for b in bundles],
    }
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_path, out_path)

    print(f"=== 驗證完成（總耗時 {time.time() - t0:.2f}s）===")
    print(f"證據快照已原子寫入: {out_path}")
    return out_path


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    run_phase2_live_verification(root)
