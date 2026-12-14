"""Tests for 5-stock batch LLM inference, Groq dual-key round-robin, and same-day AI draft cache."""
from __future__ import annotations

import json
from pathlib import Path
import time

import requests

from radar.ai.strata_client import (
    StrataAnalyst,
    build_ai_cache_key,
    extract_batch_items_lenient,
)
from radar.fetchers.cache import LocalDiskCache
from radar.main import (
    GROQ_OPENAI_BASE_URL,
    _save_cached_ai_draft,
    _try_load_cached_ai_draft,
)
from radar.schemas import (
    AISignalDraft,
    FactorScores,
    NewsItem,
    RiskAssessment,
    TechSnapshot,
    WatchlistItem,
)

KEY1 = "gsk_rr_key_one"
KEY2 = "gsk_rr_key_two"


class _FakeResp:
    def __init__(self, status: int = 200, headers=None, content: str = "ok"):
        self.status_code = status
        self.headers = headers or {}
        self._content = content

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Error", response=self)

    def json(self) -> dict:
        return {"choices": [{"message": {"content": self._content}}]}

    def close(self) -> None:
        pass


def _make_entry(code: str, close: float = 100.0) -> dict:
    item = WatchlistItem(code=code, name=f"測試{code}", market="TW")
    tech = TechSnapshot(
        date="2026-12-14",
        close=close,
        pct_change=1.2,
        volume_lots=5000,
        vol_ma5_lots=4000,
        ma5=99.5,
        ma10=99.0,
        ma20=98.0,
        ma60=95.0,
        kd_k=55.0,
        kd_d=50.0,
        rsi14=56.0,
        macd_hist=0.5,
        atr14=2.2,
        support_20d=94.0,
        resistance_20d=115.0,
        tech_score=70.0,
        tech_reasons=["多頭排列"],
    )
    factors = FactorScores(
        momentum=70.0,
        stability=75.0,
        chips=65.0,
        value=68.0,
        composite_score=69.5,
        overhead_supply_pct=15.0,
        ref_buy_low=96.0,
        ref_buy_high=99.0,
        ref_stop_loss=92.0,
        ref_target_price=116.0,
    )
    risk = RiskAssessment(
        risk_score=10.0,
        risk_penalty=0.0,
        adjusted_score=69.5,
        risk_level="low",
        risk_flags=[],
        red_flags=[],
    )
    news = [
        NewsItem(
            news_id=f"NEWS_{code}_01",
            source="鉅亨網",
            title=f"{code} 營運看旺",
            published_at="2026-12-14",
            is_official=False,
        )
    ]
    return {
        "item": item,
        "tech": tech,
        "factors": factors,
        "risk": risk,
        "valuation": None,
        "revenue": None,
        "chips": None,
        "margin": None,
        "tdcc": None,
        "news": news,
    }


def _valid_item_json(code: str) -> dict:
    return {
        "code": code,
        "action": "觀望",
        "confidence": "中",
        "buy_low": 96.0,
        "buy_high": 99.0,
        "stop_loss": 92.0,
        "target_price": 116.0,
        "thesis": f"{code} 趨勢穩健觀察量能",
        "catalysts": ["法人買超"],
        "watch_items": ["月線支撐"],
        "invalidators": ["跌破 92"],
        "news_verdicts": [],
        "rationale": "技術面偏多但風報比待拉回確認。",
    }


def test_round_robin_alternates_keys_and_switches_immediately_on_429(monkeypatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    calls: list[str] = []
    script = [
        _FakeResp(200, content="r1"),
        _FakeResp(200, content="r2"),
        _FakeResp(429, headers={"Retry-After": "12s"}),  # KEY1 hits 429 -> immediately switches to KEY2
        _FakeResp(200, content="r3"),
        _FakeResp(200, content="r4"),
    ]

    def _fake_post(url, headers=None, json=None, timeout=None, stream=False):
        calls.append((headers or {}).get("Authorization", ""))
        return script[len(calls) - 1]

    monkeypatch.setattr("radar.ai.strata_client.requests.post", _fake_post)
    analyst = StrataAnalyst(
        base_url=GROQ_OPENAI_BASE_URL,
        model_id="qwen/qwen3.8-27b",
        api_key=KEY1,
        api_key_fallback=KEY2,
        use_stream=False,
        show_live_timer=False,
        round_robin_keys=True,
        request_delay_sec=0.0,
    )
    assert analyst._call_model([{"role": "user", "content": "a"}], label="1") == "r1"
    assert analyst._call_model([{"role": "user", "content": "b"}], label="2") == "r2"
    assert analyst._call_model([{"role": "user", "content": "c"}], label="3") == "r3"
    assert analyst._call_model([{"role": "user", "content": "d"}], label="4") == "r4"
    assert calls == [
        f"Bearer {KEY1}",
        f"Bearer {KEY2}",
        f"Bearer {KEY1}",
        f"Bearer {KEY2}",
        f"Bearer {KEY2}",
    ]


def test_round_robin_evicts_dead_401_key_permanently(monkeypatch) -> None:
    calls: list[str] = []
    script = [
        _FakeResp(401),
        _FakeResp(200, content="ok1"),
        _FakeResp(200, content="ok2"),
    ]

    def _fake_post(url, headers=None, json=None, timeout=None, stream=False):
        calls.append((headers or {}).get("Authorization", ""))
        return script[len(calls) - 1]

    monkeypatch.setattr("radar.ai.strata_client.requests.post", _fake_post)
    analyst = StrataAnalyst(
        base_url=GROQ_OPENAI_BASE_URL,
        model_id="qwen/qwen3.8-27b",
        api_key=KEY1,
        api_key_fallback=KEY2,
        use_stream=False,
        show_live_timer=False,
        round_robin_keys=True,
    )
    assert analyst._call_model([{"role": "user", "content": "1"}], label="1") == "ok1"
    assert analyst._call_model([{"role": "user", "content": "2"}], label="2") == "ok2"
    assert calls == [f"Bearer {KEY1}", f"Bearer {KEY2}", f"Bearer {KEY2}"]
    assert analyst.round_robin_keys is False
    assert analyst.api_key == KEY2


def test_analyze_stocks_batch_chunks_by_5_and_falls_back_missing_item() -> None:
    codes = ["2330", "2317", "2454", "2308", "2382", "3231", "2881"]
    entries = [_make_entry(c) for c in codes]
    seen_calls: list[str] = []

    def _transport(messages: list[dict[str, str]]) -> str:
        user_msg = messages[-1]["content"]
        seen_calls.append(user_msg)
        # First chunk omits 2382 so we test single-stock fallback for that 1 stock only
        if "2330, 2317, 2454, 2308, 2382" in user_msg:
            return json.dumps({"items": [_valid_item_json(c) for c in ["2330", "2317", "2454", "2308"]]}, ensure_ascii=False)
        if "3231, 2881" in user_msg:
            return json.dumps({"items": [_valid_item_json(c) for c in ["3231", "2881"]]}, ensure_ascii=False)
        # Single-stock fallback for 2382
        single = _valid_item_json("2382")
        single.pop("code")
        return json.dumps(single, ensure_ascii=False)

    analyst = StrataAnalyst(
        base_url=GROQ_OPENAI_BASE_URL,
        model_id="qwen/qwen3.8-27b",
        api_key=KEY1,
        use_stream=False,
        show_live_timer=False,
        transport=_transport,
    )
    assert analyst.supports_batch is True
    out = analyst.analyze_stocks_batch(entries, batch_size=5)
    # 2 batch calls (5 + 2) + 1 single-stock fallback for omitted 2382 = 3 calls total (instead of 7)
    assert len(seen_calls) == 3
    for c in codes:
        draft, gate, _att, _sec, err = out[c]
        assert draft is not None and gate is not None and gate.passed is True
        assert err is None


def test_extract_batch_items_lenient_accepts_top_level_array() -> None:
    raw = "```json\n" + json.dumps([_valid_item_json("2330.TW"), _valid_item_json("5274.TWO")], ensure_ascii=False) + "\n```"
    parsed = extract_batch_items_lenient(raw)
    assert set(parsed.keys()) == {"2330", "5274"}
    assert "code" not in parsed["2330"]


def test_same_day_ai_cache_hits_and_invalidates_on_chips_or_price_change(tmp_path: Path) -> None:
    cache = LocalDiskCache(tmp_path)
    entry = _make_entry("2330", close=100.0)
    key_pre1700 = build_ai_cache_key("2330", "2026-12-14", 100.0, "2026-12-11", "qwen/qwen3.8-27b", ["MOPS_01"])
    key_post1700 = build_ai_cache_key("2330", "2026-12-14", 100.0, "2026-12-14", "qwen/qwen3.8-27b", ["MOPS_01"])
    key_new_close = build_ai_cache_key("2330", "2026-12-14", 101.5, "2026-12-14", "qwen/qwen3.8-27b", ["MOPS_01"])
    key_new_mops = build_ai_cache_key("2330", "2026-12-14", 100.0, "2026-12-14", "qwen/qwen3.8-27b", ["MOPS_01", "MOPS_02"])

    assert key_pre1700 != key_post1700
    assert key_post1700 != key_new_close
    assert key_post1700 != key_new_mops

    draft_dict = _valid_item_json("2330")
    draft_dict.pop("code")
    draft_dict["news_verdicts"] = [
        {"news_id": "STALE_RSS_99", "sentiment": 0, "credibility": "多方報導", "summary": "舊新聞"}
    ]
    draft = AISignalDraft(**draft_dict)
    _save_cached_ai_draft(cache, key_post1700, draft)

    # Same-day re-run with rotated RSS IDs still hits cache safely (stale verdict filtered before gate)
    hit_draft, hit_gate = _try_load_cached_ai_draft(
        cache,
        key_post1700,
        tech=entry["tech"],
        valid_news_ids={"NEWS_2330_01"},
        min_rr=1.5,
        cred_weights=None,
        red_flags=[],
    )
    assert hit_draft is not None and hit_gate is not None and hit_gate.passed is True
    assert hit_draft.news_verdicts == []
    assert hit_draft.thesis == draft.thesis

    # New chips date / close misses cache cleanly
    miss_draft, miss_gate = _try_load_cached_ai_draft(
        cache,
        key_new_close,
        tech=entry["tech"],
        valid_news_ids={"NEWS_2330_01"},
        min_rr=1.5,
        cred_weights=None,
        red_flags=[],
    )
    assert miss_draft is None and miss_gate is None
