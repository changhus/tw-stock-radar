from __future__ import annotations

import ast
import datetime
from pathlib import Path

from radar.engines.time_machine import (
    build_stock_time_machine_pack,
    build_trade_plan,
    detect_daily_setups,
    evaluate_pretrade_plan,
    run_historical_rule_replay,
    run_time_machine_10k,
    tw_tick_round,
)
from radar.reporters.html_report import render_html_report
from radar.reporters.markdown_report import render_markdown_report
from radar.schemas import (
    DataGateResult,
    FactorScores,
    GateResult,
    RiskAssessment,
    StockReportRecord,
    TechSnapshot,
    WatchlistItem,
)


def _synth_ohlc(n: int = 80, start: float = 100.0, drift: float = 0.002) -> tuple[list[list[float]], list[str]]:
    base_d = datetime.date(2026, 6, 1)
    ohlc: list[list[float]] = []
    dates: list[str] = []
    px = start
    for i in range(n):
        d = base_d + datetime.timedelta(days=i)
        step = drift + (0.012 if i % 3 != 0 else -0.011)
        nxt = round(px * (1.0 + step), 2)
        op = round(px * (1.0 + step * 0.25), 2)
        hi = round(max(op, nxt) * 1.014, 2)
        lo = round(min(op, nxt) * 0.986, 2)
        ohlc.append([op, hi, lo, nxt])
        dates.append(d.isoformat())
        px = nxt
    return ohlc, dates


def test_time_machine_engine_is_pure_offline_no_network_imports() -> None:
    src_path = Path(__file__).resolve().parents[1] / "src" / "radar" / "engines" / "time_machine.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    forbidden = {"requests", "urllib", "http", "yfinance", "httpx", "aiohttp", "socket"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in forbidden
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in forbidden


def test_tw_tick_rounding_official_tiers() -> None:
    assert tw_tick_round(9.876, "down") == 9.87
    assert tw_tick_round(23.43, "down") == 23.40
    assert tw_tick_round(78.34, "up") == 78.40
    assert tw_tick_round(241.3, "down") == 241.0
    assert tw_tick_round(612.4, "down") == 612.0
    assert tw_tick_round(1083.0, "down") == 1080.0


def test_run_time_machine_10k_deterministic_stop_first_and_prefix() -> None:
    ohlc, dates = _synth_ohlc(90, start=100.0, drift=0.002)
    last_c = ohlc[-1][3]
    stop = tw_tick_round(last_c * 0.94, "down")
    target = tw_tick_round(last_c * 1.12, "up")

    r1 = run_time_machine_10k(ohlc, entry=last_c, stop=stop, target=target, horizon_days=10, replays=10_000, seed=19)
    r2 = run_time_machine_10k(ohlc, entry=last_c, stop=stop, target=target, horizon_days=10, replays=10_000, seed=19)
    assert r1 == r2
    assert r1["available"] is True
    assert r1["replays"] == 10_000
    assert len(r1["bands"]) == 11
    assert len(r1["hist"]["bins"]) == 24
    assert r1["verdict_short"].startswith("萬次")
    assert r1["verdict"].startswith("萬次")
    assert abs((r1["p_target"] + r1["p_stop"] + r1["p_neither"]) - 1.0) < 0.002

    # Conservative stop-first rule: bars that sweep +/-15% every day MUST count as 100% stop, 0% target
    wide_bars = [[100.0, 115.0, 85.0, 100.0] for _ in range(30)]
    r_cons = run_time_machine_10k(wide_bars, entry=100.0, stop=95.0, target=105.0, horizon_days=5, replays=1000, seed=19)
    assert r_cons["available"] is True
    assert r_cons["p_stop"] == 1.0
    assert r_cons["p_target"] == 0.0
    assert r_cons["avg_R"] == -1.0

    # Insufficient history -> honest available=False, zero fabrication
    r_short = run_time_machine_10k(ohlc[:10], entry=100.0, stop=95.0, target=110.0)
    assert r_short["available"] is False

    # Historical rule replay
    hist = run_historical_rule_replay(ohlc, dates, stop_pct=6.0, target_r=2.0, horizon_days=10)
    assert hist["triggered"] >= 3
    assert hist["target"] + hist["stop"] + hist["close"] == hist["triggered"]


def test_detect_daily_setups_breakout_and_reclaim() -> None:
    # 20-day breakout: flat 100 for 22 days, then jump to 108
    bars_bo = [[100.0, 101.0, 99.0, 100.0] for _ in range(25)] + [[102.0, 109.0, 101.5, 108.0]]
    hits_bo = {s["key"] for s in detect_daily_setups(bars_bo)}
    assert "breakout_20d" in hits_bo

    # Reclaim MA20: 19 days at 100, day 20 dips to 95 (below MA20), day 21 rebounds to 103 (above MA20)
    bars_rc = [[100.0, 101.0, 99.0, 100.0] for _ in range(20)] + [[96.0, 97.0, 94.0, 95.0], [98.0, 104.0, 97.5, 103.0]]
    hits_rc = {s["key"] for s in detect_daily_setups(bars_rc)}
    assert "reclaim_ma20" in hits_rc


def test_pretrade_sizing_and_risk_gate_pass_and_block() -> None:
    plan = build_trade_plan(entry=100.0, stop_rule="pct", stop_param=5.0, target_r=2.0)
    assert plan["valid"] is True
    assert plan["stop"] == 95.0
    assert plan["target"] == 110.0
    assert plan["reward_risk"] == 2.0

    # PASS case
    res_pass = evaluate_pretrade_plan(
        entry=100.0,
        stop=95.0,
        target=110.0,
        budget_ntd=500_000,
        max_loss_ntd=10_000,
        max_pos_pct=30.0,
        min_rr=1.5,
        tm_result={"available": True, "avg_R": 0.28, "verdict_short": "萬次略偏多", "verdict_level": "lean_bull"},
    )
    assert res_pass["status"] == "PASS"
    assert res_pass["sizing"]["shares"] > 0
    assert res_pass["sizing"]["est_max_loss_ntd"] <= 10_500

    # BLOCK case: disposal + low R:R + strongly bearish 10k replay
    res_block = evaluate_pretrade_plan(
        entry=100.0,
        stop=95.0,
        target=104.0,
        budget_ntd=500_000,
        max_loss_ntd=10_000,
        min_rr=1.5,
        is_disposal=True,
        tm_result={"available": True, "avg_R": -0.35, "verdict_short": "萬次顯著偏空", "verdict_level": "strong_bear"},
    )
    assert res_block["status"] == "BLOCK"
    assert len(res_block["blocks"]) >= 3


def test_html_and_markdown_integrate_wan_ci_time_machine() -> None:
    ohlc, dates = _synth_ohlc(90, start=120.0, drift=0.0025)
    last_c = ohlc[-1][3]
    tm_pack = build_stock_time_machine_pack(
        ohlc_1y=ohlc,
        dates_1y=dates,
        entry=last_c,
        stop=tw_tick_round(last_c * 0.94, "down"),
        target=tw_tick_round(last_c * 1.12, "up"),
        support_20d=round(last_c * 0.95, 2),
        atr14=3.5,
    )
    assert tm_pack["available"] is True

    rec = StockReportRecord(
        item=WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"]),
        data_gate=DataGateResult(passed=True),
        tech=TechSnapshot(
            date=dates[-1],
            close=last_c,
            pct_change=1.2,
            volume_lots=15000,
            vol_ma5_lots=12000,
            ma5=round(last_c * 0.99, 2),
            ma10=round(last_c * 0.98, 2),
            ma20=round(last_c * 0.96, 2),
            ma60=round(last_c * 0.92, 2),
            kd_k=62.0,
            kd_d=55.0,
            rsi14=58.0,
            macd_hist=0.45,
            atr14=3.5,
            support_20d=round(last_c * 0.95, 2),
            resistance_20d=round(last_c * 1.08, 2),
            tech_score=4,
            tech_reasons=["均線多頭排列"],
        ),
        factors=FactorScores(
            momentum=72.0,
            stability=68.0,
            chips=70.0,
            value=66.0,
            composite_score=69.4,
            max_drawdown_20d_pct=-4.2,
            overhead_supply_pct=15.0,
            ref_buy_low=round(last_c * 0.97, 2),
            ref_buy_high=round(last_c * 0.99, 2),
            ref_stop_loss=tw_tick_round(last_c * 0.94, "down"),
            ref_target_price=tw_tick_round(last_c * 1.12, "up"),
        ),
        risk=RiskAssessment(
            risk_score=16.0,
            risk_level="low",
            risk_penalty=0.0,
            red_flags=[],
            risk_flags=[],
            adjusted_score=69.4,
        ),
        signal_gate=GateResult(passed=True, final_action="分批低接", computed_rr=2.0),
        ohlc_1y=ohlc,
        ohlc_dates_1y=dates,
        volumes_1y=[12000 for _ in ohlc],
        macd_1y=[[0.4, 0.3, 0.1] for _ in ohlc],
        time_machine=tm_pack,
    )

    html = render_html_report(
        records=[rec],
        generated_at="2026-12-07 11:30:00",
        model_id="test",
        elapsed_sec=0.5,
    )
    for tok in (
        'data-wb-tab="timemachine"',
        'id="wb-pane-timemachine"',
        'id="cm-open-tm-btn"',
        "function runClientTimeMachine10k(",
        "萬次先觸目標",
        "萬次先觸停損",
        "萬次收紅勝率",
        "萬次平均期望",
        "萬次到期中位價",
        "萬次P95最大回撤",
        "萬次模擬",
    ):
        assert tok in html, f"missing token: {tok}"
    assert '<b class=""' not in html

    md = render_markdown_report(records=[rec], generated_at="2026-12-07 11:30:00", model_id="test", elapsed_sec=0.5)
    assert "萬次模擬" in md
    assert "萬次先觸目標" in md
