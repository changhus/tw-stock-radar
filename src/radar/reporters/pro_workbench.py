from __future__ import annotations

PRO_WORKBENCH_CSS = r"""
/* === Wave 1 & Wave 2: 專業 K 線工作台・6 軸雷達・產業星鏈・基本面四圖 === */
.wb-subtabs-bar {
  display: flex; justify-content: space-between; align-items: center; gap: 8px;
  flex-wrap: wrap; background: var(--sub); border: 1px solid var(--border);
  border-radius: 10px; padding: 7px 10px; margin: 8px 0 10px;
}
.wb-tab-group { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.wb-subtabs-bar .btn { padding: 4px 10px; font-size: 14px; }
.wb-toolbar {
  display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
  background: var(--sub); border: 1px solid var(--border);
  border-radius: 9px; padding: 8px 10px; margin-bottom: 8px;
}
.wb-tool-group {
  display: inline-flex; gap: 4px; align-items: center; flex-wrap: wrap;
  padding-right: 8px; border-right: 1px solid var(--border);
}
.wb-tool-group:last-child { border-right: none; padding-right: 0; }
.wb-tool-lbl { font-size: 14px; color: var(--muted); font-weight: 600; margin-right: 2px; }
.wb-toolbar .btn { padding: 3px 8px; font-size: 14.5px; }
.wb-stage {
  background: var(--sub); border: 1px solid var(--border); border-radius: 10px;
  padding: 8px; overflow: hidden;
}
.wb-stage svg { width: 100%; height: auto; max-height: 195px; display: block; }
.wb-pattern-strip {
  display: flex; gap: 6px; flex-wrap: wrap; align-items: center;
  margin-top: 8px; padding: 6px 10px; background: var(--sub);
  border: 1px solid var(--border); border-radius: 8px; font-size: 14px;
}
.wb-pat-pill {
  display: inline-flex; align-items: center; gap: 4px; padding: 2px 7px;
  border-radius: 5px; font-family: var(--font-mono); font-size: 14px;
  border: 1px solid var(--border); background: var(--surface);
}
.wb-pat-pill.bull { color: var(--up); border-color: rgba(248,113,113,0.4); background: var(--up-soft); }
.wb-pat-pill.bear { color: var(--down); border-color: rgba(52,211,153,0.4); background: var(--down-soft); }
.wb-pat-pill.neutral { color: var(--warn); border-color: rgba(251,191,36,0.4); background: var(--warn-soft); }

/* 多維雷達與動能 Grid（零重疊、零破版設計） */
.wb-radar-grid {
  display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px;
}
@media (max-width: 960px) { .wb-radar-grid { grid-template-columns: 1fr; } }
.wb-card {
  background: var(--sub); border: 1px solid var(--border); border-radius: 10px;
  padding: 12px 14px; min-width: 0; overflow: hidden;
}
.wb-card-title {
  display: flex; justify-content: space-between; align-items: center; gap: 8px;
  margin: 0 0 10px; font-size: 15px; font-weight: 700; color: var(--ink);
}
.wb-radar-box { display: flex; align-items: center; justify-content: center; gap: 14px; flex-wrap: wrap; }
.wb-radar-box svg { width: 240px; max-width: 100%; height: auto; display: block; flex-shrink: 0; }
.wb-radar-meta { flex: 1; min-width: 160px; display: flex; flex-direction: column; gap: 6px; }
.wb-grade-badge {
  display: inline-flex; align-items: baseline; gap: 6px; padding: 5px 10px;
  border-radius: 8px; border: 1px solid var(--border); background: var(--surface);
  font-family: var(--font-mono);
}
.wb-grade-badge .g-letter { font-size: 24px; font-weight: 800; line-height: 1; }
.wb-grade-A .g-letter { color: var(--down); }
.wb-grade-B .g-letter { color: var(--accent-hi); }
.wb-grade-C .g-letter { color: var(--warn); }
.wb-grade-D .g-letter { color: var(--up); }

/* 交通號誌四燈 */
.wb-lights-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.wb-light-item {
  display: flex; align-items: center; gap: 10px; padding: 8px 10px;
  border-radius: 8px; background: var(--surface); border: 1px solid var(--border);
  min-width: 0;
}
.wb-lamp {
  width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0;
  box-shadow: 0 0 8px currentColor;
}
.wb-lamp.bull { background: #10b981; color: #10b981; }
.wb-lamp.neutral { background: #f59e0b; color: #f59e0b; }
.wb-lamp.warn { background: #ef4444; color: #ef4444; }
.wb-light-txt { min-width: 0; }
.wb-light-txt .lt-lbl { font-size: 14px; color: var(--muted); }
.wb-light-txt .lt-val { font-size: 14px; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

/* 20 日多空量能條 */
.wb-energy-track {
  height: 16px; border-radius: 999px; overflow: hidden; display: flex;
  background: var(--surface); border: 1px solid var(--border); margin: 8px 0;
}
.wb-energy-bull { background: var(--up); height: 100%; transition: width .25s ease; }
.wb-energy-bear { background: var(--down); height: 100%; transition: width .25s ease; }

/* 四圓環健康度（固定寬高、文字置於圓環下方，杜絕重疊破版） */
.wb-donut-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
@media (max-width: 720px) { .wb-donut-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.wb-donut-cell {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding: 8px 4px; border-radius: 8px; background: var(--surface); border: 1px solid var(--border);
  text-align: center;
}
.wb-donut-cell svg { width: 68px; height: 68px; display: block; }
.wb-donut-lbl { font-size: 14px; color: var(--muted); margin-top: 4px; line-height: 1.25; }

/* 籌碼熱區分布 */
.wb-heat-list { display: flex; flex-direction: column; gap: 6px; }
.wb-heat-row { display: grid; grid-template-columns: 148px 1fr 48px; gap: 8px; align-items: center; font-size: 14px; }
.wb-heat-bar-bg { height: 11px; border-radius: 999px; background: var(--surface); overflow: hidden; border: 1px solid var(--border); }
.wb-heat-bar-fill { height: 100%; border-radius: 999px; }

/* 產業星鏈圖（Wave 2） */
.wb-starlink-grid { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(260px, 1fr); gap: 12px; }
@media (max-width: 980px) { .wb-starlink-grid { grid-template-columns: 1fr; } }
.wb-star-svg-box {
  background: radial-gradient(circle at 50% 50%, rgba(59,130,246,0.12), rgba(15,23,42,0.88) 78%);
  border: 1px solid var(--border); border-radius: 10px; padding: 6px; overflow: hidden;
}
:root[data-theme="light"] .wb-star-svg-box {
  background: radial-gradient(circle at 50% 50%, rgba(37,99,235,0.08), #0f172a 86%);
}
.wb-star-node { cursor: pointer; }
.wb-star-node:hover circle { stroke-width: 2.6; filter: brightness(1.15); }
.wb-peer-table-wrap { max-height: 270px; overflow-y: auto; border: 1px solid var(--border); border-radius: 8px; }
.wb-peer-table-wrap table { font-size: 14.5px; }
.wb-peer-row { cursor: pointer; }
.wb-peer-row:hover { background: var(--accent-soft); }
.wb-peer-row.is-self { background: var(--warn-soft); font-weight: 700; }

/* 基本面四圖（Wave 2） */
.wb-fund-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
@media (max-width: 980px) { .wb-fund-grid { grid-template-columns: 1fr; } }
.wb-fund-svg { width: 100%; height: auto; display: block; border-radius: 6px; background: var(--surface); border: 1px solid var(--border); }
.wb-fund-foot { font-size: 14px; color: var(--muted); margin-top: 6px; line-height: 1.45; }

/* 萬次模擬・進場前風控工作台 (day-trader-skill 深度整合) */
.tm-ctrl-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-bottom: 10px; background: var(--sub); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
@media (max-width: 960px) { .tm-ctrl-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.tm-fld { display: flex; flex-direction: column; gap: 3px; font-size: 14px; color: var(--muted); }
.tm-fld input, .tm-fld select { padding: 5px 8px; font-size: 14.5px; border-radius: 6px; }
.tm-kpi-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; margin-bottom: 10px; }
@media (max-width: 1100px) { .tm-kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 640px) { .tm-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.tm-kpi { background: var(--sub); border: 1px solid var(--border); border-radius: 9px; padding: 9px 10px; min-width: 0; }
.tm-kpi .lbl { font-size: 13.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tm-kpi .val { font-size: 18px; font-weight: 800; font-family: var(--font-mono); margin-top: 2px; }
.tm-kpi .sub { font-size: 13.5px; color: var(--muted); margin-top: 2px; }
.tm-verdict-box { padding: 10px 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--sub); margin-bottom: 10px; font-size: 14.5px; line-height: 1.5; }
.tm-verdict-box.bull { border-color: rgba(248,113,113,0.45); background: var(--up-soft); }
.tm-verdict-box.bear { border-color: rgba(52,211,153,0.45); background: var(--down-soft); }
.tm-verdict-box.neutral { border-color: rgba(251,191,36,0.45); background: var(--warn-soft); }
.tm-charts-grid { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: 12px; margin-bottom: 10px; }
@media (max-width: 980px) { .tm-charts-grid { grid-template-columns: 1fr; } }
.tm-bottom-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
@media (max-width: 980px) { .tm-bottom-grid { grid-template-columns: 1fr; } }
.tm-gate-badge { display: inline-flex; align-items: center; gap: 4px; padding: 2px 9px; border-radius: 999px; font-weight: 800; font-size: 14px; font-family: var(--font-mono); }
.tm-gate-PASS { background: rgba(16,185,129,0.18); color: #10b981; border: 1px solid rgba(16,185,129,0.5); }
.tm-gate-WARN { background: rgba(245,158,11,0.18); color: #f59e0b; border: 1px solid rgba(245,158,11,0.5); }
.tm-gate-BLOCK { background: rgba(239,68,68,0.18); color: #ef4444; border: 1px solid rgba(239,68,68,0.55); }
.tm-check-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 5px 0; border-bottom: 1px solid var(--border); font-size: 14px; }
.tm-check-row:last-child { border-bottom: none; }
.tm-setup-strip { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-bottom: 8px; }
"""


def render_workbench_subtabs_and_panes() -> tuple[str, str]:
    """Return (subtabs_bar_html, four_new_workbench_panes_html) for injection inside #split-right-pane."""
    subtabs_html = """
    <div class="wb-subtabs-bar no-print" id="wb-subtabs">
      <div class="wb-tab-group">
        <button type="button" class="btn primary" data-wb-tab="basic">📊 綜合看盤與籌碼</button>
        <button type="button" class="btn" data-wb-tab="lab">🛠️ K線工作台</button>
        <button type="button" class="btn" data-wb-tab="radar">🧭 多維雷達與動能</button>
        <button type="button" class="btn" data-wb-tab="starlink">⭐ 產業星鏈</button>
        <button type="button" class="btn" data-wb-tab="fundamental">💰 基本面四圖</button>
        <button type="button" class="btn" data-wb-tab="timemachine" title="萬次歷史K棒重抽樣模擬、5大形態、歷史回放與台股進場前風控倉位精算">⏱️ 萬次模擬・風控</button>
      </div>
      <div class="wb-tab-group">
        <button type="button" class="btn" id="wb-export-csv-btn" title="下載目前個股 250 日價量與法人明細 CSV">⬇️ CSV</button>
        <button type="button" class="btn" id="wb-export-png-btn" title="將目前工作台圖表匯出成 PNG 圖片">🖼️ PNG</button>
      </div>
    </div>
    """

    panes_html = """
    <div id="wb-pane-lab" style="display:none;">
      <div class="wb-toolbar no-print">
        <div class="wb-tool-group" id="wb-period-btns">
          <span class="wb-tool-lbl">週期</span>
          <button type="button" class="btn primary" data-wb-period="D">日K</button>
          <button type="button" class="btn" data-wb-period="W">週K</button>
          <button type="button" class="btn" data-wb-period="M">月K</button>
        </div>
        <div class="wb-tool-group" id="wb-range-btns">
          <span class="wb-tool-lbl">範圍</span>
          <button type="button" class="btn" data-wb-range="60">60根</button>
          <button type="button" class="btn primary" data-wb-range="120">120根</button>
          <button type="button" class="btn" data-wb-range="250">250根</button>
        </div>
        <div class="wb-tool-group" id="wb-overlay-btns">
          <span class="wb-tool-lbl">疊圖</span>
          <button type="button" class="btn primary" data-wb-ov="ma">均線</button>
          <button type="button" class="btn primary" data-wb-ov="bb">布林通道</button>
          <button type="button" class="btn primary" data-wb-ov="vwap">20日VWAP</button>
          <button type="button" class="btn primary" data-wb-ov="pat">型態辨識</button>
        </div>
        <div class="wb-tool-group" id="wb-subind-btns">
          <span class="wb-tool-lbl">副圖</span>
          <button type="button" class="btn primary" data-wb-sub="atr">ATR</button>
          <button type="button" class="btn" data-wb-sub="obv">OBV</button>
          <button type="button" class="btn" data-wb-sub="dmi">DMI</button>
          <button type="button" class="btn" data-wb-sub="bias">乖離率</button>
          <button type="button" class="btn" data-wb-sub="macd">MACD</button>
        </div>
      </div>
      <div class="wb-toolbar no-print">
        <div class="wb-tool-group" id="wb-draw-btns">
          <span class="wb-tool-lbl">畫線工具</span>
          <button type="button" class="btn primary" data-wb-tool="pan" title="滑鼠瀏覽與十字游標">🖱️ 瀏覽</button>
          <button type="button" class="btn" data-wb-tool="trend" title="依序點擊 K 線圖兩點繪製趨勢線（自動記憶）">╱ 趨勢線</button>
          <button type="button" class="btn" data-wb-tool="hline" title="點擊 K 線圖任一價位繪製水平支撐／壓力線">━ 水平線</button>
          <button type="button" class="btn" data-wb-tool="fib" title="依序點擊波段高點與低點繪製費波那契回撤">≡ 費波那契</button>
          <button type="button" class="btn" id="wb-draw-undo-btn" title="復原上一條畫線">↩️ 復原</button>
          <button type="button" class="btn danger" id="wb-draw-clear-btn" title="清除本檔個股目前週期的全部畫線">🗑️ 清除</button>
        </div>
        <span class="small dim" id="wb-draw-hint">畫線將依股票代號自動存於本機瀏覽器</span>
      </div>
      <div class="split-hover-bar mono small" id="wb-lab-hover">移動滑鼠至 K 線工作台檢視開高低收、布林通道、20日 VWAP 與副圖指標</div>
      <div class="wb-stage" id="wb-lab-main-stage"></div>
      <div class="wb-stage" id="wb-lab-sub-stage" style="margin-top:8px;"></div>
      <div class="wb-pattern-strip" id="wb-lab-pattern-strip"></div>
      <div class="wb-blade-strip" id="wb-lab-blade-strip" style="margin-top:8px;"></div>
    </div>

    <div id="wb-pane-radar" style="display:none;">
      <div class="wb-radar-grid" id="wb-radar-content"></div>
    </div>

    <div id="wb-pane-starlink" style="display:none;">
      <div class="wb-toolbar no-print" style="justify-content:space-between;">
        <div class="wb-tool-group" id="wb-star-tf-btns">
          <span class="wb-tool-lbl">⭐ 產業星鏈週期</span>
          <button type="button" class="btn primary" data-star-tf="1d">今日</button>
          <button type="button" class="btn" data-star-tf="20d">20日 (含相關係數)</button>
          <button type="button" class="btn" data-star-tf="60d">60日 (含相關係數)</button>
        </div>
        <div class="wb-tool-group">
          <span class="small dim" id="wb-star-status">點擊星鏈任一同業節點可快速切換檢視</span>
          <button type="button" class="btn" id="wb-star-sync-btn" title="從官方 FinMind 補抓同業 60 日報酬與相關係數">↻ 計算同業相關</button>
        </div>
      </div>
      <div class="wb-starlink-grid" id="wb-starlink-content"></div>
    </div>

    <div id="wb-pane-fundamental" style="display:none;">
      <div class="wb-toolbar no-print" style="justify-content:space-between;">
        <div class="small" id="wb-fund-status">💰 基本面四圖（24個月營收 · 近5年PE/PB河流圖 · 歷年股利殖利率 · 近1年外資持股比）</div>
        <button type="button" class="btn" id="wb-fund-refresh-btn">↻ 重新抓取官方基本面</button>
      </div>
      <div class="wb-fund-grid" id="wb-fund-content"></div>
    </div>

    <div id="wb-pane-timemachine" style="display:none;">
      <div class="wb-toolbar no-print" style="justify-content:space-between;">
        <div class="small"><b>⏱️ 萬次模擬・進場前風控工作台</b> <span class="dim">（從個股自身近一年真實日K重抽樣 10,000 次 · 停損優先保守原則 · 固定種子可重現）</span></div>
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          <button type="button" class="btn" id="tm-reset-btn" title="恢復為系統建議之進場／防守停損／目標價">↺ 恢復建議價位</button>
          <button type="button" class="btn primary" id="tm-run-btn">⚡ 重新執行萬次模擬 (10,000次)</button>
        </div>
      </div>
      <div class="tm-ctrl-grid no-print" id="tm-controls">
        <label class="tm-fld">進場價 (NT$)
          <input type="number" id="tm-in-entry" step="0.05" />
        </label>
        <label class="tm-fld">停損規則
          <select id="tm-in-stop-rule">
            <option value="default">預設防守停損位</option>
            <option value="atr15">1.5 × ATR14</option>
            <option value="atr20">2.0 × ATR14</option>
            <option value="pct5">固定 -5% 停損</option>
            <option value="pct8">固定 -8% 停損</option>
            <option value="custom">自訂停損價</option>
          </select>
        </label>
        <label class="tm-fld">停損價 (NT$)
          <input type="number" id="tm-in-stop" step="0.05" />
        </label>
        <label class="tm-fld">目標倍數 / 目標價
          <div style="display:flex;gap:4px;">
            <select id="tm-in-target-rule" style="width:46%;">
              <option value="default">預設目標</option>
              <option value="1R">1R</option>
              <option value="1.5R">1.5R</option>
              <option value="2R">2R</option>
              <option value="3R">3R</option>
              <option value="custom">自訂</option>
            </select>
            <input type="number" id="tm-in-target" step="0.05" style="width:54%;" />
          </div>
        </label>
        <label class="tm-fld">模擬持有天數 (交易日)
          <select id="tm-in-horizon">
            <option value="5">5 個交易日 (1週)</option>
            <option value="10" selected>10 個交易日 (2週)</option>
            <option value="20">20 個交易日 (1個月)</option>
          </select>
        </label>
        <label class="tm-fld">帳戶總資金 (NT$)
          <input type="number" id="tm-in-budget" value="500000" step="50000" min="10000" />
        </label>
        <label class="tm-fld">單筆最大容許虧損 (NT$)
          <input type="number" id="tm-in-maxloss" value="10000" step="1000" min="500" />
        </label>
        <label class="tm-fld">單檔上限(%) / 最低風報比
          <div style="display:flex;gap:4px;">
            <input type="number" id="tm-in-maxpos" value="25" step="5" min="5" max="100" style="width:50%;" title="單檔最高佔總資金百分比" />
            <input type="number" id="tm-in-minrr" value="1.5" step="0.1" min="0.5" max="5" style="width:50%;" title="風控閘門最低風報比門檻" />
          </div>
        </label>
      </div>
      <div id="wb-tm-content"></div>
    </div>
    """
    return subtabs_html, panes_html


PRO_WORKBENCH_JS = r"""
  // ======================== Wave 1 & 2: 專業 K 線工作台・多維雷達・產業星鏈・基本面四圖 ========================
  var LS_DRAWINGS_KEY = "tw_stock_radar_drawings_v1";
  var LS_FUND_CACHE_KEY = "tw_stock_radar_fund_v1";
  var LS_PEER_CORR_KEY = "tw_stock_radar_peer_corr_v1";

  var wbActiveTab = "basic";
  var wbLabPeriod = "D";
  var wbLabRange = 120;
  var wbLabOverlays = { ma: true, bb: true, vwap: true, pat: true };
  var wbLabSubInd = "atr";
  var wbDrawTool = "pan";
  var wbPendingPt = null;
  var wbStarTf = "1d";
  var wbPeerCache = {};
  var wbFundInFlight = {};

  function wbNum(v, defVal) {
    var n = Number(v);
    return (v !== null && v !== undefined && v !== "" && isFinite(n)) ? n : (defVal === undefined ? 0 : defVal);
  }
  function wbClamp(v, lo, hi) {
    var n = wbNum(v, lo);
    return Math.max(lo, Math.min(hi, n));
  }
  function wbMedian(arr) {
    var clean = (arr || []).filter(function(x) { return x !== null && x !== undefined && isFinite(Number(x)); }).map(Number).sort(function(a, b) { return a - b; });
    if (!clean.length) return null;
    var mid = Math.floor(clean.length / 2);
    return (clean.length % 2) ? clean[mid] : ((clean[mid - 1] + clean[mid]) / 2);
  }
  function wbPercentile(sortedArr, p) {
    if (!sortedArr.length) return null;
    var idx = (sortedArr.length - 1) * (p / 100);
    var lo = Math.floor(idx), hi = Math.ceil(idx);
    if (lo === hi) return sortedArr[lo];
    return sortedArr[lo] + (sortedArr[hi] - sortedArr[lo]) * (idx - lo);
  }

  // --- 1. 確定性技術指標與型態運算（與 Python chart_analytics.py 100% 一致） ---
  function wbIsoWeekKey(isoStr) {
    var parts = String(isoStr || "").slice(0, 10).split("-");
    if (parts.length !== 3) return String(isoStr || "").slice(0, 7);
    var d = new Date(Date.UTC(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1, parseInt(parts[2], 10)));
    if (isNaN(d.getTime())) return String(isoStr || "").slice(0, 7);
    var dayNum = d.getUTCDay() || 7;
    d.setUTCDate(d.getUTCDate() + 4 - dayNum);
    var yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
    var wk = Math.ceil((((d - yearStart) / 86400000) + 1) / 7);
    return d.getUTCFullYear() + "-W" + (wk < 10 ? "0" : "") + wk;
  }

  function wbResampleOhlcv(ohlc, dates, vols, period) {
    var n = Math.min((ohlc || []).length, (dates || []).length);
    if (!n) return { ohlc: [], dates: [], vols: [] };
    if (period === "D") {
      return {
        ohlc: ohlc.slice(0, n),
        dates: dates.slice(0, n),
        vols: (vols || []).slice(0, n)
      };
    }
    var outO = [], outD = [], outV = [];
    var curKey = null, curBar = null, curVol = 0, curDt = "";
    for (var i = 0; i < n; i++) {
      var dt = String(dates[i] || "").slice(0, 10);
      var key = (period === "W") ? wbIsoWeekKey(dt) : dt.slice(0, 7);
      var b = ohlc[i];
      var o = wbNum(b[0]), h = wbNum(b[1]), l = wbNum(b[2]), c = wbNum(b[3]);
      var v = Math.max(0, wbNum(vols && vols[i], 0));
      if (key !== curKey) {
        if (curBar) { outO.push(curBar); outD.push(curDt); outV.push(Math.round(curVol)); }
        curKey = key; curBar = [o, h, l, c]; curVol = v; curDt = dt;
      } else {
        curBar[1] = Math.max(curBar[1], h);
        curBar[2] = Math.min(curBar[2], l);
        curBar[3] = c;
        curVol += v;
        curDt = dt;
      }
    }
    if (curBar) { outO.push(curBar); outD.push(curDt); outV.push(Math.round(curVol)); }
    return { ohlc: outO, dates: outD, vols: outV };
  }

  function wbCalcBollinger(closes, win, mult) {
    var n = closes.length, w = win || 20, k = mult || 2;
    var mid = [], up = [], dn = [];
    for (var i = 0; i < n; i++) {
      if (i < w - 1) { mid.push(null); up.push(null); dn.push(null); continue; }
      var sum = 0;
      for (var j = i - w + 1; j <= i; j++) sum += closes[j];
      var mean = sum / w, vSum = 0;
      for (var j2 = i - w + 1; j2 <= i; j2++) vSum += Math.pow(closes[j2] - mean, 2);
      var sd = Math.sqrt(Math.max(0, vSum / w));
      mid.push(mean); up.push(mean + k * sd); dn.push(mean - k * sd);
    }
    return { mid: mid, up: up, dn: dn };
  }

  function wbCalcVwap(ohlc, vols, win) {
    var n = ohlc.length, w = win || 20, out = [];
    for (var i = 0; i < n; i++) {
      var st = Math.max(0, i - w + 1), pv = 0, vs = 0, tpSum = 0, cnt = 0;
      for (var j = st; j <= i; j++) {
        var tp = (wbNum(ohlc[j][1]) + wbNum(ohlc[j][2]) + wbNum(ohlc[j][3])) / 3;
        var v = Math.max(0, wbNum(vols && vols[j], 0));
        pv += tp * v; vs += v; tpSum += tp; cnt++;
      }
      out.push(vs > 0 ? (pv / vs) : (cnt > 0 ? tpSum / cnt : wbNum(ohlc[i][3])));
    }
    return out;
  }

  function wbCalcAtr(ohlc, period) {
    var n = ohlc.length, p = period || 14, trs = [], out = new Array(n).fill(null);
    if (!n) return out;
    for (var i = 0; i < n; i++) {
      var h = wbNum(ohlc[i][1]), l = wbNum(ohlc[i][2]);
      if (i === 0) trs.push(Math.max(0, h - l));
      else {
        var pc = wbNum(ohlc[i - 1][3]);
        trs.push(Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc)));
      }
    }
    if (n < p) {
      var s0 = 0;
      for (var j = 0; j < n; j++) { s0 += trs[j]; out[j] = s0 / (j + 1); }
      return out;
    }
    var sum = 0;
    for (var k = 0; k < p; k++) sum += trs[k];
    var atr = sum / p;
    out[p - 1] = atr;
    for (var m = p; m < n; m++) {
      atr = ((atr * (p - 1)) + trs[m]) / p;
      out[m] = atr;
    }
    return out;
  }

  function wbCalcObv(ohlc, vols) {
    var n = ohlc.length, out = [];
    if (!n) return out;
    out.push(0);
    for (var i = 1; i < n; i++) {
      var c = wbNum(ohlc[i][3]), pc = wbNum(ohlc[i - 1][3]);
      var v = Math.max(0, wbNum(vols && vols[i], 0));
      if (c > pc) out.push(out[i - 1] + v);
      else if (c < pc) out.push(out[i - 1] - v);
      else out.push(out[i - 1]);
    }
    return out;
  }

  function wbCalcDmi(ohlc, period) {
    var n = ohlc.length, p = period || 14;
    var pdi = new Array(n).fill(null), mdi = new Array(n).fill(null), adx = new Array(n).fill(null);
    if (n < p + 1) return { pdi: pdi, mdi: mdi, adx: adx };
    var tr = new Array(n).fill(0), pdm = new Array(n).fill(0), mdm = new Array(n).fill(0);
    for (var i = 1; i < n; i++) {
      var h = wbNum(ohlc[i][1]), l = wbNum(ohlc[i][2]);
      var ph = wbNum(ohlc[i - 1][1]), pl = wbNum(ohlc[i - 1][2]), pc = wbNum(ohlc[i - 1][3]);
      tr[i] = Math.max(h - l, Math.abs(h - pc), Math.abs(l - pc));
      var upM = h - ph, dnM = pl - l;
      pdm[i] = (upM > dnM && upM > 0) ? upM : 0;
      mdm[i] = (dnM > upM && dnM > 0) ? dnM : 0;
    }
    var smTr = 0, smP = 0, smM = 0;
    for (var k = 1; k <= p; k++) { smTr += tr[k]; smP += pdm[k]; smM += mdm[k]; }
    var dxs = [];
    for (var j = p; j < n; j++) {
      if (j > p) {
        smTr = smTr - (smTr / p) + tr[j];
        smP = smP - (smP / p) + pdm[j];
        smM = smM - (smM / p) + mdm[j];
      }
      var pi = smTr > 1e-9 ? (100 * smP / smTr) : 0;
      var mi = smTr > 1e-9 ? (100 * smM / smTr) : 0;
      pdi[j] = pi; mdi[j] = mi;
      var dx = (pi + mi) > 1e-9 ? (100 * Math.abs(pi - mi) / (pi + mi)) : 0;
      dxs.push(dx);
      if (dxs.length === p) {
        var ds = 0; dxs.forEach(function(v) { ds += v; });
        adx[j] = ds / p;
      } else if (dxs.length > p) {
        var prevA = adx[j - 1] !== null ? adx[j - 1] : dx;
        adx[j] = ((prevA * (p - 1)) + dx) / p;
      }
    }
    return { pdi: pdi, mdi: mdi, adx: adx };
  }

  function wbCalcBias(closes, win) {
    var n = closes.length, w = win || 20, out = [];
    for (var i = 0; i < n; i++) {
      if (i < w - 1) { out.push(null); continue; }
      var s = 0;
      for (var j = i - w + 1; j <= i; j++) s += closes[j];
      var ma = s / w;
      out.push(ma > 1e-9 ? ((closes[i] - ma) / ma) * 100 : 0);
    }
    return out;
  }

  function wbDetectPatterns(ohlc, dates) {
    var n = Math.min(ohlc.length, dates.length), pats = [];
    if (n < 3) return pats;
    for (var i = 0; i < n; i++) {
      var o = wbNum(ohlc[i][0]), h = wbNum(ohlc[i][1]), l = wbNum(ohlc[i][2]), c = wbNum(ohlc[i][3]);
      var rng = h - l, body = Math.abs(c - o);
      if (rng > 0 && body <= rng * 0.12 && (h - Math.max(o, c)) >= rng * 0.25 && (Math.min(o, c) - l) >= rng * 0.25) {
        pats.push({ idx: i, date: dates[i], type: "doji", label: "十字星", bias: "neutral", price: h });
      }
      if (i >= 1) {
        var po = wbNum(ohlc[i - 1][0]), pc = wbNum(ohlc[i - 1][3]), pBody = Math.abs(pc - po);
        if (pc < po && c > o && o <= pc * 1.002 && c >= po * 0.998 && body > Math.max(pBody * 1.1, rng * 0.45)) {
          pats.push({ idx: i, date: dates[i], type: "bull_engulf", label: "多頭吞噬", bias: "bull", price: l });
        } else if (pc > po && c < o && o >= pc * 0.998 && c <= po * 1.002 && body > Math.max(pBody * 1.1, rng * 0.45)) {
          pats.push({ idx: i, date: dates[i], type: "bear_engulf", label: "空頭吞噬", bias: "bear", price: h });
        }
      }
    }
    var k = 3, pivL = [];
    for (var p = k; p < n - k; p++) {
      var lv = wbNum(ohlc[p][2]), isMin = true;
      for (var q = p - k; q <= p + k; q++) { if (q !== p && wbNum(ohlc[q][2]) < lv) { isMin = false; break; } }
      if (isMin) pivL.push([p, lv]);
    }
    var lastC = wbNum(ohlc[n - 1][3]);
    var foundW = false;
    for (var a = pivL.length - 1; a >= 1 && !foundW; a--) {
      for (var b = a - 1; b >= 0; b--) {
        var i1 = pivL[b][0], l1 = pivL[b][1], i2 = pivL[a][0], l2 = pivL[a][1];
        if (i2 - i1 < 5 || i2 - i1 > 48) continue;
        var avgL = (l1 + l2) / 2;
        if (avgL <= 0 || Math.abs(l1 - l2) / avgL > 0.045) continue;
        var neck = 0;
        for (var m = i1; m <= i2; m++) neck = Math.max(neck, wbNum(ohlc[m][1]));
        if ((neck - avgL) / avgL < 0.035) continue;
        pats.push({
          idx: i2, date: dates[i2], type: "w_bottom",
          label: lastC >= neck * 0.995 ? "W底・已過頸線" : "W底・成形中",
          bias: "bull", price: l2, neckline: neck, startIdx: i1, endIdx: i2
        });
        foundW = true;
        break;
      }
    }
    if (pivL.length >= 3) {
      for (var a2 = pivL.length - 1; a2 >= 2; a2--) {
        var i3 = pivL[a2][0], rSh = pivL[a2][1];
        var ih = pivL[a2 - 1][0], hd = pivL[a2 - 1][1];
        var i0 = pivL[a2 - 2][0], lSh = pivL[a2 - 2][1];
        if (i3 - i0 < 10 || i3 - i0 > 85) continue;
        var shAvg = (lSh + rSh) / 2;
        if (shAvg <= 0 || Math.abs(lSh - rSh) / shAvg > 0.06 || hd >= Math.min(lSh, rSh) * 0.97) continue;
        var pk1 = 0, pk2 = 0;
        for (var m1 = i0; m1 <= ih; m1++) pk1 = Math.max(pk1, wbNum(ohlc[m1][1]));
        for (var m2 = ih; m2 <= i3; m2++) pk2 = Math.max(pk2, wbNum(ohlc[m2][1]));
        var nk = (pk1 + pk2) / 2;
        pats.push({
          idx: ih, date: dates[ih], type: "hs_bottom",
          label: lastC >= nk * 0.995 ? "頭肩底・已過頸線" : "頭肩底・成形中",
          bias: "bull", price: hd, neckline: nk, startIdx: i0, endIdx: i3
        });
        break;
      }
    }
    return pats;
  }

  // --- 2. 畫線持久化 (localStorage) ---
  function wbLoadDrawingsMap() {
    try {
      var o = JSON.parse(localStorage.getItem(LS_DRAWINGS_KEY) || "{}");
      return (o && typeof o === "object") ? o : {};
    } catch (e) { return {}; }
  }
  function wbSaveDrawingsList(key, arr) {
    try {
      var m = wbLoadDrawingsMap();
      if (arr && arr.length) m[key] = arr;
      else delete m[key];
      localStorage.setItem(LS_DRAWINGS_KEY, JSON.stringify(m));
    } catch (e) {}
  }
  function wbGetDrawings(code, period) {
    var m = wbLoadDrawingsMap();
    var k = String(code || "").toUpperCase() + ":" + (period || "D");
    return Array.isArray(m[k]) ? m[k] : [];
  }

  // --- 3. Tab 1: 🛠️ K線工作台 ---
  function renderWbLab(code) {
    var mainStage = document.getElementById("wb-lab-main-stage");
    var subStage = document.getElementById("wb-lab-sub-stage");
    var hoverBar = document.getElementById("wb-lab-hover");
    var patStrip = document.getElementById("wb-lab-pattern-strip");
    if (!mainStage || !STOCK_SERIES || !STOCK_SERIES[code]) return;
    var p = STOCK_SERIES[code];
    // 三刀流（60 分 K）面板：張飛藍／關羽綠／劉備橘；資料來自 STOCK_SERIES[code].tech_60m（伺服器端注入）
    // 波波操徽章：資料來自 STOCK_SERIES[code].bobo_cao（伺服器端三層閘門確定性計算），與三刀流並列。
    var bladeStrip = document.getElementById("wb-lab-blade-strip");
    if (bladeStrip) {
      var t60 = p.tech_60m || null;
      var boboHtml = "";
      if (p.bobo_cao && p.bobo_cao.tagged) {
        var boboTip = Array.isArray(p.bobo_cao.reasons) ? p.bobo_cao.reasons.join("；") : "波波操：市場／季節／個股三層閘門皆通過";
        boboHtml = ' <span class="badge ok" title="' + escHtml(boboTip) + '">🌊 波波操</span>';
      }
      if (t60) {
        var fNum60 = function(v) { return (v === null || v === undefined) ? "–" : Number(v).toFixed(2); };
        var fCls60 = (t60.formation === "多方排列") ? "ok" : (t60.formation === "空方排列" ? "bad" : (t60.formation === "糾結" ? "accent" : ""));
        bladeStrip.innerHTML =
          '<div class="small mono" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">' +
          '<span class="badge ' + fCls60 + '">三刀流（60分K）· ' + escHtml(t60.formation || "資料不足") + '</span>' +
          boboHtml +
          '<span>張飛 <b style="color:#3B82F6;">' + fNum60(t60.ma20) + '</b></span>' +
          '<span>關羽 <b style="color:#22C55E;">' + fNum60(t60.ma60) + '</b></span>' +
          '<span>劉備 <b style="color:#F59E0B;">' + fNum60(t60.ma240) + '</b></span>' +
          '<span class="dim">' + escHtml(t60.last_bar || "") + ' · ' + Number(t60.bars_count || 0) + '根 · 240MA ≈ 季線</span>' +
          (t60.reclaimed_ma240 ? '<span class="badge ok">收復小橘</span>' : '') +
          (t60.broke_ma60 ? '<span class="badge bad">跌破小綠</span>' : '') +
          '</div>';
      } else {
        bladeStrip.innerHTML = '<div class="small dim mono">三刀流（60分K）：資料不足</div>' + (boboHtml ? '<div class="small mono" style="margin-top:4px;">' + boboHtml + '</div>' : '');
      }
    }
    var rs = wbResampleOhlcv(p.ohlc || [], p.dates || [], p.vols || [], wbLabPeriod);
    if (!rs.ohlc.length) {
      mainStage.innerHTML = '<div class="small dim" style="padding:18px;text-align:center;">尚無足夠 K 線資料</div>';
      if (subStage) subStage.innerHTML = "";
      return;
    }

    var allO = rs.ohlc, allD = rs.dates, allV = rs.vols;
    var allC = allO.map(function(b) { return wbNum(b[3]); });
    var ma5All = calcSma(allC, 5), ma10All = calcSma(allC, 10), ma20All = calcSma(allC, 20), ma60All = calcSma(allC, 60);
    var bbAll = wbCalcBollinger(allC, 20, 2);
    var vwapAll = wbCalcVwap(allO, allV, 20);
    var atrAll = wbCalcAtr(allO, 14);
    var obvAll = wbCalcObv(allO, allV);
    var dmiAll = wbCalcDmi(allO, 14);
    var biasAll = wbCalcBias(allC, 20);
    var macdAll = (typeof computeMacdSeriesJs === "function") ? computeMacdSeriesJs(allC) : [];

    var startIdx = Math.max(0, allO.length - wbLabRange);
    var ohlc = allO.slice(startIdx), dates = allD.slice(startIdx), vols = allV.slice(startIdx);
    var ma5 = ma5All.slice(startIdx), ma10 = ma10All.slice(startIdx), ma20 = ma20All.slice(startIdx), ma60 = ma60All.slice(startIdx);
    var bbUp = bbAll.up.slice(startIdx), bbMid = bbAll.mid.slice(startIdx), bbDn = bbAll.dn.slice(startIdx);
    var vwap = vwapAll.slice(startIdx);
    var pats = wbLabOverlays.pat ? wbDetectPatterns(ohlc, dates) : [];

    var W = 980, H = 160, padL = 14, padT = 16, padB = 18, axisW = 64;
    var plotW = W - padL - axisW, plotH = H - padT - padB;
    var lo = ohlc[0][2], hi = ohlc[0][1];
    for (var i = 0; i < ohlc.length; i++) {
      lo = Math.min(lo, wbNum(ohlc[i][2]));
      hi = Math.max(hi, wbNum(ohlc[i][1]));
      if (wbLabOverlays.bb) {
        if (bbUp[i] !== null) hi = Math.max(hi, bbUp[i]);
        if (bbDn[i] !== null) lo = Math.min(lo, bbDn[i]);
      }
    }
    var padSpan = Math.max((hi - lo) * 0.08, hi * 0.006, 0.1);
    lo -= padSpan; hi += padSpan;
    var span = Math.max(hi - lo, 1e-4);
    var yOf = function(v) { return padT + (1 - (v - lo) / span) * plotH; };
    var pOfY = function(y) { return lo + (1 - (y - padT) / plotH) * span; };
    var step = plotW / Math.max(ohlc.length, 1);
    var bw = Math.max(2, Math.min(20, step * 0.56));
    var xOfIdx = function(idx) { return padL + (idx + 0.5) * step; };

    var parts = [];
    // Grid + Price Axis
    for (var g = 0; g <= 4; g++) {
      var gv = lo + (span * g / 4), gy = yOf(gv);
      parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + gy.toFixed(1) + '" y2="' + gy.toFixed(1) + '" stroke="rgba(148,163,184,0.16)" stroke-width="1"/>');
      parts.push('<text x="' + (padL + plotW + 6) + '" y="' + (gy + 4).toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + gv.toFixed(2) + '</text>');
    }

    // Bollinger Band Fill & Lines
    if (wbLabOverlays.bb) {
      var upPts = [], dnPts = [], midPts = [];
      for (var bi = 0; bi < ohlc.length; bi++) {
        if (bbUp[bi] !== null && bbDn[bi] !== null) {
          var bx = xOfIdx(bi).toFixed(1);
          upPts.push(bx + "," + yOf(bbUp[bi]).toFixed(1));
          dnPts.unshift(bx + "," + yOf(bbDn[bi]).toFixed(1));
          midPts.push(bx + "," + yOf(bbMid[bi]).toFixed(1));
        }
      }
      if (upPts.length >= 2) {
        parts.push('<polygon points="' + upPts.join(" ") + " " + dnPts.join(" ") + '" fill="#f59e0b" fill-opacity="0.08"/>');
        parts.push('<polyline fill="none" stroke="#f59e0b" stroke-width="1.1" stroke-dasharray="4,3" points="' + upPts.join(" ") + '"/>');
        parts.push('<polyline fill="none" stroke="#f59e0b" stroke-width="1.1" stroke-dasharray="4,3" points="' + dnPts.slice().reverse().join(" ") + '"/>');
      }
    }

    // Candlesticks
    for (var ci = 0; ci < ohlc.length; ci++) {
      var bar = ohlc[ci], cx = xOfIdx(ci);
      var col = bar[3] >= bar[0] ? "var(--up)" : "var(--down)";
      var yT = yOf(Math.max(bar[0], bar[3])), yB = yOf(Math.min(bar[0], bar[3]));
      parts.push('<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + yOf(bar[1]).toFixed(1) + '" y2="' + yOf(bar[2]).toFixed(1) + '" stroke="' + col + '" stroke-width="1.2"/>');
      parts.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + yT.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(1.8, yB - yT).toFixed(1) + '" fill="' + col + '" rx="0.6"/>');
    }

    function drawLine(arr, color, width, dash) {
      var pts = [];
      for (var k = 0; k < arr.length; k++) {
        if (arr[k] !== null && isFinite(arr[k])) pts.push(xOfIdx(k).toFixed(1) + "," + yOf(arr[k]).toFixed(1));
      }
      if (pts.length >= 2) {
        parts.push('<polyline fill="none" stroke="' + color + '" stroke-width="' + (width || 1.3) + '"' + (dash ? (' stroke-dasharray="' + dash + '"') : '') + ' points="' + pts.join(" ") + '"/>');
      }
    }
    if (wbLabOverlays.ma) {
      drawLine(ma5, "#38bdf8", 1.3);
      drawLine(ma10, "#34d399", 1.2);
      drawLine(ma20, "#fbbf24", 1.4);
      drawLine(ma60, "#c084fc", 1.3, "3,2");
    }
    if (wbLabOverlays.vwap) {
      drawLine(vwap, "#ec4899", 1.5, "5,3");
    }

    // Pattern overlays
    if (wbLabOverlays.pat && pats.length) {
      pats.forEach(function(pt) {
        var px = xOfIdx(pt.idx), py = yOf(pt.price);
        if (pt.type === "doji") {
          parts.push('<polygon points="' + px.toFixed(1) + ',' + (py - 11).toFixed(1) + ' ' + (px - 3.5).toFixed(1) + ',' + (py - 7.5).toFixed(1) + ' ' + px.toFixed(1) + ',' + (py - 4).toFixed(1) + ' ' + (px + 3.5).toFixed(1) + ',' + (py - 7.5).toFixed(1) + '" fill="#fbbf24"/>');
        } else if (pt.type === "bull_engulf") {
          parts.push('<polygon points="' + px.toFixed(1) + ',' + (py + 4).toFixed(1) + ' ' + (px - 4.5).toFixed(1) + ',' + (py + 11).toFixed(1) + ' ' + (px + 4.5).toFixed(1) + ',' + (py + 11).toFixed(1) + '" fill="var(--up)"/>');
        } else if (pt.type === "bear_engulf") {
          parts.push('<polygon points="' + px.toFixed(1) + ',' + (py - 4).toFixed(1) + ' ' + (px - 4.5).toFixed(1) + ',' + (py - 11).toFixed(1) + ' ' + (px + 4.5).toFixed(1) + ',' + (py - 11).toFixed(1) + '" fill="var(--down)"/>');
        } else if ((pt.type === "w_bottom" || pt.type === "hs_bottom") && pt.neckline) {
          var ny = yOf(pt.neckline);
          var x1 = xOfIdx(pt.startIdx || 0), x2 = Math.min(padL + plotW, xOfIdx(Math.min(ohlc.length - 1, (pt.endIdx || pt.idx) + 12)));
          parts.push('<line x1="' + x1.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y1="' + ny.toFixed(1) + '" y2="' + ny.toFixed(1) + '" stroke="#f43f5e" stroke-width="1.5" stroke-dasharray="5,3"/>');
          var lblX = Math.min(padL + plotW - 110, Math.max(padL + 6, x1));
          parts.push('<rect x="' + lblX.toFixed(1) + '" y="' + Math.max(padT + 2, ny - 18).toFixed(1) + '" width="106" height="16" rx="4" fill="#be123c" fill-opacity="0.9"/>');
          parts.push('<text x="' + (lblX + 5).toFixed(1) + '" y="' + Math.max(padT + 13, ny - 6).toFixed(1) + '" fill="#fff" font-size="13.5" font-weight="700">' + escHtml(pt.label) + '</text>');
        }
      });
    }

    // Saved User Drawings (Trendline / HLine / Fibonacci)
    var dateToIdx = {};
    dates.forEach(function(d, idx) { dateToIdx[d] = idx; });
    var drawKey = String(code || "").toUpperCase() + ":" + wbLabPeriod;
    var drawings = wbGetDrawings(code, wbLabPeriod);
    drawings.forEach(function(dr) {
      if (dr.type === "hline" && isFinite(dr.p1)) {
        var hy = yOf(dr.p1);
        if (hy >= padT && hy <= padT + plotH) {
          parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + hy.toFixed(1) + '" y2="' + hy.toFixed(1) + '" stroke="#06b6d4" stroke-width="1.6" stroke-dasharray="6,3"/>');
          parts.push('<rect x="' + (padL + plotW + 2) + '" y="' + (hy - 8).toFixed(1) + '" width="58" height="16" rx="3" fill="#0891b2"/>');
          parts.push('<text x="' + (padL + plotW + 6) + '" y="' + (hy + 3.5).toFixed(1) + '" fill="#fff" font-size="13.5" font-family="var(--font-mono)">' + Number(dr.p1).toFixed(2) + '</text>');
        }
      } else if (dr.type === "trend" && dr.d1 && dr.d2) {
        var i1 = (dateToIdx[dr.d1] !== undefined) ? dateToIdx[dr.d1] : 0;
        var i2 = (dateToIdx[dr.d2] !== undefined) ? dateToIdx[dr.d2] : (ohlc.length - 1);
        var x1t = xOfIdx(i1), y1t = yOf(dr.p1), x2t = xOfIdx(i2), y2t = yOf(dr.p2);
        parts.push('<line x1="' + x1t.toFixed(1) + '" y1="' + y1t.toFixed(1) + '" x2="' + x2t.toFixed(1) + '" y2="' + y2t.toFixed(1) + '" stroke="#f97316" stroke-width="2"/>');
        parts.push('<circle cx="' + x1t.toFixed(1) + '" cy="' + y1t.toFixed(1) + '" r="3.5" fill="#f97316"/>');
        parts.push('<circle cx="' + x2t.toFixed(1) + '" cy="' + y2t.toFixed(1) + '" r="3.5" fill="#f97316"/>');
      } else if (dr.type === "fib" && isFinite(dr.p1) && isFinite(dr.p2)) {
        var fHi = Math.max(dr.p1, dr.p2), fLo = Math.min(dr.p1, dr.p2), fSpan = fHi - fLo;
        var levels = [0, 0.236, 0.382, 0.5, 0.618, 1.0];
        var cols = ["#94a3b8", "#38bdf8", "#34d399", "#fbbf24", "#f97316", "#94a3b8"];
        levels.forEach(function(lv, li) {
          var fp = fHi - fSpan * lv, fy = yOf(fp);
          if (fy >= padT - 4 && fy <= padT + plotH + 4) {
            parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + fy.toFixed(1) + '" y2="' + fy.toFixed(1) + '" stroke="' + cols[li] + '" stroke-width="1.2" stroke-dasharray="3,3"/>');
            parts.push('<text x="' + (padL + 6) + '" y="' + (fy - 3).toFixed(1) + '" fill="' + cols[li] + '" font-size="13.5" font-family="var(--font-mono)">Fib ' + (lv * 100).toFixed(1) + '% · ' + fp.toFixed(2) + '</text>');
          }
        });
      }
    });
    if (wbPendingPt && wbPendingPt.code === code && wbPendingPt.period === wbLabPeriod) {
      var pIdx = dateToIdx[wbPendingPt.d1];
      if (pIdx !== undefined) {
        parts.push('<circle cx="' + xOfIdx(pIdx).toFixed(1) + '" cy="' + yOf(wbPendingPt.p1).toFixed(1) + '" r="5" fill="none" stroke="#f97316" stroke-width="2"/>');
      }
    }

    // Legend top-left
    var lx = padL;
    var legendItems = [
      ["MA5", "#38bdf8", wbLabOverlays.ma], ["MA10", "#34d399", wbLabOverlays.ma],
      ["MA20", "#fbbf24", wbLabOverlays.ma], ["MA60", "#c084fc", wbLabOverlays.ma],
      ["布林(20,2)", "#f59e0b", wbLabOverlays.bb], ["20日VWAP " + wbNum(vwap[vwap.length - 1]).toFixed(1), "#ec4899", wbLabOverlays.vwap]
    ];
    legendItems.forEach(function(it) {
      if (!it[2]) return;
      parts.push('<text x="' + lx + '" y="' + (padT - 8) + '" font-size="13.5" font-family="var(--font-mono)" fill="' + it[1] + '">' + escHtml(it[0]) + '</text>');
      lx += (it[0].length * 7.2 + 14);
    });

    // Date ticks
    var tickN = Math.min(7, dates.length);
    for (var ti = 0; ti < tickN; ti++) {
      var idxT = tickN === 1 ? 0 : Math.floor(ti * (dates.length - 1) / (tickN - 1));
      var tx = xOfIdx(idxT);
      parts.push('<text x="' + Math.min(padL + plotW - 58, Math.max(padL, tx - 24)).toFixed(1) + '" y="' + (H - 6) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml(String(dates[idxT] || "").slice(2)) + '</text>');
    }
    parts.push('<line id="wb-lab-cross" x1="-10" x2="-10" y1="' + padT + '" y2="' + (H - padB) + '" stroke="var(--accent-hi)" stroke-dasharray="3,3" stroke-width="1" style="display:none;"/>');
    parts.push('<rect id="wb-lab-hit" x="' + padL + '" y="' + padT + '" width="' + plotW + '" height="' + plotH + '" fill="transparent" style="cursor:' + (wbDrawTool === "pan" ? "crosshair" : "cell") + ';"/>');
    mainStage.innerHTML = '<svg id="wb-lab-svg" viewBox="0 0 ' + W + ' ' + H + '">' + parts.join("") + '</svg>';

    // Render Sub-Indicator Chart (ATR / OBV / DMI / Bias / MACD)
    if (subStage) {
      var sH = 128, sPadT = 22, sPadB = 18, sPlotH = sH - sPadT - sPadB;
      var sParts = [];
      var subTitle = "";
      function renderSingleLineSub(arr, title, color, unit, zeroLine) {
        var valid = arr.filter(function(v) { return v !== null && isFinite(v); });
        if (!valid.length) { subStage.innerHTML = '<div class="small dim" style="padding:10px;">此週期資料不足以計算 ' + escHtml(title) + '</div>'; return; }
        var sLo = Math.min.apply(null, valid), sHi = Math.max.apply(null, valid);
        if (zeroLine) { sLo = Math.min(sLo, 0); sHi = Math.max(sHi, 0); }
        var sSpan = Math.max(sHi - sLo, 1e-4);
        var syOf = function(v) { return sPadT + (1 - (v - sLo) / sSpan) * sPlotH; };
        if (zeroLine) {
          var zy = syOf(0);
          sParts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + zy.toFixed(1) + '" y2="' + zy.toFixed(1) + '" stroke="rgba(148,163,184,0.35)" stroke-dasharray="3,3"/>');
        }
        var pts = [];
        for (var q = 0; q < arr.length; q++) {
          if (arr[q] !== null && isFinite(arr[q])) pts.push(xOfIdx(q).toFixed(1) + "," + syOf(arr[q]).toFixed(1));
        }
        sParts.push('<text x="' + (padL + plotW + 6) + '" y="' + (sPadT + 8) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + sHi.toFixed(unit === "張" ? 0 : 2) + '</text>');
        sParts.push('<text x="' + (padL + plotW + 6) + '" y="' + (sH - sPadB) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + sLo.toFixed(unit === "張" ? 0 : 2) + '</text>');
        if (pts.length >= 2) sParts.push('<polyline fill="none" stroke="' + color + '" stroke-width="1.6" points="' + pts.join(" ") + '"/>');
        var lastV = valid[valid.length - 1];
        subTitle = title + ' · 最新 <b style="color:' + color + ';">' + (unit === "張" ? Math.round(lastV).toLocaleString() : lastV.toFixed(2)) + (unit || "") + '</b>';
        subStage.innerHTML = '<div class="small mono" style="margin-bottom:4px;">' + subTitle + '</div><svg id="wb-lab-sub-svg" viewBox="0 0 ' + W + ' ' + sH + '">' + sParts.join("") + '</svg>';
      }

      if (wbLabSubInd === "atr") {
        var atrSl = atrAll.slice(startIdx);
        var lastAtr = atrSl[atrSl.length - 1], lastCl = wbNum(ohlc[ohlc.length - 1][3], 1);
        var pctAtr = (lastAtr !== null && lastCl > 0) ? ((lastAtr / lastCl) * 100).toFixed(2) : "–";
        renderSingleLineSub(atrSl, "ATR(14) 真實波幅（佔股價 " + pctAtr + "% · 停損距離參考）", "#f59e0b", " 元", false);
      } else if (wbLabSubInd === "obv") {
        renderSingleLineSub(obvAll.slice(startIdx), "OBV 能量潮（累積量能動能）", "#38bdf8", "張", false);
      } else if (wbLabSubInd === "bias") {
        renderSingleLineSub(biasAll.slice(startIdx), "20期均線乖離率 (%)", "#c084fc", "%", true);
      } else if (wbLabSubInd === "dmi") {
        var pdiSl = dmiAll.pdi.slice(startIdx), mdiSl = dmiAll.mdi.slice(startIdx), adxSl = dmiAll.adx.slice(startIdx);
        var allDmi = pdiSl.concat(mdiSl, adxSl).filter(function(v) { return v !== null && isFinite(v); });
        if (!allDmi.length) {
          subStage.innerHTML = '<div class="small dim" style="padding:10px;">此週期根數不足以計算 DMI(14)</div>';
        } else {
          var dHi = Math.max(40, Math.max.apply(null, allDmi)), dLo = 0;
          var dyOf = function(v) { return sPadT + (1 - (v - dLo) / Math.max(dHi - dLo, 1)) * sPlotH; };
          sParts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + dyOf(25).toFixed(1) + '" y2="' + dyOf(25).toFixed(1) + '" stroke="rgba(148,163,184,0.3)" stroke-dasharray="3,3"/>');
          [[pdiSl, "var(--up)"], [mdiSl, "var(--down)"], [adxSl, "#fbbf24"]].forEach(function(pair) {
            var pts = [];
            for (var q = 0; q < pair[0].length; q++) if (pair[0][q] !== null) pts.push(xOfIdx(q).toFixed(1) + "," + dyOf(pair[0][q]).toFixed(1));
            if (pts.length >= 2) sParts.push('<polyline fill="none" stroke="' + pair[1] + '" stroke-width="1.5" points="' + pts.join(" ") + '"/>');
          });
          var lP = pdiSl[pdiSl.length - 1], lM = mdiSl[mdiSl.length - 1], lA = adxSl[adxSl.length - 1];
          subTitle = 'DMI(14) · <span class="up">+DI ' + (lP !== null ? lP.toFixed(1) : "–") + '</span> · <span class="down">-DI ' + (lM !== null ? lM.toFixed(1) : "–") + '</span> · <span style="color:#fbbf24;">ADX ' + (lA !== null ? lA.toFixed(1) : "–") + '</span>';
          subStage.innerHTML = '<div class="small mono" style="margin-bottom:4px;">' + subTitle + '</div><svg id="wb-lab-sub-svg" viewBox="0 0 ' + W + ' ' + sH + '">' + sParts.join("") + '</svg>';
        }
      } else {
        var mcSl = macdAll.slice(startIdx);
        var mMax = 0;
        mcSl.forEach(function(b) { mMax = Math.max(mMax, Math.abs(b[0]), Math.abs(b[1]), Math.abs(b[2])); });
        if (mMax <= 1e-6) mMax = 1;
        var midM = sPadT + sPlotH / 2, halfM = sPlotH / 2;
        sParts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + midM.toFixed(1) + '" y2="' + midM.toFixed(1) + '" stroke="rgba(148,163,184,0.3)"/>');
        var dp = [], sp = [];
        for (var mi = 0; mi < mcSl.length; mi++) {
          var mx = xOfIdx(mi), hv = mcSl[mi][2], mh = Math.max(1.5, (Math.abs(hv) / mMax) * halfM);
          sParts.push('<rect x="' + (mx - bw / 2).toFixed(1) + '" y="' + (hv >= 0 ? midM - mh : midM).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + mh.toFixed(1) + '" fill="' + (hv >= 0 ? "var(--up)" : "var(--down)") + '" fill-opacity="0.78"/>');
          dp.push(mx.toFixed(1) + "," + (midM - (mcSl[mi][0] / mMax) * halfM).toFixed(1));
          sp.push(mx.toFixed(1) + "," + (midM - (mcSl[mi][1] / mMax) * halfM).toFixed(1));
        }
        if (dp.length >= 2) {
          sParts.push('<polyline fill="none" stroke="#60a5fa" stroke-width="1.5" points="' + dp.join(" ") + '"/>');
          sParts.push('<polyline fill="none" stroke="#fbbf24" stroke-width="1.3" points="' + sp.join(" ") + '"/>');
        }
        var lm = mcSl[mcSl.length - 1] || [0, 0, 0];
        subTitle = 'MACD(12,26,9) · <span style="color:#60a5fa;">DIF ' + wbNum(lm[0]).toFixed(2) + '</span> · <span style="color:#fbbf24;">DEA ' + wbNum(lm[1]).toFixed(2) + '</span> · 柱 <b>' + wbNum(lm[2]).toFixed(2) + '</b>';
        subStage.innerHTML = '<div class="small mono" style="margin-bottom:4px;">' + subTitle + '</div><svg id="wb-lab-sub-svg" viewBox="0 0 ' + W + ' ' + sH + '">' + sParts.join("") + '</svg>';
      }
    }

    // Pattern summary strip
    if (patStrip) {
      var perLbl = wbLabPeriod === "W" ? "週K" : (wbLabPeriod === "M" ? "月K" : "日K");
      var recentPats = pats.slice(-8).reverse();
      var patHtml = '<span class="mono dim">' + perLbl + ' ' + ohlc.length + '根 (' + escHtml(dates[0] || "") + ' ~ ' + escHtml(dates[dates.length - 1] || "") + ')</span>';
      if (recentPats.length) {
        patHtml += ' <span class="dim">｜ 近期型態：</span>' + recentPats.map(function(pt) {
          return '<span class="wb-pat-pill ' + pt.bias + '">' + escHtml(String(pt.date || "").slice(5)) + ' ' + escHtml(pt.label) + '</span>';
        }).join("");
      } else {
        patHtml += ' <span class="dim">｜ 區間無顯著吞噬／底型訊號（可開啟型態辨識或切換週期）</span>';
      }
      patStrip.innerHTML = patHtml;
    }

    // Hover & Drawing Click Handlers
    function updateLabHover(idx) {
      if (idx < 0 || idx >= ohlc.length) return;
      var b = ohlc[idx], prevC = idx > 0 ? ohlc[idx - 1][3] : b[0];
      var pct = prevC > 0 ? ((b[3] - prevC) / prevC) * 100 : 0;
      var bbStr = (bbUp[idx] !== null) ? (' ｜ 布林 ' + bbDn[idx].toFixed(1) + ' / ' + bbMid[idx].toFixed(1) + ' / ' + bbUp[idx].toFixed(1)) : '';
      var vwStr = (vwap[idx] !== null) ? (' ｜ 20日VWAP ' + vwap[idx].toFixed(2)) : '';
      if (hoverBar) {
        hoverBar.innerHTML = '<b>' + escHtml(dates[idx]) + '</b> ｜ 開 ' + b[0].toFixed(2) + ' 高 ' + b[1].toFixed(2) + ' 低 ' + b[2].toFixed(2) + ' 收 <b>' + b[3].toFixed(2) + '</b> (' + fmtSignedHtml(pct, true) + ') ｜ 量 ' + Math.round(wbNum(vols[idx])).toLocaleString() + '張' + bbStr + vwStr;
      }
      var cr = document.getElementById("wb-lab-cross");
      if (cr) { var cx = xOfIdx(idx).toFixed(1); cr.setAttribute("x1", cx); cr.setAttribute("x2", cx); cr.style.display = ""; }
    }
    updateLabHover(ohlc.length - 1);

    var hitEl = document.getElementById("wb-lab-hit");
    var svgEl = document.getElementById("wb-lab-svg");
    if (hitEl && svgEl) {
      hitEl.addEventListener("mousemove", function(ev) {
        var r = svgEl.getBoundingClientRect();
        var relX = ((ev.clientX - r.left) / Math.max(r.width, 1)) * W - padL;
        updateLabHover(Math.max(0, Math.min(ohlc.length - 1, Math.floor(relX / step))));
      });
      hitEl.addEventListener("click", function(ev) {
        if (wbDrawTool === "pan") return;
        var r = svgEl.getBoundingClientRect();
        var relX = ((ev.clientX - r.left) / Math.max(r.width, 1)) * W - padL;
        var relY = ((ev.clientY - r.top) / Math.max(r.height, 1)) * H;
        var idx = Math.max(0, Math.min(ohlc.length - 1, Math.floor(relX / step)));
        var price = Number(pOfY(relY).toFixed(2));
        var dt = dates[idx];
        var hintEl = document.getElementById("wb-draw-hint");
        if (wbDrawTool === "hline") {
          var list = wbGetDrawings(code, wbLabPeriod).slice();
          list.push({ type: "hline", p1: price, d1: dt });
          wbSaveDrawingsList(drawKey, list);
          if (hintEl) hintEl.textContent = "✓ 已新增水平線：" + price.toFixed(2) + "（自動存檔）";
          renderWbLab(code);
        } else if (wbDrawTool === "trend" || wbDrawTool === "fib") {
          if (!wbPendingPt || wbPendingPt.code !== code || wbPendingPt.period !== wbLabPeriod || wbPendingPt.tool !== wbDrawTool) {
            wbPendingPt = { code: code, period: wbLabPeriod, tool: wbDrawTool, d1: dt, p1: price };
            if (hintEl) hintEl.textContent = "已鎖定起點 " + dt + " (" + price.toFixed(2) + ")，請點擊第二點完成繪製";
            renderWbLab(code);
          } else {
            var list2 = wbGetDrawings(code, wbLabPeriod).slice();
            list2.push({ type: wbDrawTool, d1: wbPendingPt.d1, p1: wbPendingPt.p1, d2: dt, p2: price });
            wbPendingPt = null;
            wbSaveDrawingsList(drawKey, list2);
            if (hintEl) hintEl.textContent = "✓ 已儲存" + (wbDrawTool === "trend" ? "趨勢線" : "費波那契回撤") + "（自動存於瀏覽器）";
            renderWbLab(code);
          }
        }
      });
    }
  }

  // --- 4. Tab 2: 🧭 多維雷達與動能（0 NaN、0 重疊） ---
  function wbComputeClientRadar(code, p) {
    if (p && p.radar && Array.isArray(p.radar.axes) && p.radar.axes.length === 6) return p.radar;
    var ohlc = Array.isArray(p.ohlc) ? p.ohlc : [];
    var closes = ohlc.map(function(b) { return wbNum(b[3]); });
    var cNow = wbNum(p.close, closes.length ? closes[closes.length - 1] : 0);
    function lastMa(w) {
      if (!closes.length) return cNow;
      var sl = closes.slice(-Math.min(w, closes.length));
      var s = 0; sl.forEach(function(v) { s += v; });
      return s / sl.length;
    }
    var ma5 = lastMa(5), ma20 = lastMa(20), ma60 = lastMa(60);
    var trend = 50 + (cNow >= ma5 ? 12 : -10) + (cNow >= ma20 ? 16 : -14) + (cNow >= ma60 ? 12 : -10) + (ma5 >= ma20 ? 8 : 0);
    var f = p.factors || {};
    var sc = wbClamp(wbNum(p.score, 50), 0, 100);
    var effVol = Math.max(wbNum(p.vol_lots), wbNum(p.vol_ma5_lots));
    var tm = wbNum(p.turnover_m, effVol * cNow / 1000);
    var liq = tm >= 2000 || effVol >= 20000 ? 94 : (tm >= 500 || effVol >= 5000 ? 80 : (tm >= 100 || effVol >= 1000 ? 58 : 34));
    var mom = wbClamp(wbNum(f.momentum, sc), 0, 100);
    var chp = wbClamp(wbNum(f.chips, sc), 0, 100);
    var stb = wbClamp(wbNum(f.stability, p.risk_level === "low" ? 72 : (p.risk_level === "high" ? 32 : 55)), 0, 100);
    var val = wbClamp(wbNum(f.value, 55), 0, 100);
    var trd = wbClamp(trend, 0, 100);
    var grade = sc >= 75 ? "A" : (sc >= 62 ? "B" : (sc >= 48 ? "C" : "D"));
    return {
      axes: [
        { key: "momentum", label: "動能", val: Number(mom.toFixed(1)) },
        { key: "trend", label: "趨勢", val: Number(trd.toFixed(1)) },
        { key: "chips", label: "籌碼", val: Number(chp.toFixed(1)) },
        { key: "liquidity", label: "流動性", val: Number(liq.toFixed(1)) },
        { key: "stability", label: "穩定", val: Number(stb.toFixed(1)) },
        { key: "value", label: "估值", val: Number(val.toFixed(1)) }
      ],
      total_score: Number(sc.toFixed(1)),
      grade: grade,
      lights: [
        { key: "trend", label: "趨勢", state: trd >= 65 ? "bull" : (trd < 42 ? "warn" : "neutral"), text: trd >= 65 ? "多頭排列" : (trd < 42 ? "空頭破線" : "區間震盪") },
        { key: "chips", label: "籌碼", state: chp >= 62 ? "bull" : (chp < 42 ? "warn" : "neutral"), text: chp >= 62 ? "法人偏多" : (chp < 42 ? "籌碼偏弱" : "籌碼中性") },
        { key: "momentum", label: "動能", state: mom >= 62 ? "bull" : (mom < 42 ? "warn" : "neutral"), text: mom >= 62 ? "動能偏強" : (mom < 42 ? "動能轉弱" : "動能平緩") },
        { key: "risk", label: "風險", state: p.risk_level === "low" ? "bull" : (p.risk_level === "high" ? "warn" : "neutral"), text: p.risk_level === "low" ? "風險可控" : (p.risk_level === "high" ? "高風險警戒" : "中度波動") }
      ]
    };
  }

  function wbComputeClientEnergy(p) {
    if (p && p.energy_20d && isFinite(Number(p.energy_20d.bull_pct))) return p.energy_20d;
    var ohlc = (p.ohlc || []).slice(-20), vols = (p.vols || []).slice(-20);
    var bv = 0, sv = 0;
    for (var i = 0; i < ohlc.length; i++) {
      var v = Math.max(0, wbNum(vols[i], 0));
      if (wbNum(ohlc[i][3]) >= wbNum(ohlc[i][0])) bv += v;
      else sv += v;
    }
    var tot = bv + sv;
    var bp = tot > 0 ? Number(((bv / tot) * 100).toFixed(1)) : 50;
    return { bull_pct: bp, bear_pct: Number((100 - bp).toFixed(1)), ratio: sv > 0 ? Number((bv / sv).toFixed(2)) : (bv > 0 ? 9.99 : 1.0), bull_vol: Math.round(bv), bear_vol: Math.round(sv) };
  }

  function wbComputeClientHeat(p) {
    if (p && p.heat_zones && Array.isArray(p.heat_zones.zones) && p.heat_zones.zones.length) return p.heat_zones;
    var ohlc = (p.ohlc || []).slice(-60), vols = (p.vols || []).slice(-60);
    if (!ohlc.length) return { zones: [], poc_price: 0, resistance_price: 0, support_price: 0 };
    var cNow = wbNum(ohlc[ohlc.length - 1][3], 1);
    var bk = [
      { label: "高檔壓力區 (>+5%)", role: "resist", v: 0 },
      { label: "近壓大量區 (+1.5~+5%)", role: "resist_near", v: 0 },
      { label: "密集成交區 (±1.5%)", role: "core", v: 0 },
      { label: "近撐緩衝區 (-5~-1.5%)", role: "support_near", v: 0 },
      { label: "低檔支撐區 (<-5%)", role: "support", v: 0 }
    ];
    var hi = wbNum(ohlc[0][1]), lo = wbNum(ohlc[0][2]), tot = 0;
    for (var i = 0; i < ohlc.length; i++) {
      var h = wbNum(ohlc[i][1]), l = wbNum(ohlc[i][2]), c = wbNum(ohlc[i][3]);
      hi = Math.max(hi, h); lo = Math.min(lo, l);
      var tp = (h + l + c) / 3, v = Math.max(1, wbNum(vols[i], 1));
      tot += v;
      var d = cNow > 0 ? ((tp - cNow) / cNow) * 100 : 0;
      if (d > 5) bk[0].v += v;
      else if (d > 1.5) bk[1].v += v;
      else if (d >= -1.5) bk[2].v += v;
      else if (d >= -5) bk[3].v += v;
      else bk[4].v += v;
    }
    return {
      zones: bk.map(function(b) { return { label: b.label, role: b.role, pct: tot > 0 ? Number(((b.v / tot) * 100).toFixed(1)) : 0 }; }),
      poc_price: Number(((hi + lo + cNow) / 3).toFixed(2)),
      resistance_price: Number(hi.toFixed(2)),
      support_price: Number(lo.toFixed(2))
    };
  }

  function wbDonutSvg(pct, color) {
    var v = wbClamp(pct, 0, 100);
    var r = 26, circ = 2 * Math.PI * r;
    var dash = (v / 100) * circ;
    return '<svg viewBox="0 0 68 68" aria-label="' + v.toFixed(0) + '%">' +
      '<circle cx="34" cy="34" r="' + r + '" fill="none" stroke="rgba(148,163,184,0.22)" stroke-width="6"/>' +
      '<circle cx="34" cy="34" r="' + r + '" fill="none" stroke="' + color + '" stroke-width="6" stroke-linecap="round" stroke-dasharray="' + dash.toFixed(1) + ' ' + circ.toFixed(1) + '" transform="rotate(-90 34 34)"/>' +
      '<text x="34" y="38" text-anchor="middle" fill="var(--ink)" font-size="14" font-weight="700" font-family="var(--font-mono)">' + Math.round(v) + '%</text></svg>';
  }

  function renderWbRadar(code) {
    var host = document.getElementById("wb-radar-content");
    if (!host || !STOCK_SERIES || !STOCK_SERIES[code]) return;
    var p = STOCK_SERIES[code];
    var rd = wbComputeClientRadar(code, p);
    var en = wbComputeClientEnergy(p);
    var ht = wbComputeClientHeat(p);

    // 1. 6-Axis Hexagon Radar SVG
    var cx = 120, cy = 115, R = 76;
    var rParts = [];
    [0.25, 0.5, 0.75, 1.0].forEach(function(lvl) {
      var ring = [];
      for (var k = 0; k < 6; k++) {
        var ang = (-Math.PI / 2) + k * (Math.PI / 3);
        ring.push((cx + R * lvl * Math.cos(ang)).toFixed(1) + "," + (cy + R * lvl * Math.sin(ang)).toFixed(1));
      }
      rParts.push('<polygon points="' + ring.join(" ") + '" fill="none" stroke="rgba(148,163,184,0.25)" stroke-width="1"/>');
    });
    var polyPts = [];
    rd.axes.forEach(function(ax, k) {
      var ang = (-Math.PI / 2) + k * (Math.PI / 3);
      var xOut = cx + R * Math.cos(ang), yOut = cy + R * Math.sin(ang);
      rParts.push('<line x1="' + cx + '" y1="' + cy + '" x2="' + xOut.toFixed(1) + '" y2="' + yOut.toFixed(1) + '" stroke="rgba(148,163,184,0.2)" stroke-width="1"/>');
      var ratio = wbClamp(ax.val, 0, 100) / 100;
      polyPts.push((cx + R * ratio * Math.cos(ang)).toFixed(1) + "," + (cy + R * ratio * Math.sin(ang)).toFixed(1));
      var lx = cx + (R + 22) * Math.cos(ang), ly = cy + (R + 18) * Math.sin(ang) + 4;
      rParts.push('<text x="' + lx.toFixed(1) + '" y="' + ly.toFixed(1) + '" text-anchor="middle" fill="var(--ink-2)" font-size="14" font-weight="600">' + escHtml(ax.label) + '</text>');
    });
    rParts.push('<polygon points="' + polyPts.join(" ") + '" fill="rgba(59,130,246,0.28)" stroke="var(--accent-hi)" stroke-width="2"/>');
    rParts.push('<text x="' + cx + '" y="' + (cy + 5) + '" text-anchor="middle" fill="var(--ink)" font-size="22" font-weight="800" font-family="var(--font-mono)">' + escHtml(rd.grade) + '</text>');
    var radarSvg = '<svg viewBox="0 0 240 230">' + rParts.join("") + '</svg>';

    var axRows = rd.axes.map(function(ax) {
      return '<div style="display:flex;justify-content:space-between;font-size:14.5px;">' +
        '<span class="dim">' + escHtml(ax.label) + '</span><b class="mono">' + wbNum(ax.val).toFixed(1) + '</b></div>';
    }).join("");

    var card1 = '<div class="wb-card">' +
      '<div class="wb-card-title"><span>🧭 多維度六軸雷達判讀</span><span class="badge accent">' + wbNum(rd.total_score).toFixed(1) + ' / 100</span></div>' +
      '<div class="wb-radar-box">' + radarSvg +
      '<div class="wb-radar-meta"><div class="wb-grade-badge wb-grade-' + escHtml(rd.grade) + '"><span class="g-letter">' + escHtml(rd.grade) + ' 級</span><span class="small dim">風險調整綜合評等</span></div>' +
      axRows + '</div></div></div>';

    // 2. Traffic Lights + 20d Bull/Bear Energy
    var lightsHtml = (rd.lights || []).map(function(lt) {
      return '<div class="wb-light-item"><span class="wb-lamp ' + escHtml(lt.state) + '"></span>' +
        '<div class="wb-light-txt"><div class="lt-lbl">' + escHtml(lt.label) + '信號</div><div class="lt-val">' + escHtml(lt.text) + '</div></div></div>';
    }).join("");

    var enBias = en.ratio >= 1.2 ? '<span class="badge ok">多方佔優</span>' : (en.ratio <= 0.85 ? '<span class="badge bad">空方偏重</span>' : '<span class="badge">多空拉鋸</span>');
    var card2 = '<div class="wb-card">' +
      '<div class="wb-card-title"><span>🚦 四維主力動態信號燈 & 20日多空能量</span>' + enBias + '</div>' +
      '<div class="wb-lights-grid" style="margin-bottom:12px;">' + lightsHtml + '</div>' +
      '<div class="small" style="display:flex;justify-content:space-between;">' +
      '<span class="up"><b>紅K多方量 ' + wbNum(en.bull_pct).toFixed(1) + '%</b> (' + Math.round(wbNum(en.bull_vol)).toLocaleString() + '張)</span>' +
      '<span class="down"><b>黑K空方量 ' + wbNum(en.bear_pct).toFixed(1) + '%</b> (' + Math.round(wbNum(en.bear_vol)).toLocaleString() + '張)</span></div>' +
      '<div class="wb-energy-track"><div class="wb-energy-bull" style="width:' + wbClamp(en.bull_pct, 0, 100) + '%;"></div><div class="wb-energy-bear" style="width:' + wbClamp(en.bear_pct, 0, 100) + '%;"></div></div>' +
      '<div class="small dim mono">20日紅K/黑K多空量能比：<b>' + wbNum(en.ratio, 1).toFixed(2) + ' 倍</b>（純成交量實算，無虛構情緒值）</div></div>';

    // 3. 4-Ring Health Assessment (Zero Overlap)
    var axMap = {};
    rd.axes.forEach(function(a) { axMap[a.key] = a.val; });
    var techHealth = Number(((wbNum(axMap.trend, 50) + wbNum(axMap.momentum, 50)) / 2).toFixed(1));
    var donuts = [
      { lbl: "技術結構度", val: techHealth, col: "#f59e0b" },
      { lbl: "籌碼健康度", val: wbNum(axMap.chips, 50), col: "#34d399" },
      { lbl: "流動資金度", val: wbNum(axMap.liquidity, 50), col: "#60a5fa" },
      { lbl: "波動穩定度", val: wbNum(axMap.stability, 50), col: "#a78bfa" }
    ];
    var card3 = '<div class="wb-card">' +
      '<div class="wb-card-title"><span>🩺 健康度綜合評估表</span><span class="small dim mono">0–100 確定性評分</span></div>' +
      '<div class="wb-donut-grid">' + donuts.map(function(d) {
        return '<div class="wb-donut-cell">' + wbDonutSvg(d.val, d.col) + '<div class="wb-donut-lbl">' + escHtml(d.lbl) + '</div></div>';
      }).join("") + '</div></div>';

    // 4. Volume-by-Price Chip Heat Zones (60d)
    var roleCol = { resist: "#ef4444", resist_near: "#f97316", core: "#3b82f6", support_near: "#2dd4bf", support: "#10b981" };
    var heatRows = (ht.zones || []).map(function(z) {
      var col = roleCol[z.role] || "var(--accent)";
      return '<div class="wb-heat-row">' +
        '<span class="dim">' + escHtml(z.label) + '</span>' +
        '<div class="wb-heat-bar-bg"><div class="wb-heat-bar-fill" style="width:' + wbClamp(z.pct, 0, 100) + '%;background:' + col + ';"></div></div>' +
        '<b class="mono" style="text-align:right;">' + wbNum(z.pct).toFixed(1) + '%</b></div>';
    }).join("");
    var card4 = '<div class="wb-card">' +
      '<div class="wb-card-title"><span>🔥 60日籌碼價量熱區分布</span><span class="small mono" style="color:var(--warn);">POC ' + wbNum(ht.poc_price).toFixed(2) + '</span></div>' +
      '<div class="wb-heat-list">' + (heatRows || '<div class="small dim">資料不足</div>') + '</div>' +
      '<div class="small mono dim" style="margin-top:8px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;">' +
      '<span>60日壓力高點：<b class="up">' + wbNum(ht.resistance_price).toFixed(2) + '</b></span>' +
      '<span>60日支撐低點：<b class="down">' + wbNum(ht.support_price).toFixed(2) + '</b></span></div></div>';

    host.innerHTML = card1 + card2 + card3 + card4;
  }

  // --- 5. Tab 3: ⭐ 產業星鏈圖（同官方產業 Top 14 ＋ 相對強弱 ＋ 按需相關係數） ---
  function wbResolveOfficialIndustry(code, p) {
    var c = String(code || "").toUpperCase();
    var cand = (typeof findMarketRowByCode === "function") ? findMarketRowByCode(c) : null;
    if (cand && cand.i && cand.i !== "其他" && cand.i !== "其他業") return cand.i;
    if (p && p.industry && /[\u4e00-\u9fff]/.test(p.industry)) return p.industry;
    if (cand && cand.i) return cand.i;
    return (p && p.industry) || "";
  }

  function wbCalcPearson(r1, r2) {
    var n = Math.min(r1.length, r2.length);
    if (n < 5) return null;
    var s1 = 0, s2 = 0;
    for (var i = 0; i < n; i++) { s1 += r1[i]; s2 += r2[i]; }
    var m1 = s1 / n, m2 = s2 / n, num = 0, d1 = 0, d2 = 0;
    for (var j = 0; j < n; j++) {
      var a = r1[j] - m1, b = r2[j] - m2;
      num += a * b; d1 += a * a; d2 += b * b;
    }
    var den = Math.sqrt(d1 * d2);
    return den > 1e-9 ? Number((num / den).toFixed(2)) : null;
  }

  function wbCollectIndustryPeers(code, p) {
    var c = String(code || "").toUpperCase();
    var ind = wbResolveOfficialIndustry(c, p);
    var pool = [];
    var seen = {};
    if (Array.isArray(ALL_MARKET_CANDIDATES) && ind) {
      ALL_MARKET_CANDIDATES.forEach(function(r) {
        if (!r || !r.c) return;
        if (r.i === ind) {
          var rc = String(r.c).toUpperCase();
          if (!seen[rc]) {
            seen[rc] = true;
            pool.push({ code: rc, name: r.n || rc, market: r.m || "TW", price: wbNum(r.p), pct1d: wbNum(r.pct), tm: wbNum(r.tm), pe: r.pe });
          }
        }
      });
    }
    // Also merge watchlist stocks in same industry (useful in offline/QA environments)
    Object.keys(STOCK_SERIES || {}).forEach(function(sc) {
      var sp = STOCK_SERIES[sc];
      if (!sp) return;
      var sInd = wbResolveOfficialIndustry(sc, sp);
      if (ind && sInd === ind && !seen[sc]) {
        seen[sc] = true;
        var effV = Math.max(wbNum(sp.vol_lots), wbNum(sp.vol_ma5_lots));
        pool.push({ code: sc, name: sp.name || sc, market: sp.market || "TW", price: wbNum(sp.close), pct1d: wbNum(sp.pct), tm: wbNum(sp.turnover_m, effV * wbNum(sp.close) / 1000), pe: sp.pe });
      }
    });
    if (!seen[c]) {
      var effV0 = Math.max(wbNum(p.vol_lots), wbNum(p.vol_ma5_lots));
      pool.push({ code: c, name: p.name || c, market: p.market || "TW", price: wbNum(p.close), pct1d: wbNum(p.pct), tm: wbNum(p.turnover_m, effV0 * wbNum(p.close) / 1000), pe: p.pe });
    }
    pool.sort(function(a, b) { return b.tm - a.tm; });
    var selfItem = pool.find(function(x) { return x.code === c; });
    var others = pool.filter(function(x) { return x.code !== c; }).slice(0, 14);
    return { industry: ind || "未分類產業", totalInIndustry: pool.length, self: selfItem, peers: others };
  }

  function wbHydratePeerReturns(code, peers) {
    var statusEl = document.getElementById("wb-star-status");
    var p = STOCK_SERIES[code];
    if (!p || !Array.isArray(p.ohlc) || p.ohlc.length < 22) return;
    var baseMap = {};
    for (var i = 1; i < p.ohlc.length; i++) {
      var prev = wbNum(p.ohlc[i - 1][3]);
      if (prev > 0 && p.dates && p.dates[i]) baseMap[p.dates[i]] = (wbNum(p.ohlc[i][3]) - prev) / prev;
    }
    var toFetch = peers.filter(function(x) { return !wbPeerCache[x.code]; }).slice(0, 12);
    if (!toFetch.length) { renderWbStarlink(code); return; }
    if (statusEl) statusEl.textContent = "⏳ 正在向官方 FinMind 補抓 " + toFetch.length + " 檔同業 60 日報酬與相關係數...";
    var dStart = new Date(); dStart.setDate(dStart.getDate() - 105);
    var startIso = dStart.toISOString().slice(0, 10);

    Promise.all(toFetch.map(function(pr) {
      // If peer is already in STOCK_SERIES with >= 60 bars, compute locally with 0 network!
      var loc = STOCK_SERIES[pr.code];
      if (loc && Array.isArray(loc.ohlc) && loc.ohlc.length >= 22) {
        var r20 = (loc.tf && loc.tf["1m"]) ? wbNum(loc.tf["1m"].pct_change, null) : null;
        var r60 = (loc.tf && loc.tf["3m"]) ? wbNum(loc.tf["3m"].pct_change, null) : null;
        var a1 = [], a2 = [];
        for (var j = 1; j < loc.ohlc.length; j++) {
          var dt = loc.dates && loc.dates[j];
          var pc = wbNum(loc.ohlc[j - 1][3]);
          if (dt && pc > 0 && baseMap[dt] !== undefined) {
            a1.push(baseMap[dt]);
            a2.push((wbNum(loc.ohlc[j][3]) - pc) / pc);
          }
        }
        wbPeerCache[pr.code] = { pct20d: r20, pct60d: r60, corr: wbCalcPearson(a1.slice(-60), a2.slice(-60)) };
        return Promise.resolve();
      }
      var u = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice&data_id=" + encodeURIComponent(pr.code) + "&start_date=" + startIso;
      return fetch(u).then(function(r) { return r.ok ? r.json() : null; }).then(function(js) {
        var rows = (js && Array.isArray(js.data)) ? js.data.filter(function(x) { return x && Number(x.close) > 0; }) : [];
        if (rows.length < 5) return;
        rows.sort(function(a, b) { return String(a.date).localeCompare(String(b.date)); });
        var cEnd = Number(rows[rows.length - 1].close);
        var c20 = Number(rows[Math.max(0, rows.length - 21)].close);
        var c60 = Number(rows[Math.max(0, rows.length - 61)].close);
        var a1 = [], a2 = [];
        for (var k = 1; k < rows.length; k++) {
          var pc = Number(rows[k - 1].close), dt = String(rows[k].date);
          if (pc > 0 && baseMap[dt] !== undefined) {
            a1.push(baseMap[dt]);
            a2.push((Number(rows[k].close) - pc) / pc);
          }
        }
        wbPeerCache[pr.code] = {
          pct20d: c20 > 0 ? Number((((cEnd - c20) / c20) * 100).toFixed(2)) : null,
          pct60d: c60 > 0 ? Number((((cEnd - c60) / c60) * 100).toFixed(2)) : null,
          corr: wbCalcPearson(a1.slice(-60), a2.slice(-60))
        };
      }).catch(function() {});
    })).then(function() {
      if (statusEl) statusEl.textContent = "✓ 同業 20日/60日 報酬與相關係數已同步完成（點擊節點可檢視個股）";
      if (wbActiveTab === "starlink") renderWbStarlink(code);
    });
  }

  function renderWbStarlink(code) {
    var host = document.getElementById("wb-starlink-content");
    if (!host || !STOCK_SERIES || !STOCK_SERIES[code]) return;
    var p = STOCK_SERIES[code];
    var grp = wbCollectIndustryPeers(code, p);
    var peers = grp.peers;
    var selfItem = grp.self;

    function getRet(item, isSelf) {
      if (wbStarTf === "1d") return wbNum(item.pct1d, 0);
      if (isSelf) {
        if (wbStarTf === "20d") return (p.tf && p.tf["1m"]) ? wbNum(p.tf["1m"].pct_change, wbNum(item.pct1d)) : wbNum(item.pct1d);
        return (p.tf && p.tf["3m"]) ? wbNum(p.tf["3m"].pct_change, wbNum(item.pct1d)) : wbNum(item.pct1d);
      }
      var cObj = wbPeerCache[item.code];
      if (cObj) {
        if (wbStarTf === "20d" && cObj.pct20d !== null) return cObj.pct20d;
        if (wbStarTf === "60d" && cObj.pct60d !== null) return cObj.pct60d;
      }
      var loc = STOCK_SERIES[item.code];
      if (loc && loc.tf) {
        if (wbStarTf === "20d" && loc.tf["1m"]) return wbNum(loc.tf["1m"].pct_change, wbNum(item.pct1d));
        if (wbStarTf === "60d" && loc.tf["3m"]) return wbNum(loc.tf["3m"].pct_change, wbNum(item.pct1d));
      }
      return wbNum(item.pct1d, 0);
    }

    var selfRet = getRet(selfItem, true);
    var allList = [selfItem].concat(peers);
    var rets = allList.map(function(x, i) { return getRet(x, i === 0); });
    var medRet = wbMedian(rets);
    var relDiff = (medRet !== null) ? Number((selfRet - medRet).toFixed(2)) : 0;
    var rankPos = 1;
    rets.forEach(function(r, i) { if (i > 0 && r > selfRet) rankPos++; });

    // SVG Galaxy Star-Link Diagram
    var W = 560, H = 360, cx = W / 2, cy = H / 2;
    var maxTm = Math.max.apply(null, allList.map(function(x) { return wbNum(x.tm, 1); })) || 1;
    var svgParts = [
      '<circle cx="' + cx + '" cy="' + cy + '" r="138" fill="none" stroke="rgba(148,163,184,0.16)" stroke-dasharray="4,4"/>',
      '<circle cx="' + cx + '" cy="' + cy + '" r="92" fill="none" stroke="rgba(148,163,184,0.22)" stroke-dasharray="3,3"/>',
      '<text x="14" y="22" fill="#e2e8f0" font-size="14.5" font-weight="700">✦ ' + escHtml(grp.industry) + '</text>',
      '<text x="14" y="39" fill="#94a3b8" font-size="13.5">同業共 ' + grp.totalInIndustry + ' 檔 · 成交值前 ' + peers.length + ' 檔 ｜ 紅漲綠跌 · 球大=高成交</text>'
    ];

    var corrs = [];
    peers.forEach(function(pr, idx) {
      var ang = (-Math.PI / 2) + (idx * 2 * Math.PI / Math.max(peers.length, 1));
      var cObj = wbPeerCache[pr.code];
      var corr = (cObj && cObj.corr !== null && isFinite(cObj.corr)) ? cObj.corr : null;
      if (corr !== null) corrs.push({ name: pr.name, code: pr.code, corr: corr });
      // Closer to center = higher correlation (or tighter return proximity if offline)
      var distRatio = (corr !== null) ? (1.0 - wbClamp(corr, 0, 1) * 0.45) : (0.72 + (idx % 3) * 0.12);
      var rx = cx + Math.cos(ang) * (142 * distRatio);
      var ry = cy + Math.sin(ang) * (114 * distRatio);
      var ret = getRet(pr, false);
      var rad = 10 + Math.sqrt(wbNum(pr.tm, 1) / maxTm) * 12;
      var col = ret > 0 ? "#ef4444" : (ret < 0 ? "#10b981" : "#64748b");
      var strokeW = (corr !== null && corr >= 0.7) ? 2.4 : 1.2;
      var strokeCol = (corr !== null && corr >= 0.75) ? "#a855f7" : (corr !== null && corr < 0 ? "#f59e0b" : "#60a5fa");
      svgParts.push('<line x1="' + cx + '" y1="' + cy + '" x2="' + rx.toFixed(1) + '" y2="' + ry.toFixed(1) + '" stroke="' + strokeCol + '" stroke-opacity="0.5" stroke-width="' + strokeW + '"' + (corr !== null && corr < 0 ? ' stroke-dasharray="4,3"' : '') + '/>');
      svgParts.push('<g class="wb-star-node" data-star-code="' + escHtml(pr.code) + '"><circle cx="' + rx.toFixed(1) + '" cy="' + ry.toFixed(1) + '" r="' + rad.toFixed(1) + '" fill="' + col + '" fill-opacity="0.88" stroke="#f8fafc" stroke-width="1.2"/>' +
        '<text x="' + rx.toFixed(1) + '" y="' + (ry + rad + 12).toFixed(1) + '" text-anchor="middle" fill="#f1f5f9" font-size="13.5" font-weight="600">' + escHtml(pr.name) + '</text>' +
        '<text x="' + rx.toFixed(1) + '" y="' + (ry + rad + 23).toFixed(1) + '" text-anchor="middle" fill="' + (ret >= 0 ? "#fca5a5" : "#6ee7b7") + '" font-size="13.5" font-family="var(--font-mono)">' + (ret >= 0 ? "+" : "") + ret.toFixed(1) + '%</text></g>');
    });

    // Center Target Hub
    svgParts.push('<circle cx="' + cx + '" cy="' + cy + '" r="26" fill="#eab308" fill-opacity="0.22"/>');
    svgParts.push('<circle cx="' + cx + '" cy="' + cy + '" r="20" fill="#eab308" stroke="#fef08a" stroke-width="2.4"/>');
    svgParts.push('<text x="' + cx + '" y="' + (cy + 33) + '" text-anchor="middle" fill="#fef08a" font-size="14.5" font-weight="800">' + escHtml(selfItem.code + " " + selfItem.name) + '</text>');
    svgParts.push('<text x="' + cx + '" y="' + (cy + 46) + '" text-anchor="middle" fill="' + (selfRet >= 0 ? "#fca5a5" : "#6ee7b7") + '" font-size="13.5" font-family="var(--font-mono)">' + (selfRet >= 0 ? "+" : "") + selfRet.toFixed(2) + '%</text>');

    var starSvg = '<div class="wb-star-svg-box"><svg viewBox="0 0 ' + W + ' ' + H + '">' + svgParts.join("") + '</svg></div>';

    // Right Relative Strength Panel
    corrs.sort(function(a, b) { return b.corr - a.corr; });
    var avgCorr = corrs.length ? (corrs.reduce(function(a, b) { return a + b.corr; }, 0) / corrs.length).toFixed(2) : "點「計算同業相關」取得";
    var topCorrTxt = corrs.length ? corrs.slice(0, 3).map(function(x) { return escHtml(x.name) + "(" + x.corr.toFixed(2) + ")"; }).join("、") : "尚待同步 60 日日報酬";
    var tfLbl = wbStarTf === "1d" ? "今日" : (wbStarTf === "20d" ? "近20日" : "近60日");
    var relBadge = relDiff >= 0
      ? '<span class="badge ok">領先產業 +' + relDiff.toFixed(2) + ' 個百分點</span>'
      : '<span class="badge bad">落後產業 ' + relDiff.toFixed(2) + ' 個百分點</span>';

    var tableRows = allList.map(function(it, idx) {
      var r = getRet(it, idx === 0);
      var cObj = wbPeerCache[it.code];
      var corrTxt = idx === 0 ? "—" : ((cObj && cObj.corr !== null) ? cObj.corr.toFixed(2) : "–");
      return '<tr class="wb-peer-row' + (idx === 0 ? " is-self" : "") + '" data-star-code="' + escHtml(it.code) + '">' +
        '<td class="l">' + escHtml(it.code + " " + it.name) + '</td>' +
        '<td class="mono">' + fmtSignedHtml(r, true) + '</td>' +
        '<td class="mono">' + (wbNum(it.tm) / 100).toFixed(1) + '億</td>' +
        '<td class="mono dim">' + (it.pe !== null && it.pe !== undefined ? wbNum(it.pe).toFixed(1) : "–") + '</td>' +
        '<td class="mono">' + corrTxt + '</td></tr>';
    }).join("");

    var rightPanel = '<div class="wb-card" style="display:flex;flex-direction:column;gap:8px;">' +
      '<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;"><span class="badge accent">' + escHtml(grp.industry) + '</span>' + relBadge + '</div>' +
      '<div class="small" style="display:grid;grid-template-columns:1fr 1fr;gap:6px;">' +
      '<div><span class="dim">' + tfLbl + '漲跌：</span><b class="mono">' + fmtSignedHtml(selfRet, true) + '</b> (第 ' + rankPos + '/' + allList.length + ' 名)</div>' +
      '<div><span class="dim">產業中位數：</span><b class="mono">' + fmtSignedHtml(medRet, true) + '</b></div>' +
      '<div><span class="dim">平均相關度：</span><b class="mono">' + escHtml(String(avgCorr)) + '</b></div>' +
      '<div><span class="dim">最同步同業：</span><span>' + topCorrTxt + '</span></div></div>' +
      '<div class="wb-peer-table-wrap"><table><thead><tr><th class="l">個股</th><th>' + tfLbl + '</th><th>成交額</th><th>PE</th><th>相關</th></tr></thead><tbody>' + tableRows + '</tbody></table></div></div>';

    host.innerHTML = starSvg + rightPanel;
  }

  // --- 6. Tab 4: 💰 基本面四圖（FinMind 按需懶載入 ＋ 當日快取 ＋ 無資料降級） ---
  function wbLoadFundCache() {
    try {
      var o = JSON.parse(localStorage.getItem(LS_FUND_CACHE_KEY) || "{}");
      if (o && o.trade_date === TRADE_DATE && o.items) return o;
    } catch (e) {}
    return { trade_date: TRADE_DATE, items: {} };
  }
  function wbSaveFundCache(code, payload) {
    try {
      var c = wbLoadFundCache();
      c.items[code] = payload;
      var ks = Object.keys(c.items);
      if (ks.length > 25) delete c.items[ks[0]];
      localStorage.setItem(LS_FUND_CACHE_KEY, JSON.stringify(c));
    } catch (e) {}
  }

  function wbRenderFundChartsFromData(code, data) {
    var host = document.getElementById("wb-fund-content");
    if (!host) return;
    var p = STOCK_SERIES[code] || {};
    var W = 470, H = 195, padL = 44, padR = 58, padT = 22, padB = 28;
    var pW = W - padL - padR, pH = H - padT - padB;

    // 24. Monthly Revenue (24m Bar + YoY% + MoM%)
    var revHtml = "";
    var revs = (data && Array.isArray(data.rev)) ? data.rev : [];
    if (revs.length >= 2) {
      var maxR = Math.max.apply(null, revs.map(function(x) { return wbNum(x.revB); })) || 1;
      var yVals = [];
      revs.forEach(function(x) { if (x.yoy !== null) yVals.push(x.yoy); if (x.mom !== null) yVals.push(x.mom); });
      var yHi = yVals.length ? Math.max(20, Math.max.apply(null, yVals)) : 50;
      var yLo = yVals.length ? Math.min(-20, Math.min.apply(null, yVals)) : -20;
      var ySpan = Math.max(yHi - yLo, 1);
      var st = pW / revs.length, bw = Math.max(4, st * 0.56);
      var s = [];
      var yoyPts = [], momPts = [];
      revs.forEach(function(r, i) {
        var cx = padL + (i + 0.5) * st;
        var bh = Math.max(2, (wbNum(r.revB) / maxR) * pH);
        var col = (r.yoy === null || r.yoy >= 0) ? "var(--up)" : "var(--down)";
        s.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + (padT + pH - bh).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + bh.toFixed(1) + '" fill="' + col + '" fill-opacity="0.72" rx="1"/>');
        if (r.yoy !== null) yoyPts.push(cx.toFixed(1) + "," + (padT + (1 - (r.yoy - yLo) / ySpan) * pH).toFixed(1));
        if (r.mom !== null) momPts.push(cx.toFixed(1) + "," + (padT + (1 - (r.mom - yLo) / ySpan) * pH).toFixed(1));
        if (i === 0 || i === Math.floor(revs.length / 2) || i === revs.length - 1) {
          s.push('<text x="' + cx.toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml(r.ym) + '</text>');
        }
      });
      if (yoyPts.length >= 2) s.push('<polyline fill="none" stroke="#fbbf24" stroke-width="1.8" points="' + yoyPts.join(" ") + '"/>');
      if (momPts.length >= 2) s.push('<polyline fill="none" stroke="#60a5fa" stroke-width="1.3" stroke-dasharray="3,2" points="' + momPts.join(" ") + '"/>');
      s.push('<text x="4" y="' + (padT + 8) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + maxR.toFixed(0) + '億</text>');
      s.push('<text x="' + (W - padR + 4) + '" y="' + (padT + 8) + '" fill="#fbbf24" font-size="13.5" font-family="var(--font-mono)">' + yHi.toFixed(0) + '%</text>');
      s.push('<text x="' + (W - padR + 4) + '" y="' + (padT + pH) + '" fill="#fbbf24" font-size="13.5" font-family="var(--font-mono)">' + yLo.toFixed(0) + '%</text>');
      var lr = revs[revs.length - 1];
      revHtml = '<svg class="wb-fund-svg" viewBox="0 0 ' + W + ' ' + H + '">' + s.join("") + '</svg>' +
        '<div class="wb-fund-foot mono">最新 <b>' + escHtml(lr.ym) + '</b>：營收 <b>' + wbNum(lr.revB).toFixed(2) + '億</b> · 年增 ' + fmtSignedHtml(lr.yoy, true) + ' · 月增 ' + fmtSignedHtml(lr.mom, true) + '（黃線=YoY、藍虛線=MoM）</div>';
    } else {
      revHtml = '<div class="small dim" style="padding:20px 8px;">' + (String(code).indexOf("00") === 0 ? "ETF 無月營收申報資料" : ("尚無近 24 個月歷史營收明細（當期月營收 YoY：" + (p.rev_yoy !== undefined && p.rev_yoy !== null ? fmtSignedHtml(p.rev_yoy, true) : "–") + "）")) + '</div>';
    }

    // 25. 5-Year PE & PB River Chart (10/25/50/75/90 Percentile Bands)
    var perHtml = "";
    var pers = (data && Array.isArray(data.per)) ? data.per : [];
    var peValid = pers.filter(function(x) { return x.pe !== null && x.pe > 0 && x.pe < 200; });
    var pbValid = pers.filter(function(x) { return x.pb !== null && x.pb > 0 && x.pb < 50; });
    if (peValid.length >= 12 || pbValid.length >= 12) {
      function buildRiverHalf(arr, field, title, yTop, hHalf, lineCol) {
        if (arr.length < 6) return "";
        var sorted = arr.map(function(x) { return x[field]; }).sort(function(a, b) { return a - b; });
        var p10 = wbPercentile(sorted, 10), p25 = wbPercentile(sorted, 25), p50 = wbPercentile(sorted, 50), p75 = wbPercentile(sorted, 75), p90 = wbPercentile(sorted, 90);
        var lo = Math.min(p10, sorted[0]) * 0.92, hi = Math.max(p90, sorted[sorted.length - 1]) * 1.05;
        var sp = Math.max(hi - lo, 0.1);
        var fy = function(v) { return yTop + (1 - (v - lo) / sp) * hHalf; };
        var out = [];
        out.push('<rect x="' + padL + '" y="' + fy(p90).toFixed(1) + '" width="' + pW + '" height="' + Math.max(1, fy(p75) - fy(p90)).toFixed(1) + '" fill="#ef4444" fill-opacity="0.14"/>');
        out.push('<rect x="' + padL + '" y="' + fy(p75).toFixed(1) + '" width="' + pW + '" height="' + Math.max(1, fy(p50) - fy(p75)).toFixed(1) + '" fill="#f59e0b" fill-opacity="0.12"/>');
        out.push('<rect x="' + padL + '" y="' + fy(p50).toFixed(1) + '" width="' + pW + '" height="' + Math.max(1, fy(p25) - fy(p50)).toFixed(1) + '" fill="#3b82f6" fill-opacity="0.12"/>');
        out.push('<rect x="' + padL + '" y="' + fy(p25).toFixed(1) + '" width="' + pW + '" height="' + Math.max(1, fy(p10) - fy(p25)).toFixed(1) + '" fill="#10b981" fill-opacity="0.14"/>');
        var stepX = pW / Math.max(arr.length - 1, 1);
        var pts = arr.map(function(x, i) { return (padL + i * stepX).toFixed(1) + "," + fy(x[field]).toFixed(1); });
        out.push('<polyline fill="none" stroke="' + lineCol + '" stroke-width="1.6" points="' + pts.join(" ") + '"/>');
        out.push('<text x="4" y="' + (yTop + 10) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + title + '</text>');
        out.push('<text x="' + (W - padR + 4) + '" y="' + (fy(p90) + 4).toFixed(1) + '" fill="#ef4444" font-size="13.5" font-family="var(--font-mono)">P90 ' + p90.toFixed(1) + '</text>');
        out.push('<text x="' + (W - padR + 4) + '" y="' + (fy(p50) + 4).toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">P50 ' + p50.toFixed(1) + '</text>');
        out.push('<text x="' + (W - padR + 4) + '" y="' + (fy(p10) + 4).toFixed(1) + '" fill="#10b981" font-size="13.5" font-family="var(--font-mono)">P10 ' + p10.toFixed(1) + '</text>');
        return out.join("");
      }
      var curPe = peValid.length ? peValid[peValid.length - 1].pe : null;
      var pePct = curPe !== null ? Math.round((peValid.filter(function(x) { return x.pe <= curPe; }).length / peValid.length) * 100) : null;
      var curPb = pbValid.length ? pbValid[pbValid.length - 1].pb : null;
      var pbPct = curPb !== null ? Math.round((pbValid.filter(function(x) { return x.pb <= curPb; }).length / pbValid.length) * 100) : null;
      function zoneLbl(pct) { return pct === null ? "–" : (pct >= 75 ? "偏高" : (pct <= 25 ? "便宜區" : "合理區間")); }
      perHtml = '<svg class="wb-fund-svg" viewBox="0 0 ' + W + ' ' + H + '">' +
        buildRiverHalf(peValid, "pe", "PE", 14, 72, "#fbbf24") +
        buildRiverHalf(pbValid, "pb", "PB", 104, 72, "#60a5fa") + '</svg>' +
        '<div class="wb-fund-foot mono">近 5 年評價：本益比 <b>' + (curPe !== null ? curPe.toFixed(1) + "倍" : "–") + '</b> (百分位 ' + (pePct !== null ? pePct + "% · " + zoneLbl(pePct) : "–") + ') ｜ 淨值比 <b>' + (curPb !== null ? curPb.toFixed(2) + "倍" : "–") + '</b> (百分位 ' + (pbPct !== null ? pbPct + "% · " + zoneLbl(pbPct) : "–") + ')</div>';
    } else {
      perHtml = '<div class="small dim" style="padding:20px 8px;">目前當期估值：PE <b>' + (p.pe !== null && p.pe !== undefined ? wbNum(p.pe).toFixed(1) : "–") + '</b> · PB <b>' + (p.pb !== null && p.pb !== undefined ? wbNum(p.pb).toFixed(2) : "–") + '</b>（尚無近 5 年河流歷史，可按右上角重新抓取）</div>';
    }

    // 26. Dividend & Yield History
    var divHtml = "";
    var divs = (data && Array.isArray(data.div)) ? data.div : [];
    if (divs.length >= 1) {
      var maxD = Math.max.apply(null, divs.map(function(x) { return wbNum(x.cash) + wbNum(x.stock); })) || 1;
      var stD = pW / divs.length, bwD = Math.max(10, Math.min(30, stD * 0.56));
      var ds = [];
      divs.forEach(function(d, i) {
        var cx = padL + (i + 0.5) * stD;
        var ch = Math.max(2, (wbNum(d.cash) / maxD) * pH);
        var sh = (wbNum(d.stock) / maxD) * pH;
        ds.push('<rect x="' + (cx - bwD / 2).toFixed(1) + '" y="' + (padT + pH - ch).toFixed(1) + '" width="' + bwD.toFixed(1) + '" height="' + ch.toFixed(1) + '" fill="#eab308" fill-opacity="0.82" rx="1.5"/>');
        if (sh > 0.5) ds.push('<rect x="' + (cx - bwD / 2).toFixed(1) + '" y="' + (padT + pH - ch - sh).toFixed(1) + '" width="' + bwD.toFixed(1) + '" height="' + sh.toFixed(1) + '" fill="#a855f7" fill-opacity="0.82" rx="1.5"/>');
        ds.push('<text x="' + cx.toFixed(1) + '" y="' + (padT + pH - ch - sh - 4).toFixed(1) + '" text-anchor="middle" fill="var(--ink-2)" font-size="13.5" font-family="var(--font-mono)">' + (wbNum(d.cash) + wbNum(d.stock)).toFixed(1) + '</text>');
        ds.push('<text x="' + cx.toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml(d.year) + '</text>');
      });
      ds.push('<text x="4" y="' + (padT + 8) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + maxD.toFixed(1) + '元</text>');
      var ld = divs[divs.length - 1];
      var curDy = (p.close > 0 && ld.cash > 0) ? ((ld.cash / p.close) * 100).toFixed(2) + "%" : (p.dy ? wbNum(p.dy).toFixed(2) + "%" : "–");
      divHtml = '<svg class="wb-fund-svg" viewBox="0 0 ' + W + ' ' + H + '">' + ds.join("") + '</svg>' +
        '<div class="wb-fund-foot mono">最近 ' + escHtml(ld.year) + ' 年度：現金股利 <b>' + wbNum(ld.cash).toFixed(2) + ' 元</b> · 股票股利 <b>' + wbNum(ld.stock).toFixed(2) + ' 元</b> · 估計殖利率 <b>' + curDy + '</b>（連續配息 ' + divs.length + ' 年）</div>';
    } else {
      divHtml = '<div class="small dim" style="padding:20px 8px;">目前參考現金殖利率：<b>' + (p.dy !== null && p.dy !== undefined ? wbNum(p.dy).toFixed(2) + "%" : "–") + '</b>（尚無歷年配息明細）</div>';
    }

    // 27. Foreign Shareholding % vs Price (1Y Dual-Axis)
    var fshHtml = "";
    var fsh = (data && Array.isArray(data.fsh)) ? data.fsh : [];
    if (fsh.length >= 5) {
      var rVals = fsh.map(function(x) { return wbNum(x.ratio); });
      var rLo = Math.min.apply(null, rVals) - 0.5, rHi = Math.max.apply(null, rVals) + 0.5;
      var rSpan = Math.max(rHi - rLo, 1);
      var pxMap = {};
      (p.dates || []).forEach(function(dt, i) { if (p.ohlc && p.ohlc[i]) pxMap[dt] = wbNum(p.ohlc[i][3]); });
      var pArr = fsh.map(function(x) { return pxMap[x.date] !== undefined ? pxMap[x.date] : null; });
      var pValid = pArr.filter(function(v) { return v !== null; });
      var pLo = pValid.length ? Math.min.apply(null, pValid) : 0, pHi = pValid.length ? Math.max.apply(null, pValid) : 1;
      var pSpan = Math.max(pHi - pLo, 1);
      var stF = pW / Math.max(fsh.length - 1, 1);
      var fPts = [], prPts = [];
      fsh.forEach(function(x, i) {
        var fx = padL + i * stF;
        fPts.push(fx.toFixed(1) + "," + (padT + (1 - (wbNum(x.ratio) - rLo) / rSpan) * pH).toFixed(1));
        if (pArr[i] !== null) prPts.push(fx.toFixed(1) + "," + (padT + (1 - (pArr[i] - pLo) / pSpan) * pH).toFixed(1));
      });
      var fs = [
        '<polyline fill="none" stroke="#60a5fa" stroke-width="1.8" points="' + fPts.join(" ") + '"/>',
        prPts.length >= 2 ? ('<polyline fill="none" stroke="#fbbf24" stroke-width="1.4" points="' + prPts.join(" ") + '"/>') : '',
        '<text x="4" y="' + (padT + 8) + '" fill="#60a5fa" font-size="13.5" font-family="var(--font-mono)">' + rHi.toFixed(1) + '%</text>',
        '<text x="4" y="' + (padT + pH) + '" fill="#60a5fa" font-size="13.5" font-family="var(--font-mono)">' + rLo.toFixed(1) + '%</text>',
        '<text x="' + (W - padR + 4) + '" y="' + (padT + 8) + '" fill="#fbbf24" font-size="13.5" font-family="var(--font-mono)">' + pHi.toFixed(0) + '</text>',
        '<text x="' + (W - padR + 4) + '" y="' + (padT + pH) + '" fill="#fbbf24" font-size="13.5" font-family="var(--font-mono)">' + pLo.toFixed(0) + '</text>',
        '<text x="' + padL + '" y="' + (H - 8) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml(fsh[0].date) + '</text>',
        '<text x="' + (padL + pW) + '" y="' + (H - 8) + '" text-anchor="end" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml(fsh[fsh.length - 1].date) + '</text>'
      ];
      var lastR = wbNum(fsh[fsh.length - 1].ratio);
      var d20 = fsh.length >= 21 ? (lastR - wbNum(fsh[fsh.length - 21].ratio)) : null;
      var d1y = lastR - wbNum(fsh[0].ratio);
      fshHtml = '<svg class="wb-fund-svg" viewBox="0 0 ' + W + ' ' + H + '">' + fs.join("") + '</svg>' +
        '<div class="wb-fund-foot mono">目前外資持股 <b>' + lastR.toFixed(2) + '%</b> ｜ 近20日 ' + fmtSignedHtml(d20, true) + ' ｜ 近1年 ' + fmtSignedHtml(d1y, true) + '（藍線=外資%、黃線=股價）</div>';
    } else {
      fshHtml = '<div class="small dim" style="padding:20px 8px;">尚無近 1 年外資持股比率歷史資料（按右上角可向官方 FinMind 同步）</div>';
    }

    host.innerHTML =
      '<div class="wb-card"><div class="wb-card-title"><span>📊 24 · 月營收（年增率・月增率）</span><span class="small dim">近24個月</span></div>' + revHtml + '</div>' +
      '<div class="wb-card"><div class="wb-card-title"><span>🌊 25 · 本益比 / 淨值比河流圖</span><span class="small dim">近5年評價位階</span></div>' + perHtml + '</div>' +
      '<div class="wb-card"><div class="wb-card-title"><span>🎁 26 · 股利與殖利率</span><span class="small dim">歷年配發</span></div>' + divHtml + '</div>' +
      '<div class="wb-card"><div class="wb-card-title"><span>🌍 27 · 外資持股比率 vs 股價</span><span class="small dim">近1年雙軸</span></div>' + fshHtml + '</div>';
  }

  function renderWbFundamental(code, forceRefresh) {
    var c = String(code || "").toUpperCase();
    var statusEl = document.getElementById("wb-fund-status");
    var cache = wbLoadFundCache();
    if (!forceRefresh && cache.items[c]) {
      if (statusEl) statusEl.textContent = "✓ 基本面四圖已載入（FinMind 官方當日快取）";
      wbRenderFundChartsFromData(c, cache.items[c]);
      return;
    }
    // Render immediate placeholder/snapshot first so UI never hangs
    wbRenderFundChartsFromData(c, null);
    if (wbFundInFlight[c]) return;
    wbFundInFlight[c] = true;
    if (statusEl) statusEl.textContent = "⏳ 正在向官方 FinMind 按需載入 " + c + " 營收／5年河流／股利／外資持股...";

    var d2y = new Date(); d2y.setMonth(d2y.getMonth() - 37);
    var d5y = new Date(); d5y.setFullYear(d5y.getFullYear() - 5);
    var d10y = new Date(); d10y.setFullYear(d10y.getFullYear() - 10);
    var d1y = new Date(); d1y.setFullYear(d1y.getFullYear() - 1);
    var base = "https://api.finmindtrade.com/api/v4/data?data_id=" + encodeURIComponent(c) + "&dataset=";
    var urls = [
      base + "TaiwanStockMonthRevenue&start_date=" + d2y.toISOString().slice(0, 10),
      base + "TaiwanStockPER&start_date=" + d5y.toISOString().slice(0, 10),
      base + "TaiwanStockDividend&start_date=" + d10y.toISOString().slice(0, 10),
      base + "TaiwanStockShareholding&start_date=" + d1y.toISOString().slice(0, 10)
    ];

    Promise.all(urls.map(function(u) {
      return fetch(u).then(function(r) { return r.ok ? r.json() : null; }).catch(function() { return null; });
    })).then(function(arr) {
      delete wbFundInFlight[c];
      // 1) Parse Monthly Revenue + YoY/MoM
      var revRaw = (arr[0] && Array.isArray(arr[0].data)) ? arr[0].data : [];
      var revByYm = {};
      revRaw.forEach(function(r) {
        if (!r || !r.revenue_year || !r.revenue_month) return;
        var ym = r.revenue_year + "/" + (Number(r.revenue_month) < 10 ? "0" : "") + Number(r.revenue_month);
        revByYm[ym] = { ym: ym, yr: Number(r.revenue_year), mo: Number(r.revenue_month), revB: Number(r.revenue || 0) / 1e8 };
      });
      var ymKeys = Object.keys(revByYm).sort();
      var revOut = ymKeys.slice(-24).map(function(k) {
        var cur = revByYm[k];
        var prevYKey = (cur.yr - 1) + "/" + (cur.mo < 10 ? "0" : "") + cur.mo;
        var prevMKey = (cur.mo === 1 ? (cur.yr - 1) + "/12" : cur.yr + "/" + (cur.mo - 1 < 10 ? "0" : "") + (cur.mo - 1));
        var py = revByYm[prevYKey], pm = revByYm[prevMKey];
        return {
          ym: k, revB: Number(cur.revB.toFixed(2)),
          yoy: (py && py.revB > 0) ? Number((((cur.revB - py.revB) / py.revB) * 100).toFixed(1)) : null,
          mom: (pm && pm.revB > 0) ? Number((((cur.revB - pm.revB) / pm.revB) * 100).toFixed(1)) : null
        };
      });

      // 2) Parse 5Y PER/PBR (downsample to ~120 points for fast SVG)
      var perRaw = (arr[1] && Array.isArray(arr[1].data)) ? arr[1].data : [];
      var stride = Math.max(1, Math.floor(perRaw.length / 120));
      var perOut = [];
      for (var i = 0; i < perRaw.length; i += stride) {
        var r = perRaw[i];
        perOut.push({ d: String(r.date || ""), pe: Number(r.PER) > 0 ? Number(r.PER) : null, pb: Number(r.PBR) > 0 ? Number(r.PBR) : null });
      }
      if (perRaw.length) {
        var lr = perRaw[perRaw.length - 1];
        perOut.push({ d: String(lr.date || ""), pe: Number(lr.PER) > 0 ? Number(lr.PER) : null, pb: Number(lr.PBR) > 0 ? Number(lr.PBR) : null });
      }

      // 3) Parse Dividends grouped by year
      var divRaw = (arr[2] && Array.isArray(arr[2].data)) ? arr[2].data : [];
      var divByY = {};
      divRaw.forEach(function(r) {
        var yr = String(r.date || r.year || "").slice(0, 4);
        if (!yr) return;
        if (!divByY[yr]) divByY[yr] = { year: yr, cash: 0, stock: 0 };
        divByY[yr].cash += wbNum(r.CashEarningsDistribution) + wbNum(r.CashStatutorySurplus);
        divByY[yr].stock += wbNum(r.StockEarningsDistribution) + wbNum(r.StockStatutorySurplus);
      });
      var divOut = Object.keys(divByY).sort().slice(-10).map(function(y) {
        return { year: y, cash: Number(divByY[y].cash.toFixed(2)), stock: Number(divByY[y].stock.toFixed(2)) };
      });

      // 4) Parse Foreign Shareholding %
      var fshRaw = (arr[3] && Array.isArray(arr[3].data)) ? arr[3].data : [];
      var fStride = Math.max(1, Math.floor(fshRaw.length / 90));
      var fshOut = [];
      for (var fi = 0; fi < fshRaw.length; fi += fStride) {
        var fr = fshRaw[fi];
        if (fr && fr.ForeignInvestmentSharesRatio !== undefined) {
          fshOut.push({ date: String(fr.date || ""), ratio: wbNum(fr.ForeignInvestmentSharesRatio) });
        }
      }
      if (fshRaw.length && fshRaw[fshRaw.length - 1].ForeignInvestmentSharesRatio !== undefined) {
        var lfr = fshRaw[fshRaw.length - 1];
        fshOut.push({ date: String(lfr.date || ""), ratio: wbNum(lfr.ForeignInvestmentSharesRatio) });
      }

      var bundle = { rev: revOut, per: perOut, div: divOut, fsh: fshOut };
      if (revOut.length || perOut.length || divOut.length || fshOut.length) {
        wbSaveFundCache(c, bundle);
        if (statusEl) statusEl.textContent = "✓ 已從官方 FinMind 同步基本面四圖（營收 " + revOut.length + " 月 · 河流 " + perOut.length + " 點 · 股利 " + divOut.length + " 年）";
      } else {
        if (statusEl) statusEl.textContent = "⚠️ 離線環境或 ETF 暫無 FinMind 基本面明細，顯示系統內建估值快照";
      }
      if (wbActiveTab === "fundamental" && splitActiveCode === c) wbRenderFundChartsFromData(c, bundle);
    });
  }

  // --- 7. CSV & PNG 匯出 ---
  function wbExportCsv(code) {
    var p = STOCK_SERIES && STOCK_SERIES[code];
    if (!p || !Array.isArray(p.ohlc) || !p.ohlc.length) { showToast("目前無可匯出的個股價量資料"); return; }
    var chMap = {};
    (p.chips_daily || []).forEach(function(r) { chMap[r[0]] = r; });
    var lines = ["date,open,high,low,close,volume_lots,foreign_lots,trust_lots,dealer_lots"];
    for (var i = 0; i < p.ohlc.length; i++) {
      var dt = (p.dates && p.dates[i]) || "";
      var b = p.ohlc[i], ch = chMap[dt];
      lines.push([dt, b[0], b[1], b[2], b[3], (p.vols && p.vols[i]) || 0, ch ? ch[1] : "", ch ? ch[2] : "", ch ? ch[3] : ""].join(","));
    }
    downloadFile(code + "_" + (p.name || "stock") + "_250d.csv", "\uFEFF" + lines.join("\n") + "\n", "text/csv;charset=utf-8");
    showToast("✓ 已匯出 " + code + " " + (p.name || "") + " 250日價量籌碼 CSV");
  }

  function wbExportPng(code) {
    var paneId = wbActiveTab === "basic" ? "split-basic-pane" : ("wb-pane-" + wbActiveTab);
    var pane = document.getElementById(paneId);
    var svg = pane ? pane.querySelector("svg") : null;
    if (!svg) { showToast("目前分頁尚無可匯出之圖表"); return; }
    try {
      var clone = svg.cloneNode(true);
      var vb = (clone.getAttribute("viewBox") || "0 0 980 340").split(/\s+/).map(Number);
      var sw = vb[2] || 980, sh = vb[3] || 340;
      clone.setAttribute("width", String(sw));
      clone.setAttribute("height", String(sh));
      var cs = getComputedStyle(document.documentElement);
      var xml = new XMLSerializer().serializeToString(clone)
        .replace(/var\(--up\)/g, cs.getPropertyValue("--up").trim() || "#dc2626")
        .replace(/var\(--down\)/g, cs.getPropertyValue("--down").trim() || "#059669")
        .replace(/var\(--muted\)/g, cs.getPropertyValue("--muted").trim() || "#64748b")
        .replace(/var\(--ink-2\)/g, cs.getPropertyValue("--ink-2").trim() || "#334155")
        .replace(/var\(--ink\)/g, cs.getPropertyValue("--ink").trim() || "#0f172a")
        .replace(/var\(--accent-hi\)/g, cs.getPropertyValue("--accent-hi").trim() || "#2563eb")
        .replace(/var\(--warn\)/g, cs.getPropertyValue("--warn").trim() || "#b45309");
      var img = new Image();
      img.onload = function() {
        var canvas = document.createElement("canvas");
        canvas.width = sw * 2; canvas.height = sh * 2;
        var ctx = canvas.getContext("2d");
        ctx.fillStyle = cs.getPropertyValue("--surface").trim() || "#ffffff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.scale(2, 2);
        ctx.drawImage(img, 0, 0, sw, sh);
        var a = document.createElement("a");
        a.download = code + "_" + wbActiveTab + ".png";
        a.href = canvas.toDataURL("image/png");
        document.body.appendChild(a); a.click(); document.body.removeChild(a);
        showToast("✓ 已匯出高解析圖表 PNG：" + a.download);
      };
      img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml);
    } catch (e) {
      showToast("匯出 PNG 失敗：" + e.message);
    }
  }

  // --- 7B. 萬次模擬・歷史回放・5大形態・台股進場前風控工作台 ---
  var tmLastCode = null;

  function tmTickSizeJs(price) {
    var p = Number(price || 0);
    if (p < 10) return 0.01;
    if (p < 50) return 0.05;
    if (p < 100) return 0.1;
    if (p < 500) return 0.5;
    if (p < 1000) return 1.0;
    return 5.0;
  }

  function tmTickRoundJs(price, dir) {
    var p = Number(price || 0);
    if (!isFinite(p) || p <= 0) return 0;
    var tk = tmTickSizeJs(p);
    var st = p / tk;
    var v = dir === "down" ? Math.floor(st + 1e-9) * tk : (dir === "up" ? Math.ceil(st - 1e-9) * tk : Math.round(st) * tk);
    return Math.round(Math.max(tk, v) * 100) / 100;
  }

  function tmMulberry32(seed) {
    var a = (seed >>> 0) || 19;
    return function() {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function tmPctSorted(sortedArr, q) {
    if (!sortedArr.length) return 0;
    var idx = Math.min(sortedArr.length - 1, Math.max(0, Math.floor(q * sortedArr.length)));
    return sortedArr[idx];
  }

  function runClientTimeMachine10k(ohlc, entry, stop, target, horizonDays, replays, seed) {
    var bars = (Array.isArray(ohlc) ? ohlc : []).filter(function(b) {
      return Array.isArray(b) && b.length >= 4 && b[0] > 0 && b[1] > 0 && b[2] > 0 && b[3] > 0;
    });
    var H = Math.max(1, Math.min(60, parseInt(horizonDays, 10) || 10));
    var N = Math.max(1000, Math.min(20000, parseInt(replays, 10) || 10000));
    var E = Number(entry), SL = Number(stop), TP = Number(target);
    if (bars.length < 21 || !(SL > 0 && SL < E && E < TP)) {
      return { available: false, replays: N, seed: seed || 19, horizon_days: H, reason: "歷史日K不足20根或須滿足 停損價 < 進場價 < 目標價" };
    }
    var pool = [];
    for (var i = 1; i < bars.length; i++) {
      var pc = bars[i - 1][3];
      if (!(pc > 0)) continue;
      var cr = bars[i][3] / pc;
      if (cr > 1.35 || cr < 0.65) continue;
      pool.push([bars[i][0] / pc, Math.max(bars[i][1], bars[i][0], bars[i][3]) / pc, Math.min(bars[i][2], bars[i][0], bars[i][3]) / pc, cr]);
    }
    if (pool.length < 20) {
      return { available: false, replays: N, seed: seed || 19, horizon_days: H, reason: "有效日K抽樣池不足 20 根" };
    }
    var rng = tmMulberry32(seed || 19);
    var pLen = pool.length;
    var risk = E - SL;
    var rTarget = Math.round(((TP - E) / risk) * 10000) / 10000;
    var nTarget = 0, nStop = 0, nNeither = 0, nGreen = 0, sumR = 0;
    var closes = new Float64Array(N);
    var ddArr = new Float64Array(N);
    var bandCols = [];
    for (var s0 = 0; s0 < H; s0++) bandCols.push(new Float64Array(N));

    for (var n = 0; n < N; n++) {
      var cur = E, minLo = E, st = 0;
      for (var s = 0; s < H; s++) {
        var rBar = pool[Math.floor(rng() * pLen)];
        var hi = cur * rBar[1], lo = cur * rBar[2], cl = cur * rBar[3];
        if (lo < minLo) minLo = lo;
        if (st === 0) {
          if (lo <= SL) st = -1;
          else if (hi >= TP) st = 1;
        }
        cur = cl;
        bandCols[s][n] = cur;
      }
      closes[n] = cur;
      ddArr[n] = ((minLo - E) / E) * 100.0;
      if (st === 1) { nTarget++; nGreen++; sumR += rTarget; }
      else if (st === -1) { nStop++; sumR -= 1.0; }
      else { nNeither++; if (cur > E) nGreen++; sumR += (cur - E) / risk; }
    }

    var bands = [[Math.round(E * 100) / 100, Math.round(E * 100) / 100, Math.round(E * 100) / 100, Math.round(E * 100) / 100, Math.round(E * 100) / 100]];
    var qs = [0.05, 0.25, 0.50, 0.75, 0.95];
    for (var s2 = 0; s2 < H; s2++) {
      var col = Array.prototype.slice.call(bandCols[s2]).sort(function(a, b) { return a - b; });
      bands.push(qs.map(function(q) { return Math.round(tmPctSorted(col, q) * 100) / 100; }));
    }
    var srtC = Array.prototype.slice.call(closes).sort(function(a, b) { return a - b; });
    var srtDd = Array.prototype.slice.call(ddArr).sort(function(a, b) { return a - b; });
    var pTarget = nTarget / N, pStop = nStop / N, pNeither = nNeither / N, pGreen = nGreen / N;
    var avgR = Math.round((sumR / N) * 1000) / 1000;
    var loH = Math.round(tmPctSorted(srtC, 0.01) * 100) / 100;
    var hiH = Math.round(tmPctSorted(srtC, 0.99) * 100) / 100;
    var bins = new Array(24).fill(0);
    var bw = (hiH - loH) / 24;
    for (var k = 0; k < srtC.length; k++) {
      var bi = bw > 0 ? Math.floor((srtC[k] - loH) / bw) : 0;
      if (bi >= 0 && bi < 24) bins[bi]++;
    }

    var decided = pTarget + pStop;
    var breakeven = 1.0 / (1.0 + Math.max(0.05, rTarget));
    var vShort = "萬次區間震盪", vLevel = "neutral", vText = "", vNotes = [];
    var decShare = null, edgePp = null;
    if (decided <= 1e-9) {
      vText = "萬次模擬在 " + H + " 日內皆未觸及目標或停損，勝負完全取決於到期收盤價。";
    } else {
      var share = pTarget / decided;
      edgePp = Math.round((share - breakeven) * 1000) / 10;
      decShare = Math.round(share * 1000) / 10;
      var oneR = Math.abs(rTarget - 1.0) < 0.02;
      if (Math.abs(edgePp) < 5.0) { vShort = oneR ? "萬次接近丟硬幣" : "萬次接近損平"; vLevel = "coin_flip"; }
      else if (Math.abs(edgePp) < 15.0) { vShort = edgePp > 0 ? "萬次略偏多" : "萬次略偏空"; vLevel = edgePp > 0 ? "lean_bull" : "lean_bear"; }
      else { vShort = edgePp > 0 ? "萬次顯著偏多" : "萬次顯著偏空"; vLevel = edgePp > 0 ? "strong_bull" : "strong_bear"; }
      vText = vShort + "：在 " + rTarget.toFixed(2) + "R 風報比下，已分勝負路徑須達 " + (breakeven * 100).toFixed(1) + "% 先觸目標才損平，萬次實測為 " + decShare.toFixed(1) + "%（優勢 " + (edgePp >= 0 ? "+" : "") + edgePp.toFixed(1) + "pp；先觸目標 " + (pTarget * 100).toFixed(1) + "% vs 先觸停損 " + (pStop * 100).toFixed(1) + "%）。";
      if (pNeither * 100 > 40.0) vNotes.push("萬次模擬有 " + (pNeither * 100).toFixed(1) + "% 在 " + H + " 個交易日到期時仍未觸價，最終損益取決於到期收盤。");
      if (Math.abs(edgePp) >= 5.0 && avgR !== 0 && ((avgR > 0) !== (edgePp > 0))) vNotes.push("萬次平均期望為 " + (avgR >= 0 ? "+" : "") + avgR.toFixed(3) + "R，與先觸價勝率方向相反：未觸價到期路徑拉動了整體期望值。");
    }

    return {
      available: true, replays: N, seed: seed || 19, horizon_days: H, pool_bars: pLen,
      p_target: Math.round(pTarget * 10000) / 10000, p_stop: Math.round(pStop * 10000) / 10000,
      p_neither: Math.round(pNeither * 10000) / 10000, p_green: Math.round(pGreen * 10000) / 10000,
      p_target_pct: Math.round(pTarget * 1000) / 10, p_stop_pct: Math.round(pStop * 1000) / 10,
      p_neither_pct: Math.round(pNeither * 1000) / 10, p_green_pct: Math.round(pGreen * 1000) / 10,
      avg_R: avgR, r_at_target: Math.round(rTarget * 100) / 100,
      breakeven_win_pct: Math.round(breakeven * 1000) / 10, decided_target_share_pct: decShare, edge_pp: edgePp,
      median_close: Math.round(tmPctSorted(srtC, 0.50) * 100) / 100,
      p5_close: Math.round(tmPctSorted(srtC, 0.05) * 100) / 100,
      p25_close: Math.round(tmPctSorted(srtC, 0.25) * 100) / 100,
      p75_close: Math.round(tmPctSorted(srtC, 0.75) * 100) / 100,
      p95_close: Math.round(tmPctSorted(srtC, 0.95) * 100) / 100,
      max_dd_p95_pct: Math.round(tmPctSorted(srtDd, 0.05) * 100) / 100,
      bands: bands, hist: { lo: loH, hi: hiH, bins: bins },
      verdict_short: vShort, verdict_level: vLevel, verdict: vText, verdict_notes: vNotes
    };
  }

  function runHistReplayJs(ohlc, dates, stopPct, targetR, horizonDays) {
    var bars = (Array.isArray(ohlc) ? ohlc : []).filter(function(b) { return Array.isArray(b) && b.length >= 4 && b[3] > 0; });
    var n = bars.length, H = Math.max(1, Math.min(60, parseInt(horizonDays, 10) || 10));
    if (n < H + 5 || !(stopPct > 0) || !(targetR > 0)) return { sessions: n, triggered: 0, target: 0, stop: 0, close: 0, green: 0, win_rate_pct: null, avg_R: null, trades: [] };
    var frac = stopPct / 100.0, trades = [], i = 0;
    while (i < n - H) {
      var e = bars[i][3], sl = e * (1 - frac), risk = e - sl;
      if (!(risk > 0)) { i++; continue; }
      var tp = e + targetR * risk, oc = "close", ex = i + H;
      for (var j = i + 1; j < Math.min(n, i + H + 1); j++) {
        if (bars[j][2] <= sl) { oc = "stop"; ex = j; break; }
        if (bars[j][1] >= tp) { oc = "target"; ex = j; break; }
      }
      var rv = oc === "target" ? targetR : (oc === "stop" ? -1.0 : (bars[ex][3] - e) / risk);
      trades.push({ date: (dates && dates[i]) ? String(dates[i]) : ("T-" + (n - i)), entry: Math.round(e * 100) / 100, stop: Math.round(sl * 100) / 100, target: Math.round(tp * 100) / 100, outcome: oc, R: Math.round(rv * 100) / 100 });
      i = ex + 1;
    }
    var trig = trades.length;
    var nt = trades.filter(function(x) { return x.outcome === "target"; }).length;
    var ns = trades.filter(function(x) { return x.outcome === "stop"; }).length;
    var nc = trades.filter(function(x) { return x.outcome === "close"; }).length;
    var ng = trades.filter(function(x) { return x.R > 0; }).length;
    var avgR = trig ? Math.round((trades.reduce(function(a, x) { return a + x.R; }, 0) / trig) * 1000) / 1000 : null;
    return { sessions: n, triggered: trig, target: nt, stop: ns, close: nc, green: ng, win_rate_pct: trig ? Math.round((ng / trig) * 1000) / 10 : null, avg_R: avgR, trades: trades.slice(-10) };
  }

  function evaluateTmPretradeJs(entry, stop, target, budgetNtd, maxLossNtd, maxPosPct, minRr, pack, mc) {
    var E = Number(entry), SL = Number(stop), TP = Number(target);
    var budget = Math.max(0, Number(budgetNtd || 500000));
    var maxLoss = Math.max(0, Number(maxLossNtd || 10000));
    var maxPos = Math.max(5, Math.min(100, Number(maxPosPct || 25)));
    var minR = Math.max(0.5, Number(minRr || 1.5));
    var isEtf = !!(pack && String(pack.code || splitActiveCode || "").indexOf("00") === 0);
    var taxRate = isEtf ? 0.001 : 0.003;
    var effFee = 0.001425 * 0.6;
    var blocks = [], warns = [], checks = [];
    if (!(SL > 0 && SL < E && E < TP)) {
      blocks.push("多單價位必須滿足 停損價 < 進場價 < 目標價");
      return { status: "BLOCK", blocks: blocks, warnings: warns, checks: [{ name: "價位結構", status: "BLOCK", detail: blocks[0] }], sizing: { shares: 0, lots: 0, odd_shares: 0, gross_buy_ntd: 0, pos_weight_pct: 0, est_max_loss_ntd: 0, est_net_profit_ntd: 0, net_rr: 0, binding_limit: "價位無效" } };
    }
    var risk = E - SL, rr = Math.round(((TP - E) / risk) * 100) / 100, rPct = Math.round((risk / E) * 10000) / 100;
    if (rPct < 0.5) { blocks.push("停損距離過窄 (" + rPct.toFixed(2) + "% < 0.5%)"); checks.push({ name: "停損結構", status: "BLOCK", detail: "風險幅過窄" }); }
    else if (rPct > 15.0) { warns.push("停損距離偏寬 (" + rPct.toFixed(1) + "% > 15%)"); checks.push({ name: "停損結構", status: "WARN", detail: "風險幅偏寬 -" + rPct.toFixed(1) + "%" }); }
    else checks.push({ name: "停損結構", status: "PASS", detail: "每股風險 " + risk.toFixed(2) + " 元 (-" + rPct.toFixed(2) + "%)" });

    if (rr < minR) { blocks.push("風報比 " + rr.toFixed(2) + "x 低於門檻 " + minR.toFixed(2) + "x"); checks.push({ name: "風報比", status: "BLOCK", detail: rr.toFixed(2) + "x < " + minR.toFixed(2) + "x" }); }
    else checks.push({ name: "風報比", status: "PASS", detail: rr.toFixed(2) + "x ≥ " + minR.toFixed(2) + "x" });

    var costStopPerSh = risk + E * effFee + SL * (effFee + taxRate);
    var shLoss = Math.floor(maxLoss / Math.max(0.01, costStopPerSh));
    var shPos = Math.floor((budget * maxPos / 100.0) / (E * (1 + effFee)));
    var shCash = Math.floor((budget * 0.90) / (E * (1 + effFee)));
    var cands = [["單筆最大虧損上限", shLoss], ["單檔權重上限(" + maxPos + "%)", shPos], ["現金緩衝(10%)", shCash]];
    cands.sort(function(a, b) { return a[1] - b[1]; });
    var bindLbl = cands[0][0], shares = Math.max(0, cands[0][1]);
    var lots = Math.floor(shares / 1000), odd = shares % 1000;
    var grossBuy = Math.round(shares * E);
    var buyFee = shares > 0 ? Math.max(20, Math.round(grossBuy * effFee)) : 0;
    var slGross = Math.round(shares * SL), slFee = shares > 0 ? Math.max(20, Math.round(slGross * effFee)) : 0, slTax = shares > 0 ? Math.round(slGross * taxRate) : 0;
    var estMaxLoss = shares > 0 ? ((grossBuy + buyFee) - (slGross - slFee - slTax)) : 0;
    var tpGross = Math.round(shares * TP), tpFee = shares > 0 ? Math.max(20, Math.round(tpGross * effFee)) : 0, tpTax = shares > 0 ? Math.round(tpGross * taxRate) : 0;
    var estNetProfit = shares > 0 ? ((tpGross - tpFee - tpTax) - (grossBuy + buyFee)) : 0;
    var posW = budget > 0 ? Math.round((grossBuy / budget) * 1000) / 10 : 0;
    if (shares <= 0) { blocks.push("依單筆最大虧損與資金上限，可買股數為 0 股"); checks.push({ name: "倉位與虧損額度", status: "BLOCK", detail: "可買股數 0 股" }); }
    else checks.push({ name: "倉位與虧損額度", status: "PASS", detail: shares.toLocaleString() + " 股 (" + lots + "張+" + odd + "股，受限於" + bindLbl + ")" });

    var alerts = (pack && Array.isArray(pack.alerts)) ? pack.alerts : [];
    var isDisp = alerts.some(function(a) { return a && a.type === "disposal"; });
    var isNot = alerts.some(function(a) { return a && a.type === "notice"; });
    var hasRf = !!(pack && Array.isArray(pack.red_flags) && pack.red_flags.length);
    if (isDisp || hasRf) { blocks.push("處置股或重大紅旗警示"); checks.push({ name: "監理排雷", status: "BLOCK", detail: "處置／紅旗攔截" }); }
    else if (isNot) { warns.push("官方注意股，短線波動大"); checks.push({ name: "監理排雷", status: "WARN", detail: "官方注意股" }); }
    else checks.push({ name: "監理排雷", status: "PASS", detail: "無處置或重大紅旗" });

    var at = (pack && pack.anti_trap) ? pack.anti_trap : null;
    if (at && at.severity === "block") {
      var atBlockTxt = at.summary || (Array.isArray(at.reasons) ? at.reasons.join("；") : "高危養套殺結構");
      blocks.push("反養套殺風控攔截：" + atBlockTxt);
      checks.push({ name: "反養套殺籌碼", status: "BLOCK", detail: (Array.isArray(at.flags) ? at.flags.join(" / ") : "BLOCK") });
    } else if (at && at.severity === "warn") {
      var atWarnTxt = at.summary || (Array.isArray(at.reasons) ? at.reasons.join("；") : "籌碼警示");
      warns.push("反養套殺警示：" + atWarnTxt);
      checks.push({ name: "反養套殺籌碼", status: "WARN", detail: (Array.isArray(at.flags) ? at.flags.join(" / ") : "WARN") });
    } else if (at) {
      checks.push({ name: "反養套殺籌碼", status: "PASS", detail: "融資／設質／當沖／分點無高危結構" });
    }

    if (mc && mc.available) {
      var ar = Number(mc.avg_R || 0);
      if (mc.verdict_level === "strong_bear" || ar <= -0.15) {
        blocks.push("萬次模擬顯著不利（" + mc.verdict_short + "，萬次期望 " + (ar >= 0 ? "+" : "") + ar.toFixed(3) + "R）");
        checks.push({ name: "萬次模擬檢驗", status: "BLOCK", detail: mc.verdict_short + " · " + (ar >= 0 ? "+" : "") + ar.toFixed(3) + "R" });
      } else if (mc.verdict_level === "lean_bear" || mc.verdict_level === "coin_flip" || ar < 0) {
        warns.push("萬次模擬優勢有限（" + mc.verdict_short + "，萬次期望 " + (ar >= 0 ? "+" : "") + ar.toFixed(3) + "R）");
        checks.push({ name: "萬次模擬檢驗", status: "WARN", detail: mc.verdict_short + " · " + (ar >= 0 ? "+" : "") + ar.toFixed(3) + "R" });
      } else {
        checks.push({ name: "萬次模擬檢驗", status: "PASS", detail: mc.verdict_short + " · " + (ar >= 0 ? "+" : "") + ar.toFixed(3) + "R" });
      }
    }
    var status = blocks.length ? "BLOCK" : (warns.length ? "WARN" : "PASS");
    return { status: status, blocks: blocks, warnings: warns, checks: checks, sizing: { shares: shares, lots: lots, odd_shares: odd, binding_limit: bindLbl, gross_buy_ntd: grossBuy, pos_weight_pct: posW, est_max_loss_ntd: estMaxLoss, est_net_profit_ntd: estNetProfit, net_rr: estMaxLoss > 0 ? Math.round((estNetProfit / estMaxLoss) * 100) / 100 : 0 } };
  }

  function renderTmFanChartSvg(mc, entry, stop, target) {
    var bands = (mc && Array.isArray(mc.bands)) ? mc.bands : [];
    if (bands.length < 2) return '<div class="small dim">資料不足以繪製萬次扇形圖</div>';
    var W = 560, H = 130, padL = 52, padR = 56, padT = 16, padB = 22;
    var vals = [entry, stop, target];
    bands.forEach(function(b) { vals.push(b[0], b[4]); });
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
    var span = (hi - lo) || 1;
    lo -= span * 0.06; hi += span * 0.06;
    var n = bands.length - 1;
    var xOf = function(i) { return padL + (i / n) * (W - padL - padR); };
    var yOf = function(v) { return padT + ((hi - v) / (hi - lo)) * (H - padT - padB); };

    var poly = function(hiIdx, loIdx) {
      var pts = [];
      for (var i = 0; i <= n; i++) pts.push(xOf(i).toFixed(1) + "," + yOf(bands[i][hiIdx]).toFixed(1));
      for (var j = n; j >= 0; j--) pts.push(xOf(j).toFixed(1) + "," + yOf(bands[j][loIdx]).toFixed(1));
      return pts.join(" ");
    };
    var medPts = [];
    for (var m = 0; m <= n; m++) medPts.push(xOf(m).toFixed(1) + "," + yOf(bands[m][2]).toFixed(1));

    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block;" aria-label="萬次模擬機率扇形圖">';
    // 水平參考格線
    for (var g = 0; g <= 4; g++) {
      var gv = lo + (hi - lo) * (g / 4);
      var gy = yOf(gv).toFixed(1);
      svg += '<line x1="' + padL + '" y1="' + gy + '" x2="' + (W - padR) + '" y2="' + gy + '" stroke="var(--border)" stroke-width="0.8"/>';
      svg += '<text x="' + (padL - 5) + '" y="' + (Number(gy) + 3.5) + '" text-anchor="end" font-size="13.5" fill="var(--muted)" font-family="var(--font-mono)">' + gv.toFixed(1) + '</text>';
    }
    // P5-P95 (90%) & P25-P75 (50%) 機率扇形帶
    svg += '<polygon points="' + poly(4, 0) + '" fill="rgba(59,130,246,0.16)" stroke="none"/>';
    svg += '<polygon points="' + poly(3, 1) + '" fill="rgba(59,130,246,0.32)" stroke="none"/>';
    svg += '<polyline points="' + medPts.join(" ") + '" fill="none" stroke="var(--accent-hi)" stroke-width="2.2"/>';

    // 目標 / 進場 / 停損線
    var lines = [
      { v: target, c: "var(--up)", lbl: "目標 " + target.toFixed(1), dash: "5,3" },
      { v: entry, c: "var(--ink-2)", lbl: "進場 " + entry.toFixed(1), dash: "2,2" },
      { v: stop, c: "var(--down)", lbl: "停損 " + stop.toFixed(1), dash: "5,3" }
    ];
    lines.forEach(function(ln) {
      var yy = yOf(ln.v).toFixed(1);
      svg += '<line x1="' + padL + '" y1="' + yy + '" x2="' + (W - padR) + '" y2="' + yy + '" stroke="' + ln.c + '" stroke-width="1.3" stroke-dasharray="' + ln.dash + '"/>';
      svg += '<text x="' + (W - padR + 4) + '" y="' + (Number(yy) + 3.5) + '" font-size="13.5" font-weight="700" fill="' + ln.c + '" font-family="var(--font-mono)">' + ln.lbl + '</text>';
    });
    // X 軸標籤
    [0, Math.floor(n / 2), n].forEach(function(ti) {
      svg += '<text x="' + xOf(ti).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" font-size="13.5" fill="var(--muted)" font-family="var(--font-mono)">T+' + ti + '日</text>';
    });
    svg += '<text x="' + padL + '" y="13" font-size="13.5" font-weight="700" fill="var(--ink-2)">萬次機率扇形帶（深藍50% · 淺藍90% · 實線中位數）</text>';
    svg += '</svg>';
    return svg;
  }

  function renderTmHistSvg(mc, entry, stop, target) {
    var h = mc && mc.hist;
    if (!h || !Array.isArray(h.bins) || !h.bins.length) return '<div class="small dim">無終值分布資料</div>';
    var W = 400, H = 130, padL = 34, padR = 14, padT = 16, padB = 26;
    var bins = h.bins, nb = bins.length, maxC = Math.max.apply(null, bins) || 1;
    var lo = Number(h.lo), hi = Number(h.hi), span = (hi - lo) || 1;
    var barW = (W - padL - padR) / nb;
    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block;" aria-label="萬次到期終值分布直方圖">';
    for (var i = 0; i < nb; i++) {
      var midP = lo + ((i + 0.5) / nb) * span;
      var bh = (bins[i] / maxC) * (H - padT - padB);
      var bx = padL + i * barW;
      var by = H - padB - bh;
      var fill = midP >= entry ? "rgba(239,68,68,0.68)" : "rgba(16,185,129,0.65)";
      svg += '<rect x="' + (bx + 1).toFixed(1) + '" y="' + by.toFixed(1) + '" width="' + Math.max(2, barW - 2).toFixed(1) + '" height="' + Math.max(1, bh).toFixed(1) + '" rx="2" fill="' + fill + '"><title>' + midP.toFixed(2) + ' 元：' + bins[i] + ' 次</title></rect>';
    }
    var markX = function(v, col, lbl) {
      if (v < lo || v > hi) return;
      var xx = padL + ((v - lo) / span) * (W - padL - padR);
      svg += '<line x1="' + xx.toFixed(1) + '" y1="' + padT + '" x2="' + xx.toFixed(1) + '" y2="' + (H - padB) + '" stroke="' + col + '" stroke-width="1.5" stroke-dasharray="4,2"/>';
      svg += '<text x="' + xx.toFixed(1) + '" y="' + (H - padB + 12) + '" text-anchor="middle" font-size="13.5" font-weight="700" fill="' + col + '">' + lbl + '</text>';
    };
    markX(stop, "var(--down)", "停損");
    markX(entry, "var(--ink)", "進場");
    markX(target, "var(--up)", "目標");
    svg += '<text x="' + padL + '" y="' + (H - 6) + '" font-size="13.5" fill="var(--muted)" font-family="var(--font-mono)">P1 ' + lo.toFixed(1) + '</text>';
    svg += '<text x="' + (W - padR) + '" y="' + (H - 6) + '" text-anchor="end" font-size="13.5" fill="var(--muted)" font-family="var(--font-mono)">P99 ' + hi.toFixed(1) + '</text>';
    svg += '<text x="' + padL + '" y="14" font-size="13.5" font-weight="700" fill="var(--ink-2)">萬次到期價格分布（紅獲利／綠虧損）</text>';
    svg += '</svg>';
    return svg;
  }

  function syncTmInputsForStock(code, forceReset) {
    var p = STOCK_SERIES && STOCK_SERIES[code];
    if (!p) return;
    var inE = document.getElementById("tm-in-entry");
    var inSR = document.getElementById("tm-in-stop-rule");
    var inSL = document.getElementById("tm-in-stop");
    var inTR = document.getElementById("tm-in-target-rule");
    var inTP = document.getElementById("tm-in-target");
    if (!inE || !inSL || !inTP) return;
    if (!forceReset && tmLastCode === code) return;
    tmLastCode = code;
    var plan = (p.tm && p.tm.plan && p.tm.plan.valid) ? p.tm.plan : null;
    var e = plan ? Number(plan.entry) : tmTickRoundJs(p.close || 100, "nearest");
    var sl = plan ? Number(plan.stop) : (p.ref_stop && p.ref_stop < e ? Number(p.ref_stop) : tmTickRoundJs(e * 0.94, "down"));
    var tp = plan ? Number(plan.target) : (p.ref_target && p.ref_target > e ? Number(p.ref_target) : tmTickRoundJs(e + 2 * (e - sl), "up"));
    inE.value = e.toFixed(2);
    inSL.value = sl.toFixed(2);
    inTP.value = tp.toFixed(2);
    if (inSR) inSR.value = "default";
    if (inTR) inTR.value = "default";
  }

  function applyTmRuleSelectors(code) {
    var p = STOCK_SERIES && STOCK_SERIES[code];
    var inE = document.getElementById("tm-in-entry");
    var inSR = document.getElementById("tm-in-stop-rule");
    var inSL = document.getElementById("tm-in-stop");
    var inTR = document.getElementById("tm-in-target-rule");
    var inTP = document.getElementById("tm-in-target");
    if (!p || !inE || !inSL || !inTP) return;
    var e = Number(inE.value || p.close || 0);
    if (!(e > 0)) return;
    var sr = inSR ? inSR.value : "default";
    var atr = Number(p.atr14 || 0);
    if (sr === "default") {
      var dSl = (p.tm && p.tm.plan && p.tm.plan.stop) ? Number(p.tm.plan.stop) : (p.ref_stop || e * 0.94);
      inSL.value = tmTickRoundJs(dSl < e ? dSl : e * 0.94, "down").toFixed(2);
    } else if (sr === "atr15") {
      inSL.value = tmTickRoundJs(e - (atr > 0 ? 1.5 * atr : e * 0.045), "down").toFixed(2);
    } else if (sr === "atr20") {
      inSL.value = tmTickRoundJs(e - (atr > 0 ? 2.0 * atr : e * 0.06), "down").toFixed(2);
    } else if (sr === "pct5") {
      inSL.value = tmTickRoundJs(e * 0.95, "down").toFixed(2);
    } else if (sr === "pct8") {
      inSL.value = tmTickRoundJs(e * 0.92, "down").toFixed(2);
    }
    var sl = Number(inSL.value || 0);
    var risk = Math.max(0.01, e - sl);
    var tr = inTR ? inTR.value : "default";
    if (tr === "default") {
      var dTp = (p.tm && p.tm.plan && p.tm.plan.target) ? Number(p.tm.plan.target) : (p.ref_target || e + 2 * risk);
      inTP.value = tmTickRoundJs(dTp > e ? dTp : e + 2 * risk, "up").toFixed(2);
    } else if (tr === "1R" || tr === "1.5R" || tr === "2R" || tr === "3R") {
      var rm = parseFloat(tr);
      inTP.value = tmTickRoundJs(e + rm * risk, "up").toFixed(2);
    }
  }

  function renderWbTimeMachine(code, forceCustomRun) {
    var box = document.getElementById("wb-tm-content");
    if (!box) return;
    var p = STOCK_SERIES && STOCK_SERIES[code];
    if (!p) { box.innerHTML = '<div class="warn-box">找不到個股歷史日K資料</div>'; return; }
    syncTmInputsForStock(code, false);

    var entry = Number((document.getElementById("tm-in-entry") || {}).value || p.close || 0);
    var stop = Number((document.getElementById("tm-in-stop") || {}).value || 0);
    var target = Number((document.getElementById("tm-in-target") || {}).value || 0);
    var horizon = parseInt((document.getElementById("tm-in-horizon") || {}).value, 10) || 10;
    var budget = Number((document.getElementById("tm-in-budget") || {}).value || 500000);
    var maxLoss = Number((document.getElementById("tm-in-maxloss") || {}).value || 10000);
    var maxPos = Number((document.getElementById("tm-in-maxpos") || {}).value || 25);
    var minRr = Number((document.getElementById("tm-in-minrr") || {}).value || 1.5);

    var usePre = (!forceCustomRun && p.tm && p.tm.available && p.tm.plan &&
      Math.abs(Number(p.tm.plan.entry) - entry) < 0.01 &&
      Math.abs(Number(p.tm.plan.stop) - stop) < 0.01 &&
      Math.abs(Number(p.tm.plan.target) - target) < 0.01 &&
      Number(p.tm.mc.horizon_days) === horizon);

    var mc = usePre ? p.tm.mc : runClientTimeMachine10k(p.ohlc, entry, stop, target, horizon, 10000, 19);
    var riskPct = (entry > 0 && stop > 0 && entry > stop) ? ((entry - stop) / entry * 100.0) : 0;
    var rMult = (entry > stop && target > entry) ? ((target - entry) / (entry - stop)) : 0;
    var hist = usePre ? p.tm.history : runHistReplayJs(p.ohlc, p.dates, riskPct, rMult, horizon);
    var pretrade = evaluateTmPretradeJs(entry, stop, target, budget, maxLoss, maxPos, minRr, p, mc);
    var setups = (p.tm && Array.isArray(p.tm.setups)) ? p.tm.setups : [];

    var setupHtml = '<div class="tm-setup-strip"><span class="small dim" style="font-weight:600;">🔍 日線經典形態掃描：</span>' +
      (setups.length
        ? setups.map(function(s) { return '<span class="wb-pat-pill ' + escHtml(s.tone || "bull") + '" title="' + escHtml(s.detail || "") + '">' + escHtml(s.label) + '</span>'; }).join("")
        : '<span class="small dim">今日無特殊突破／旗形／超賣反彈觸發（正常整理）</span>') +
      '</div>';

    if (!mc || !mc.available) {
      box.innerHTML = setupHtml + '<div class="warn-box">⚠️ 無法執行萬次模擬：' + escHtml((mc && mc.reason) || "請確認停損價 < 進場價 < 目標價且歷史日K ≥ 20 根") + '</div>';
      return;
    }

    var vTone = (mc.verdict_level === "strong_bull" || mc.verdict_level === "lean_bull") ? "bull"
      : ((mc.verdict_level === "strong_bear" || mc.verdict_level === "lean_bear") ? "bear" : "neutral");
    var notesHtml = (Array.isArray(mc.verdict_notes) && mc.verdict_notes.length)
      ? ('<div class="small dim" style="margin-top:4px;">' + mc.verdict_notes.map(function(x) { return "• " + escHtml(x); }).join("<br/>") + '</div>')
      : "";

    var kpiHtml = '<div class="tm-kpi-grid">' +
      '<div class="tm-kpi"><div class="lbl">萬次先觸目標</div><div class="val up">' + Number(mc.p_target_pct).toFixed(1) + '%</div><div class="sub">損平門檻 ' + Number(mc.breakeven_win_pct || 50).toFixed(1) + '%</div></div>' +
      '<div class="tm-kpi"><div class="lbl">萬次先觸停損</div><div class="val down">' + Number(mc.p_stop_pct).toFixed(1) + '%</div><div class="sub">保守停損優先判定</div></div>' +
      '<div class="tm-kpi"><div class="lbl">萬次收紅勝率</div><div class="val ' + (mc.p_green_pct >= 50 ? "up" : "down") + '">' + Number(mc.p_green_pct).toFixed(1) + '%</div><div class="sub">未觸價 ' + Number(mc.p_neither_pct).toFixed(1) + '%</div></div>' +
      '<div class="tm-kpi"><div class="lbl">萬次平均期望R</div><div class="val ' + (mc.avg_R > 0 ? "up" : (mc.avg_R < 0 ? "down" : "")) + '">' + (mc.avg_R >= 0 ? "+" : "") + Number(mc.avg_R).toFixed(3) + 'R</div><div class="sub">目標倍數 ' + Number(mc.r_at_target).toFixed(2) + 'R</div></div>' +
      '<div class="tm-kpi"><div class="lbl">萬次到期中位價</div><div class="val">' + Number(mc.median_close).toFixed(2) + '</div><div class="sub">P5 ' + Number(mc.p5_close).toFixed(1) + ' ~ P95 ' + Number(mc.p95_close).toFixed(1) + '</div></div>' +
      '<div class="tm-kpi"><div class="lbl">萬次P95最大回撤</div><div class="val down">' + Number(mc.max_dd_p95_pct).toFixed(1) + '%</div><div class="sub">樣本池 ' + mc.pool_bars + ' 根日K</div></div>' +
      '</div>';

    var verdictHtml = '<div class="tm-verdict-box ' + vTone + '">' +
      '<div><b>🎯 ' + escHtml(mc.verdict) + '</b></div>' + notesHtml +
      '<div class="small dim" style="margin-top:4px;">註：萬次模擬以 ' + escHtml(code) + ' 自身近 ' + mc.pool_bars + ' 根歷史日K重抽樣 ' + Number(mc.replays).toLocaleString() + ' 次（Seed ' + mc.seed + ' 可重現）；屬風險現實檢驗，非未來漲跌保證。</div>' +
      '</div>';

    var chartsHtml = '<div class="tm-charts-grid">' +
      '<div class="wb-card">' + renderTmFanChartSvg(mc, entry, stop, target) + '</div>' +
      '<div class="wb-card">' + renderTmHistSvg(mc, entry, stop, target) + '</div>' +
      '</div>';

    // 左下：歷史同規則真實回放
    var histRows = (hist && Array.isArray(hist.trades) && hist.trades.length)
      ? hist.trades.slice().reverse().slice(0, 6).map(function(tr) {
          var ocLbl = tr.outcome === "target" ? '<span class="badge ok">觸目標</span>' : (tr.outcome === "stop" ? '<span class="badge bad">觸停損</span>' : '<span class="badge">到期收</span>');
          return '<tr><td class="l mono">' + escHtml(tr.date) + '</td><td class="mono">' + Number(tr.entry).toFixed(1) + '</td><td>' + ocLbl + '</td><td class="mono ' + (tr.R > 0 ? "up" : "down") + '">' + (tr.R >= 0 ? "+" : "") + Number(tr.R).toFixed(2) + 'R</td></tr>';
        }).join("")
      : '<tr><td colspan="4" class="l dim">歷史樣本不足</td></tr>';

    var histHtml = '<div class="wb-card">' +
      '<div class="wb-card-title"><span>📜 同規則近一年真實歷史回放（對照萬次模擬）</span><span class="small mono dim">共 ' + (hist ? hist.triggered : 0) + ' 次</span></div>' +
      '<div class="small mono" style="margin-bottom:8px;">觸目標 <b class="up">' + (hist ? hist.target : 0) + '</b> ｜ 觸停損 <b class="down">' + (hist ? hist.stop : 0) + '</b> ｜ 到期收 <b>' + (hist ? hist.close : 0) + '</b> ｜ 勝 <b>' + (hist && hist.green !== undefined && hist.green !== null ? hist.green : 0) + ' 筆</b> ｜ 歷史勝率 <b>' + (hist && hist.win_rate_pct !== null ? hist.win_rate_pct + "%" : "–") + '</b> ｜ 歷史均R <b>' + (hist && hist.avg_R !== null ? ((hist.avg_R >= 0 ? "+" : "") + hist.avg_R.toFixed(3) + "R") : "–") + '</b></div>' +
      '<table style="font-size:14px;"><thead><tr><th class="l">進場日</th><th>進場價</th><th>結果</th><th>報酬R</th></tr></thead><tbody>' + histRows + '</tbody></table>' +
      '</div>';

    // 右下：台股倉位精算 ＋ 進場前風控閘門
    var sz = pretrade.sizing || {};
    var checksHtml = (pretrade.checks || []).map(function(ck) {
      return '<div class="tm-check-row"><span><b>' + escHtml(ck.name) + '</b></span><span class="small mono">' + escHtml(ck.detail) + ' <span class="tm-gate-badge tm-gate-' + escHtml(ck.status) + '" style="padding:0 6px;font-size:13.5px;">' + escHtml(ck.status) + '</span></span></div>';
    }).join("");
    var gateHtml = '<div class="wb-card">' +
      '<div class="wb-card-title"><span>🛡️ 台股倉位精算 ＆ 進場前風控閘門</span><span class="tm-gate-badge tm-gate-' + escHtml(pretrade.status) + '">' + escHtml(pretrade.status) + '</span></div>' +
      '<div class="small mono" style="margin-bottom:8px;padding:7px 9px;border-radius:7px;background:var(--surface);border:1px solid var(--border);">' +
      '建議買進：<b>' + Number(sz.shares || 0).toLocaleString() + ' 股</b>（<b>' + (sz.lots || 0) + ' 張 + ' + (sz.odd_shares || 0) + ' 股</b> · 金額 NT$' + Number(sz.gross_buy_ntd || 0).toLocaleString() + ' · 佔資金 ' + (sz.pos_weight_pct || 0) + '%）<br/>' +
      '停損實虧(含稅費)：<b class="down">-NT$' + Number(sz.est_max_loss_ntd || 0).toLocaleString() + '</b> ｜ 達標淨利(含稅費)：<b class="up">+NT$' + Number(sz.est_net_profit_ntd || 0).toLocaleString() + '</b>（稅後淨風報 <b>' + (sz.net_rr || 0) + 'x</b>）' +
      '</div>' +
      checksHtml +
      '</div>';

    box.innerHTML = setupHtml + kpiHtml + verdictHtml + chartsHtml + '<div class="tm-bottom-grid">' + histHtml + gateHtml + '</div>';
  }

  // --- 8. 工作台分頁切換與事件繫結 ---
  function renderActiveWorkbenchTab(code) {
    if (!code) return;
    ["basic", "lab", "radar", "starlink", "fundamental", "timemachine"].forEach(function(t) {
      var el = document.getElementById(t === "basic" ? "split-basic-pane" : ("wb-pane-" + t));
      if (el) el.style.display = (t === wbActiveTab) ? "" : "none";
    });
    var tabsEl = document.getElementById("wb-subtabs");
    if (tabsEl) {
      tabsEl.querySelectorAll("button[data-wb-tab]").forEach(function(b) {
        b.classList.toggle("primary", b.getAttribute("data-wb-tab") === wbActiveTab);
      });
    }
    if (wbActiveTab === "lab") renderWbLab(code);
    else if (wbActiveTab === "radar") renderWbRadar(code);
    else if (wbActiveTab === "starlink") renderWbStarlink(code);
    else if (wbActiveTab === "fundamental") renderWbFundamental(code, false);
    else if (wbActiveTab === "timemachine") renderWbTimeMachine(code, false);
  }
  window.renderActiveWorkbenchTab = renderActiveWorkbenchTab;

  function openStockInWorkbench(code, targetTab) {
    wbActiveTab = targetTab || "lab";
    if (typeof switchWlView === "function") switchWlView("split", code);
    renderActiveWorkbenchTab(code);
    var ov = document.getElementById("overview");
    if (ov && ov.scrollIntoView) ov.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  window.openStockInWorkbench = openStockInWorkbench;

  var wbSubtabsEl = document.getElementById("wb-subtabs");
  if (wbSubtabsEl) {
    wbSubtabsEl.addEventListener("click", function(e) {
      var tb = e.target.closest("button[data-wb-tab]");
      if (tb) {
        wbActiveTab = tb.getAttribute("data-wb-tab") || "basic";
        if (splitActiveCode) renderActiveWorkbenchTab(splitActiveCode);
        return;
      }
      if (e.target.closest("#wb-export-csv-btn") && splitActiveCode) wbExportCsv(splitActiveCode);
      if (e.target.closest("#wb-export-png-btn") && splitActiveCode) wbExportPng(splitActiveCode);
    });
  }

  var wbLabPane = document.getElementById("wb-pane-lab");
  if (wbLabPane) {
    wbLabPane.addEventListener("click", function(e) {
      var pb = e.target.closest("button[data-wb-period]");
      if (pb) {
        wbLabPeriod = pb.getAttribute("data-wb-period") || "D";
        wbPendingPt = null;
        wbLabPane.querySelectorAll("button[data-wb-period]").forEach(function(b) { b.classList.toggle("primary", b === pb); });
        if (splitActiveCode) renderWbLab(splitActiveCode);
        return;
      }
      var rb = e.target.closest("button[data-wb-range]");
      if (rb) {
        wbLabRange = parseInt(rb.getAttribute("data-wb-range"), 10) || 120;
        wbLabPane.querySelectorAll("button[data-wb-range]").forEach(function(b) { b.classList.toggle("primary", b === rb); });
        if (splitActiveCode) renderWbLab(splitActiveCode);
        return;
      }
      var ob = e.target.closest("button[data-wb-ov]");
      if (ob) {
        var ovKey = ob.getAttribute("data-wb-ov");
        wbLabOverlays[ovKey] = !wbLabOverlays[ovKey];
        ob.classList.toggle("primary", !!wbLabOverlays[ovKey]);
        if (splitActiveCode) renderWbLab(splitActiveCode);
        return;
      }
      var sb = e.target.closest("button[data-wb-sub]");
      if (sb) {
        wbLabSubInd = sb.getAttribute("data-wb-sub") || "atr";
        wbLabPane.querySelectorAll("button[data-wb-sub]").forEach(function(b) { b.classList.toggle("primary", b === sb); });
        if (splitActiveCode) renderWbLab(splitActiveCode);
        return;
      }
      var tl = e.target.closest("button[data-wb-tool]");
      if (tl) {
        wbDrawTool = tl.getAttribute("data-wb-tool") || "pan";
        wbPendingPt = null;
        wbLabPane.querySelectorAll("button[data-wb-tool]").forEach(function(b) { b.classList.toggle("primary", b === tl); });
        var hint = document.getElementById("wb-draw-hint");
        if (hint) {
          var mapH = { pan: "瀏覽模式：移動滑鼠查看逐日數據", trend: "趨勢線模式：依序點擊 K 線圖兩點", hline: "水平線模式：點擊任一價位即畫出支撐／壓力線", fib: "費波那契模式：依序點擊高點與低點繪製回撤比例" };
          hint.textContent = mapH[wbDrawTool] || "";
        }
        if (splitActiveCode) renderWbLab(splitActiveCode);
        return;
      }
      if (e.target.closest("#wb-draw-undo-btn") && splitActiveCode) {
        var dk = String(splitActiveCode).toUpperCase() + ":" + wbLabPeriod;
        var list = wbGetDrawings(splitActiveCode, wbLabPeriod).slice();
        list.pop();
        wbSaveDrawingsList(dk, list);
        wbPendingPt = null;
        renderWbLab(splitActiveCode);
        showToast("已復原上一筆畫線");
        return;
      }
      if (e.target.closest("#wb-draw-clear-btn") && splitActiveCode) {
        var dk2 = String(splitActiveCode).toUpperCase() + ":" + wbLabPeriod;
        wbSaveDrawingsList(dk2, []);
        wbPendingPt = null;
        renderWbLab(splitActiveCode);
        showToast("已清除 " + splitActiveCode + " 的全部畫線");
      }
    });
  }

  var wbStarPane = document.getElementById("wb-pane-starlink");
  if (wbStarPane) {
    wbStarPane.addEventListener("click", function(e) {
      var tfb = e.target.closest("button[data-star-tf]");
      if (tfb) {
        wbStarTf = tfb.getAttribute("data-star-tf") || "1d";
        wbStarPane.querySelectorAll("button[data-star-tf]").forEach(function(b) { b.classList.toggle("primary", b === tfb); });
        if (splitActiveCode) {
          renderWbStarlink(splitActiveCode);
          if (wbStarTf !== "1d") {
            var grp = wbCollectIndustryPeers(splitActiveCode, STOCK_SERIES[splitActiveCode]);
            wbHydratePeerReturns(splitActiveCode, grp.peers);
          }
        }
        return;
      }
      if (e.target.closest("#wb-star-sync-btn") && splitActiveCode) {
        var grp2 = wbCollectIndustryPeers(splitActiveCode, STOCK_SERIES[splitActiveCode]);
        wbHydratePeerReturns(splitActiveCode, grp2.peers);
        return;
      }
      var peerEl = e.target.closest("[data-star-code]");
      if (peerEl) {
        var targetC = peerEl.getAttribute("data-star-code");
        if (targetC && STOCK_SERIES && STOCK_SERIES[targetC]) {
          splitActiveCode = targetC;
          if (typeof renderSplitLeftList === "function") renderSplitLeftList();
          if (typeof renderSplitRightPane === "function") renderSplitRightPane(targetC);
        } else if (targetC) {
          showToast("同業 " + targetC + " 尚未加入自選股，可至 02 全市場雷達或「批次加入」加入追蹤");
        }
      }
    });
  }

  var wbFundRefresh = document.getElementById("wb-fund-refresh-btn");
  if (wbFundRefresh) {
    wbFundRefresh.addEventListener("click", function() {
      if (splitActiveCode) renderWbFundamental(splitActiveCode, true);
    });
  }

  var tmRunBtn = document.getElementById("tm-run-btn");
  if (tmRunBtn) {
    tmRunBtn.addEventListener("click", function() {
      if (splitActiveCode) {
        renderWbTimeMachine(splitActiveCode, true);
        showToast("⚡ 已完成 " + splitActiveCode + " 萬次模擬 (10,000次) 與進場前風控檢驗");
      }
    });
  }
  var tmResetBtn = document.getElementById("tm-reset-btn");
  if (tmResetBtn) {
    tmResetBtn.addEventListener("click", function() {
      if (splitActiveCode) {
        syncTmInputsForStock(splitActiveCode, true);
        renderWbTimeMachine(splitActiveCode, false);
      }
    });
  }
  var tmStopSel = document.getElementById("tm-in-stop-rule");
  var tmTargetSel = document.getElementById("tm-in-target-rule");
  var tmHorizonSel = document.getElementById("tm-in-horizon");
  [tmStopSel, tmTargetSel].forEach(function(el) {
    if (el) el.addEventListener("change", function() {
      if (splitActiveCode) {
        applyTmRuleSelectors(splitActiveCode);
        renderWbTimeMachine(splitActiveCode, true);
      }
    });
  });
  if (tmHorizonSel) {
    tmHorizonSel.addEventListener("change", function() {
      if (splitActiveCode) renderWbTimeMachine(splitActiveCode, true);
    });
  }
  ["tm-in-stop", "tm-in-target"].forEach(function(id) {
    var inp = document.getElementById(id);
    if (inp) inp.addEventListener("input", function() {
      var sel = document.getElementById(id === "tm-in-stop" ? "tm-in-stop-rule" : "tm-in-target-rule");
      if (sel) sel.value = "custom";
    });
  });
"""
