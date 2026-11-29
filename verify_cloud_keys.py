from __future__ import annotations

import datetime
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from radar.ai.strata_client import extract_json_lenient
from radar.main import resolve_runtime_config
from radar.notify import dispatch_notifications, redact_secrets


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and v and not os.environ.get(k):
            os.environ[k] = v


def test_cloud_llm() -> bool:
    rt = resolve_runtime_config({}, ROOT)
    print(f"=== 1. 實測雲端 LLM ({rt['provider']} / {rt['model_id']}) ===")
    api_key = rt["api_key"]
    if not api_key:
        print("❌ 未設定 GROQ_API_KEY 或 GEMINI_API_KEY")
        return False

    payload = {
        "model": rt["model_id"],
        "temperature": 0.1,
        "max_tokens": 256,
        "messages": [
            {"role": "system", "content": "只輸出合法 JSON，禁止任何多餘文字或 Markdown 標記。"},
            {"role": "user", "content": '請回傳以下格式 JSON：{"status":"ok","action":"觀望","confidence":"中"}'},
        ],
    }
    t0 = time.time()
    try:
        resp = requests.post(
            f"{rt['base_url']}/chat/completions",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            json=payload,
            timeout=30,
        )
        elapsed = time.time() - t0
        print(f"HTTP 狀態: {resp.status_code} | 端點: {rt['provider']} | 模型: {rt['model_id']} | 耗時: {elapsed:.2f}s")
        if resp.status_code != 200:
            print("❌ 錯誤回應:", redact_secrets(resp.text[:300]))
            return False
        content = str(resp.json()["choices"][0]["message"].get("content") or "")
        parsed = extract_json_lenient(content)
        print("✅ 雲端 LLM 純 JSON 解析 PASS ->", json.dumps(parsed, ensure_ascii=False))
        return True
    except Exception as exc:
        print("❌ 雲端 LLM 連線失敗:", redact_secrets(str(exc)))
        return False


def test_discord() -> bool:
    print("\n=== 2. 實測 Discord Webhook 推播 ===")
    notify_urls = (os.getenv("RADAR_NOTIFY_URLS") or "").strip()
    if not notify_urls:
        print("❌ 未設定 RADAR_NOTIFY_URLS")
        return False

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        logs = dispatch_notifications(
            raw_urls=notify_urls,
            trade_date=f"test_{now_str}",
            title="台股 AI 雷達 — 連線實測",
            body=f"✅ Discord Webhook 測試成功！\n測試時間：{now_str}\n下一步：上雲 GitHub Actions 即可免開機自動推播。",
            lock_dir=ROOT / ".cache" / "verify_lock",
            force=True,
        )
        for line in logs:
            print("  ->", line)
        ok = any("已推播" in line or "discord" in line.lower() for line in logs) and not any(
            "失敗" in line for line in logs
        )
        if ok:
            print("✅ Discord Webhook 推播 PASS（請查看你的 Discord 頻道）")
        else:
            print("❌ Discord Webhook 推播未成功，請確認上方訊息")
        return ok
    except Exception as exc:
        print("❌ Discord 推播例外:", redact_secrets(str(exc)))
        return False


if __name__ == "__main__":
    _load_dotenv(ROOT / ".env")
    ok_llm = test_cloud_llm()
    ok_discord = test_discord()
    print("\n=== 總結 ===")
    print(f"雲端 LLM       : {'PASS' if ok_llm else 'FAIL'}")
    print(f"Discord Webhook: {'PASS' if ok_discord else 'FAIL'}")
    sys.exit(0 if (ok_llm and ok_discord) else 1)
