import numpy as np
import pandas as pd
import pytest
from radar.engines.technicals import compute_technicals
from radar.schemas import AISignalDraft, NewsVerdict
from radar.verifiers.signal_gate import verify_ai_signal


def _make_df(closes: list[float], spread: float = 1.0, vol: float = 10_000_000.0) -> pd.DataFrame:
    dates = pd.bdate_range("2026-07-01", periods=len(closes))
    c = np.array(closes, dtype=float)
    return pd.DataFrame(
        {
            "Open": c,
            "High": c + spread,
            "Low": np.maximum(c - spread, 0.1),
            "Close": c,
            "Volume": np.full(len(closes), vol),
        },
        index=dates,
    )


def test_normal_80d_stock():
    df = _make_df([100.0 + i * 0.5 for i in range(80)])
    snap = compute_technicals(df)
    assert snap.ma60 is not None
    assert snap.close > snap.ma20 > snap.ma60
    assert 0.0 <= snap.kd_k <= 100.0
    assert 0.0 <= snap.rsi14 <= 100.0


def test_young_stock_under_60_days_no_false_ma60_score():
    df = _make_df([100.0 + i * 0.2 for i in range(30)])
    snap = compute_technicals(df)
    assert snap.ma60 is None
    assert any("季線樣本不足" in r for r in snap.tech_reasons)


def test_flat_locked_price_no_div_zero_nan():
    df = _make_df([50.0] * 30, spread=0.0)
    snap = compute_technicals(df)
    assert snap.kd_k == 50.0
    assert snap.kd_d == 50.0
    assert snap.rsi14 == 50.0


def test_pure_rally_wilder_rsi_is_100():
    df = _make_df([100.0 + i for i in range(30)], spread=0.5)
    snap = compute_technicals(df)
    assert snap.rsi14 == 100.0


def test_insufficient_rows_rejected():
    df = _make_df([100.0] * 10)
    with pytest.raises(ValueError, match="樣本不足"):
        compute_technicals(df)


def test_signal_gate_blocks_bad_prices_and_hallucinated_news():
    tech = compute_technicals(_make_df([1000.0 + i for i in range(70)]))
    bad_draft = AISignalDraft(
        action="分批低接",
        confidence="高",
        buy_low=1060.0,
        buy_high=1070.0,
        stop_loss=1080.0,  # 停損高於現價與買價
        target_price=1200.0,
        news_verdicts=[
            NewsVerdict(news_id="FAKE_99", sentiment=1, credibility="官方", summary="捏造新聞")
        ],
        rationale="測試異常單",
    )
    res = verify_ai_signal(bad_draft, tech, valid_news_ids={"MOPS_01"})
    assert res.passed is False
    assert any("S02" in v for v in res.violations)
    assert any("S05" in v for v in res.violations)


def test_signal_gate_rr_hard_override_and_rumor_half_weight():
    tech = compute_technicals(_make_df([100.0] * 70, spread=1.0))
    # close = 100, stop = 90 (risk 10), target = 110 (reward 10) -> RR = 1.0 (< 1.5)
    draft = AISignalDraft(
        action="分批低接",
        confidence="中",
        buy_low=96.0,
        buy_high=100.0,
        stop_loss=90.0,
        target_price=110.0,
        news_verdicts=[
            NewsVerdict(news_id="MOPS_01", sentiment=1, credibility="官方", summary="官方利多"),
            NewsVerdict(news_id="NEWS_01", sentiment=1, credibility="未證實", summary="市場傳聞"),
        ],
        rationale="測試風報比覆寫與傳聞減半",
    )
    res = verify_ai_signal(draft, tech, valid_news_ids={"MOPS_01", "NEWS_01"})
    assert res.passed is True
    assert res.computed_rr == 1.0
    assert res.final_action == "觀望"
    assert res.override_reason is not None
    assert res.computed_news_score == 1.5
