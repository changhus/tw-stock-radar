"""Phase 13：llms.txt / llms-full.txt 產生邏輯。

產生器見 src/radar/reporters/llms_txt.py：純文字、離線、確定性；
由 main.py 在 index.html 寫出後呼叫，寫入 outputs/reports/ 隨 Pages 發佈。
"""
from __future__ import annotations

import json
from pathlib import Path

from radar.reporters.llms_txt import (
    render_llms_full_txt,
    render_llms_txt,
    write_llms_txt_files,
)

REPO = "https://github.com/changhus/tw-stock-radar/blob/main/"
SITE = "https://changhus.github.io/tw-stock-radar/"

# 產出文字絕對不可出現：持股字樣、任何金鑰名稱／前綴、本機路徑、無效數值。
FORBIDDEN_SUBSTRINGS = (
    "holdings",
    "Holdings",
    "API_KEY",
    "GROQ",
    "GEMINI",
    "gsk_",
    "sk-",
    "D:\\",
    "E:\\",
    "C:\\",
    "/home/",
    "/Users/",
    "127.0.0.1",
    "NaN",
)


def test_llms_txt_is_index_with_required_links() -> None:
    text = render_llms_txt()
    assert text.startswith("# tw-stock-radar\n")
    assert text.splitlines()[2].startswith("> ")
    for section in (
        "## Docs",
        "## Code",
        "## Config",
        "## Machine-readable data",
        "## Low zone",
        "## Run & publish",
    ):
        assert section in text
    for rel in (
        "AGENTS.md",
        "docs/ARCHITECTURE.md",
        "docs/QUALITY_GATES.md",
        "docs/LOW_ZONE_CALIBRATION.md",
        "src/radar/main.py",
        "src/radar/schemas.py",
        "src/radar/engines/low_zone.py",
        "src/radar/engines/action_lists.py",
        "src/radar/engines/technicals.py",
        "src/radar/engines/dsa_bridge.py",
        "src/radar/fetchers/options_pcr.py",
        "src/radar/reporters/llms_txt.py",
        "config/watchlist.yaml",
        "config/settings.yaml",
        "config/scoring_weights.yaml",
        ".github/workflows/daily_radar.yml",
        "outputs/ledger/signals_ledger.jsonl",
    ):
        assert f"{REPO}{rel}" in text, f"缺少連結：{rel}"
    assert f"{SITE}radar_screener_latest.json" in text
    assert f"{SITE}llms-full.txt" in text
    assert "(https://changhus.github.io/tw-stock-radar/)" in text
    assert "16:17" in text
    # 索引版只放摘要，比完整版短得多
    assert len(text) < len(render_llms_full_txt())


def test_llms_txt_contains_unvalidated_warning() -> None:
    text = render_llms_txt()
    assert "尚未驗證" in text
    assert "不得單獨作為買進依據" in text
    assert "2024-08-05" in text and "2025-04-07" in text and "2026-07-29" in text


def test_llms_full_txt_has_sources_scoring_blades_lowzone() -> None:
    text = render_llms_full_txt()
    assert text.startswith(render_llms_txt())
    for section in (
        "## Data sources",
        "## Scoring & screening",
        "## 60m three-blade",
        "## Low zone — thresholds & warning",
        "## Privacy",
        "## Red lines",
        "## Generation",
    ):
        assert section in text
    for source in ("yfinance", "TWSE", "TPEx", "FinMind", "TDCC", "MOPS", "TAIFEX", "VIX"):
        assert source in text, f"缺少資料來源：{source}"
    # 三刀流：均線、顏色、規則
    assert "20MA" in text and "60MA" in text and "240MA" in text
    assert "#3B82F6" in text and "#22C55E" in text and "#F59E0B" in text
    assert "跌破小綠" in text and "收復小橘" in text and "多頭排列" in text
    assert "compute_technicals_60m" in text and "TechSnapshot60m" in text
    # 低位區門檻與警示（TAIFEX 校準值，見 docs/LOW_ZONE_CALIBRATION.md）
    assert "1.10" in text and "1.22" in text and "30" in text
    assert "709" in text
    assert "0.69" in text and "0.91" in text and "1.00" in text
    assert "尚未驗證為台股底部指標" in text
    assert "不得單獨作為買進依據" in text
    # 持股隱私：只寫政策，不寫資料
    assert "永不進入 repo" in text and "永不上 bridge" in text
    # 紅線
    assert "絕對禁聯網" in text and "絕不交給 LLM" in text


def test_llms_thresholds_are_parameterised_from_settings() -> None:
    text = render_llms_full_txt(panic_ma5=9.99, capitulation_day=8.88, vix_capitulation=42.0)
    assert "≥ 9.99" in text and "≥ 8.88" in text and "VIX ≥ 42" in text
    assert "≥ 1.10" not in text and "≥ 1.22" not in text


def test_generated_text_has_no_secrets_holdings_or_local_paths() -> None:
    for text in (render_llms_txt(), render_llms_full_txt()):
        for bad in FORBIDDEN_SUBSTRINGS:
            assert bad not in text, f"產出含禁字：{bad!r}"


def test_write_files_creates_both_and_copies_bridge(tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    bridge_src = tmp_path / "exports" / "radar_screener_latest.json"
    bridge_src.parent.mkdir(parents=True)
    bridge_src.write_text(json.dumps({"watchlist": [{"code": "2330"}]}), encoding="utf-8")
    written = write_llms_txt_files(
        reports,
        low_zone_thresholds=(1.10, 1.22, 30.0),
        bridge_latest_path=bridge_src,
    )
    assert set(written) == {"llms.txt", "llms-full.txt", "radar_screener_latest.json"}
    assert (reports / "llms.txt").read_text(encoding="utf-8") == render_llms_txt()
    assert (reports / "llms-full.txt").read_text(encoding="utf-8") == render_llms_full_txt()
    copied = json.loads((reports / "radar_screener_latest.json").read_text(encoding="utf-8"))
    assert copied == {"watchlist": [{"code": "2330"}]}
    # 無殘留 tmp 檔
    assert list(reports.glob("*.tmp")) == []


def test_write_files_without_bridge_writes_only_txt(tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    written = write_llms_txt_files(reports)
    assert set(written) == {"llms.txt", "llms-full.txt"}
    assert (reports / "llms.txt").is_file()
    assert (reports / "llms-full.txt").is_file()
    assert not (reports / "radar_screener_latest.json").exists()
