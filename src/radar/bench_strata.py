from __future__ import annotations
import json
import time
from pathlib import Path
import requests
import yaml
from radar.ai.strata_client import extract_json_lenient, parse_sse_line


def run_benchmark(project_root: Path) -> None:
    cfg = yaml.safe_load((project_root / "config" / "settings.yaml").read_text(encoding="utf-8"))["strata"]
    base_url = cfg["base_url"].rstrip("/")
    model_id = cfg["model_id"]

    sample_user = (
        '請直接輸出純 JSON：{"action":"觀望","confidence":"中","buy_low":2050,"buy_high":2150,'
        '"stop_loss":1980,"target_price":2380,"thesis":"外資連賣但營收強勁","rationale":"先觀察月線支撐"}'
    )
    messages = [
        {"role": "system", "content": "只輸出純 JSON，避免冗長思考。"},
        {"role": "user", "content": sample_user},
    ]

    cases = [
        ("模式A：關閉思考 (enable_thinking=False)", {"chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "low"}),
        ("模式B：低度思考 (reasoning_effort=low)", {"reasoning_effort": "low"}),
        ("模式C：無額外參數 (純標準串流)", {}),
    ]

    print(f"=== Strata 串流速度與思考控制實測 ({base_url} | {model_id}) ===\n")
    for title, extras in cases:
        payload = {
            "model": model_id,
            "temperature": 0.1,
            "max_tokens": 800,
            "stream": True,
            "messages": messages,
            **extras,
        }
        t0 = time.monotonic()
        r_cnt = 0
        c_cnt = 0
        ttft = None
        content_parts: list[str] = []
        try:
            resp = requests.post(f"{base_url}/chat/completions", json=payload, timeout=(10, 60), stream=True)
            try:
                if resp.status_code != 200:
                    print(f"[{title}] HTTP {resp.status_code} -> {resp.text[:160]}\n")
                    continue
                for raw in resp.iter_lines(decode_unicode=False):
                    if not raw:
                        continue
                    c_d, r_d, done = parse_sse_line(raw.decode("utf-8", errors="ignore"))
                    if (c_d or r_d) and ttft is None:
                        ttft = time.monotonic() - t0
                    if r_d:
                        r_cnt += 1
                    if c_d:
                        c_cnt += 1
                        content_parts.append(c_d)
                    if done:
                        break
            finally:
                resp.close()
            elapsed = time.monotonic() - t0
            speed = (r_cnt + c_cnt) / max(elapsed, 0.1)
            raw_out = "".join(content_parts)
            try:
                extract_json_lenient(raw_out)
                json_ok = "PASS"
            except Exception as e:
                json_ok = f"FAIL ({e})"
            print(
                f"[{title}]\n"
                f"  總耗時: {elapsed:.2f}s | 首字延遲: {ttft or 0:.2f}s | 速度: {speed:.1f} tok/s\n"
                f"  思考片段: {r_cnt} | 正文片段: {c_cnt} | JSON 驗證: {json_ok}\n"
            )
        except Exception as exc:
            print(f"[{title}] 失敗 -> {exc}\n")


if __name__ == "__main__":
    run_benchmark(Path(__file__).resolve().parents[2])
