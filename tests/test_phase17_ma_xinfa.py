"""Phase 17：馬克羊心法（馬推推監控卡／波波操個股標籤／方法論文件）。

對應 2026-12-09 使用者確認的對照表：
- 馬推推＝市場層級監控卡（00 區大盤儀表板），兩個招式皆需即時報價；
  未接 feed 時顯示「待即時報價」，絕不編造即時觸發訊號；日資料只能事後
  標出「出現過跌停日」；風險註記（錯誤交易取消／兩腿風險、必歸零只對
  快到期 Put 成立）；「穩賺不賠」只作暱稱，不得寫成保證獲利。
- 波波操＝個股標籤「🌊 波波操」，三層閘門（市場／季節／個股）缺一不可：
  大盤融資維持率估算＜130% 且融資餘額金額 5 個交易日減少 ≥5%、
  12 月、低估值代理＋強剛需電子鏈（避開高本益比夢想股）；缺資料顯示
  資料不足，絕不編造；engines 絕不連網、數值指標確定性計算、跨模組用 Pydantic。
- 心法層面（正期望值、槓桿尺度、長期偏多）記成方法論 docs/ma-xinfa.md。

渲染檢查：除字串斷言外，另以 stdlib html.parser 做等效 DOM 檢查
（找出 id="ma-tui-tui-box" 卡片與「🌊 波波操」徽章元素及其文字），
並以 node --check 驗證改動後的行內 JS 無語法錯誤。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser

import numpy as np
import pandas as pd
import pytest

from radar.engines.ma_xinfa import (
    MA_TUI_TUI_MOVE_A,
    MA_TUI_TUI_MOVE_B,
    MA_TUI_TUI_NICKNAME_NOTE,
    MA_TUI_TUI_NO_FEED,
    MA_TUI_TUI_RISK_NOTES,
    build_ma_tui_tui_card,
    classify_bobo_chain,
    compute_market_margin_state,
    detect_limit_down_days,
    evaluate_bobo_cao,
    ma_xinfa_thresholds_from_settings,
    pe_proxy_value,
)
from radar.engines.scoring import compute_factor_scores, compute_timeframe_metrics
from radar.engines.technicals import compute_technicals
from radar.fetchers.cache import LocalDiskCache
from radar.fetchers.margin_market import fetch_total_margin_money, parse_total_margin_rows
from radar.reporters.html_report import (
    _render_bobo_badge_html,
    _render_bobo_detail_line_html,
    _render_screener_section,
    render_html_report,
)
from radar.reporters.pro_views import render_market_dashboard_section
from radar.schemas import (
    BoboCaoTag,
    DataGateResult,
    GateResult,
    MaTuiTuiCard,
    MarketDashboardData,
    MarketIndexQuote,
    MarketMarginDaily,
    MarketMarginState,
    MarketScreenerResult,
    RiskAssessment,
    ScreenerPick,
    StockReportRecord,
    TechSnapshot60m,
    ValuationSnapshot,
    WatchlistItem,
)


# ---------------------------------------------------------------- 假資料與小工具
class _FakeResp:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _FakeSession:
    """回傳固定 FinMind 總量表列的假 session；fail_next=True 時模擬斷網。"""

    def __init__(self, rows: list[dict], fail_next: bool = False) -> None:
        self._rows = rows
        self.fail_next = fail_next
        self.calls = 0

    def get(self, url: str, params: dict | None = None, timeout: int = 180):  # noqa: ANN202
        self.calls += 1
        if self.fail_next:
            raise ConnectionError("simulated network failure")
        return _FakeResp({"msg": "success", "status": 200, "data": list(self._rows)})


def _total_rows(dates: list[str], money: list[int]) -> list[dict]:
    rows: list[dict] = []
    for d, m in zip(dates, money):
        rows.append({"date": d, "name": "MarginPurchaseMoney", "TodayBalance": m, "YesBalance": m})
        rows.append({"date": d, "name": "MarginPurchase", "TodayBalance": 8_000_000, "YesBalance": 8_000_000})
        rows.append({"date": d, "name": "ShortSale", "TodayBalance": 200_000, "YesBalance": 200_000})
    return rows


def _money_records() -> list[MarketMarginDaily]:
    """6 個交易日、融資餘額金額由 1000 億降至 940 億（5 日 -6.0%）。"""
    dates = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]
    money = [100_000_000_000, 99_000_000_000, 98_000_000_000, 97_000_000_000, 95_000_000_000, 94_000_000_000]
    return [MarketMarginDaily(date=d, margin_money_balance=m) for d, m in zip(dates, money)]


def _passing_market_state() -> MarketMarginState:
    return compute_market_margin_state(
        _money_records(),
        {"2330": 1000, "2303": 2000},
        {"2330": 1000.0, "2303": 500.0},
        trade_date="2026-12-08",
    )


def _record(code: str, *, name: str, bobo: BoboCaoTag | None) -> StockReportRecord:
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
        red_flags=[], risk_flags=[], red_flag_capped=False, adjusted_score=76.0,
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
        tech_60m=TechSnapshot60m(code=code, formation="多方排列", ma20=98.0, ma60=95.0, ma240=90.0, close=100.0, bars_count=300),
        bobo_cao=bobo,
    )


def _pick(code: str, *, bobo: BoboCaoTag | None) -> ScreenerPick:
    return ScreenerPick(
        code=code, name=f"測試{code}", market="TW", industry="半導體業",
        recommendation="建議加碼", score=75.0, close=100.0, pct_change=1.0,
        turnover_m=900.0, pe_ratio=18.5, rev_yoy_pct=12.0, rev_cum_yoy_pct=10.0,
        bobo_cao=bobo,
    )


def _dashboard_with_card(card: MaTuiTuiCard) -> MarketDashboardData:
    return MarketDashboardData(
        generated_at="2026-12-08 17:00:00",
        trade_date="2026-12-08",
        major_indices=[
            MarketIndexQuote(symbol="TAIEX", name="加權指數", category="tw_index", trade_date="2026-12-08", close=38886.28, change=-100.0, pct_change=-0.26)
        ],
        ma_tui_tui=card,
    )


class _DomFinder(HTMLParser):
    """等效 DOM 檢查：收集指定 id 的元素全文與 <span class=badge> 徽章文字。
    以深度計數正確處理巢狀 div，不因內層 </div> 提前截斷。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.by_id: dict[str, str] = {}
        self.badges: list[str] = []
        self._depth = 0
        self._id_stack: list[tuple[str, int, list[str]]] = []
        self._badge_buf: list[str] | None = None

    _VOID_TAGS = {"br", "img", "hr", "input", "meta", "link", "wbr"}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._VOID_TAGS:
            return  # 空元素無內容、不佔深度，避免 </div> 配對錯位
        self._depth += 1
        ad = dict(attrs)
        if ad.get("id"):
            self._id_stack.append((str(ad["id"]), self._depth, []))
        if tag == "span" and "badge" in (ad.get("class") or ""):
            self._badge_buf = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        return  # 自閉合空元素（如 <br/>）無內容、不佔深度

    def handle_data(self, data: str) -> None:
        for _, _, buf in self._id_stack:
            buf.append(data)
        if self._badge_buf is not None:
            self._badge_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in self._VOID_TAGS:
            return
        if tag == "span" and self._badge_buf is not None:
            self.badges.append("".join(self._badge_buf).strip())
            self._badge_buf = None
        while self._id_stack and self._id_stack[-1][1] == self._depth:
            eid, _, buf = self._id_stack.pop()
            self.by_id[eid] = "".join(buf)
        self._depth -= 1


# ---------------------------------------------------------------- fetcher
def test_parse_total_margin_rows_groups_by_name() -> None:
    rows = _total_rows(["2026-12-07"], [427_640_528_000])
    parsed = parse_total_margin_rows(rows)
    assert parsed["2026-12-07"].margin_money_balance == 427_640_528_000
    assert parsed["2026-12-07"].margin_lots_balance == 8_000_000
    assert parsed["2026-12-07"].short_lots_balance == 200_000
    # 未知 name 與缺欄列不應炸掉、也不應產生假數字
    parsed2 = parse_total_margin_rows([{"date": "2026-12-07", "name": "Unknown", "TodayBalance": 1}])
    assert parsed2 == {}


def test_fetch_total_margin_money_uses_cache_and_fails_open(tmp_path) -> None:
    import datetime

    cache = LocalDiskCache(tmp_path)
    rows = _total_rows(["2026-12-01", "2026-12-02"], [100_000_000_000, 99_000_000_000])
    sess = _FakeSession(rows)
    recs, health = fetch_total_margin_money(
        cache, datetime.date(2026, 12, 1), datetime.date(2026, 12, 2), session=sess
    )
    assert health.ok and len(recs) == 2
    assert recs[0].margin_money_balance == 100_000_000_000
    # 第二次同一區間應命中快取、不再打 API
    recs2, _ = fetch_total_margin_money(
        cache, datetime.date(2026, 12, 1), datetime.date(2026, 12, 2), session=sess
    )
    assert sess.calls == 1 and len(recs2) == 2
    # 斷網時回傳既有快取且 health 不 ok，絕不編數字
    sess.fail_next = True
    recs3, health3 = fetch_total_margin_money(
        cache, datetime.date(2026, 12, 1), datetime.date(2026, 12, 3), session=sess
    )
    assert not health3.ok
    assert [r.date for r in recs3] == ["2026-12-01", "2026-12-02"]


# ---------------------------------------------------------------- 市場閘門引擎
def test_market_margin_state_both_gates_pass() -> None:
    st = _passing_market_state()
    # 分子＝(1000×1000×1000 + 2000×1000×500)＝2,000,000,000；分母 94,000,000,000 → 2.1%
    assert st.maintenance_ratio_estimate == pytest.approx(2.1, abs=0.05)
    assert st.margin_money_5d_change_pct == pytest.approx(-6.0, abs=0.01)
    assert st.maintenance_ratio_gate and st.margin_drop_gate
    assert st.market_gate_passed and st.data_status == "完整"


def test_market_margin_state_ratio_above_gate_fails() -> None:
    # 維持率估算 150%（分子大）→ 市場閘門不通過；5 日 -6% 仍通過
    st = compute_market_margin_state(
        _money_records(),
        {"2330": 1000},
        {"2330": 141_000.0},
        trade_date="2026-12-08",
    )
    assert st.maintenance_ratio_estimate == pytest.approx(150.0, abs=0.1)
    assert not st.maintenance_ratio_gate
    assert st.margin_drop_gate
    assert not st.market_gate_passed


def test_market_margin_state_missing_data_is_insufficient_not_fabricated() -> None:
    st = compute_market_margin_state([], {}, {}, trade_date="2026-12-08")
    assert st.maintenance_ratio_estimate is None
    assert st.margin_money_5d_change_pct is None
    assert not st.market_gate_passed
    assert st.data_status == "資料不足"
    # 只有總量表、無收盤價：5 日變化可算，維持率估算仍為 None
    st2 = compute_market_margin_state(_money_records(), {}, {}, trade_date="2026-12-08")
    assert st2.margin_money_5d_change_pct == pytest.approx(-6.0, abs=0.01)
    assert st2.maintenance_ratio_estimate is None
    assert st2.data_status == "部分缺失"
    assert not st2.market_gate_passed


def test_thresholds_from_settings_override_and_fallback() -> None:
    th = ma_xinfa_thresholds_from_settings({"ma_xinfa": {"maintenance_ratio_gate_pct": 120.0}})
    assert th["maintenance_ratio_gate_pct"] == 120.0
    assert th["margin_money_drop_5d_pct"] == 5.0  # 未覆寫者用預設
    th2 = ma_xinfa_thresholds_from_settings({"ma_xinfa": {"max_pe_proxy": "bad"}})
    assert th2["max_pe_proxy"] == 20.0


# ---------------------------------------------------------------- 跌停日事後標記
def test_detect_limit_down_days_marks_9pct_drop_only() -> None:
    closes = [
        ("2026-12-04", 40000.0),
        ("2026-12-07", 36400.0),  # -9.0%
        ("2026-12-08", 38000.0),  # +4.4%
    ]
    assert detect_limit_down_days(closes) == ["2026-12-07"]
    closes2 = [("2026-12-04", 40000.0), ("2026-12-07", 38000.0)]  # -5.0%
    assert detect_limit_down_days(closes2) == []
    assert detect_limit_down_days([]) == []


# ---------------------------------------------------------------- 馬推推卡片
def test_ma_tui_tui_card_honest_without_realtime_feed() -> None:
    card = build_ma_tui_tui_card(
        trade_date="2026-12-08",
        taiex_closes=[("2026-12-04", 40000.0), ("2026-12-07", 36400.0), ("2026-12-08", 38000.0)],
    )
    assert card.realtime_feed_status == "待即時報價"
    assert card.limit_down_dates == ["2026-12-07"]
    body = "\n".join(card.display_lines)
    assert "50～60 點" in body
    assert "履約價低於次日跌停價的 Put" in body
    assert "10 點／500 元至 800 元以上" in body
    assert "待即時報價" in body
    assert "事後標記" in body and "2026-12-07" in body
    risks = "\n".join(card.risk_notes)
    assert "交易所可能認定錯誤交易而取消" in risks
    assert "只對快到期 Put 成立" in risks
    assert "長到期 Put 之後幾天連續跌停仍可進價內" in risks
    assert "大量賣出有尾部風險" in risks
    # 「穩賺不賠」只作暱稱：暱稱註記明寫不代表保證獲利，顯示行內不得出現該詞
    assert "穩賺不賠" not in body
    assert "僅為暱稱" in MA_TUI_TUI_NICKNAME_NOTE
    assert "不代表保證獲利" in MA_TUI_TUI_NICKNAME_NOTE
    # 固定文案本身不得把保證獲利寫成事實
    assert MA_TUI_TUI_MOVE_A.startswith("招式 A")
    assert MA_TUI_TUI_MOVE_B.startswith("招式 B")
    assert "官方修復後短期難再出現" in MA_TUI_TUI_MOVE_A
    assert "待即時報價" in MA_TUI_TUI_NO_FEED
    assert "不編造即時觸發訊號" in MA_TUI_TUI_NO_FEED
    assert all("必歸零" in r or "官方修復" in r for r in MA_TUI_TUI_RISK_NOTES)


# ---------------------------------------------------------------- 波波操個股條件
def test_classify_bobo_chain() -> None:
    ok, _ = classify_bobo_chain("半導體業", "台積電")
    assert ok
    ok2, _ = classify_bobo_chain("電子零組件業", "國巨")
    assert ok2
    ok3, _ = classify_bobo_chain("Semiconductors", "TSMC")
    assert ok3
    ok4, _ = classify_bobo_chain("", "華邦電記憶體")
    assert ok4
    no, _ = classify_bobo_chain("光電業", "上詮")
    assert not no
    no2, _ = classify_bobo_chain("食品工業", "統一")
    assert not no2


def test_pe_proxy_prefers_forward_eps() -> None:
    assert pe_proxy_value(100.0, 5.0, 25.0) == (20.0, "forward")
    assert pe_proxy_value(100.0, None, 18.5) == (18.5, "trailing")
    assert pe_proxy_value(None, None, None) == (None, "")
    assert pe_proxy_value(100.0, -1.0, None) == (None, "")


def test_bobo_tag_all_three_gates_pass() -> None:
    tag = evaluate_bobo_cao(
        code="2303", name="聯電", industry="半導體業", close=50.0,
        forward_eps=3.0, trailing_pe=25.0,  # forward PE 16.7（優先採用）
        revenue_yoy_pct=8.0, revenue_cum_yoy_pct=10.0,
        market_state=_passing_market_state(), trade_date="2026-12-08",
    )
    assert tag.tagged
    assert tag.market_gate_passed and tag.season_gate_passed and tag.stock_gate_passed
    assert tag.pe_proxy == pytest.approx(16.7, abs=0.05)
    assert tag.pe_proxy_kind == "forward"
    assert tag.revenue_yoy_pct == 10.0  # 累計 YoY 優先
    assert any("季節性與籌碼訊號是歷史傾向，不是保證" in r for r in tag.reasons)


@pytest.mark.parametrize(
    "kw",
    [
        {"trade_date": "2026-11-08"},  # 非 12 月
        {"industry": "光電業", "name": "上詮"},  # 非強剛需鏈
        {"name": "光通訊測試", "industry": "半導體業"},  # 光通訊關鍵字排除
        {"forward_eps": 1.0, "trailing_pe": None},  # PE 代理 50.0＞30 夢想股排除
        {"trailing_pe": 25.0, "forward_eps": None},  # PE 代理 25＞20
        {"revenue_yoy_pct": -3.0, "revenue_cum_yoy_pct": None},  # 營收 YoY 未＞0
    ],
)
def test_bobo_tag_each_gate_can_block(kw: dict) -> None:
    base: dict = {
        "code": "2303", "name": "聯電", "industry": "半導體業", "close": 50.0,
        "forward_eps": 3.0, "trailing_pe": 18.0,
        "revenue_yoy_pct": 8.0, "revenue_cum_yoy_pct": 10.0,
        "market_state": _passing_market_state(), "trade_date": "2026-12-08",
    }
    base.update(kw)
    tag = evaluate_bobo_cao(**base)
    assert not tag.tagged


def test_bobo_tag_market_gate_blocks_and_missing_data() -> None:
    st = compute_market_margin_state([], {}, {}, trade_date="2026-12-08")
    tag = evaluate_bobo_cao(
        code="2303", name="聯電", industry="半導體業", close=50.0,
        forward_eps=3.0, trailing_pe=18.0, revenue_yoy_pct=8.0,
        market_state=st, trade_date="2026-12-08",
    )
    assert not tag.tagged and not tag.market_gate_passed
    assert tag.data_status == "資料不足"
    # 個股 PE／營收缺資料亦不編造、不標籤
    tag2 = evaluate_bobo_cao(
        code="2303", name="聯電", industry="半導體業", close=50.0,
        forward_eps=None, trailing_pe=None, revenue_yoy_pct=None,
        market_state=_passing_market_state(), trade_date="2026-12-08",
    )
    assert not tag2.tagged and tag2.pe_proxy is None
    assert tag2.data_status == "資料不足"


# ---------------------------------------------------------------- 渲染
def test_ma_tui_tui_card_renders_with_exact_copy() -> None:
    card = build_ma_tui_tui_card(
        trade_date="2026-12-08",
        taiex_closes=[("2026-12-04", 40000.0), ("2026-12-07", 36400.0), ("2026-12-08", 38000.0)],
    )
    html = render_market_dashboard_section(_dashboard_with_card(card))
    assert 'id="ma-tui-tui-box"' in html
    assert "馬推推 · 事件套利監控" in html
    assert "待即時報價" in html
    assert "50～60 點" in html
    assert "履約價低於次日跌停價的 Put" in html
    assert "10 點／500 元至 800 元以上" in html
    assert "2026-12-07" in html and "事後標記" in html
    assert "交易所可能認定錯誤交易而取消" in html
    assert "只對快到期 Put 成立" in html
    assert "僅為暱稱，不代表保證獲利" in html
    # 無跌停日時顯示「無大盤跌停日」，不謊稱有
    card2 = build_ma_tui_tui_card(
        trade_date="2026-12-08",
        taiex_closes=[("2026-12-04", 40000.0), ("2026-12-07", 38000.0)],
    )
    html2 = render_market_dashboard_section(_dashboard_with_card(card2))
    assert "無大盤跌停日" in html2
    # 無卡片時不渲染空殼
    no_card_dash = MarketDashboardData(
        generated_at="2026-12-08 17:00:00", trade_date="2026-12-08",
        major_indices=[MarketIndexQuote(symbol="TAIEX", name="加權指數", category="tw_index", trade_date="2026-12-08", close=38886.28, change=0.0, pct_change=0.0)],
    )
    html3 = render_market_dashboard_section(no_card_dash)
    assert 'id="ma-tui-tui-box"' not in html3


def test_bobo_badge_helpers() -> None:
    tagged = evaluate_bobo_cao(
        code="2303", name="聯電", industry="半導體業", close=50.0,
        forward_eps=3.0, trailing_pe=25.0, revenue_yoy_pct=8.0,
        revenue_cum_yoy_pct=10.0, market_state=_passing_market_state(),
        trade_date="2026-12-08",
    )
    assert tagged.tagged
    badge = _render_bobo_badge_html(tagged)
    assert "🌊 波波操" in badge
    assert _render_bobo_badge_html(None) == ""
    assert _render_bobo_badge_html(BoboCaoTag(tagged=False)) == ""
    detail = _render_bobo_detail_line_html(tagged)
    assert "符合三層閘門" in detail and "歷史傾向，不是保證" in detail
    detail2 = _render_bobo_detail_line_html(BoboCaoTag(tagged=False, market_gate_passed=True, season_gate_passed=True))
    assert "未符合" in detail2 and "市場✓" in detail2 and "個股✗" in detail2


def test_watchlist_and_screener_rows_carry_bobo_badge() -> None:
    tagged = evaluate_bobo_cao(
        code="2303", name="聯電", industry="半導體業", close=50.0,
        forward_eps=3.0, trailing_pe=25.0, revenue_yoy_pct=8.0,
        revenue_cum_yoy_pct=10.0, market_state=_passing_market_state(),
        trade_date="2026-12-08",
    )
    rec = _record("2303", name="聯電", bobo=tagged)
    html = render_html_report(
        records=[rec], generated_at="2026-12-07 17:00:00", model_id="test", elapsed_sec=0.5,
        screener=MarketScreenerResult(generated_at="2026-12-07 17:00:00", add_picks=[_pick("2303", bobo=tagged)]),
    )
    assert "🌊 波波操" in html
    # 與三刀流徽章並列於同一儲存格
    assert re.search(r'<span class="badge blade-pill ok"[^>]*>多方</span> <span class="badge ok"[^>]*>🌊 波波操</span>', html)
    # STOCK_SERIES payload 帶 bobo_cao，供工作台右欄使用（_js_json 為緊湊 JSON）
    assert '"bobo_cao":{"tagged":true' in html
    # 詳情窗格有閘門狀態行
    assert "符合三層閘門" in html


def test_dom_check_badge_and_card_via_html_parser() -> None:
    """等效 DOM 檢查：以 html.parser 找出卡片元素與徽章元素及其文字。"""
    card = build_ma_tui_tui_card(
        trade_date="2026-12-08",
        taiex_closes=[("2026-12-04", 40000.0), ("2026-12-07", 36400.0), ("2026-12-08", 38000.0)],
    )
    html = render_market_dashboard_section(_dashboard_with_card(card))
    finder = _DomFinder()
    finder.feed(html)
    assert "ma-tui-tui-box" in finder.by_id
    assert "待即時報價" in finder.by_id["ma-tui-tui-box"]
    assert "50～60 點" in finder.by_id["ma-tui-tui-box"]

    tagged = evaluate_bobo_cao(
        code="2303", name="聯電", industry="半導體業", close=50.0,
        forward_eps=3.0, trailing_pe=25.0, revenue_yoy_pct=8.0,
        revenue_cum_yoy_pct=10.0, market_state=_passing_market_state(),
        trade_date="2026-12-08",
    )
    html2 = render_html_report(
        records=[_record("2303", name="聯電", bobo=tagged)],
        generated_at="2026-12-07 17:00:00", model_id="test", elapsed_sec=0.5,
        screener=MarketScreenerResult(generated_at="2026-12-07 17:00:00", add_picks=[_pick("2303", bobo=tagged)]),
    )
    finder2 = _DomFinder()
    finder2.feed(html2)
    assert any("🌊 波波操" in b for b in finder2.badges)
    assert any("三刀流" in b for b in finder2.badges)


@pytest.mark.skipif(shutil.which("node") is None, reason="node 未安裝，跳過 JS 語法檢查")
def test_rendered_inline_js_parses_with_node_after_ma_xinfa() -> None:
    """把報表內所有行內 <script> 丟給 node --check，確保波波操／馬推推改動沒有語法錯誤。"""
    tagged = evaluate_bobo_cao(
        code="2303", name="聯電", industry="半導體業", close=50.0,
        forward_eps=3.0, trailing_pe=25.0, revenue_yoy_pct=8.0,
        revenue_cum_yoy_pct=10.0, market_state=_passing_market_state(),
        trade_date="2026-12-08",
    )
    html = render_html_report(
        records=[_record("2303", name="聯電", bobo=tagged)],
        generated_at="2026-12-07 17:00:00", model_id="test", elapsed_sec=0.5,
        market_dashboard=_dashboard_with_card(
            build_ma_tui_tui_card(trade_date="2026-12-08", taiex_closes=[("2026-12-04", 40000.0), ("2026-12-07", 36400.0)])
        ),
        screener=MarketScreenerResult(generated_at="2026-12-07 17:00:00", add_picks=[_pick("2303", bobo=tagged)]),
    )
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert scripts, "報表內應有行內 script"
    assert any("bobo_cao" in s for s in scripts)
    for src in scripts:
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(src)
            tmp = f.name
        res = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr


def test_five_audit_fixes_bobo_status_60m_lots_etf_margin_breakout_sell_and_ui() -> None:
    """回歸測試：涵蓋 5 項實盤健檢修正。"""
    from radar.engines.action_lists import build_sell_list
    from radar.engines.technicals import build_60m_chart
    from radar.schemas import HoldingLot, HoldingPnLRow, PortfolioSummary, TechSnapshot, TechSnapshot60m

    # 1. BoboCaoTag.data_status：資料齊全時不應永遠卡在「資料不足」
    tag_pass = evaluate_bobo_cao(
        code="2303", name="聯電", industry="半導體業", close=50.0,
        forward_eps=3.0, trailing_pe=16.7, revenue_yoy_pct=8.0, revenue_cum_yoy_pct=10.0,
        market_state=_passing_market_state(), trade_date="2026-12-08",
    )
    assert tag_pass.tagged is True
    assert tag_pass.data_status == "完整"

    st_high = compute_market_margin_state(
        _money_records(), {"2330": 1000}, {"2330": 141_000.0}, trade_date="2026-12-08",
    )
    tag_unmet = evaluate_bobo_cao(
        code="2379", name="瑞昱", industry="半導體業", close=480.0,
        forward_eps=None, trailing_pe=16.5, revenue_yoy_pct=32.0, revenue_cum_yoy_pct=17.0,
        market_state=st_high, trade_date="2026-12-08",
    )
    assert tag_unmet.tagged is False
    assert tag_unmet.stock_gate_passed is True
    assert tag_unmet.data_status == "條件未符"

    # 2. build_60m_chart：Yahoo 原始股數須正確換算成「張」（÷1000）
    idx = pd.date_range("2026-11-02 09:00", periods=30, freq="60min")
    df_60m = pd.DataFrame(
        {"Open": [500.0] * 30, "High": [505.0] * 30, "Low": [498.0] * 30, "Close": [502.0] * 30, "Volume": [477_045.0] * 30},
        index=idx,
    )
    chart_60m = build_60m_chart(df_60m, "2379")
    assert chart_60m is not None
    assert chart_60m.volumes[-1] == 477

    # 3. 大盤融資維持率分子包含 ETF 收盤價（不因普通股過濾而漏計）
    st_with_etf = compute_market_margin_state(
        _money_records(),
        {"2330": 1000, "0050": 100_000},
        {"2330": 1000.0, "0050": 200.0},
        trade_date="2026-12-08",
    )
    st_no_etf = compute_market_margin_state(
        _money_records(),
        {"2330": 1000, "0050": 100_000},
        {"2330": 1000.0},
        trade_date="2026-12-08",
    )
    assert st_with_etf.maintenance_ratio_estimate is not None
    assert st_no_etf.maintenance_ratio_estimate is not None
    assert st_with_etf.maintenance_ratio_estimate > st_no_etf.maintenance_ratio_estimate + 15.0

    # 4. 一鍵賣清單：創 20 日新高之強勢多頭領漲股（未過熱）不應被誤列賣出；非強勢或月乖離過熱者仍觸發
    def _hrow(code: str, price: float, roi: float) -> HoldingPnLRow:
        return HoldingPnLRow(
            lot=HoldingLot(lot_id="L1", code=code, name=f"測{code}", market="TW", buy_date="2026-11-01", buy_price=100.0, shares=1000),
            current_price=price, price_date="2026-12-08", buy_gross=100000, buy_fee_used=142,
            buy_fee_is_auto=True, total_cost=100142, tax_rate_pct=0.3, net_roi_pct=roi, breakeven_price=100.5, cash_cost=100142,
        )

    tech_breakout = TechSnapshot(
        date="2026-12-08", close=108.0, pct_change=2.5, volume_lots=5000, vol_ma5_lots=4000,
        ma5=106.0, ma10=104.0, ma20=102.0, ma60=96.0, kd_k=70.0, kd_d=65.0, rsi14=62.0,
        macd_hist=0.5, atr14=2.0, support_20d=98.0, resistance_20d=108.0, tech_score=4, tech_reasons=["多頭突破"],
    )
    t60_bull = TechSnapshot60m(code="2330", formation="多方排列", ma20=106.0, ma60=103.0, ma240=98.0, close=108.0, bars_count=300)
    rec_bo = _record("2330", name="台積電", bobo=None)
    rec_bo = rec_bo.model_copy(update={"tech": tech_breakout, "tech_60m": t60_bull})
    pf_bo = PortfolioSummary(as_of_date="2026-12-08", rows=[_hrow("2330", 108.0, 8.0)])
    assert build_sell_list({"2330": rec_bo}, pf_bo, 20.0) == []

    # 月乖離過熱 >= 12% 觸及 20 日高點 -> 仍應觸發分批停利代理
    tech_hot = tech_breakout.model_copy(update={"close": 116.0, "resistance_20d": 116.0})
    rec_hot = rec_bo.model_copy(update={"tech": tech_hot})
    sold_hot = build_sell_list({"2330": rec_hot}, PortfolioSummary(as_of_date="2026-12-08", rows=[_hrow("2330", 116.0, 16.0)]), 20.0)
    assert len(sold_hot) == 1 and any("乖離過熱" in r for r in sold_hot[0].reasons)

    # 5. 00 區顯示波波操市場層融資閘門卡 ＋ 回到頂端按鈕改置右下角不遮擋左欄卡片文字
    dash = _dashboard_with_card(build_ma_tui_tui_card(trade_date="2026-12-08"))
    dash = dash.model_copy(update={"market_margin": st_high})
    html_ui = render_html_report(
        records=[_record("2379", name="瑞昱", bobo=tag_unmet)],
        generated_at="2026-12-08 17:00:00", model_id="test", elapsed_sec=0.5,
        market_dashboard=dash,
    )
    assert 'id="bobo-market-gate-box"' in html_ui
    assert "150.0%" in html_ui
    assert "市場閘門未通過" in html_ui
    assert "條件未符" in html_ui
    assert "#back-to-top-btn { position: fixed; right: 18px;" in html_ui
