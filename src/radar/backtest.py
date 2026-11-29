from __future__ import annotations
import datetime
import json
import math
import os
from pathlib import Path
from typing import Any, Optional
import pandas as pd
from radar.fetchers.registry import clean_short_name, is_verbose_legal_name
from radar.schemas import (
    BacktestHorizonSummary,
    BacktestReport,
    BacktestTradeEval,
    MarketType,
)

ACTIONABLE_ACTIONS = frozenset({"分批低接", "續抱"})


def is_locked_limit_up(
    open_p: float,
    high_p: float,
    low_p: float,
    close_p: float,
    prev_close: Optional[float],
    limit_up_threshold_pct: float = 9.5,
) -> bool:
    if prev_close is None or prev_close <= 0 or open_p <= 0:
        return False
    gap_pct = (open_p / prev_close - 1.0) * 100.0
    if gap_pct < limit_up_threshold_pct:
        return False
    tol = max(open_p * 0.001, 0.01)
    return (
        abs(high_p - open_p) <= tol
        and abs(low_p - open_p) <= tol
        and abs(close_p - open_p) <= tol
    )


def _normalize_bars(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)
    work = work.sort_index()
    work["_iso_date"] = [
        str(idx.date()) if hasattr(idx, "date") else str(idx)[:10]
        for idx in work.index
    ]
    return work.drop_duplicates(subset=["_iso_date"], keep="last").reset_index(drop=True)


def _resolve_display_name(code: str, raw_name: str, name_map: Optional[dict[str, str]]) -> str:
    clean_code = code.strip().upper()
    if name_map and clean_code in name_map:
        mapped = name_map[clean_code].strip()
        if mapped and mapped.upper() != clean_code:
            return mapped
    rn = (raw_name or "").strip()
    if is_verbose_legal_name(rn):
        return clean_short_name(rn) or clean_code
    return rn or clean_code


def evaluate_signal_on_bars(
    signal: dict[str, Any],
    stock_df: pd.DataFrame,
    benchmark_df: Optional[pd.DataFrame],
    horizon: int = 5,
    cost_bps_stock: int = 45,
    cost_bps_etf: int = 25,
    limit_up_threshold_pct: float = 9.5,
    name_map: Optional[dict[str, str]] = None,
) -> BacktestTradeEval:
    trade_date = str(signal.get("trade_date") or "")[:10]
    code = str(signal.get("code") or "").strip().upper()
    name = _resolve_display_name(code, str(signal.get("name") or ""), name_map)
    market: MarketType = "TWO" if str(signal.get("market") or "TW").upper() == "TWO" else "TW"
    final_action = str(signal.get("final_action") or "觀望")
    adj_score = signal.get("adjusted_score")

    bars = _normalize_bars(stock_df)
    if bars.empty or not trade_date:
        return BacktestTradeEval(
            trade_date=trade_date,
            code=code,
            name=name,
            market=market,
            final_action=final_action,
            adjusted_score=adj_score,
            horizon=horizon,
            status="missing_data",
            note="查無行情歷史資料",
        )

    post_indices = bars.index[bars["_iso_date"] > trade_date].tolist()
    if not post_indices:
        return BacktestTradeEval(
            trade_date=trade_date,
            code=code,
            name=name,
            market=market,
            final_action=final_action,
            adjusted_score=adj_score,
            horizon=horizon,
            status="pending",
            remaining_trading_days=horizon,
            note="尚未到達次一交易日開盤",
        )

    entry_idx = post_indices[0]
    entry_row = bars.iloc[entry_idx]
    entry_date = str(entry_row["_iso_date"])
    entry_open = float(entry_row["Open"])
    entry_high = float(entry_row["High"])
    entry_low = float(entry_row["Low"])
    entry_close = float(entry_row["Close"])

    prev_close = float(bars.iloc[entry_idx - 1]["Close"]) if entry_idx > 0 else float(signal.get("close") or 0.0)

    if not math.isfinite(entry_open) or entry_open <= 0:
        return BacktestTradeEval(
            trade_date=trade_date,
            code=code,
            name=name,
            market=market,
            final_action=final_action,
            adjusted_score=adj_score,
            horizon=horizon,
            status="missing_data",
            entry_date=entry_date,
            note="次日開盤價無效",
        )

    if is_locked_limit_up(
        entry_open,
        entry_high,
        entry_low,
        entry_close,
        prev_close,
        limit_up_threshold_pct=limit_up_threshold_pct,
    ):
        return BacktestTradeEval(
            trade_date=trade_date,
            code=code,
            name=name,
            market=market,
            final_action=final_action,
            adjusted_score=adj_score,
            horizon=horizon,
            status="untradable_limit_up",
            entry_date=entry_date,
            entry_open=round(entry_open, 2),
            note="次日開盤一字漲停鎖死，依真實口徑標記為不可成交",
        )

    if len(post_indices) < horizon:
        rem = horizon - len(post_indices)
        return BacktestTradeEval(
            trade_date=trade_date,
            code=code,
            name=name,
            market=market,
            final_action=final_action,
            adjusted_score=adj_score,
            horizon=horizon,
            status="pending",
            entry_date=entry_date,
            entry_open=round(entry_open, 2),
            remaining_trading_days=rem,
            note=f"已於 {entry_date} 開盤進場，尚待 {rem} 個交易日到期",
        )

    exit_idx = post_indices[horizon - 1]
    exit_row = bars.iloc[exit_idx]
    exit_date = str(exit_row["_iso_date"])
    exit_close = float(exit_row["Close"])

    gross_ret = (exit_close / entry_open - 1.0) * 100.0
    is_etf = code.startswith("00")
    cost_pct = (cost_bps_etf if is_etf else cost_bps_stock) / 100.0
    net_ret = gross_ret - cost_pct

    bench_ret: Optional[float] = None
    excess_ret: Optional[float] = None
    if benchmark_df is not None and not benchmark_df.empty:
        b_bars = _normalize_bars(benchmark_df)
        b_entry = b_bars[b_bars["_iso_date"] == entry_date]
        b_exit = b_bars[b_bars["_iso_date"] == exit_date]
        if not b_entry.empty and not b_exit.empty:
            b_open = float(b_entry.iloc[0]["Open"])
            b_close = float(b_exit.iloc[0]["Close"])
            if math.isfinite(b_open) and b_open > 0 and math.isfinite(b_close) and b_close > 0:
                bench_ret = round((b_close / b_open - 1.0) * 100.0, 2)
                excess_ret = round(net_ret - bench_ret, 2)

    return BacktestTradeEval(
        trade_date=trade_date,
        code=code,
        name=name,
        market=market,
        final_action=final_action,
        adjusted_score=adj_score,
        horizon=horizon,
        status="evaluated",
        entry_date=entry_date,
        entry_open=round(entry_open, 2),
        exit_date=exit_date,
        exit_close=round(exit_close, 2),
        gross_return_pct=round(gross_ret, 2),
        net_return_pct=round(net_ret, 2),
        benchmark_return_pct=bench_ret,
        excess_return_pct=excess_ret,
        remaining_trading_days=0,
        note=f"扣除往返成本 {cost_bps_etf if is_etf else cost_bps_stock}bp",
    )


def summarize_horizon(horizon: int, evals: list[BacktestTradeEval]) -> BacktestHorizonSummary:
    evaluated = [e for e in evals if e.status == "evaluated" and e.net_return_pct is not None]
    pending = [e for e in evals if e.status == "pending"]
    untradable = [e for e in evals if e.status == "untradable_limit_up"]
    missing = [e for e in evals if e.status == "missing_data"]

    def _avg(vals: list[float]) -> Optional[float]:
        return round(sum(vals) / len(vals), 2) if vals else None

    gross_vals = [e.gross_return_pct for e in evaluated if e.gross_return_pct is not None]
    net_vals = [e.net_return_pct for e in evaluated if e.net_return_pct is not None]
    bench_vals = [e.benchmark_return_pct for e in evaluated if e.benchmark_return_pct is not None]
    excess_vals = [e.excess_return_pct for e in evaluated if e.excess_return_pct is not None]

    win_rate = round(sum(1 for v in net_vals if v > 0) / len(net_vals) * 100.0, 1) if net_vals else None
    beat_rate = round(sum(1 for v in excess_vals if v > 0) / len(excess_vals) * 100.0, 1) if excess_vals else None

    actionable = [e for e in evaluated if e.final_action in ACTIONABLE_ACTIONS]
    act_net = _avg([e.net_return_pct for e in actionable if e.net_return_pct is not None])
    act_exc = _avg([e.excess_return_pct for e in actionable if e.excess_return_pct is not None])

    ordered_trades = sorted(evals, key=lambda x: (x.trade_date, x.code), reverse=True)

    return BacktestHorizonSummary(
        horizon=horizon,
        total_signals=len(evals),
        evaluated_count=len(evaluated),
        pending_count=len(pending),
        untradable_count=len(untradable),
        missing_count=len(missing),
        avg_gross_return_pct=_avg(gross_vals),
        avg_net_return_pct=_avg(net_vals),
        avg_benchmark_return_pct=_avg(bench_vals),
        avg_excess_return_pct=_avg(excess_vals),
        win_rate_pct=win_rate,
        beat_benchmark_rate_pct=beat_rate,
        actionable_count=len(actionable),
        actionable_avg_net_return_pct=act_net,
        actionable_avg_excess_pct=act_exc,
        trades=ordered_trades[:60],
    )


def load_deduped_ledger(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.exists():
        return []
    seen: set[tuple[str, str]] = set()
    rows: list[dict[str, Any]] = []
    for raw_line in ledger_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        tdate = str(obj.get("trade_date") or "")[:10]
        code = str(obj.get("code") or "").strip().upper()
        if not tdate or not code:
            continue
        key = (tdate, code)
        if key in seen:
            continue
        seen.add(key)
        rows.append(obj)
    return rows


def run_ledger_backtest(
    project_root: Path,
    horizons: tuple[int, ...] = (5, 10),
    cost_bps_stock: int = 45,
    cost_bps_etf: int = 25,
    benchmark_symbol: str = "^TWII",
    benchmark_name: str = "台灣加權指數",
    limit_up_threshold_pct: float = 9.5,
    name_map: Optional[dict[str, str]] = None,
    market_map: Optional[dict[str, str]] = None,
) -> BacktestReport:
    import yfinance as yf

    ledger_path = project_root / "outputs" / "ledger" / "signals_ledger.jsonl"
    signals = load_deduped_ledger(ledger_path)
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    unique_days = len({s["trade_date"] for s in signals})

    if not signals:
        return BacktestReport(
            generated_at=now_str,
            cost_bps_stock=cost_bps_stock,
            cost_bps_etf=cost_bps_etf,
            benchmark_symbol=benchmark_symbol,
            benchmark_name=benchmark_name,
            ledger_records_total=0,
            unique_signal_days=0,
            horizons={str(h): BacktestHorizonSummary(horizon=h) for h in horizons},
            notes=["帳本尚無歷史訊號紀錄；每日盤後掃描後將自動累積並於 T+5 / T+10 到期驗真。"],
        )

    min_date = min(s["trade_date"] for s in signals)
    start_dt = (datetime.date.fromisoformat(min_date) - datetime.timedelta(days=10)).isoformat()

    # 若歷史帳本紀錄誤填 TW，透過主檔 market_map 修正行情查詢代碼
    resolved_symbols: dict[str, str] = {}
    for s in signals:
        code = str(s["code"]).strip().upper()
        mkt = (market_map.get(code) if market_map else None) or str(s.get("market") or "TW").upper()
        resolved_symbols[code] = f"{code}.{mkt}"

    price_cache: dict[str, pd.DataFrame] = {}
    for sym in sorted(set(resolved_symbols.values())):
        try:
            df = yf.download(sym, start=start_dt, interval="1d", progress=False)
            price_cache[sym] = df if df is not None else pd.DataFrame()
        except Exception:
            price_cache[sym] = pd.DataFrame()

    try:
        bench_df = yf.download(benchmark_symbol, start=start_dt, interval="1d", progress=False)
    except Exception:
        bench_df = pd.DataFrame()

    horizon_summaries: dict[str, BacktestHorizonSummary] = {}
    for h in horizons:
        evals = []
        for sig in signals:
            code = str(sig["code"]).strip().upper()
            sym = resolved_symbols[code]
            evals.append(
                evaluate_signal_on_bars(
                    signal=sig,
                    stock_df=price_cache.get(sym, pd.DataFrame()),
                    benchmark_df=bench_df,
                    horizon=h,
                    cost_bps_stock=cost_bps_stock,
                    cost_bps_etf=cost_bps_etf,
                    limit_up_threshold_pct=limit_up_threshold_pct,
                    name_map=name_map,
                )
            )
        horizon_summaries[str(h)] = summarize_horizon(h, evals)

    notes = [
        f"進場口徑：訊號隔日開盤價 (next_open)，開盤一字漲停 (>=+{limit_up_threshold_pct}%) 標記不可成交且不計入報酬。",
        f"交易成本：個股扣除往返 {cost_bps_stock}bp（含 0.3% 證交稅與券商手續費折讓），ETF 扣除 {cost_bps_etf}bp。",
        f"超額收益：個股淨報酬減去同期 {benchmark_name} ({benchmark_symbol}) 報酬。",
    ]

    report = BacktestReport(
        generated_at=now_str,
        cost_bps_stock=cost_bps_stock,
        cost_bps_etf=cost_bps_etf,
        benchmark_symbol=benchmark_symbol,
        benchmark_name=benchmark_name,
        ledger_records_total=len(signals),
        unique_signal_days=unique_days,
        horizons=horizon_summaries,
        notes=notes,
    )

    out_path = project_root / "outputs" / "audits" / "backtest_latest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, out_path)
    return report


if __name__ == "__main__":
    import yaml
    from radar.fetchers.cache import LocalDiskCache
    from radar.fetchers.registry import SecurityRegistry

    root = Path(__file__).resolve().parents[2]
    cfg = yaml.safe_load((root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    bt_cfg = cfg.get("backtest", {})
    cache_dir = cfg.get("paths", {}).get("local_cache_dir", r"D:\strata_cache\tw_stock_radar")
    reg = SecurityRegistry(cache=LocalDiskCache(cache_dir))
    entries = reg.ensure_loaded()
    n_map = {k: v.name for k, v in entries.items()}
    m_map = {k: v.market for k, v in entries.items()}

    rpt = run_ledger_backtest(
        project_root=root,
        horizons=tuple(int(x) for x in bt_cfg.get("horizons", [5, 10])),
        cost_bps_stock=int(bt_cfg.get("round_trip_cost_bps", 45)),
        cost_bps_etf=int(bt_cfg.get("etf_round_trip_cost_bps", 25)),
        benchmark_symbol=str(bt_cfg.get("benchmark_symbol", "^TWII")),
        benchmark_name=str(bt_cfg.get("benchmark_name", "台灣加權指數")),
        limit_up_threshold_pct=float(bt_cfg.get("limit_up_threshold_pct", 9.5)),
        name_map=n_map,
        market_map=m_map,
    )
    print(f"=== 公開帳本 T+N 真實回測報告 ({rpt.generated_at}) ===")
    print(f"帳本不重複訊號總數：{rpt.ledger_records_total} 筆（涵蓋 {rpt.unique_signal_days} 個交易日）\n")
    for h_key, summ in rpt.horizons.items():
        print(
            f"[T+{h_key}] 已到期 {summ.evaluated_count} ｜ 待到期 {summ.pending_count} ｜ "
            f"一字漲停不可成交 {summ.untradable_count} ｜ 平均淨報酬 {summ.avg_net_return_pct}% ｜ "
            f"相對大盤超額 {summ.avg_excess_return_pct}% ｜ 勝率 {summ.win_rate_pct}%"
        )
    print(f"\n回測明細已寫入：{root / 'outputs' / 'audits' / 'backtest_latest.json'}")
