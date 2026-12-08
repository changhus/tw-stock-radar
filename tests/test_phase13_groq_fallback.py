"""Groq 雙 key 備援測試（GROQ_API_KEY -> GROQ_API_KEY_2）。

備援規則：
- 第一組缺失／為空時直接用第二組；兩組皆有時第二組為備援。
- 第一組呼叫回 401／403／429 時，改用第二組重試一次。
- 第二組也失敗時，例外繼續往上，由 analyze_stock 降級為純量化規則模式。
- 未設定第二組時，行為與舊版完全相同。
- 紀錄檔只寫「第一組／第二組」代號；測試全程只用假金鑰字串，不含真實金鑰。
"""

from pathlib import Path

import pytest
import requests

from radar.ai.strata_client import StrataAnalyst
from radar.main import GROQ_OPENAI_BASE_URL, resolve_runtime_config

KEY1 = "gsk_test_key_one"
KEY2 = "gsk_test_key_two"


class _FakeResp:
    """最小的 requests.Response 替身：只提供 _call_model 用到的介面。"""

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


def _make_post(script, calls):
    """依 script 依序回應；每次呼叫記錄 Authorization 標頭。"""

    def _fake_post(url, headers=None, json=None, timeout=None, stream=False):
        auth = (headers or {}).get("Authorization", "")
        calls.append(auth)
        item = script[min(len(calls) - 1, len(script) - 1)]
        if isinstance(item, Exception):
            raise item
        return item

    return _fake_post


def _http_error(status: int, headers=None) -> requests.HTTPError:
    resp = _FakeResp(status=status, headers=headers)
    try:
        resp.raise_for_status()
    except requests.HTTPError as exc:
        return exc
    raise AssertionError("expected HTTPError")


def _analyst(**kwargs):
    params = dict(
        base_url=GROQ_OPENAI_BASE_URL,
        model_id="qwen/qwen3.8-27b",
        api_key=KEY1,
        api_key_fallback=KEY2,
        use_stream=False,
        show_live_timer=False,
    )
    params.update(kwargs)
    return StrataAnalyst(**params)


# ---------- resolve_runtime_config ----------


def test_resolve_groq_key1_preferred_key2_is_fallback() -> None:
    cfg = resolve_runtime_config(
        {}, Path("/repo"), environ={"GROQ_API_KEY": KEY1, "GROQ_API_KEY_2": KEY2}, platform_name="posix"
    )
    assert cfg["provider"] == "groq"
    assert cfg["api_key"] == KEY1
    assert cfg["api_key_fallback"] == KEY2
    assert cfg["api_key_slot"] == 1


def test_resolve_groq_key2_used_when_key1_missing() -> None:
    cfg = resolve_runtime_config({}, Path("/repo"), environ={"GROQ_API_KEY_2": KEY2}, platform_name="posix")
    assert cfg["provider"] == "groq"
    assert cfg["api_key"] == KEY2
    assert cfg["api_key_fallback"] is None
    assert cfg["api_key_slot"] == 2


def test_resolve_groq_no_fallback_when_key2_unset() -> None:
    cfg = resolve_runtime_config({}, Path("/repo"), environ={"GROQ_API_KEY": KEY1}, platform_name="posix")
    assert cfg["provider"] == "groq"
    assert cfg["api_key"] == KEY1
    assert cfg["api_key_fallback"] is None
    assert cfg["api_key_slot"] == 1


def test_resolve_gemini_has_no_groq_fallback() -> None:
    cfg = resolve_runtime_config({}, Path("/repo"), environ={"GEMINI_API_KEY": "AIza-fake"}, platform_name="posix")
    assert cfg["provider"] == "gemini"
    assert cfg["api_key_fallback"] is None
    assert cfg["api_key_slot"] == 0


def test_resolve_custom_key_override_gets_no_fallback() -> None:
    cfg = resolve_runtime_config(
        {},
        Path("/repo"),
        environ={"RADAR_LLM_API_KEY": "gsk_custom", "GROQ_API_KEY": KEY1, "GROQ_API_KEY_2": KEY2},
        platform_name="posix",
    )
    assert cfg["provider"] == "groq"
    assert cfg["api_key"] == "gsk_custom"
    assert cfg["api_key_fallback"] is None
    assert cfg["api_key_slot"] == 0


# ---------- StrataAnalyst 備援 ----------


def test_analyst_falls_back_on_401_then_succeeds(monkeypatch) -> None:
    calls: list[str] = []
    script = [_http_error(401), _FakeResp(status=200, content="ok")]
    monkeypatch.setattr("radar.ai.strata_client.requests.post", _make_post(script, calls))
    analyst = _analyst()
    assert analyst._call_model([{"role": "user", "content": "hi"}], label="t") == "ok"
    assert calls == [f"Bearer {KEY1}", f"Bearer {KEY2}"]
    assert analyst.api_key == KEY2
    assert analyst.api_key_slot == 2
    assert analyst.api_key_fallback is None


def test_analyst_falls_back_on_429_after_retries_then_succeeds(monkeypatch) -> None:
    import time

    monkeypatch.setattr(time, "sleep", lambda _s: None)
    calls: list[str] = []
    script = [
        _http_error(429, {"Retry-After": "0"}),
        _http_error(429, {"Retry-After": "0"}),
        _http_error(429, {"Retry-After": "0"}),
        _FakeResp(status=200, content="ok"),
    ]
    monkeypatch.setattr("radar.ai.strata_client.requests.post", _make_post(script, calls))
    analyst = _analyst()
    assert analyst._call_model([{"role": "user", "content": "hi"}], label="t") == "ok"
    # 第一組先走完既有的 3 次 429 重試，才切換到第二組重試一次。
    assert calls == [f"Bearer {KEY1}"] * 3 + [f"Bearer {KEY2}"]
    assert analyst.api_key_slot == 2


def test_analyst_no_fallback_when_key2_unset_401_raises(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "radar.ai.strata_client.requests.post", _make_post([_http_error(401)], calls)
    )
    analyst = _analyst(api_key_fallback=None)
    with pytest.raises(requests.HTTPError):
        analyst._call_model([{"role": "user", "content": "hi"}], label="t")
    assert calls == [f"Bearer {KEY1}"]
    assert analyst.api_key == KEY1


def test_analyst_key2_failure_propagates(monkeypatch) -> None:
    calls: list[str] = []
    script = [_http_error(401), _http_error(403)]
    monkeypatch.setattr("radar.ai.strata_client.requests.post", _make_post(script, calls))
    analyst = _analyst()
    with pytest.raises(requests.HTTPError) as excinfo:
        analyst._call_model([{"role": "user", "content": "hi"}], label="t")
    assert excinfo.value.response.status_code == 403
    assert calls == [f"Bearer {KEY1}", f"Bearer {KEY2}"]


def test_analyst_no_fallback_on_500(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "radar.ai.strata_client.requests.post", _make_post([_http_error(500)], calls)
    )
    analyst = _analyst()
    with pytest.raises(requests.HTTPError):
        analyst._call_model([{"role": "user", "content": "hi"}], label="t")
    # 500 不是備援觸發條件：只呼叫一次、key 不切換、備援保留。
    assert calls == [f"Bearer {KEY1}"]
    assert analyst.api_key == KEY1
    assert analyst.api_key_fallback == KEY2
    assert analyst.api_key_slot == 1


def test_analyst_fallback_is_persistent_for_next_call(monkeypatch) -> None:
    calls: list[str] = []
    script = [_http_error(403), _FakeResp(status=200, content="ok"), _FakeResp(status=200, content="ok2")]
    monkeypatch.setattr("radar.ai.strata_client.requests.post", _make_post(script, calls))
    analyst = _analyst()
    assert analyst._call_model([{"role": "user", "content": "hi"}], label="t1") == "ok"
    assert analyst._call_model([{"role": "user", "content": "hi"}], label="t2") == "ok2"
    # 切換後第二次呼叫直接用第二組，不再浪費一次第一組的失敗呼叫。
    assert calls == [f"Bearer {KEY1}", f"Bearer {KEY2}", f"Bearer {KEY2}"]
