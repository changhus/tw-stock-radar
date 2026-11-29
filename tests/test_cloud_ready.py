from pathlib import Path

from radar.ai.strata_client import StrataAnalyst
from radar.main import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GROQ_MODEL,
    GEMINI_OPENAI_BASE_URL,
    GROQ_OPENAI_BASE_URL,
    resolve_runtime_config,
)


def test_resolve_runtime_config_defaults_to_local_strata() -> None:
    settings = {
        "strata": {"base_url": "http://127.0.0.1:47831/v1", "model_id": "unsloth-ud-q3_k_xl", "use_stream": True},
        "paths": {"local_cache_dir": r"D:\strata_cache\tw_stock_radar"},
    }
    cfg = resolve_runtime_config(settings, Path("/repo"), environ={}, platform_name="nt")
    assert cfg["provider"] == "strata"
    assert cfg["base_url"] == "http://127.0.0.1:47831/v1"
    assert cfg["model_id"] == "unsloth-ud-q3_k_xl"
    assert cfg["api_key"] is None
    assert cfg["use_stream"] is True
    assert cfg["cache_dir"] == r"D:\strata_cache\tw_stock_radar"


def test_resolve_runtime_config_gemini_cloud_and_posix_cache() -> None:
    settings = {
        "strata": {"base_url": "http://127.0.0.1:47831/v1", "model_id": "unsloth-ud-q4_k_xl", "use_stream": True},
        "paths": {"local_cache_dir": r"D:\strata_cache\tw_stock_radar"},
    }
    env = {
        "GEMINI_API_KEY": "AIza-fake-key",
        "CI": "true",
        "RADAR_REPORT_URL": "https://user.github.io/tw-stock-radar/",
        "RADAR_RUN_LABEL": "盤後 15:30",
    }
    cfg = resolve_runtime_config(settings, Path("/workspace/app"), environ=env, platform_name="posix")
    assert cfg["provider"] == "gemini"
    assert cfg["base_url"] == GEMINI_OPENAI_BASE_URL
    assert cfg["model_id"] == DEFAULT_GEMINI_MODEL
    assert cfg["api_key"] == "AIza-fake-key"
    assert cfg["use_stream"] is False
    assert cfg["request_delay_sec"] == 2.0
    assert cfg["show_live_timer"] is False
    assert cfg["cache_dir"].endswith("tw_stock_radar")
    assert "D:\\" not in cfg["cache_dir"]
    assert cfg["report_url"] == "https://user.github.io/tw-stock-radar/"
    assert cfg["run_label"] == "盤後 15:30"


def test_resolve_runtime_config_custom_overrides() -> None:
    env = {
        "RADAR_LLM_BASE_URL": "https://api.openai.com/v1/",
        "RADAR_LLM_MODEL": "gpt-4o-mini",
        "RADAR_LLM_API_KEY": "sk-test",
        "RADAR_CACHE_DIR": "/tmp/custom_cache",
        "RADAR_LLM_DELAY_SEC": "0.5",
    }
    cfg = resolve_runtime_config({}, Path("/repo"), environ=env, platform_name="posix")
    assert cfg["provider"] == "cloud_openai"
    assert cfg["base_url"] == "https://api.openai.com/v1"
    assert cfg["model_id"] == "gpt-4o-mini"
    assert cfg["api_key"] == "sk-test"
    assert cfg["cache_dir"] == "/tmp/custom_cache"
    assert cfg["request_delay_sec"] == 0.5


def test_strata_analyst_headers_and_cloud_payload_clean() -> None:
    cloud = StrataAnalyst(
        base_url=GEMINI_OPENAI_BASE_URL,
        model_id=DEFAULT_GEMINI_MODEL,
        api_key="secret-123",
        use_stream=False,
    )
    assert cloud._build_headers()["Authorization"] == "Bearer secret-123"
    cloud_payload = cloud._build_payload([{"role": "user", "content": "hi"}], include_extras=True)
    assert "chat_template_kwargs" not in cloud_payload
    assert "reasoning_effort" not in cloud_payload

    local = StrataAnalyst(
        base_url="http://127.0.0.1:47831/v1",
        model_id="unsloth-ud-q3_k_xl",
        use_stream=True,
    )
    assert "Authorization" not in local._build_headers()
    local_payload = local._build_payload([{"role": "user", "content": "hi"}], include_extras=True)
    assert local_payload["chat_template_kwargs"] == {"enable_thinking": False}
    assert local_payload["reasoning_effort"] == "low"


def test_notify_dedup_lock_sanitizes_windows_illegal_chars(tmp_path: Path) -> None:
    from radar.notify import _dedup_lock_path

    lock = _dedup_lock_path(tmp_path, "2026-11-29_盤後 15:30", "https://discord.com/api/webhooks/1/abc")
    assert ":" not in lock.name
    lock.write_text("ok", encoding="utf-8")
    assert lock.exists()


def test_resolve_runtime_config_groq_auto_detection() -> None:
    cfg = resolve_runtime_config({}, Path("/repo"), environ={"GROQ_API_KEY": "\ufeffgsk_test123"}, platform_name="posix")
    assert cfg["provider"] == "groq"
    assert cfg["base_url"] == GROQ_OPENAI_BASE_URL
    assert cfg["model_id"] == DEFAULT_GROQ_MODEL
    assert cfg["api_key"] == "gsk_test123"
    assert cfg["use_stream"] is False
    assert cfg["request_delay_sec"] == 2.0


def test_parse_notify_urls_strips_utf8_bom() -> None:
    from radar.notify import parse_notify_urls

    urls = parse_notify_urls("\ufeffhttps://discord.com/api/webhooks/1/abc")
    assert urls == ["https://discord.com/api/webhooks/1/abc"]
