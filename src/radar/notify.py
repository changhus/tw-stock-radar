from __future__ import annotations
import datetime
import hashlib
import os
import re
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse
import requests

TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))


def get_taipei_now() -> datetime.datetime:
    """回傳目前台北時間 (UTC+8)，不依賴系統時區設定。"""
    return datetime.datetime.now(datetime.timezone.utc).astimezone(TAIPEI_TZ)


def is_within_notify_window(
    now_dt: Optional[datetime.datetime] = None,
    start_hour: int = 8,
    end_hour: int = 21,
) -> bool:
    """確定性勿擾時段檢查：僅允許台北時間 [start_hour, end_hour) 內推播（預設 08:00~20:59），
    徹底杜絕 GitHub Actions 排程延遲在半夜或凌晨四點吵醒使用者。
    """
    dt = now_dt if now_dt is not None else get_taipei_now()
    if dt.tzinfo is not None:
        dt = dt.astimezone(TAIPEI_TZ)
    hour = dt.hour
    s = max(0, min(23, int(start_hour)))
    e = max(1, min(24, int(end_hour)))
    if s < e:
        return s <= hour < e
    return hour >= s or hour < e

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
        full_text = f"**{title}**\n{body}"
        chunks = _split_discord_chunks(full_text, limit=1900)
        for chunk in chunks:
            resp = requests.post(endpoint, json={"content": chunk}, timeout=timeout_sec)
            resp.raise_for_status()
        return f"discord({len(chunks)}則)" if len(chunks) > 1 else "discord"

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


def _split_discord_chunks(text: str, limit: int = 1900) -> list[str]:
    """依換行邊界安全分段，避免 Discord 超過 2000 字被硬截斷。"""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for line in text.splitlines():
        add_len = len(line) + (1 if cur else 0)
        if cur and cur_len + add_len > limit:
            chunks.append("\n".join(cur))
            cur = [line]
            cur_len = len(line)
        else:
            cur.append(line)
            cur_len += add_len
    if cur:
        chunks.append("\n".join(cur))
    return chunks


_ACTION_TIERS: list[tuple[str, str]] = [
    ("分批低接", "🟢【加碼｜分批低接】"),
    ("續抱", "🔵【守著｜穩健續抱】"),
    ("觀望", "🟡【觀望｜等待訊號】"),
    ("減碼", "🟠【快跑｜逢高減碼】"),
    ("避開", "🔴【別碰｜避開排雷】"),
]


def format_action_grouped_summary(
    records: list,
    global_markets: list | None = None,
    report_url: str = "",
    market_dashboard: object | None = None,
) -> str:
    """將掃描結果依專業操作分級（加碼／守著／觀望／快跑／別碰）排序並格式化，適合手機 3 秒判讀。"""
    lines: list[str] = []

    if market_dashboard is not None:
        tw_parts: list[str] = []
        for mq in getattr(market_dashboard, "major_indices", []) or []:
            if mq.symbol in ("TAIEX", "TPEX", "TX_position"):
                tw_parts.append(f"{mq.name} {mq.close:,.2f} ({mq.pct_change:+.2f}%)")
        br = getattr(market_dashboard, "breadth", None)
        if br and br.total_stocks > 0:
            tw_parts.append(f"漲 {br.up_count} / 跌 {br.down_count} (漲停 {br.limit_up_count} / 跌停 {br.limit_down_count})")
        if tw_parts:
            lines.append("🇹🇼 台股大盤：" + " | ".join(tw_parts))
        macro_parts = [
            f"{mq.name.replace('(%)', '')} {mq.close:.2f} ({mq.change:+.2f})"
            for mq in (getattr(market_dashboard, "macro_indicators", []) or [])
            if mq.symbol in ("^VIX", "^TNX", "DX-Y.NYB")
        ]
        if macro_parts:
            lines.append("🌡️ 總經風險：" + " | ".join(macro_parts))

    if global_markets:
        us_brief = " | ".join(
            f"{q.name} {q.pct_change:+.2f}%"
            for q in global_markets
            if q.region == "US" and q.symbol in ("^DJI", "^IXIC", "^SOX", "TSM", "NVDA")
        )
        in_brief = " | ".join(
            f"{q.name} {q.pct_change:+.2f}%"
            for q in global_markets
            if q.region == "IN" and q.symbol in ("^NSEI", "^BSESN")
        )
        if us_brief:
            lines.append(f"🇺🇸 前日美股：{us_brief}")
        if in_brief:
            lines.append(f"🇮🇳 前日印度：{in_brief}")

    buckets: dict[str, list] = {k: [] for k, _ in _ACTION_TIERS}
    for r in records:
        if not getattr(r, "tech", None) or not getattr(r, "risk", None):
            continue
        act = r.signal_gate.final_action if getattr(r, "signal_gate", None) else "觀望"
        buckets.setdefault(act, []).append(r)

    counts_bar = " ｜ ".join(
        [
            f"🟢加碼 {len(buckets['分批低接'])}",
            f"🔵守著 {len(buckets['續抱'])}",
            f"🟡觀望 {len(buckets['觀望'])}",
            f"🟠快跑 {len(buckets['減碼'])}",
            f"🔴別碰 {len(buckets['避開'])}",
        ]
    )
    if lines:
        lines.append("")
    lines.append(f"📌 今日總覽：{counts_bar}")

    for act_key, header in _ACTION_TIERS:
        grp = sorted(buckets.get(act_key, []), key=lambda x: x.risk.adjusted_score, reverse=True)
        if not grp:
            continue
        lines.append("")
        lines.append(f"**{header} ({len(grp)})**")
        for r in grp:
            reg_tags: list[str] = []
            for al in getattr(r, "regulatory_alerts", []) or []:
                if al.alert_type == "disposal" and al.is_active:
                    reg_tags.append("🚫處置")
                elif al.alert_type == "notice":
                    reg_tags.append("⚠️注意")
            reg_prefix = (" ".join(dict.fromkeys(reg_tags)) + " ") if reg_tags else ""
            base = f"• {reg_prefix}`{r.item.code}` **{r.item.name}** {r.tech.close} ({r.tech.pct_change:+.2f}%)｜分 {r.risk.adjusted_score:.1f}"
            if act_key in ("分批低接", "續抱") and getattr(r, "factors", None):
                sl = r.ai_draft.stop_loss if getattr(r, "ai_draft", None) else r.factors.ref_stop_loss
                tp = r.ai_draft.target_price if getattr(r, "ai_draft", None) else r.factors.ref_target_price
                base += f"｜損 {sl} / 標 {tp}"
            elif act_key == "避開" and r.risk.red_flags:
                base += f"｜⚠️{r.risk.red_flags[0][:20]}"
            lines.append(base)

    if report_url:
        lines.append("")
        lines.append(f"📊 完整圖表日報：{report_url}")

    return "\n".join(lines) or "今日掃描完成"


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
