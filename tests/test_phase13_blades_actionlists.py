"""Phase 13：60 分 K 三刀流＋一鍵選／一鍵賣清單＋bridge 自選股匯出。"""
from __future__ import annotations

import numpy as np
import pandas as pd

from radar.engines.action_lists import build_buy_list, build_sell_list
from radar.engines.dsa_bridge import build_dsa_bridge_export
from radar.engines.screener import screen_quality_trend_stocks
from radar.engines.scoring import compute_factor_scores, compute_timeframe_metrics
from radar.engines.technicals import compute_technicals, compute_technicals_60m
from radar.reporters.html_report import (
    _render_action_lists_html,
    _render_blade_line_html,
    render_html_report,
)
from radar.schemas import (
    ActionListPick,
    DataGateResult,
    GateResult,
    HoldingLot,
    HoldingPnLRow,
    LowZoneState,
    MarketCandidateRow,
    MarketScreenerResult,
    PortfolioSummary,
    RiskAssessment,
    ScreenerPick,
    StockReportRecord,
    TechSnapshot,
    TechSnapshot60m,
    ValuationSnapshot,
    WatchlistItem,
)


def _closes_60m(values: list[float]) -> pd.DataFrame:
    idx = pd.date_range("2026-11-02 09:00", periods=len(values), freq="60min")
    return pd.DataFrame(
        {
            "Open": values,
            "High": values,
            "Low": values,
            "Close": values,
            "Volume": [1000] * len(values),
        },
        index=idx,
    )


def _tech(*, close: float = 100.0, ma20: float = 95.0, ma60: float = 90.0, support: float = 85.0, resistance: float = 115.0, score: int = 2) -> TechSnapshot:
    return TechSnapshot(
        date="2026-12-07",
        close=close,
        pct_change=1.0,
        volume_lots=1000,
        vol_ma5_lots=900,
        ma5=98.0,
        ma10=97.0,
        ma20=ma20,
        ma60=ma60,
        kd_k=60.0,
        kd_d=55.0,
        rsi14=60.0,
        macd_hist=0.5,
        atr14=2.0,
        support_20d=support,
        resistance_20d=resistance,
        tech_score=score,
        tech_reasons=[],
    )


def _record(code: str, *, tech: TechSnapshot | None = None, t60: TechSnapshot60m | None = None) -> StockReportRecord:
    return StockReportRecord(
        item=WatchlistItem(code=code, name=f"測試{code}", market="TW"),
        data_gate=DataGateResult(passed=True),
        tech=tech if tech is not None else _tech(),
        tech_60m=t60,
    )


def _pick(code: str, *, score: float = 75.0) -> ScreenerPick:
    return ScreenerPick(
        code=code,
        name=f"測試{code}",
        market="TW",
        industry="半導體業",
        recommendation="建議加碼",
        score=score,
        close=100.0,
        pct_change=1.0,
        turnover_m=900.0,
    )


def _low_zone(state: str) -> LowZoneState:
    return LowZoneState(trade_date="2026-12-07", state=state, volume_pcr=1.05, volume_pcr_ma5=1.12, vix=25.6)  # type: ignore[arg-type]


def test_technicals_60m_bullish_bearish_tangled() -> None:
    rising = _closes_60m([50.0 + i * 0.5 for i in range(300)])
    snap = compute_technicals_60m(rising, "2330")
    assert snap.formation == "多方排列"
    assert snap.ma240 is not None and snap.ma240 < snap.ma60 < snap.ma20 < snap.close
    assert snap.above_ma240 is True
    falling = _closes_60m([200.0 - i * 0.5 for i in range(300)])
    snap_f = compute_technicals_60m(falling, "2330")
    assert snap_f.formation == "空方排列"
    assert snap_f.above_ma240 is False
    # 震盪：均線糾結（收盤在 20MA 與 240MA 之間來回）
    choppy = _closes_60m([100.0 + (5.0 if i % 2 else -5.0) for i in range(300)])
    snap_c = compute_technicals_60m(choppy, "2330")
    assert snap_c.formation == "糾結"


def test_technicals_60m_insufficient_sample() -> None:
    snap = compute_technicals_60m(_closes_60m([100.0] * 100), "2330")
    assert snap.ma20 is not None
    assert snap.ma60 is not None
    assert snap.ma240 is None
    assert snap.formation == "資料不足"
    assert "未滿 240 根" in snap.notes[0]
    snap2 = compute_technicals_60m(_closes_60m([100.0] * 30), "2330")
    assert snap2.ma60 is None
    snap3 = compute_technicals_60m(_closes_60m([]), "2330")
    assert snap3.formation == "資料不足"


def test_technicals_60m_reclaim_and_break_events() -> None:
    # 前 240 根平盤 100，尾段 99, 99, 99, 99, 120：前一根在 240MA 下、本根站上 → 收復小橘
    values = [100.0] * 240 + [99.0, 99.0, 99.0, 99.0, 120.0]
    snap = compute_technicals_60m(_closes_60m(values), "2330")
    assert snap.reclaimed_ma240 is True
    # 前 240 根平盤 100，尾段 105, 106, 107, 108, 80：前一根在 60MA 上、本根跌破 → 跌破小綠
    values2 = [100.0] * 240 + [105.0, 106.0, 107.0, 108.0, 80.0]
    snap2 = compute_technicals_60m(_closes_60m(values2), "2330")
    assert snap2.broke_ma60 is True


def test_buy_list_requires_all_three_gates() -> None:
    t60 = TechSnapshot60m(code="2330", formation="多方排列", ma20=98.0, ma60=95.0, ma240=90.0, close=100.0, bars_count=300, reclaimed_ma240=True)
    records = {"2330": _record("2330", t60=t60)}
    # 市場層未過 → 空清單
    assert build_buy_list([_pick("2330")], records, _low_zone("正常")) == []
    # 三層皆過 → 列入（停損 85、目標 115、收盤 100：R/R = 15/15 = 1.0 < 1.5，不列入）
    assert build_buy_list([_pick("2330")], records, _low_zone("投降日")) == []
    # 目標拉高至 125：R/R = 25/15 = 1.67 ≥ 1.5 → 列入
    rec2 = _record("2330", tech=_tech(resistance=125.0), t60=t60)
    bought = build_buy_list([_pick("2330")], {"2330": rec2}, _low_zone("恐慌區"))
    assert len(bought) == 1
    assert bought[0].code == "2330"
    assert bought[0].risk_reward == 1.67
    assert bought[0].stop_loss == 85.0
    assert bought[0].target_price == 125.0
    assert any("三刀流" in g for g in bought[0].gates_passed)
    # 三刀流糾結 → 不列入
    t60_bad = TechSnapshot60m(code="2330", formation="糾結", ma20=98.0, ma60=95.0, ma240=90.0, close=100.0, bars_count=300)
    rec3 = _record("2330", tech=_tech(resistance=125.0), t60=t60_bad)
    assert build_buy_list([_pick("2330")], {"2330": rec3}, _low_zone("投降日")) == []


def test_sell_list_triggers() -> None:
    def _holding(code: str, *, price: float, roi: float) -> HoldingPnLRow:
        return HoldingPnLRow(
            lot=HoldingLot(lot_id="L1", code=code, name=f"測試{code}", market="TW", buy_date="2026-11-01", buy_price=100.0, shares=1000),
            current_price=price,
            price_date="2026-12-07",
            buy_gross=100000,
            buy_fee_used=142,
            buy_fee_is_auto=True,
            total_cost=100142,
            tax_rate_pct=0.3,
            net_roi_pct=roi,
            breakeven_price=100.5,
            cash_cost=100142,
        )

    t60_broke = TechSnapshot60m(code="2330", formation="空方排列", ma20=98.0, ma60=95.0, ma240=90.0, close=80.0, bars_count=300, broke_ma60=True)
    rec = _record("2330", tech=_tech(close=80.0, ma20=95.0, ma60=90.0, score=-2), t60=t60_broke)
    pf = PortfolioSummary(as_of_date="2026-12-07", rows=[_holding("2330", price=80.0, roi=-20.0)])
    sold = build_sell_list({"2330": rec}, pf, 25.0)
    assert len(sold) == 1
    assert any("跌破小綠" in r for r in sold[0].reasons)
    assert any("MA20" in r for r in sold[0].reasons)
    assert sold[0].unrealized_roi_pct == -20.0
    # 無任何觸發 → 空清單
    t60_ok = TechSnapshot60m(code="2330", formation="多方排列", ma20=98.0, ma60=95.0, ma240=90.0, close=100.0, bars_count=300)
    rec_ok = _record("2330", tech=_tech(), t60=t60_ok)
    pf_ok = PortfolioSummary(as_of_date="2026-12-07", rows=[_holding("2330", price=100.0, roi=0.0)])
    assert build_sell_list({"2330": rec_ok}, pf_ok, 25.0) == []
    # VIX ≥ 30 且持股虧損 → 觸發（即使技術面正常）
    sold_vix = build_sell_list({"2330": rec_ok}, PortfolioSummary(as_of_date="2026-12-07", rows=[_holding("2330", price=95.0, roi=-5.0)]), 32.0)
    assert len(sold_vix) == 1
    assert any("VIX" in r for r in sold_vix[0].reasons)


def test_bridge_export_includes_watchlist_not_holdings() -> None:
    rows = [
        MarketCandidateRow(code="2330", name="台積電", market="TW", industry="半導體業", close=100.0, change=1.0, pct_change=1.0, volume_lots=1000, turnover_m=900.0),
    ]
    screener = screen_quality_trend_stocks(rows)
    watchlist = [WatchlistItem(code="2330", name="台積電", market="TW"), WatchlistItem(code="2317", name="鴻海", market="TW")]
    export = build_dsa_bridge_export(screener, trade_date="2026-12-07", watchlist=watchlist)
    assert export.schema_version == "radar_dsa_bridge.v1"
    assert len(export.watchlist) == 2
    assert [w.code for w in export.watchlist] == ["2330", "2317"]
    dumped = export.model_dump()
    assert "holdings" not in dumped  # 持股絕對不上公開 bridge
    # 未傳 watchlist 時為空清單（向下相容）
    export2 = build_dsa_bridge_export(screener, trade_date="2026-12-07")
    assert export2.watchlist == []


def test_blade_and_action_lists_render_without_nan() -> None:
    t60 = TechSnapshot60m(code="2330", formation="多方排列", ma20=98.0, ma60=95.0, ma240=90.0, close=100.0, bars_count=300, last_bar="2026-12-07 13:00", reclaimed_ma240=True)
    blade = _render_blade_line_html(t60)
    assert "多方排列" in blade
    assert "#3B82F6" in blade  # 張飛藍
    assert "#22C55E" in blade  # 關羽綠
    assert "#F59E0B" in blade  # 劉備橘
    assert "收復小橘" in blade
    assert "NaN%" not in blade
    assert "資料不足" in _render_blade_line_html(None)
    screener = MarketScreenerResult(
        generated_at="2026-12-07 17:00:00",
        buy_list=[
            ActionListPick(code="2330", name="台積電", market="TW", action="買進", score=75.0, close=100.0, stop_loss=85.0, target_price=125.0, risk_reward=1.67, reasons=["三刀流：多方排列"]),
        ],
        sell_list=[
            ActionListPick(code="2317", name="鴻海", market="TW", action="賣出", close=95.0, unrealized_roi_pct=-5.0, reasons=["60 分 K 跌破小綠（關羽 60MA）"]),
        ],
    )
    html = _render_action_lists_html(screener)
    assert "一鍵選／一鍵賣清單" in html
    assert "台積電" in html and "鴻海" in html
    assert "NaN%" not in html
    assert "一鍵選／一鍵賣清單" in _render_action_lists_html(MarketScreenerResult(generated_at="2026-12-07 17:00:00"))


def test_full_record_renders_blade_line_and_js_payload() -> None:
    """端到端：完整個股卡片含三刀流行、JS payload 含 tech_60m、K 線實驗室含 blade strip。"""
    dates = pd.bdate_range(end="2026-12-07", periods=130)
    xs = np.linspace(900.0, 1050.0, 130)
    df = pd.DataFrame(
        {"Open": xs * 0.996, "High": xs * 1.01, "Low": xs * 0.99, "Close": xs, "Volume": np.full(130, 25_000_000.0)},
        index=dates,
    )
    tech = compute_technicals(df)
    val = ValuationSnapshot(code="2330", industry="Semiconductors", pe_ratio=18.5, pb_ratio=4.8, dividend_yield_pct=2.1)
    factors = compute_factor_scores(df, tech, valuation=val, industry="半導體業", name="台積電")
    risk = RiskAssessment(
        risk_score=18.0, risk_level="low", risk_penalty=0.0,
        red_flags=[], risk_flags=[], red_flag_capped=False, adjusted_score=76.0,
    )
    tf = compute_timeframe_metrics(df, tech, factors, risk, base_action="分批低接", base_rr=2.1)
    t60 = compute_technicals_60m(_closes_60m([50.0 + i * 0.5 for i in range(300)]), "2330")
    assert t60.formation == "多方排列"
    rec = StockReportRecord(
        item=WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"]),
        data_gate=DataGateResult(passed=True),
        tech=tech,
        valuation=val,
        factors=factors,
        risk=risk,
        signal_gate=GateResult(passed=True, final_action="分批低接", computed_rr=2.1),
        tf_metrics=tf,
        tech_60m=t60,
        ohlc_1y=[[round(float(r.Open), 2), round(float(r.High), 2), round(float(r.Low), 2), round(float(r.Close), 2)] for r in df.itertuples()],
        ohlc_dates_1y=[d.strftime("%Y-%m-%d") for d in df.index],
        volumes_1y=[25000] * len(df),
        macd_1y=[[1.2, 0.9, 0.3]] * len(df),
    )
    html = render_html_report(
        records=[rec],
        generated_at="2026-12-07 17:00:00",
        model_id="test",
        elapsed_sec=0.5,
    )
    assert "\x08" not in html
    assert "NaN%" not in html
    assert "三刀流" in html
    assert "多方排列" in html
    assert "#3B82F6" in html  # 張飛藍
    assert "#22C55E" in html  # 關羽綠
    assert "#F59E0B" in html  # 劉備橘
    assert '"tech_60m"' in html  # 個股視窗／K 線實驗室的 JS 資料來源
    assert 'id="wb-lab-blade-strip"' in html
