"""Phase 15：KPI 與列表一致性、一鍵清單緊湊呈現、三刀流遍及各卡片、MC／VIX 會計。

對應 2026-12-08 使用者回饋（DSA 截圖三類問題在 radar 的同類稽核與修復）：
- KPI 數字必須等於其列表長度（紅旗計檔、回測缺資料欄、初篩漏斗三數加總）。
- 一鍵買／賣改可收合、標頭寫明宇宙（買進＝加碼精選 ∩ 自選股；賣出＝持股）。
- 三刀流判讀出現在自選總表、初篩表、買賣清單（個股卡片與 modal 早已有）。
- Monte Carlo 分區加總可驗（到期未觸價）、歷史回放勝率附勝筆數；
  VIX 缺資料時誠實附註並說明投降日無法判定。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from radar.engines.action_lists import build_buy_list, build_sell_list
from radar.engines.low_zone import compute_low_zone
from radar.engines.scoring import compute_factor_scores, compute_timeframe_metrics
from radar.engines.technicals import compute_technicals
from radar.engines.time_machine import build_stock_time_machine_pack, run_historical_rule_replay
from radar.reporters.html_report import (
    _render_action_lists_html,
    _render_screener_section,
    render_html_report,
)
from radar.reporters.pro_views import PRO_VIEWS_JS
from radar.reporters.pro_workbench import PRO_WORKBENCH_JS
from radar.schemas import (
    ActionListPick,
    BacktestHorizonSummary,
    BacktestReport,
    DataGateResult,
    GateResult,
    HoldingLot,
    HoldingPnLRow,
    LowZoneState,
    MarketScreenerResult,
    PcrDailyRecord,
    PortfolioSummary,
    RiskAssessment,
    ScreenerPick,
    StockReportRecord,
    TechSnapshot,
    TechSnapshot60m,
    ValuationSnapshot,
    WatchlistItem,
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


def _t60(code: str, *, formation: str = "多方排列", reclaimed: bool = False, broke: bool = False) -> TechSnapshot60m:
    return TechSnapshot60m(
        code=code, formation=formation, ma20=98.0, ma60=95.0, ma240=90.0,
        close=100.0, bars_count=300, last_bar="2026-12-07 13:00",
        reclaimed_ma240=reclaimed, broke_ma60=broke,
    )


def _full_record(code: str, *, name: str, red_flags: list[str] | None = None, t60: TechSnapshot60m | None = None) -> StockReportRecord:
    dates = pd.bdate_range(end="2026-12-07", periods=130)
    xs = np.linspace(900.0, 1050.0, 130)
    df = pd.DataFrame(
        {"Open": xs * 0.996, "High": xs * 1.01, "Low": xs * 0.99, "Close": xs, "Volume": np.full(130, 25_000_000.0)},
        index=dates,
    )
    tech = compute_technicals(df)
    val = ValuationSnapshot(code=code, industry="Semiconductors", pe_ratio=18.5, pb_ratio=4.8, dividend_yield_pct=2.1)
    factors = compute_factor_scores(df, tech, valuation=val, industry="半導體業", name=name)
    risk = RiskAssessment(
        risk_score=18.0, risk_level="low", risk_penalty=0.0,
        red_flags=list(red_flags or []), risk_flags=[], red_flag_capped=False, adjusted_score=76.0,
    )
    tf = compute_timeframe_metrics(df, tech, factors, risk, base_action="分批低接", base_rr=2.1)
    return StockReportRecord(
        item=WatchlistItem(code=code, name=name, market="TW", group="自選股1", groups=["自選股1"]),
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


def _pick(code: str, *, score: float = 75.0, blade: str | None = None) -> ScreenerPick:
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
        blade_formation=blade,
    )


def _low_zone(state: str) -> LowZoneState:
    return LowZoneState(trade_date="2026-12-07", state=state, volume_pcr=1.05, volume_pcr_ma5=1.12, vix=25.6)  # type: ignore[arg-type]


def _render(records, **kwargs) -> str:
    return render_html_report(
        records=records,
        generated_at="2026-12-07 17:00:00",
        model_id="test",
        elapsed_sec=0.5,
        **kwargs,
    )


def test_red_flag_kpi_counts_records_not_flags() -> None:
    """紅旗 KPI 計「檔」對上排雷卡片數；紅旗「件」數只放 title 供核對。"""
    rec_a = _full_record("2330", name="台積電", red_flags=["減持", "裁罰"])
    rec_b = _full_record("2317", name="鴻海", red_flags=["搜索"])
    html = _render([rec_a, rec_b])
    assert 'title="共 3 件紅旗，分布於 2 檔">2 檔</div>' in html
    assert html.count('class="alert-card"') == 2


def test_screener_funnel_header_adds_up() -> None:
    """初篩漏斗：掃描＝紅旗剔除＋未通過流動性＋通過流動性，三數皆顯示。"""
    screener = MarketScreenerResult(
        generated_at="2026-12-07 17:00:00",
        universe_scanned=100,
        passed_liquidity=70,
        red_flag_excluded=10,
        add_picks=[_pick("2330")],
    )
    html = _render_screener_section(screener)
    assert "全市場掃描 100 檔" in html
    assert "通過流動性 70 檔" in html
    assert "未通過流動性 20 檔" in html
    assert "處置與紅旗排雷剔除 10 檔" in html
    assert 70 + 20 + 10 == 100


def test_backtest_missing_column_and_capped_detail_note() -> None:
    """回測視窗表補「缺資料」欄，總訊號＝已到期＋待到期＋不可成交＋缺資料；
    明細僅列最新 20 筆時標示清楚。"""
    bt = BacktestReport(
        generated_at="2026-12-01 10:00:00",
        ledger_records_total=60,
        unique_signal_days=2,
        horizons={
            "5": BacktestHorizonSummary(
                horizon=5, total_signals=60, evaluated_count=10,
                pending_count=37, untradable_count=5, missing_count=8,
            ),
        },
        notes=["測試註記"],
    )
    html = _render([], backtest=bt)
    assert "<th>缺資料</th>" in html
    assert '<td class="mono">8</td>' in html
    assert "缺資料" in html  # KPI 條亦有缺資料格
    assert "明細僅列最新 20 筆" in html
    assert 10 + 37 + 5 + 8 == 60


def test_action_lists_collapsible_universe_and_blade() -> None:
    """一鍵清單：可收合 <details>、標頭寫明宇宙與數量、三刀流欄；>5 檔預設收合。"""
    screener = MarketScreenerResult(
        generated_at="2026-12-07 17:00:00",
        buy_list=[
            ActionListPick(
                code="2330", name="台積電", market="TW", action="買進", score=75.0,
                close=100.0, stop_loss=85.0, target_price=125.0, risk_reward=1.67,
                reasons=["三刀流：多方排列"],
                blade_formation="多方排列", blade_reclaimed_ma240=True,
            ),
        ],
        sell_list=[
            ActionListPick(
                code="2317", name="鴻海", market="TW", action="賣出", close=95.0,
                unrealized_roi_pct=-5.0, reasons=["60 分 K 跌破小綠（關羽 60MA）"],
            ),
        ],
    )
    html = _render_action_lists_html(screener)
    assert "一鍵買進（1 檔）· 宇宙：全市場加碼精選 ∩ 自選股" in html
    assert "一鍵賣出（1 檔）· 宇宙：持股" in html
    assert "買進 1 檔／賣出 1 檔" in html
    assert '<span class="badge blade-pill ok" title="三刀流 · 多方排列">多方</span>' in html
    assert "收復小橘" in html
    assert "資料不足" in html  # 賣出行無 60 分 K 快照
    assert "<details open" in html  # ≤5 檔預設展開

    many = MarketScreenerResult(
        generated_at="2026-12-07 17:00:00",
        buy_list=[
            ActionListPick(code=f"100{i}", name=f"測試{i}", market="TW", action="買進", score=75.0, close=100.0, reasons=["三刀流：多方排列"], blade_formation="多方排列")
            for i in range(6)
        ],
    )
    html_many = _render_action_lists_html(many)
    assert "一鍵買進（6 檔）" in html_many
    assert "<details open" not in html_many  # >5 檔預設收合
    assert "<details " in html_many  # details 標籤帶 style 屬性


def test_blade_on_overview_and_screener_rows() -> None:
    """三刀流判讀出現在自選總表與初篩表；無 60 分 K 資料者顯示「資料不足」。"""
    rec_ok = _full_record("2330", name="台積電", t60=_t60("2330", formation="多方排列", reclaimed=True))
    rec_no = _full_record("2317", name="鴻海", t60=None)
    html = _render([rec_ok, rec_no])
    overview = html.split('id="overview-tbody"')[1].split("</tbody>")[0]
    assert '<span class="badge blade-pill ok" title="三刀流 · 多方排列">多方</span>' in overview
    assert "資料不足" in overview

    screener = MarketScreenerResult(
        generated_at="2026-12-07 17:00:00",
        add_picks=[_pick("2330", blade="空方排列"), _pick("2317", blade=None)],
    )
    scr_html = _render_screener_section(screener)
    assert "col-scr-blade" in scr_html
    assert '<span class="badge blade-pill bad" title="三刀流 · 空方排列">空方</span>' in scr_html
    assert "資料不足" in scr_html
    # JS payload（SCREENER_INDUSTRIES）亦帶 blade 欄位，供產業頁籤重渲染使用
    full = _render([rec_ok], screener=screener)
    assert "blade_formation" in full


def test_buy_sell_lists_carry_blade_fields() -> None:
    """買／賣清單物件本身帶三刀流欄位（渲染層只顯示、不重算）。"""
    t60 = _t60("2330", formation="多方排列", reclaimed=True)
    rec = StockReportRecord(
        item=WatchlistItem(code="2330", name="測試2330", market="TW"),
        data_gate=DataGateResult(passed=True),
        tech=_tech(resistance=125.0),
        tech_60m=t60,
    )
    bought = build_buy_list([_pick("2330")], {"2330": rec}, _low_zone("投降日"))
    assert len(bought) == 1
    assert bought[0].blade_formation == "多方排列"
    assert bought[0].blade_reclaimed_ma240 is True
    assert bought[0].blade_broke_ma60 is False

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

    t60_broke = _t60("2330", formation="空方排列", broke=True)
    rec_broke = StockReportRecord(
        item=WatchlistItem(code="2330", name="測試2330", market="TW"),
        data_gate=DataGateResult(passed=True),
        tech=_tech(close=80.0, ma20=95.0, ma60=90.0, score=-2),
        tech_60m=t60_broke,
    )
    pf = PortfolioSummary(as_of_date="2026-12-07", rows=[_holding("2330", price=80.0, roi=-20.0)])
    sold = build_sell_list({"2330": rec_broke}, pf, 25.0)
    assert len(sold) == 1
    assert sold[0].blade_formation == "空方排列"
    assert sold[0].blade_broke_ma60 is True

    # 無 60 分 K 快照仍可因日線觸發列入賣出，但三刀流欄位為 None → 顯示資料不足
    rec_noblade = StockReportRecord(
        item=WatchlistItem(code="2330", name="測試2330", market="TW"),
        data_gate=DataGateResult(passed=True),
        tech=_tech(close=80.0, ma20=95.0, ma60=90.0, score=-2),
        tech_60m=None,
    )
    sold2 = build_sell_list({"2330": rec_noblade}, pf, 25.0)
    assert len(sold2) == 1
    assert sold2[0].blade_formation is None


def test_low_zone_vix_missing_explains_capitulation_gate() -> None:
    """VIX 缺資料時：不判定投降日，且附註說明投降日無法判定（單日 PCR 已達門檻亦然）。"""
    pcr = [PcrDailyRecord(date="2026-12-07", volume_pcr=1.30, volume_pcr_ma5=1.05, oi_pcr=0.90)]
    state = compute_low_zone(pcr, None)
    assert state.state == "正常"
    assert any("VIX 缺資料" in n for n in state.notes)
    assert any("未判定為投降日" in n for n in state.notes)

    state_vix = compute_low_zone(pcr, 35.0)
    assert state_vix.state == "投降日"

    pcr_panic = [PcrDailyRecord(date="2026-12-07", volume_pcr=1.05, volume_pcr_ma5=1.12, oi_pcr=0.90)]
    state_panic = compute_low_zone(pcr_panic, None)
    assert state_panic.state == "恐慌區"
    assert any("VIX 缺資料" in n for n in state_panic.notes)


def test_time_machine_partition_and_card_neither() -> None:
    """萬次模擬三區加總＝100%（卡片顯示到期未觸價）；歷史回放三桶加總＝觸發數，
    勝筆數與勝率一致。"""
    ohlc = [[100.0 + i * 0.1, 101.0 + i * 0.1, 99.0 + i * 0.1, 100.5 + i * 0.1] for i in range(250)]
    dates = [f"2026-01-{(i % 28) + 1:02d}" for i in range(250)]
    hist = run_historical_rule_replay(ohlc, dates, stop_pct=3.0, target_r=1.5, horizon_days=10)
    assert hist["target"] + hist["stop"] + hist["close"] == hist["triggered"]
    # trades 僅保留最後 12 筆供顯示，green 計全部觸發次數；勝率須與 green/triggered 一致
    assert hist["green"] <= hist["triggered"]
    if hist["triggered"]:
        assert abs(hist["win_rate_pct"] - round(hist["green"] / hist["triggered"] * 100.0, 1)) < 0.05

    rec = _full_record("2330", name="台積電", t60=_t60("2330", formation="多方排列", reclaimed=True))
    pack = build_stock_time_machine_pack(
        ohlc_1y=rec.ohlc_1y, dates_1y=rec.ohlc_dates_1y,
        entry=1050.0, stop=1000.0, target=1100.0,
    )
    assert pack["available"] is True
    mc = pack["mc"]
    assert abs(mc["p_target_pct"] + mc["p_stop_pct"] + mc["p_neither_pct"] - 100.0) <= 0.2
    rec2 = rec.model_copy(update={"time_machine": pack})
    html = _render([rec2])
    assert "萬次到期未觸價" in html


def test_workbench_hist_line_shows_green_count() -> None:
    """工作台歷史回放列顯示勝筆數（勝率不再是無分母的百分比）。"""
    assert "hist.green" in PRO_WORKBENCH_JS


def test_click_opens_split_pane_not_jump() -> None:
    """點股票開左右分欄右欄詳細資料（自選與初篩皆然）；跳轉與返回程式碼已拆；
    常駐回到頂端按鈕保留。"""
    rec = _full_record("2330", name="台積電", t60=_t60("2330", formation="多方排列", reclaimed=True))
    screener = MarketScreenerResult(
        generated_at="2026-12-07 17:00:00",
        add_picks=[_pick("2317", blade=None)],
    )
    html = _render([rec], screener=screener)
    assert 'id="wl-view-split"' in html
    assert 'id="split-right-pane"' in html
    assert "openStockInSplit" in html
    assert "fetchSingleLocalStock" in html  # 初篩股未載入時先補抓再開分欄
    assert "floating-back-wl-btn" not in html
    assert "back-to-wl-btn" not in html
    assert "returnToWatchlistView" not in html
    assert "跳至深度卡片" not in html
    assert 'href="#stock-' not in html
    assert 'id="back-to-top-btn"' in html


def test_split_right_pane_shows_blade_and_keeps_non_watchlist_code() -> None:
    """右欄詳細資料含三刀流判讀；初篩點進的非自選股不被左欄重設，頂部顯示目前檢視。"""
    assert "三刀流（60分K）" in PRO_VIEWS_JS
    assert "renderSplitRightPane" in PRO_VIEWS_JS
    assert "目前檢視 · 非自選" in PRO_VIEWS_JS
    assert "openStockInSplit" in PRO_VIEWS_JS
    assert 'switchWlView("split"' in PRO_VIEWS_JS
