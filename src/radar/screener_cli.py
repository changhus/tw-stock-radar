from __future__ import annotations
from pathlib import Path
import yaml
from radar.engines.screener import screen_quality_trend_stocks
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.market_snapshot import FullMarketSnapshotFetcher


def run_standalone_screener(project_root: Path) -> None:
    cfg = yaml.safe_load((project_root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    scr_cfg = cfg.get("screener", {})
    cache_dir = cfg.get("paths", {}).get("local_cache_dir", r"D:\strata_cache\tw_stock_radar")
    fetcher = FullMarketSnapshotFetcher(cache=LocalDiskCache(cache_dir))

    print("=== 全市場台股趨勢績優股掃描中（上市＋上櫃）===")
    rows = fetcher.fetch_all_common_stocks()
    res = screen_quality_trend_stocks(
        rows,
        min_turnover_m=float(scr_cfg.get("min_turnover_m", 50.0)),
        max_pe=float(scr_cfg.get("max_pe", 35.0)),
        max_per_sector=int(scr_cfg.get("max_per_sector", 3)),
        top_n_add=int(scr_cfg.get("top_n_add", 10)),
        top_n_hold=int(scr_cfg.get("top_n_hold", 10)),
    )
    print(f"掃描總家數：{res.universe_scanned} ｜ 流動性合格：{res.passed_liquidity} ｜ 排雷剔除：{res.red_flag_excluded}\n")
    print("--- 🔥 趨勢加碼候選（績優成長＋法人買超）---")
    for i, p in enumerate(res.add_picks, start=1):
        print(f"  {i:2d}. {p.code}.{p.market} {p.name} [{p.industry}] 收{p.close} ({p.pct_change:+.2f}%) | PE {p.pe_ratio} | 評分 {p.score} | {'；'.join(p.reasons)}")
    print("\n--- 🛡️ 穩健續抱候選（低估價值＋殖利率保護）---")
    for i, p in enumerate(res.hold_picks, start=1):
        print(f"  {i:2d}. {p.code}.{p.market} {p.name} [{p.industry}] 收{p.close} ({p.pct_change:+.2f}%) | PE {p.pe_ratio} | 殖利率 {p.dividend_yield_pct}% | 評分 {p.score} | {'；'.join(p.reasons)}")


if __name__ == "__main__":
    run_standalone_screener(Path(__file__).resolve().parents[2])
