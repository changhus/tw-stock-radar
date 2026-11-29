import json
import numpy as np
import pandas as pd
import pytest
from radar.ai.strata_client import StrataAnalyst, extract_json_lenient
from radar.engines.scoring import (
    assess_deterministic_risk,
    compute_factor_scores,
    extract_kline_20d,
    scan_adverse_red_flags,
)
from radar.engines.technicals import compute_technicals
from radar.fetchers.chips import parse_tpex_insti_payload
from radar.reporters.html_report import render_html_report
from radar.reporters.markdown_report import render_markdown_report
from radar.schemas import (
    AISignalDraft,
    ChipsSnapshot,
    DataGateResult,
    MonthlyRevenueSnapshot,
    NewsItem,
    StockReportRecord,
    ValuationSnapshot,
    WatchlistItem,
)
from radar.verifiers.signal_gate import verify_ai_signal


def _make_df(closes: list[float], spread: float = 1.5, vol: float = 8_000_000.0) -> pd.DataFrame:
    dates = pd.bdate_range("2026-07-01", periods=len(closes))
    c = np.array(closes, dtype=float)
    return pd.DataFrame(
        {
            "Open": c - 0.3,
            "High": c + spread,
            "Low": np.maximum(c - spread, 0.1),
            "Close": c,
            "Volume": np.full(len(closes), vol),
        },
        index=dates,
    )


def test_tpex_24col_repeating_headers_real_layout_and_sum_invariant():
    """重現 8069 櫃買中心真實 24 欄重複表頭，並驗證加總不變量。"""
    fields_24 = [
        "代號", "名稱",
        "買進股數", "賣出股數", "買賣超股數",  # 2-4 外資不含自營
        "買進股數", "賣出股數", "買賣超股數",  # 5-7 外資自營
        "買進股數", "賣出股數", "買賣超股數",  # 8-10 外資合計
        "買進股數", "賣出股數", "買賣超股數",  # 11-13 投信
        "買進股數", "賣出股數", "買賣超股數",  # 14-16 自營自行
        "買進股數", "賣出股數", "買賣超股數",  # 17-19 自營避險
        "買進股數", "賣出股數", "買賣超股數",  # 20-22 自營合計
        "三大法人買賣超股數合計",               # 23
    ]
    # 假設外資合計 -500,000 (-500張)、投信 +200,000 (+200張)、自營合計 -21,000 (-21張) -> 總計 -321,000 (-321張)
    row = [
        "8069", "元太",
        "1,000,000", "1,500,000", "-500,000",
        "0", "0", "0",
        "1,000,000", "1,500,000", "-500,000",
        "300,000", "100,000", "200,000",
        "50,000", "60,000", "-10,000",
        "10,000", "21,000", "-11,000",
        "60,000", "81,000", "-21,000",
        "-321,000",
    ]
    payload = {"tables": [{"date": "115/11/27", "fields": fields_24, "data": [row]}]}
    dt, parsed = parse_tpex_insti_payload(payload, "2026-11-27")
    assert dt == "2026-11-27"
    rec = parsed["8069"]
    assert rec.foreign_lots == -500
    assert rec.trust_lots == 200
    assert rec.dealer_lots == -21
    assert rec.total_lots == -321


def test_negation_aware_announcement_mine_sweeping():
    news = [
        NewsItem(news_id="MOPS_01", source="官方重訊", published_at="2026-11-27", title="本公司澄清未涉及任何立案調查或訴訟", is_official=True),
        NewsItem(news_id="MOPS_02", source="官方重訊", published_at="2026-11-27", title="本公司已解除全額交割處置", is_official=True),
        NewsItem(news_id="NEWS_01", source="台灣財經", published_at="2026-11-27", title="某公司大股東申報轉讓五千張引發賣壓", is_official=False),
    ]
    hits = scan_adverse_red_flags(news)
    assert len(hits) == 1
    assert "NEWS_01" in hits[0]


def test_signal_gate_s08_red_flag_veto():
    tech = compute_technicals(_make_df([100.0] * 70))
    draft = AISignalDraft(
        action="分批低接",
        confidence="高",
        buy_low=96.0,
        buy_high=100.0,
        stop_loss=90.0,
        target_price=125.0,  # RR = 2.5 (>= 1.5)
        rationale="技術面看似不錯",
    )
    res = verify_ai_signal(draft, tech, valid_news_ids=set(), red_flags=["官方重訊命中[檢調搜索](MOPS_01)"])
    assert res.passed is True
    assert res.final_action == "避開"
    assert res.override_reason is not None and "S08" in res.override_reason


def test_multifactor_scoring_and_overhead_supply():
    # 先漲到 150 再跌回 110 -> 上方套牢比例應明顯高於 40%
    closes = [145.0] * 40 + [110.0] * 30
    df = _make_df(closes)
    tech = compute_technicals(df)
    val = ValuationSnapshot(code="2330", pe_ratio=15.0, pb_ratio=2.5, dividend_yield_pct=4.5, trailing_eps=45.0)
    rev = MonthlyRevenueSnapshot(code="2330", company_name="台積電", market="TW", year_month="11510", yoy_pct=35.0)
    chips = ChipsSnapshot(
        code="2330", market="TW", latest_date="2026-11-27", days_collected=5,
        foreign_1d_lots=-1000, trust_1d_lots=500, dealer_1d_lots=0, total_1d_lots=-500,
        foreign_5d_lots=-5000, trust_5d_lots=2000, dealer_5d_lots=0, total_5d_lots=-3000,
        foreign_streak_days=-5, trust_streak_days=3,
    )
    factors = compute_factor_scores(df, tech, valuation=val, revenue=rev, chips=chips)
    risk = assess_deterministic_risk(tech, factors, [], valuation=val, chips=chips)
    assert factors.overhead_supply_pct is not None and factors.overhead_supply_pct > 45.0
    assert 0.0 <= factors.composite_score <= 100.0
    assert any("上方套牢" in f for f in risk.risk_flags)
    assert any("外資連續賣超" in f for f in risk.risk_flags)
    assert len(extract_kline_20d(df)) == 20


def test_strata_client_self_correction_retry_loop():
    """模擬 Strata 第 1 次給錯停損價被 SignalGate 退件，第 2 次修正後通過。"""
    df = _make_df([100.0] * 70)
    tech = compute_technicals(df)
    factors = compute_factor_scores(df, tech)
    risk = assess_deterministic_risk(tech, factors, [])
    item = WatchlistItem(code="2330", name="台積電", market="TW")
    news = [NewsItem(news_id="NEWS_TW_01", source="台灣財經", published_at="2026-11-27", title="法說會釋出正面展望")]

    calls = {"n": 0}

    def fake_transport(messages):
        calls["n"] += 1
        if calls["n"] == 1:
            # 第一次故意回傳帶 markdown fence 且停損高於現價的違規單
            return '```json\n{"action":"觀望","confidence":"中","buy_low":95,"buy_high":99,"stop_loss":105,"target_price":120,"rationale":"違規測試",}\n```'
        # 確認系統確實把 S02 違規訊息回饋給模型
        assert any("S02" in m["content"] for m in messages if m["role"] == "user")
        return json.dumps({
            "action": "續抱",
            "confidence": "中",
            "buy_low": 95.0,
            "buy_high": 99.0,
            "stop_loss": 90.0,
            "target_price": 120.0,
            "thesis": "站穩支撐且無紅旗",
            "catalysts": ["法說展望正向"],
            "watch_items": ["月線守穩"],
            "invalidators": ["跌破 90 元"],
            "news_verdicts": [
                {"news_id": "NEWS_TW_01", "sentiment": 1, "credibility": "多方報導", "summary": "法說正面"}
            ],
            "rationale": "修正後通過全部守門員檢查",
        }, ensure_ascii=False)

    analyst = StrataAnalyst(
        base_url="http://127.0.0.1:47831/v1",
        model_id="unsloth-ud-q4_k_xl",
        max_retries=2,
        transport=fake_transport,
    )
    draft, gate, attempts, _, err = analyst.analyze_stock(item, tech, factors, risk, None, None, None, news)
    assert err is None
    assert attempts == 2
    assert gate is not None and gate.passed is True
    assert gate.computed_rr == 2.0
    assert gate.computed_news_score == 0.8
    assert draft is not None and draft.thesis == "站穩支撐且無紅旗"


def test_html_and_markdown_render_with_svg_kline():
    df = _make_df([100.0 + i * 0.3 for i in range(70)])
    tech = compute_technicals(df)
    factors = compute_factor_scores(df, tech)
    risk = assess_deterministic_risk(tech, factors, [])
    rec = StockReportRecord(
        item=WatchlistItem(code="8069", name="元太", market="TWO"),
        data_gate=DataGateResult(passed=True),
        tech=tech,
        kline_20d=extract_kline_20d(df),
        factors=factors,
        risk=risk,
        ai_mode="rule_fallback",
    )
    html_out = render_html_report([rec], "2026-11-29 12:00:00", "unsloth-ud-q4_k_xl", 12.3)
    md_out = render_markdown_report([rec], "2026-11-29 12:00:00", "unsloth-ud-q4_k_xl", 12.3)
    assert "<svg class=\"kline\"" in html_out
    assert "元太" in html_out
    assert "8069" in md_out


def test_lenient_json_extractor_handles_trailing_comma():
    parsed = extract_json_lenient('說明文字\n```json\n{"a": 1, "b": [2, 3,],}\n```')
    assert parsed == {"a": 1, "b": [2, 3]}
