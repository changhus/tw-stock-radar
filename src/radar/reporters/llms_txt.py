"""llms.txt / llms-full.txt 產生器（純文字、離線、確定性）。

依 llms.txt 規格（Jeremy Howard 2024-09 提案，現行 v2.1）：H1 專案名、
Blockquote 一句話用途、H2 分類、Markdown 連結指向各頁。
本模組只產生索引文字：不聯網、不讀取持股、不含任何密鑰或本機路徑。
產出寫入 outputs/reports/，隨 GitHub Pages 與 index.html 一起發佈。

內容與遠端 75c92929 時點的 repo 狀態一致；門檻數字以
config/settings.yaml 的 low_zone 區塊為準（main.py 會傳入即時值）。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping, Optional

REPO_URL = "https://github.com/changhus/tw-stock-radar"
SITE_URL = "https://changhus.github.io/tw-stock-radar"

# TAIFEX 低位區門檻預設值（與 config/settings.yaml 的 low_zone 一致；
# main.py 會以 low_zone_thresholds_from_settings(settings) 的即時值覆蓋）。
DEFAULT_PANIC_MA5 = 1.10
DEFAULT_CAPITULATION_DAY = 1.22
DEFAULT_VIX_CAPITULATION = 30.0

# 低位區「尚未驗證」警示（與 docs/LOW_ZONE_CALIBRATION.md、settings.yaml
# 註解及 engines/low_zone.py 的 UNVALIDATED_NOTE 同義）。
UNVALIDATED_WARNING = (
    "尚未驗證為台股底部指標：三次台股重挫日（2024-08-05、2025-04-07、"
    "2026-07-29）單日 PCR 為 0.69／0.91／1.00，均未達投降門檻 1.22；"
    "門檻僅為百分位暫定值，不得單獨作為買進依據。"
)


def _blob(path: str) -> str:
    return f"{REPO_URL}/blob/main/{path}"


def _fmt_pcr(value: float) -> str:
    return f"{value:.2f}"


def _fmt_vix(value: float) -> str:
    return f"{value:g}"


def render_llms_txt(
    *,
    panic_ma5: float = DEFAULT_PANIC_MA5,
    capitulation_day: float = DEFAULT_CAPITULATION_DAY,
    vix_capitulation: float = DEFAULT_VIX_CAPITULATION,
) -> str:
    """產生 llms.txt（索引版）：只放連結與一句話摘要，不放全文。"""
    lines = [
        "# tw-stock-radar",
        "",
        "> 台股 AI 雷達：每日盤後確定性量化掃描（評分、篩選、低位區 PCR 狀態機），"
        "本機 Strata LLM 只做解讀、絕不計算指標；每日產出視覺化日報與機器可讀 bridge JSON。",
        "",
        "## Docs",
        "",
        f"- [AGENTS.md — 工程規範與紅線（engines 禁聯網、確定性計算、缺資料誠實顯示）]({_blob('AGENTS.md')})",
        f"- [docs/ARCHITECTURE.md — 架構總覽]({_blob('docs/ARCHITECTURE.md')})",
        f"- [docs/QUALITY_GATES.md — 品質閘門 G1–G8]({_blob('docs/QUALITY_GATES.md')})",
        f"- [docs/LOW_ZONE_CALIBRATION.md — TAIFEX PCR 低位區門檻校準與未驗證警示]({_blob('docs/LOW_ZONE_CALIBRATION.md')})",
        f"- [CLOUD_SETUP.md — 雲端部署設定]({_blob('CLOUD_SETUP.md')})",
        "",
        "## Code",
        "",
        f"- [src/radar/main.py — 每日掃描主程式]({_blob('src/radar/main.py')})",
        f"- [src/radar/schemas.py — 跨模組 Pydantic 契約]({_blob('src/radar/schemas.py')})",
        f"- [src/radar/engines/low_zone.py — 低位區狀態機（TAIFEX PCR＋VIX）]({_blob('src/radar/engines/low_zone.py')})",
        f"- [src/radar/engines/action_lists.py — 一鍵選／一鍵賣清單]({_blob('src/radar/engines/action_lists.py')})",
        f"- [src/radar/engines/technicals.py — 技術指標，含 60 分 K 三刀流（20／60／240MA）]({_blob('src/radar/engines/technicals.py')})",
        f"- [src/radar/engines/scoring.py — 因子評分]({_blob('src/radar/engines/scoring.py')})",
        f"- [src/radar/engines/screener.py — 全市場績優股初篩]({_blob('src/radar/engines/screener.py')})",
        f"- [src/radar/engines/dsa_bridge.py — DSA bridge 匯出（watchlist，永不含持股）]({_blob('src/radar/engines/dsa_bridge.py')})",
        f"- [src/radar/fetchers/options_pcr.py — FinMind TXO PCR 抓取器]({_blob('src/radar/fetchers/options_pcr.py')})",
        f"- [src/radar/fetchers/price.py — 行情抓取]({_blob('src/radar/fetchers/price.py')})",
        f"- [src/radar/fetchers/chips.py — 法人籌碼]({_blob('src/radar/fetchers/chips.py')})",
        f"- [src/radar/fetchers/fundamentals.py — 基本面／營收]({_blob('src/radar/fetchers/fundamentals.py')})",
        f"- [src/radar/fetchers/market_overview.py — 大盤與 VIX]({_blob('src/radar/fetchers/market_overview.py')})",
        f"- [src/radar/reporters/html_report.py — 視覺化日報]({_blob('src/radar/reporters/html_report.py')})",
        f"- [src/radar/reporters/llms_txt.py — 本檔案的產生器]({_blob('src/radar/reporters/llms_txt.py')})",
        f"- [src/radar/verifiers/data_gate.py — 資料守門員]({_blob('src/radar/verifiers/data_gate.py')})",
        "",
        "## Config",
        "",
        f"- [config/watchlist.yaml — 自選股（公開）]({_blob('config/watchlist.yaml')})",
        f"- [config/settings.yaml — 執行參數與低位區門檻]({_blob('config/settings.yaml')})",
        f"- [config/scoring_weights.yaml — 評分權重]({_blob('config/scoring_weights.yaml')})",
        "",
        "## Machine-readable data",
        "",
        f"- [Radar screener bridge (JSON, 含 watchlist；每日更新)]({SITE_URL}/radar_screener_latest.json)",
        f"- [Signals ledger (JSONL, 訊號帳本，隨 repo 提交)]({_blob('outputs/ledger/signals_ledger.jsonl')})",
        f"- [Daily report (HTML, 每日盤後更新)]({SITE_URL}/)",
        f"- [llms-full.txt — 完整版索引（資料來源、評分、三刀流、低位區門檻與警示）]({SITE_URL}/llms-full.txt)",
        "",
        "## Low zone",
        "",
        f"- 恐慌區：成交量 PCR 5 日均 ≥ {_fmt_pcr(panic_ma5)}；投降日：單日 ≥ {_fmt_pcr(capitulation_day)} 且同日 VIX ≥ {_fmt_vix(vix_capitulation)}。"
        f"{UNVALIDATED_WARNING}",
        f"- [docs/LOW_ZONE_CALIBRATION.md — 校準樣本（709 交易日）與前瞻報酬檢驗]({_blob('docs/LOW_ZONE_CALIBRATION.md')})",
        "",
        "## Run & publish",
        "",
        f"- [Daily workflow — 週一至五台北 17:17 盤後一次（三大法人 17:00 更新後），pytest 閘門後跑 main.py，發佈 outputs/reports/ 至 Pages]({_blob('.github/workflows/daily_radar.yml')})",
        "",
    ]
    return "\n".join(lines)


def render_llms_full_txt(
    *,
    panic_ma5: float = DEFAULT_PANIC_MA5,
    capitulation_day: float = DEFAULT_CAPITULATION_DAY,
    vix_capitulation: float = DEFAULT_VIX_CAPITULATION,
) -> str:
    """產生 llms-full.txt（完整版）：llms.txt 索引＋補充說明。"""
    detail = [
        "---",
        "",
        "## Data sources",
        "",
        "- yfinance — 美股指數／VIX 等全球行情（全球恐慌輸入）。",
        "- TWSE／TPEx OpenAPI — 上市／上櫃行情與法人籌碼。",
        "- FinMind — 台指選 TXO 選擇權日資料（PCR 主來源）、部分基本面。",
        "- TDCC — 集保戶數與券商分點資料。",
        "- MOPS 公開資訊觀測站 — 營收、重大訊息、財報。",
        "- TAIFEX 期交所 — 選擇權成交量比驗證比對（FinMind 彙總值與期交所公布一致）。",
        "- VIX — 美股恐慌指數，沿用既有 15／20／30 分段，僅作全球恐慌輸入。",
        "",
        "## Scoring & screening",
        "",
        "- 綜合評分與篩選由確定性因子引擎計算（`src/radar/engines/scoring.py`、"
        "`src/radar/engines/screener.py`）；全市場初篩條件見 `config/settings.yaml` 的 screener 區塊，"
        "權重見 `config/scoring_weights.yaml`。",
        "- 一鍵選／一鍵賣清單由 `src/radar/engines/action_lists.py` 依評分、"
        "低位區狀態與風報比產生；清單是建議起點，不是交易指令。",
        "- 缺資料時誠實顯示「資料不足」，絕不編數字、絕不顯示無效數值。",
        "",
        "## 60m three-blade （三刀流）",
        "",
        "- 60 分 K 技術指標：`src/radar/engines/technicals.py` 的 `compute_technicals_60m()`，"
        "快照模型為 `src/radar/schemas.py` 的 `TechSnapshot60m`。",
        "- 三條均線：20MA 張飛藍 `#3B82F6`、60MA 關羽綠 `#22C55E`、240MA 劉備橘 `#F59E0B`；"
        "台股 240MA ≈ 53–60 交易日 ≈ 季線。",
        "- 規則：跌破小綠（60MA）不做多；收復小橘（240MA）空方結束；"
        "多頭排列（價格 > 20MA > 60MA > 240MA）才做多。",
        "",
        "## Low zone — thresholds & warning",
        "",
        f"- 恐慌區：成交量 PCR 5 日均 ≥ {_fmt_pcr(panic_ma5)}（5 日均 p90，校準樣本內 78 日達標，約 11%）。",
        f"- 投降日：單日成交量 PCR ≥ {_fmt_pcr(capitulation_day)}（單日 p95，樣本內約 35 日達標，約 5%）"
        f"且同日 VIX ≥ {_fmt_vix(vix_capitulation)}。",
        "- 校準樣本：FinMind TaiwanOptionDaily（TXO），2024-01-02～2026-12-07，共 709 個交易日；"
        "單日成交量 PCR p50=1.00／p90=1.17／p95=1.22／p99=1.30；5 日均 p50=1.00／p90=1.10／p95=1.13。",
        "- CBOE 門檻（0.9／1.0／1.2）不可直接套用：TAIFEX 成交量 PCR 中位數為 1.00，"
        "CBOE 的恐慌區門檻 0.9 低於台指選的中位數。",
        "",
        f"> **{UNVALIDATED_WARNING}**",
        ">",
        "> 三次重挫日實測：2024-08-05（史上最大跌點 −1807，單日 PCR 0.69）、"
        "2025-04-07（對等關稅跌停潮，0.91）、2026-07-29（台股重挫 3600 點，1.00）——"
        "5 日均亦未達恐慌區門檻。樣本內 5 日反彈最強的反而是低 PCR 區間（單日 ≤ 0.75：+4.21%，n=16），"
        "與 CBOE「高 PCR＝恐慌＝底部」的邏輯相反。詳見 `docs/LOW_ZONE_CALIBRATION.md`。",
        "",
        "## Privacy — 持股資料不公開",
        "",
        "- 持股資料僅存於本機／Drive，永不進入 repo、永不上 bridge、永不寫入 llms.txt／llms-full.txt。",
        "- 公開站只含自選股、評分結果與訊號帳本；任何持股數量、成本、損益都不會出現在公開輸出。",
        "",
        "## Red lines",
        "",
        "- `src/radar/engines/` 絕對禁聯網：不 import `requests`／`urllib`／`yfinance`／`openai`，"
        "所有計算 100% 離線確定性、可重現。",
        "- 所有數值指標必須用確定性程式算，絕不交給 LLM；本機 Strata LLM 只做解讀。",
        "- 跨模組資料一律用 `src/radar/schemas.py` 的 Pydantic 模型。",
        "- 缺資料要誠實顯示「資料不足」，絕不編數字。",
        "- 絕不 commit `.env`、API 金鑰、webhook、持股設定檔、`outputs/reports/`、`outputs/audits/`。",
        "- 新邏輯要補測試（品質閘門）；發佈前 pytest 必須全過。",
        "",
        "## Generation",
        "",
        "- 本檔案由 `src/radar/reporters/llms_txt.py` 的 `render_llms_txt()`／`render_llms_full_txt()` 產生，"
        "由 `src/radar/main.py` 在 `index.html` 寫出後呼叫 `write_llms_txt_files()` 寫入 `outputs/reports/`。",
        "- workflow（`.github/workflows/daily_radar.yml`）以 `upload-pages-artifact` 發佈整個 `outputs/reports/` 目錄，"
        "因此 `llms.txt`、`llms-full.txt` 與 `index.html` 一起上 Pages。",
        "- `radar_screener_latest.json`（bridge 匯出，`outputs/exports/`）若存在，會同步複製一份到 `outputs/reports/`，"
        "使 Pages 上的 bridge 連結有效；bridge 內容只有 watchlist，永不含持股。",
        "",
    ]
    return render_llms_txt(
        panic_ma5=panic_ma5,
        capitulation_day=capitulation_day,
        vix_capitulation=vix_capitulation,
    ) + "\n" + "\n".join(detail)


def _atomic_write(path: Path, text: str) -> None:
    """原子寫檔（tmp＋os.replace），與 repo 內報表寫出慣例一致。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def _atomic_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst.with_suffix(dst.suffix + ".tmp")
    tmp_path.write_bytes(src.read_bytes())
    os.replace(tmp_path, dst)


def write_llms_txt_files(
    reports_dir: Path | str,
    *,
    low_zone_thresholds: Optional[tuple[float, float, float]] = None,
    bridge_latest_path: Optional[Path | str] = None,
) -> Mapping[str, Path]:
    """寫出 llms.txt／llms-full.txt 到 reports_dir（隨 Pages 發佈）。

    bridge_latest_path 若指向已存在的 bridge 匯出（outputs/exports/
    radar_screener_latest.json），會同步複製一份到 reports_dir，使 Pages
    上的 bridge 連結有效；不存在時只寫兩個 txt 檔。回傳實際寫出的路徑。
    """
    panic_ma5, capitulation_day, vix_capitulation = (
        low_zone_thresholds
        if low_zone_thresholds is not None
        else (DEFAULT_PANIC_MA5, DEFAULT_CAPITULATION_DAY, DEFAULT_VIX_CAPITULATION)
    )
    reports = Path(reports_dir)
    written: dict[str, Path] = {}
    llms_path = reports / "llms.txt"
    _atomic_write(
        llms_path,
        render_llms_txt(
            panic_ma5=panic_ma5,
            capitulation_day=capitulation_day,
            vix_capitulation=vix_capitulation,
        ),
    )
    written["llms.txt"] = llms_path
    full_path = reports / "llms-full.txt"
    _atomic_write(
        full_path,
        render_llms_full_txt(
            panic_ma5=panic_ma5,
            capitulation_day=capitulation_day,
            vix_capitulation=vix_capitulation,
        ),
    )
    written["llms-full.txt"] = full_path
    if bridge_latest_path is not None:
        bridge_src = Path(bridge_latest_path)
        if bridge_src.is_file():
            bridge_dst = reports / "radar_screener_latest.json"
            _atomic_copy(bridge_src, bridge_dst)
            written["radar_screener_latest.json"] = bridge_dst
    return written
