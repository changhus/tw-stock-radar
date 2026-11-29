from __future__ import annotations
import csv
import io
import json
import os
import re
from pathlib import Path
from typing import Any
from radar.schemas import WatchlistItem

_VALID_CODE_RE = re.compile(r"^[0-9A-Za-z]{4,8}$")


def normalize_watchlist_item(raw: dict[str, Any]) -> WatchlistItem:
    code = str(raw.get("code") or raw.get("代號") or raw.get("股票代號") or "").strip().upper()
    # 移除常見誤貼後綴 (.TW / .TWO)
    market_hint = None
    if code.endswith(".TWO"):
        code = code[:-4]
        market_hint = "TWO"
    elif code.endswith(".TW"):
        code = code[:-3]
        market_hint = "TW"

    if not _VALID_CODE_RE.match(code):
        raise ValueError(f"無效的台股代號格式: {code!r}（應為 4~6 碼英數字，如 2330 或 0050）")

    name = str(raw.get("name") or raw.get("名稱") or raw.get("股票名稱") or code).strip()
    raw_market = str(raw.get("market") or raw.get("市場") or raw.get("市場別") or market_hint or "TW").strip().upper()
    if raw_market in ("TWO", "OTC", "上櫃", "櫃買"):
        market = "TWO"
    else:
        market = "TW"

    en_kw = str(raw.get("en_keywords") or raw.get("英文關鍵字") or "").strip() or None
    raw_groups = raw.get("groups") or raw.get("分組清單")
    groups: list[str] = []
    if isinstance(raw_groups, list):
        for g in raw_groups:
            gs = str(g or "").strip()
            if gs and gs not in groups:
                groups.append(gs)
    elif isinstance(raw_groups, str) and raw_groups.strip():
        for g in re.split(r"[,;/|、]+", raw_groups):
            gs = g.strip()
            if gs and gs not in groups:
                groups.append(gs)
    single_grp = str(raw.get("group") or raw.get("owner") or raw.get("購買者") or raw.get("分組") or "").strip()
    if single_grp and single_grp not in groups:
        groups.insert(0, single_grp)
    if not groups:
        groups = ["自選股1"]
    return WatchlistItem(code=code, name=name, market=market, en_keywords=en_kw, group=groups[0], groups=groups)


def dedupe_watchlist(items: list[WatchlistItem]) -> list[WatchlistItem]:
    by_code: dict[str, WatchlistItem] = {}
    order: list[str] = []
    for item in items:
        key = item.code.upper()
        item_groups = list(item.groups) if item.groups else [item.group or "自選股1"]
        if item.group and item.group not in item_groups:
            item_groups.insert(0, item.group)
        if key not in by_code:
            by_code[key] = item.model_copy(update={"group": item_groups[0], "groups": item_groups})
            order.append(key)
        else:
            existing = by_code[key]
            merged = list(existing.groups) if existing.groups else [existing.group or "自選股1"]
            for g in item_groups:
                if g and g not in merged:
                    merged.append(g)
            by_code[key] = existing.model_copy(update={"group": merged[0], "groups": merged})
    return [by_code[k] for k in order]


def export_watchlist_yaml(items: list[WatchlistItem]) -> str:
    """產出乾淨可讀的 watchlist.yaml（支援同一檔股票跨多個自選股分組）。"""
    lines = ["watchlist:"]
    for it in dedupe_watchlist(items):
        lines.append(f'  - code: "{it.code}"')
        safe_name = it.name.replace('"', '\\"')
        lines.append(f'    name: "{safe_name}"')
        lines.append(f'    market: "{it.market}"')
        if it.en_keywords:
            safe_kw = it.en_keywords.replace('"', '\\"')
            lines.append(f'    en_keywords: "{safe_kw}"')
        grps = list(it.groups) if it.groups else [it.group or "自選股1"]
        if grps != ["自選股1"]:
            grp_str = ", ".join('"' + g.replace('"', '\\"') + '"' for g in grps)
            lines.append(f"    groups: [{grp_str}]")
    return "\n".join(lines) + "\n"


def export_watchlist_csv(items: list[WatchlistItem]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["code", "name", "market", "en_keywords", "groups"])
    for it in dedupe_watchlist(items):
        grps = list(it.groups) if it.groups else [it.group or "自選股1"]
        writer.writerow([it.code, it.name, it.market, it.en_keywords or "", "|".join(grps)])
    return buf.getvalue()


def _parse_simple_yaml_watchlist(text: str) -> list[dict[str, Any]]:
    """當 PyYAML 不可用時的輕量回退解析器；正式環境優先使用 PyYAML。"""
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text)
        if isinstance(data, dict) and isinstance(data.get("watchlist"), list):
            return [r for r in data["watchlist"] if isinstance(r, dict)]
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
    except ImportError:
        pass

    rows: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line == "watchlist:":
            continue
        if line.startswith("- "):
            if current:
                rows.append(current)
            current = {}
            line = line[2:].strip()
        if current is not None and ":" in line:
            k, v = line.split(":", 1)
            current[k.strip()] = v.strip().strip('"').strip("'")
    if current:
        rows.append(current)
    return rows


def parse_imported_watchlist(text: str, filename: str = "") -> list[WatchlistItem]:
    """支援匯入 .yaml / .yml / .json / .csv 或純文字清單。"""
    cleaned = (text or "").strip().lstrip("\ufeff")
    if not cleaned:
        raise ValueError("匯入內容為空")

    ext = Path(filename).suffix.lower() if filename else ""
    raw_rows: list[dict[str, Any]] = []

    if ext == ".json" or cleaned.startswith("{") or cleaned.startswith("["):
        data = json.loads(cleaned)
        if isinstance(data, dict) and isinstance(data.get("watchlist"), list):
            raw_rows = [r for r in data["watchlist"] if isinstance(r, dict)]
        elif isinstance(data, list):
            raw_rows = [r for r in data if isinstance(r, dict)]
    elif ext in (".yaml", ".yml") or "watchlist:" in cleaned or cleaned.startswith("- code:"):
        raw_rows = _parse_simple_yaml_watchlist(cleaned)
    else:
        # CSV 或逗號/空白分隔清單
        sample_first = cleaned.splitlines()[0]
        if any(h in sample_first.lower() for h in ("code", "代號", "股票代號")):
            reader = csv.DictReader(io.StringIO(cleaned))
            raw_rows = [dict(r) for r in reader]
        else:
            for line in cleaned.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [p.strip() for p in re.split(r"[,;\t]+", line)]
                if parts and parts[0]:
                    raw_rows.append(
                        {
                            "code": parts[0],
                            "name": parts[1] if len(parts) > 1 and parts[1] else parts[0],
                            "market": parts[2] if len(parts) > 2 and parts[2] else "TW",
                            "en_keywords": parts[3] if len(parts) > 3 and parts[3] else "",
                        }
                    )

    parsed = [normalize_watchlist_item(r) for r in raw_rows if r]
    deduped = dedupe_watchlist(parsed)
    if not deduped:
        raise ValueError("未能從匯入檔案解析出任何有效的台股代號")
    return deduped


def load_watchlist(path: Path) -> list[WatchlistItem]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    rows = _parse_simple_yaml_watchlist(text)
    return dedupe_watchlist([normalize_watchlist_item(r) for r in rows])


def save_watchlist(path: Path, items: list[WatchlistItem]) -> list[WatchlistItem]:
    cleaned = dedupe_watchlist([normalize_watchlist_item(i.model_dump() if isinstance(i, WatchlistItem) else i) for i in items])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(export_watchlist_yaml(cleaned), encoding="utf-8")
    os.replace(tmp, path)
    return cleaned
