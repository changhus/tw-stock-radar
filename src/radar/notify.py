from __future__ import annotations
import hashlib
import os
import re
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse
import requests

_SENSITIVE_PATTERNS = [
    re.compile(r"(bot[0-9A-Za-z:_-]{10,})", re.IGNORECASE),
    re.compile(r"(https?://[^/\s]+/api/webhooks/[^/\s]+/)([^\s]+)", re.IGNORECASE),
    re.compile(r"([?&](?:key|token|secret|password)=)([^&\s]+)", re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    masked = text or ""
    for pat in _SENSITIVE_PATTERNS:
        if pat.groups >= 2:
            masked = pat.sub(r"\1***", masked)
        else:
            masked = pat.sub("***", masked)
    return masked


def parse_notify_urls(raw: str) -> list[str]:
    if not raw or not raw.strip():
        return []
    cleaned = raw.replace("\ufeff", "")
    return [part.strip().lstrip("\ufeff") for part in re.split(r"[\n,]+", cleaned) if part.strip()]


def _dedup_lock_path(lock_dir: Path, trade_date: str, channel_url: str) -> Path:
    safe_date = re.sub(r"[^0-9A-Za-z._-]+", "_", (trade_date or "unknown")).strip("_") or "unknown"
    digest = hashlib.sha256(channel_url.encode("utf-8")).hexdigest()[:12]
    return lock_dir / f"notify_lock_{safe_date}_{digest}.ok"


def _send_single_channel(url: str, title: str, body: str, timeout_sec: int = 12) -> str:
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()

    if scheme == "ntfy" or ("ntfy.sh" in parsed.netloc.lower()):
        topic = parsed.netloc if scheme == "ntfy" else parsed.path.lstrip("/")
        endpoint = f"https://ntfy.sh/{topic}" if scheme == "ntfy" else url
        resp = requests.post(
            endpoint,
            data=body.encode("utf-8"),
            headers={"Title": title.encode("utf-8"), "Priority": "default"},
            timeout=timeout_sec,
        )
        resp.raise_for_status()
        return f"ntfy:{topic}"

    if scheme == "tgram":
        # tgram://BOT_TOKEN/CHAT_ID
        token = parsed.netloc
        chat_id = parsed.path.lstrip("/")
        if not token or not chat_id:
            raise ValueError("tgram:// 格式應為 tgram://BOT_TOKEN/CHAT_ID")
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": f"{title}\n\n{body}"},
            timeout=timeout_sec,
        )
        resp.raise_for_status()
        return "telegram"

    if scheme == "bark":
        # bark://KEY 或 bark://host/KEY
        if parsed.path.strip("/"):
            endpoint = f"https://{parsed.netloc}/{parsed.path.strip('/')}"
        else:
            endpoint = f"https://api.day.app/{parsed.netloc}"
        resp = requests.post(endpoint, json={"title": title, "body": body}, timeout=timeout_sec)
        resp.raise_for_status()
        return "bark"

    if scheme == "discord" or "discord.com/api/webhooks" in url:
        endpoint = (
            f"https://discord.com/api/webhooks/{parsed.netloc}{parsed.path}"
            if scheme == "discord"
            else url
        )
        resp = requests.post(endpoint, json={"content": f"**{title}**\n{body}"[:1950]}, timeout=timeout_sec)
        resp.raise_for_status()
        return "discord"

    if scheme == "custom":
        target = url[len("custom://") :]
        resp = requests.post(target, json={"title": title, "body": body}, timeout=timeout_sec)
        resp.raise_for_status()
        return "custom_webhook"

    if scheme in ("http", "https"):
        resp = requests.post(url, json={"title": title, "body": body}, timeout=timeout_sec)
        resp.raise_for_status()
        return f"webhook:{parsed.netloc}"

    raise ValueError(f"不支援的通知協議: {scheme}")


def dispatch_notifications(
    raw_urls: str,
    trade_date: str,
    title: str,
    body: str,
    lock_dir: Path,
    force: bool = False,
) -> list[str]:
    """支援多通道推播 + 同交易日檔案雙重鎖防重複推播（參考 AlphaSift notify.py）。"""
    env_urls = os.getenv("RADAR_NOTIFY_URLS", "").strip()
    urls = parse_notify_urls(raw_urls or env_urls)
    if not urls:
        return []

    lock_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    for url in urls:
        lock_file = _dedup_lock_path(lock_dir, trade_date, url)
        if lock_file.exists() and not force:
            logs.append(f"略過重複推播 ({trade_date})")
            continue
        try:
            channel_label = _send_single_channel(url, title=title, body=body)
            lock_file.write_text("sent", encoding="utf-8")
            logs.append(f"推播成功 [{channel_label}]")
        except Exception as exc:
            logs.append(f"推播失敗：{redact_secrets(str(exc))}")
    return logs
