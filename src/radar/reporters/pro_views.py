from __future__ import annotations
import html
from typing import Optional
from radar.reporters.pro_workbench import render_workbench_subtabs_and_panes
from radar.schemas import (
    GlobalMarketQuote,
    MarketDashboardData,
    MarketIndexQuote,
    MarketScreenerResult,
    RegulatoryAlertItem,
)


TF_BUTTONS: list[tuple[str, str, int, str]] = [
    ("1d", "1日", 1, "1個交易日"),
    ("2d", "近2日", 2, "2個交易日"),
    ("3d", "近3日", 3, "3個交易日"),
    ("4d", "近4日", 4, "4個交易日"),
    ("5d", "近5日", 5, "5個交易日"),
    ("6d", "近6日", 6, "6個交易日"),
    ("7d", "近7日", 7, "7個交易日"),
    ("8d", "近8日", 8, "8個交易日"),
    ("9d", "近9日", 9, "9個交易日"),
    ("10d", "近10日", 10, "嚴格近10個交易日"),
    ("11d", "近11日", 11, "11個交易日"),
    ("12d", "近12日", 12, "12個交易日"),
    ("13d", "近13日", 13, "13個交易日"),
    ("2w", "近2週", 11, "日曆回溯14天（含週末／休市自動對齊交易日）"),
    ("15d", "近15日", 15, "15個交易日"),
    ("16d", "近16日", 16, "16個交易日"),
    ("17d", "近17日", 17, "17個交易日"),
    ("18d", "近18日", 18, "18個交易日"),
    ("19d", "近19日", 19, "19個交易日"),
    ("20d", "近20日", 20, "20個交易日"),
    ("3w", "近3週", 16, "日曆回溯21天"),
    ("22d", "近22日", 22, "22個交易日"),
    ("23d", "近23日", 23, "23個交易日"),
    ("24d", "近24日", 24, "24個交易日"),
    ("25d", "近25日", 25, "25個交易日"),
    ("26d", "近26日", 26, "26個交易日"),
    ("27d", "近27日", 27, "27個交易日"),
    ("4w", "近4週", 21, "日曆回溯28天"),
    ("29d", "近29日", 29, "29個交易日"),
    ("1m", "近1個月", 22, "日曆回溯30天"),
    ("1.5m", "近1.5個月", 33, "日曆回溯45天"),
    ("2m", "近2個月", 44, "日曆回溯60天"),
    ("2.5m", "近2.5個月", 55, "日曆回溯75天"),
    ("3m", "近3個月", 63, "日曆回溯90天"),
    ("3.5m", "近3.5個月", 74, "日曆回溯105天"),
    ("4m", "近4個月", 84, "日曆回溯120天"),
    ("4.5m", "近4.5個月", 95, "日曆回溯135天"),
    ("5m", "近5個月", 105, "日曆回溯150天"),
    ("5.5m", "近5.5個月", 116, "日曆回溯165天"),
    ("6m", "近6個月", 126, "日曆回溯180天"),
    ("6.5m", "近6.5個月", 137, "日曆回溯195天"),
    ("7m", "近7個月", 147, "日曆回溯210天"),
    ("8m", "近8個月", 168, "日曆回溯240天"),
    ("9m", "近9個月", 189, "日曆回溯270天"),
    ("10m", "近10個月", 210, "日曆回溯300天"),
    ("11m", "近11個月", 231, "日曆回溯330天"),
    ("1y", "近1年", 250, "日曆回溯365天"),
    ("13m", "近13個月", 272, "日曆回溯390天"),
    ("14m", "近14個月", 294, "日曆回溯420天"),
]


TF_SHORT_LABELS: dict[str, str] = {
    "1d": "1日",
    "2d": "2日",
    "3d": "3日",
    "4d": "4日",
    "5d": "5日",
    "6d": "6日",
    "7d": "7日",
    "8d": "8日",
    "9d": "9日",
    "10d": "10日",
    "11d": "11日",
    "12d": "12日",
    "13d": "13日",
    "2w": "2週",
    "15d": "15日",
    "16d": "16日",
    "17d": "17日",
    "18d": "18日",
    "19d": "19日",
    "20d": "20日",
    "3w": "3週",
    "22d": "22日",
    "23d": "23日",
    "24d": "24日",
    "25d": "25日",
    "26d": "26日",
    "27d": "27日",
    "4w": "4週",
    "29d": "29日",
    "1m": "1月",
    "1.5m": "1.5月",
    "2m": "2月",
    "2.5m": "2.5月",
    "3m": "3月",
    "3.5m": "3.5月",
    "4m": "4月",
    "4.5m": "4.5月",
    "5m": "5月",
    "5.5m": "5.5月",
    "6m": "6月",
    "6.5m": "6.5月",
    "7m": "7月",
    "8m": "8月",
    "9m": "9月",
    "10m": "10月",
    "11m": "11月",
    "1y": "1年",
    "13m": "13月",
    "14m": "14月",
}


def render_tf_buttons_html(
    attr_key: str,
    attr_bars: str,
    default_key: str = "1m",
    compact: bool = False,
) -> str:
    btns: list[str] = []
    for k, lbl, bars, tip in TF_BUTTONS:
        cls = "btn primary" if k == default_key else "btn"
        disp = TF_SHORT_LABELS.get(k, lbl) if compact else lbl
        full_tip = f"{lbl}（{tip}）" if compact and disp != lbl else tip
        btns.append(
            f'<button type="button" class="{cls}" {attr_key}="{k}" {attr_bars}="{bars}" title="{_e(full_tip)}">{_e(disp)}</button>'
        )
    return "".join(btns)


def render_cloud_status_and_timestamps_bar(
    generated_at: str,
    timestamps: dict[str, str],
    repo_slug: str = "changhus/tw-stock-radar",
) -> str:
    """雲端排程即時燈號條（同步 GitHub Actions 狀態）＋ 完整資料獲得時間明細。"""
    pills: list[str] = []
    for icon, label, val in (
        ("🕒", "報表產出", generated_at),
        ("📈", "台股收盤", timestamps.get("trade_date") or "–"),
        ("🏛️", "三大法人", timestamps.get("chips_date") or "–"),
        ("💳", "融資融券", timestamps.get("margin_date") or "–"),
        ("🐋", "集保大戶", timestamps.get("tdcc_date") or "–"),
        ("🌐", "美股 / VIX", timestamps.get("global_date") or "–"),
    ):
        pills.append(
            f'<span class="ts-pill"><span class="dim">{icon} {label}</span> <b class="mono">{_e(val)}</b></span>'
        )
    actions_url = f"https://github.com/{repo_slug}/actions"
    return f"""
    <section class="cloud-status-bar" id="cloud-status-panel" data-repo="{_e(repo_slug)}" data-generated-at="{_e(generated_at)}">
      <div class="csb-top">
        <div class="csb-lamp-wrap">
          <span class="lamp-dot idle" id="cloud-lamp-dot" aria-hidden="true"></span>
          <span id="cloud-lamp-text" class="csb-lamp-text">正在連線同步雲端排程最新燈號...</span>
          <span id="cloud-lamp-time" class="small mono dim"></span>
        </div>
        <div class="csb-actions no-print">
          <span id="live-quote-badge" class="small mono dim" style="margin-right:4px;">⏳ 連線即時盤價中...</span>
          <button type="button" class="btn" id="live-quote-refresh-btn" style="padding:3px 10px;font-size:14px;" title="立即向市場同步加權/櫃買指數與全部自選股最新盤中／收盤報價">⚡ 即時刷新盤價</button>
          <button type="button" class="btn primary" id="cloud-reload-btn" style="display:none;">✨ 發現新版報表，點此立即更新</button>
          <button type="button" class="btn" id="cloud-check-btn" style="padding:3px 10px;font-size:14px;">↻ 檢查燈號</button>
          <a class="btn" id="cloud-run-link" href="{_e(actions_url)}" target="_blank" rel="noopener" style="padding:3px 10px;font-size:14px;">查看雲端紀錄 ↗</a>
        </div>
      </div>
      <div class="ts-strip" id="data-freshness-strip">{"".join(pills)}</div>
    </section>
    """


def render_chart_detail_modal() -> str:
    """點擊總覽表迷你 K 線或 MACD 時立即開啟的互動詳細視窗（支援完整 16 週期 K 線 + MACD + 分價量）。"""
    tf_btns = render_tf_buttons_html("data-cm-key", "data-cm-bars", default_key="1m")
    return f"""
    <div class="modal-backdrop no-print" id="chart-detail-modal" role="dialog" aria-modal="true">
      <div class="modal chart-modal-box">
        <div class="sec-head" style="margin-bottom:8px;">
          <div id="cm-header-left"></div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <span id="cm-extra-actions" style="display:inline-flex;gap:6px;align-items:center;"></span>
            <button type="button" class="btn" id="cm-open-tm-btn" title="開啟萬次模擬（10,000次歷史重抽樣扇形圖）、歷史規則回放與台股倉位風控計劃">⏱️ 萬次模擬</button>
            <button type="button" class="btn primary" id="cm-open-wb-btn" title="開啟 K 線工作台（週月K／布林／型態／畫線）、多維雷達、產業星鏈與基本面四圖">🛠️ 專業工作台（畫線／雷達／星鏈）</button>
            <button type="button" class="btn" id="cm-open-split-btn">🖥️ 左右分欄看盤室</button>
            <button type="button" class="btn" id="close-cm-btn">關閉</button>
          </div>
        </div>
        <div class="tab-bar" id="cm-tf-btns" style="margin-bottom:8px;padding:7px 10px;">
          <span class="small dim" style="font-weight:600;margin-right:4px;">⏱️ 詳細週期：</span>
          {tf_btns}
        </div>
        <div class="split-hover-bar mono small" id="cm-hover-bar">移動滑鼠至 K 線或 MACD 上檢視逐日開高低收、DIF / DEA / 柱狀與法人買賣超</div>
        <div class="split-chart-stage" id="cm-kline-stage"></div>
        <div class="split-sub-stage" id="cm-macd-stage"></div>
        <div class="sub-panel small mono" id="cm-stats-strip" style="margin-top:10px;"></div>
      </div>
    </div>
    """


def render_market_detail_modal() -> str:
    """點擊 00 區大盤、期貨、匯率或 VIX／美債／美元指數卡片時彈出的放大互動詳細視窗。"""
    tf_btns = render_tf_buttons_html("data-mm-key", "data-mm-bars", default_key="1m")
    return f"""
    <div class="modal-backdrop no-print" id="mkt-detail-modal" role="dialog" aria-modal="true">
      <div class="modal chart-modal-box">
        <div class="sec-head" style="margin-bottom:8px;">
          <div id="mm-header-left"></div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <div class="filter-group" id="mm-style-btns">
              <button type="button" class="btn primary" data-mm-style="kline">🕯️ K線 / 均線</button>
              <button type="button" class="btn" data-mm-style="line">📈 折線 / 面積</button>
            </div>
            <button type="button" class="btn" id="close-mm-btn">關閉</button>
          </div>
        </div>
        <div class="tab-bar" id="mm-tf-btns" style="margin-bottom:8px;padding:7px 10px;">
          <span class="small dim" style="font-weight:600;margin-right:4px;">⏱️ 週期：</span>
          {tf_btns}
        </div>
        <div class="mm-kpi-grid" id="mm-kpi-strip"></div>
        <div class="split-hover-bar mono small" id="mm-hover-bar">移動滑鼠至圖表檢視每日開高低收與 MACD 數值</div>
        <div class="split-chart-stage" id="mm-main-stage"></div>
        <div class="split-sub-stage" id="mm-vol-stage"></div>
        <div class="split-sub-stage" id="mm-macd-stage"></div>
        <div class="sub-panel small" id="mm-insight-box" style="margin-top:10px;"></div>
      </div>
    </div>
    """


def _e(val: object) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _render_sparkline_svg(points: list[float], is_up: bool) -> str:
    if not points or len(points) < 2:
        return ""
    lo = min(points)
    hi = max(points)
    span = max(hi - lo, abs(hi) * 0.002, 1e-6)
    w, h, pad = 96, 30, 3
    step = (w - pad * 2) / (len(points) - 1)
    coords = []
    for i, p in enumerate(points):
        x = pad + i * step
        y = pad + (1.0 - (p - lo) / span) * (h - pad * 2)
        coords.append(f"{x:.1f},{y:.1f}")
    col = "var(--up)" if is_up else "var(--down)"
    poly = " ".join(coords)
    area = f"{pad:.1f},{h - pad:.1f} {poly} {w - pad:.1f},{h - pad:.1f}"
    return (
        f'<svg class="mkt-spark" viewBox="0 0 {w} {h}" aria-hidden="true">'
        f'<polygon points="{area}" fill="{col}" fill-opacity="0.14"/>'
        f'<polyline fill="none" stroke="{col}" stroke-width="1.6" points="{poly}"/>'
        f"</svg>"
    )


def _fmt_signed_pct(val: float) -> str:
    cls = "up" if val > 0 else ("down" if val < 0 else "")
    sign = "+" if val > 0 else ""
    return f'<span class="{cls}">{sign}{val:.2f}%</span>'


def _fmt_signed_num(val: float, digits: int = 2) -> str:
    cls = "up" if val > 0 else ("down" if val < 0 else "")
    sign = "+" if val > 0 else ""
    return f'<span class="{cls}">{sign}{val:,.{digits}f}</span>'


def render_market_dashboard_section(dashboard: Optional[MarketDashboardData]) -> str:
    """M1：大盤籌碼儀表板（加權/櫃買/台指期/類股/美股期貨/全市場漲跌分布/6大熱股排行）。"""
    if dashboard is None or (not dashboard.major_indices and dashboard.breadth is None):
        return ""

    # 1. 主要大盤與期貨大卡片
    major_cards: list[str] = []
    for q in dashboard.major_indices:
        cls = "up" if q.pct_change > 0 else ("down" if q.pct_change < 0 else "")
        spark = _render_sparkline_svg(q.sparkline, q.pct_change >= 0)
        extra_bits: list[str] = []
        if q.turnover_b is not None:
            extra_bits.append(f"成交 {q.turnover_b:,.1f}億")
        if q.note:
            extra_bits.append(q.note)
        if q.trade_date:
            extra_bits.append(q.trade_date)
        extra_html = " · ".join(_e(b) for b in extra_bits)
        major_cards.append(
            f'<div class="mkt-card clickable-card" data-mkt-sym="{_e(q.symbol)}" title="點擊放大檢視 1 年完整走勢、均線、MACD 與區間統計">'
            f'<div class="mkt-card-top"><div>'
            f'<div class="mkt-lbl">{_e(q.name)} <span class="mkt-zoom-hint">🔍</span></div>'
            f'<div class="mkt-val mono {cls}">{q.close:,.2f}</div>'
            f"</div>{spark}</div>"
            f'<div class="mkt-chg mono">{_fmt_signed_num(q.change)} ({_fmt_signed_pct(q.pct_change)})</div>'
            f'<div class="small dim mono mkt-extra" style="margin-top:2px;">{extra_html}</div>'
            f"</div>"
        )

    # 2. 類股指數快覽
    sector_chips: list[str] = []
    for sq in dashboard.sector_indices:
        sector_chips.append(
            f'<div class="sec-idx-pill">'
            f'<span class="sec-idx-name">{_e(sq.name)}</span>'
            f'<span class="mono">{sq.close:,.2f}</span> '
            f'<span class="mono">{_fmt_signed_pct(sq.pct_change)}</span>'
            f"</div>"
        )
    sector_strip = (
        f'<div class="sec-idx-strip">{"".join(sector_chips)}</div>'
        if sector_chips
        else ""
    )

    # 2.5 總經與市場恐慌溫度計（VIX 恐慌指數、美債10年殖利率、美元指數 DXY）
    macro_html = ""
    if dashboard.macro_indicators:
        m_cards: list[str] = []
        for mq in dashboard.macro_indicators:
            cls = "up" if mq.pct_change > 0 else ("down" if mq.pct_change < 0 else "")
            spark = _render_sparkline_svg(mq.sparkline, mq.pct_change >= 0)
            tone_cls = "bad" if ("極度" in mq.note or "警戒" in mq.note or "壓抑" in mq.note or "強勢" in mq.note) else ("ok" if ("低恐慌" in mq.note or "寬鬆" in mq.note or "弱勢" in mq.note) else "accent")
            val_fmt = f"{mq.close:.3f}%" if mq.symbol == "^TNX" else f"{mq.close:,.2f}"
            chg_digits = 3 if mq.symbol == "^TNX" else 2
            m_cards.append(
                f'<div class="mkt-card macro-card clickable-card" data-mkt-sym="{_e(mq.symbol)}" title="點擊放大檢視 1 年完整走勢、警戒水位線與區間統計">'
                f'<div class="mkt-card-top"><div>'
                f'<div class="mkt-lbl">🌡️ {_e(mq.name)} <span class="mono dim">{_e(mq.symbol)}</span> <span class="mkt-zoom-hint">🔍</span></div>'
                f'<div class="mkt-val mono {cls}">{val_fmt}</div>'
                f"</div>{spark}</div>"
                f'<div class="mkt-chg mono">{_fmt_signed_num(mq.change, chg_digits)} ({_fmt_signed_pct(mq.pct_change)})</div>'
                f'<div style="margin-top:4px;display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">'
                f'<span class="badge {tone_cls}" style="font-size:14.5px;">{_e(mq.note or "正常區間")}</span>'
                f'<span class="small dim mono">{_e(mq.trade_date)}</span>'
                f"</div></div>"
            )
        macro_html = (
            f'<div class="macro-strip" id="macro-thermometer">'
            f'<div class="small dim" style="font-weight:700;margin-bottom:6px;">🌡️ 全球總經與恐慌風險溫度計（VIX 恐慌指數 · 美國 10 年期公債殖利率 · 美元指數）</div>'
            f'<div class="mkt-card-grid">{"".join(m_cards)}</div>'
            f"</div>"
        )

    # 2.6 低位區綜合判斷：TAIFEX 台指選 PCR（成交量比）＋美股 VIX（全球恐慌輸入）
    low_zone_html = ""
    lz = dashboard.low_zone
    if lz is not None:
        state_cls = {
            "正常": "ok",
            "恐慌區": "accent",
            "投降日": "bad",
            "資料不足": "",
        }.get(lz.state, "")
        fmt = lambda v: f"{v:.2f}" if v is not None else "–"
        notes_html = "".join(f'<div class="small dim">{_e(n)}</div>' for n in (lz.notes or []))
        low_zone_html = (
            f'<div class="sub-panel" id="low-zone-box" style="margin-top:12px;">'
            f'<div class="sec-head" style="margin-bottom:8px;">'
            f'<h4 class="subhead" style="margin:0;">🧭 低位區綜合判斷（台指選 PCR ＋ VIX）</h4>'
            f'<span class="badge {state_cls}" style="font-size:14px;">{ _e(lz.state)}</span>'
            f"</div>"
            f'<div class="br-kpi-grid">'
            f'<div class="br-kpi"><div class="small dim">台指選成交量 PCR（單日）</div><div class="br-kpi-num mono">{fmt(lz.volume_pcr)}</div></div>'
            f'<div class="br-kpi"><div class="small dim">成交量 PCR 5 日均</div><div class="br-kpi-num mono">{fmt(lz.volume_pcr_ma5)}</div></div>'
            f'<div class="br-kpi"><div class="small dim">未平倉量 PCR（參考）</div><div class="br-kpi-num mono">{fmt(lz.oi_pcr)}</div></div>'
            f'<div class="br-kpi"><div class="small dim">VIX（美股）</div><div class="br-kpi-num mono">{fmt(lz.vix) if lz.vix is not None else "–（缺資料）"}</div></div>'
            f"</div>"
            f'<div class="small dim" style="margin-top:6px;">門檻：恐慌區＝5 日均 ≥ {lz.panic_ma5_threshold:.2f}；'
            f'投降日＝單日 ≥ {lz.capitulation_day_threshold:.2f} 且 VIX ≥ {lz.vix_capitulation_threshold:.0f}；'
            f"交易日 {_e(lz.trade_date or '–')} · 樣本 {lz.history_days} 日 · 來源 {_e(lz.source)}</div>"
            f"{notes_html}"
            f"</div>"
        )

    # 2.7 馬克羊心法「馬推推」事件套利監控卡（市場層級，非個股標籤）。
    # 兩個招式皆需即時報價（期貨各規格買賣價、TXO 各履約價報價），系統目前
    # 沒有這個 feed；未接通時一律顯示「待即時報價」，絕不編造即時觸發訊號。
    # 日資料只能事後標出「出現過跌停日」（見卡片內文）。「穩賺不賠」僅為暱稱，
    # 顯示中不得寫成保證獲利。
    ma_tui_tui_html = ""
    mt = dashboard.ma_tui_tui
    if mt is not None:
        from radar.engines.ma_xinfa import MA_TUI_TUI_NICKNAME_NOTE, MA_TUI_TUI_TITLE

        feed_cls = "accent" if mt.realtime_feed_status == "待即時報價" else "ok"
        lines_html = "".join(
            f'<div class="small" style="margin-top:4px;">{_e(ln)}</div>'
            for ln in (mt.display_lines or [])
            if ln
        )
        risks_html = "".join(
            f'<div class="small dim" style="margin-top:4px;">{_e(rn)}</div>'
            for rn in (mt.risk_notes or [])
        )
        ma_tui_tui_html = (
            f'<div class="sub-panel" id="ma-tui-tui-box" style="margin-top:12px;">'
            f'<div class="sec-head" style="margin-bottom:8px;">'
            f'<h4 class="subhead" style="margin:0;">{_e(MA_TUI_TUI_TITLE)}</h4>'
            f'<span class="badge {feed_cls}" style="font-size:14px;">即時報價：{_e(mt.realtime_feed_status)}</span>'
            f"</div>"
            f'<div class="small dim">{_e(MA_TUI_TUI_NICKNAME_NOTE)}</div>'
            f"{lines_html}"
            f"{risks_html}"
            f'<div class="small dim" style="margin-top:6px;">交易日 {_e(mt.trade_date or "–")} · '
            f"來源 {_e(mt.source)}</div>"
            f"</div>"
        )

    # 2.8 馬克羊心法「波波操」市場層融資閘門監控卡（大盤融資維持率估算＋上市融資餘額 5 日變化）
    market_margin_html = ""
    mm = dashboard.market_margin
    if mm is not None:
        mm_badge_cls = "ok" if mm.market_gate_passed else ("warn" if mm.data_status != "完整" else "neutral")
        mm_badge_txt = "市場閘門通過" if mm.market_gate_passed else (mm.data_status if mm.data_status != "完整" else "市場閘門未通過")
        ratio_str = f"{mm.maintenance_ratio_estimate:.1f}%" if mm.maintenance_ratio_estimate is not None else "–"
        bal_str = f"{mm.margin_money_balance / 1e8:,.1f} 億" if mm.margin_money_balance is not None else "–"
        chg5_str = f"{mm.margin_money_5d_change_pct:+.2f}%" if mm.margin_money_5d_change_pct is not None else "–"
        ratio_cls = "up" if mm.maintenance_ratio_gate else ""
        chg5_cls = "up" if mm.margin_drop_gate else ""
        mm_notes = "".join(f'<div class="small dim" style="margin-top:3px;">{_e(n)}</div>' for n in (mm.notes or []))
        market_margin_html = (
            f'<div class="sub-panel" id="bobo-market-gate-box" style="margin-top:12px;">'
            f'<div class="sec-head" style="margin-bottom:8px;">'
            f'<h4 class="subhead" style="margin:0;">🌊 波波操 · 市場層融資閘門（含上市普通股＋ETF 融資估算）</h4>'
            f'<span class="badge {mm_badge_cls}" style="font-size:14px;">{_e(mm_badge_txt)}</span>'
            f"</div>"
            f'<div class="br-kpi-grid">'
            f'<div class="br-kpi"><div class="small dim">大盤融資維持率（估算）</div><div class="br-kpi-num mono {ratio_cls}">{ratio_str}</div><div class="small dim">門檻 &lt; 130%</div></div>'
            f'<div class="br-kpi"><div class="small dim">上市融資餘額金額</div><div class="br-kpi-num mono">{bal_str}</div><div class="small dim">FinMind 總量表</div></div>'
            f'<div class="br-kpi"><div class="small dim">融資餘額 5 日變化</div><div class="br-kpi-num mono {chg5_cls}">{chg5_str}</div><div class="small dim">門檻 ≤ -5%</div></div>'
            f'<div class="br-kpi"><div class="small dim">維持率／減幅雙閘門</div><div class="br-kpi-num mono">{"✓" if mm.maintenance_ratio_gate else "✗"} / {"✓" if mm.margin_drop_gate else "✗"}</div><div class="small dim">基準日 {_e(mm.trade_date or "–")}</div></div>'
            f"</div>"
            f"{mm_notes}"
            f"</div>"
        )

    # 2.9 收斂 2.6~2.8 為單行三合一精簡燈號條（~40px），點擊即彈出完整浮動視窗（釋放 ~600px 主畫面空間）
    gate_pills: list[str] = []
    gate_tabs: list[str] = []
    gate_panes: list[str] = []
    if lz is not None and low_zone_html:
        lz_cls = {"正常": "ok", "恐慌區": "accent", "投降日": "bad", "資料不足": "neutral"}.get(lz.state, "neutral")
        pcr_s = f"{lz.volume_pcr:.2f}" if lz.volume_pcr is not None else "–"
        pcr5_s = f"{lz.volume_pcr_ma5:.2f}" if lz.volume_pcr_ma5 is not None else "–"
        vix_s = f"{lz.vix:.1f}" if lz.vix is not None else "–"
        gate_pills.append(
            f'<button type="button" class="mkt-gate-pill" data-gate-open="lowzone" title="點擊開啟低位區綜合判斷（PCR + VIX）完整說明與門檻浮動視窗">'
            f'<span class="mgp-title">🧭 低位區</span>'
            f'<span class="badge {lz_cls}">{_e(lz.state)}</span>'
            f'<span class="mgp-meta mono">PCR {pcr_s} / 5日 {pcr5_s} · VIX {vix_s}</span>'
            f'<span class="mgp-more">詳情 ↗</span>'
            f"</button>"
        )
        gate_tabs.append('<button type="button" class="btn" data-gate-tab="lowzone">🧭 低位區綜合判斷</button>')
        gate_panes.append(f'<div class="mkt-gate-pane" data-gate-pane="lowzone">{low_zone_html}</div>')
    if mt is not None and ma_tui_tui_html:
        mt_cls = "accent" if mt.realtime_feed_status == "待即時報價" else "ok"
        gate_pills.append(
            f'<button type="button" class="mkt-gate-pill" data-gate-open="matuitui" title="點擊開啟馬推推事件套利雙招式與風險說明浮動視窗">'
            f'<span class="mgp-title">🐎 馬推推</span>'
            f'<span class="badge {mt_cls}">{_e(mt.realtime_feed_status)}</span>'
            f'<span class="mgp-meta">事件套利雙招式監控</span>'
            f'<span class="mgp-more">詳情 ↗</span>'
            f"</button>"
        )
        gate_tabs.append('<button type="button" class="btn" data-gate-tab="matuitui">🐎 馬推推 · 事件套利</button>')
        gate_panes.append(f'<div class="mkt-gate-pane" data-gate-pane="matuitui">{ma_tui_tui_html}</div>')
    if mm is not None and market_margin_html:
        mm_cls = "ok" if mm.market_gate_passed else ("warn" if mm.data_status != "完整" else "neutral")
        mm_short = "通過" if mm.market_gate_passed else ("未通過" if mm.data_status == "完整" else mm.data_status)
        r_s = f"{mm.maintenance_ratio_estimate:.1f}%" if mm.maintenance_ratio_estimate is not None else "–"
        c5_s = f"{mm.margin_money_5d_change_pct:+.2f}%" if mm.margin_money_5d_change_pct is not None else "–"
        gate_pills.append(
            f'<button type="button" class="mkt-gate-pill" data-gate-open="bobo" title="點擊開啟波波操市場層融資維持率與減幅閘門詳情浮動視窗">'
            f'<span class="mgp-title">🌊 波波操</span>'
            f'<span class="badge {mm_cls}">{_e(mm_short)}</span>'
            f'<span class="mgp-meta mono">維持率 {r_s} · 5日 {c5_s}</span>'
            f'<span class="mgp-more">詳情 ↗</span>'
            f"</button>"
        )
        gate_tabs.append('<button type="button" class="btn" data-gate-tab="bobo">🌊 波波操 · 市場融資閘門</button>')
        gate_panes.append(f'<div class="mkt-gate-pane" data-gate-pane="bobo">{market_margin_html}</div>')

    gate_strip_and_modal_html = ""
    if gate_pills:
        gate_strip_and_modal_html = (
            f'<div class="mkt-gate-strip no-print" id="mkt-gate-strip">'
            f'{"".join(gate_pills)}'
            f"</div>"
            f'<div class="modal-backdrop no-print" id="mkt-gate-modal" role="dialog" aria-modal="true">'
            f'<div class="modal mkt-gate-modal-box">'
            f'<div class="sec-head" style="margin-bottom:10px;">'
            f'<div><h3 style="margin:0;">🛡️ 市場層風控閘門與心法監控詳情</h3>'
            f'<div class="small dim">低位區綜合判斷（PCR＋VIX）· 馬推推事件套利 · 波波操融資維持率雙閘門</div></div>'
            f'<button type="button" class="btn" id="close-mkt-gate-btn">關閉</button>'
            f"</div>"
            f'<div class="tab-bar uni-slim-bar" id="mkt-gate-modal-tabs" style="margin-bottom:10px;">{"".join(gate_tabs)}</div>'
            f'{"".join(gate_panes)}'
            f"</div></div>"
        )

    # 3. 台指期三大法人淨未平倉
    fc_html = ""
    fc = dashboard.futures_chips
    if fc is not None:
        f_cls = "up" if fc.foreign_net_oi > 0 else ("down" if fc.foreign_net_oi < 0 else "")
        d_cls = "up" if fc.foreign_daily_net > 0 else ("down" if fc.foreign_daily_net < 0 else "")
        t_cls = "up" if fc.trust_net_oi > 0 else ("down" if fc.trust_net_oi < 0 else "")
        dl_cls = "up" if fc.dealer_net_oi > 0 else ("down" if fc.dealer_net_oi < 0 else "")
        fc_html = (
            f'<div class="fc-strip">'
            f'<span class="small dim"><b>📊 台指期 ({_e(fc.contract)}) 三大法人淨未平倉</b> ({_e(fc.trade_date)})：</span>'
            f'<span class="mono">外資 <b class="{f_cls}">{fc.foreign_net_oi:+,}</b> 口'
            f' (<span class="{d_cls}">日增減 {fc.foreign_daily_net:+,}</span>)</span>'
            f'<span class="mono">投信 <b class="{t_cls}">{fc.trust_net_oi:+,}</b> 口</span>'
            f'<span class="mono">自營商 <b class="{dl_cls}">{fc.dealer_net_oi:+,}</b> 口</span>'
            f"</div>"
        )

    # 4. 全市場個股漲跌分布長條圖
    breadth_html = ""
    br = dashboard.breadth
    if br is not None and br.total_stocks > 0:
        max_cnt = max((b.count for b in br.buckets), default=1) or 1
        bars_html: list[str] = []
        for b in br.buckets:
            pct_h = max(6.0, round(b.count / max_cnt * 100.0, 1)) if b.count > 0 else 2.0
            bar_cls = "b-up" if b.tone == "up" else ("b-down" if b.tone == "down" else "b-flat")
            bars_html.append(
                f'<div class="br-col">'
                f'<div class="br-cnt mono">{b.count}</div>'
                f'<div class="br-bar-wrap"><div class="br-bar {bar_cls}" style="height:{pct_h:.1f}%"></div></div>'
                f'<div class="br-lbl mono">{_e(b.label)}</div>'
                f"</div>"
            )
        up_w = round(br.up_count / br.total_stocks * 100.0, 1)
        flat_w = round(br.flat_count / br.total_stocks * 100.0, 1)
        down_w = max(0.0, round(100.0 - up_w - flat_w, 1))
        breadth_html = f"""
        <div class="sub-panel" id="mkt-breadth-box">
          <div class="sec-head" style="margin-bottom:10px;">
            <h4 class="subhead" style="margin:0;">📈 全市場個股漲跌分布（上市＋上櫃普通股 {br.total_stocks:,} 檔）</h4>
            <span class="small dim mono">盤後結算 · {_e(br.trade_date)}</span>
          </div>
          <div class="br-kpi-grid">
            <div class="br-kpi up-bg"><div class="small dim">漲停家數</div><div class="br-kpi-num mono up">{br.limit_up_count}</div></div>
            <div class="br-kpi down-bg"><div class="small dim">跌停家數</div><div class="br-kpi-num mono down">{br.limit_down_count}</div></div>
            <div class="br-kpi"><div class="small dim">上漲總家數</div><div class="br-kpi-num mono up">{br.up_count:,}</div></div>
            <div class="br-kpi"><div class="small dim">下跌總家數</div><div class="br-kpi-num mono down">{br.down_count:,}</div></div>
          </div>
          <div class="br-chart">{"".join(bars_html)}</div>
          <div class="br-ratio-labels mono small">
            <span class="up">上漲 {br.up_count:,} ({up_w:.1f}%)</span>
            <span class="dim">平盤 {br.flat_count:,} ({flat_w:.1f}%)</span>
            <span class="down">下跌 {br.down_count:,} ({down_w:.1f}%)</span>
          </div>
          <div class="br-ratio-track">
            <div class="b-up" style="width:{up_w}%"></div>
            <div class="b-flat" style="width:{flat_w}%"></div>
            <div class="b-down" style="width:{down_w}%"></div>
          </div>
        </div>
        """

    # 5. 6 大全市場熱股排行（初始呈現強勢股，點擊 6 個分頁即時切換）
    hot_html = ""
    if dashboard.hot_rankings:
        tab_meta = [
            ("strong", "🔥 強勢股"),
            ("weak", "❄️ 弱勢股"),
            ("volume", "📊 成交量"),
            ("turnover", "💰 成交額"),
            ("limit_up", f"🚀 漲停 ({len(dashboard.hot_rankings.get('limit_up', []))})"),
            ("limit_down", f"📉 跌停 ({len(dashboard.hot_rankings.get('limit_down', []))})"),
        ]
        tab_btns = "".join(
            f'<button type="button" class="btn {"primary" if i == 0 else ""}" data-hot-tab="{k}">{lbl}</button>'
            for i, (k, lbl) in enumerate(tab_meta)
        )
        init_rows = ""
        for idx, h in enumerate(dashboard.hot_rankings.get("strong", [])[:20], start=1):
            init_rows += (
                f"<tr>"
                f'<td class="mono dim">{idx}</td>'
                f'<td class="l"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="{_e(h.code)}" data-stock-name="{_e(h.name)}" data-stock-market="{_e(h.market)}" title="點擊開啟互動 K 線 / MACD 與法人籌碼視窗"><b>{_e(h.name)}</b></a> <span class="mono dim small">{_e(h.code)}</span>'
                f'<div class="small dim">{_e(h.industry)}</div></td>'
                f'<td class="mono"><b>{h.close:.2f}</b></td>'
                f'<td class="mono">{_fmt_signed_pct(h.pct_change)}</td>'
                f'<td class="mono dim">{h.volume_lots:,}張<div class="small">{h.turnover_m:,.0f}百萬</div></td>'
                f'<td class="no-print"><button type="button" class="btn quick-add-btn" data-code="{_e(h.code)}" data-name="{_e(h.name)}" data-market="{_e(h.market)}">＋自選</button></td>'
                f"</tr>"
            )
        hot_html = f"""
        <div class="sub-panel" id="mkt-hot-box">
          <div class="sec-head" style="margin-bottom:8px;">
            <h4 class="subhead" style="margin:0;">🏆 全市場 6 大熱股排行（盤後結算）</h4>
          </div>
          <div class="filter-group no-print" id="hot-rank-tabs" style="margin-bottom:8px;">{tab_btns}</div>
          <div class="scroll" style="max-height:360px;">
            <table>
              <thead><tr><th>#</th><th class="l">標的 / 官方產業</th><th>收盤</th><th>漲跌幅</th><th>量 / 額</th><th class="no-print">操作</th></tr></thead>
              <tbody id="hot-rank-tbody">{init_rows or '<tr><td colspan="6" class="dim">無資料</td></tr>'}</tbody>
            </table>
          </div>
        </div>
        """

    bottom_grid = (
        f'<div class="grid mkt-two-col" style="margin-top:12px;">{breadth_html}{hot_html}</div>'
        if (breadth_html or hot_html)
        else ""
    )

    return f"""
    <section class="panel" id="market-dashboard">
      <div class="sec-head">
        <div>
          <h2 style="margin:0;">00 · 大盤籌碼儀表板與全市場熱股排行</h2>
          <div class="small dim">整合證交所 / 櫃買中心 / 期交所官方盤後資料與美股期貨（台股紅漲綠跌）</div>
        </div>
        <span class="badge accent mono">基準日 {_e(dashboard.trade_date)}</span>
      </div>
      <div class="mkt-card-grid">{"".join(major_cards)}</div>
      {macro_html}
      {gate_strip_and_modal_html}
      {sector_strip}
      {fc_html}
      {bottom_grid}
    </section>
    """


def render_bottom_ticker_bar(
    dashboard: Optional[MarketDashboardData],
    global_markets: Optional[list[GlobalMarketQuote]] = None,
) -> str:
    """底部常駐精簡大盤指數條（可一鍵隱藏，不干擾閱讀）。"""
    items: list[str] = []
    seen: set[str] = set()
    if dashboard:
        for q in dashboard.major_indices:
            if q.symbol in ("TAIEX", "TPEX", "TX_position", "YM=F", "NQ=F", "TWD=X"):
                seen.add(q.symbol)
                items.append(
                    f'<span class="bt-item"><b>{_e(q.name)}</b> '
                    f'<span class="mono">{q.close:,.2f}</span> '
                    f'<span class="mono">{_fmt_signed_pct(q.pct_change)}</span></span>'
                )
        for mq in dashboard.macro_indicators:
            if mq.symbol in ("^VIX", "^TNX") and mq.symbol not in seen:
                seen.add(mq.symbol)
                lbl = "VIX" if mq.symbol == "^VIX" else "美債10Y"
                val_s = f"{mq.close:.2f}%" if mq.symbol == "^TNX" else f"{mq.close:.2f}"
                items.append(
                    f'<span class="bt-item"><b>{lbl}</b> '
                    f'<span class="mono">{val_s}</span> '
                    f'<span class="mono">{_fmt_signed_pct(mq.pct_change)}</span></span>'
                )
    if global_markets:
        for gq in global_markets:
            if gq.symbol in ("^SOX", "TSM") and gq.symbol not in seen:
                items.append(
                    f'<span class="bt-item"><b>{_e(gq.name)}</b> '
                    f'<span class="mono">{gq.close:,.2f}</span> '
                    f'<span class="mono">{_fmt_signed_pct(gq.pct_change)}</span></span>'
                )
    if not items:
        return ""
    return (
        f'<div class="bottom-ticker no-print" id="bottom-ticker-bar">'
        f'<div class="bt-inner">{"".join(items)}</div>'
        f'<button type="button" class="btn bt-close" id="bt-hide-btn" title="收合底部指數條">✕</button>'
        f"</div>"
    )


def render_watchlist_view_switcher_and_panes() -> tuple[str, str]:
    """M2 + Wave 1/2：回傳 (三視圖切換列 HTML, 左右分欄專業工作台＋一鍵多圖走勢牆 HTML)。"""
    tf_split_btns = render_tf_buttons_html("data-sp-key", "data-sp-bars", default_key="1m")
    wb_subtabs, wb_panes = render_workbench_subtabs_and_panes()
    switcher = """
    <div class="tab-bar no-print" id="wl-view-tabs" style="justify-content:space-between;">
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
        <span class="small dim" style="font-weight:600;">👁️ 看盤模式：</span>
        <button type="button" class="btn primary" data-wl-view="table">📊 49週期量化表</button>
        <button type="button" class="btn" data-wl-view="split">🖥️ 左右分欄看盤室・專業工作台</button>
        <button type="button" class="btn" data-wl-view="wall">🧩 一鍵多圖走勢牆</button>
      </div>
      <span class="small dim">點進「左右分欄・專業工作台」即可使用 <b>K線畫線／布林型態／6軸雷達／產業星鏈／基本面河流圖</b></span>
    </div>
    """

    panes = f"""
    <div id="wl-view-split" style="display:none;">
      <div class="split-desk">
        <aside class="split-left">
          <div class="split-left-head small dim">
            <span>自選標的（點選同步右側圖表）</span>
            <span id="split-list-cnt" class="mono"></span>
          </div>
          <div class="split-list" id="split-stock-list"></div>
        </aside>
        <div class="split-right" id="split-right-pane">
          <div class="split-hdr" id="split-stock-header"></div>
          {wb_subtabs}
          <div id="split-basic-pane">
          <div class="split-ctrl-bar no-print">
            <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center;" id="split-tf-btns">
              {tf_split_btns}
            </div>
            <div class="split-toggles" id="split-layer-toggles">
              <label><input type="checkbox" id="sp-chk-ma" checked> 均線</label>
              <label><input type="checkbox" id="sp-chk-vp" checked> 分價量圖</label>
              <label><input type="checkbox" id="sp-chk-vol" checked> 成交量</label>
              <label><input type="checkbox" id="sp-chk-foreign" checked> 外資</label>
              <label><input type="checkbox" id="sp-chk-trust" checked> 投信</label>
              <label><input type="checkbox" id="sp-chk-dealer" checked> 自營商</label>
              <label><input type="checkbox" id="sp-chk-margin" checked> 融資餘額</label>
              <label><input type="checkbox" id="sp-chk-macd" checked> MACD</label>
            </div>
          </div>
          <div class="split-hover-bar mono small" id="split-hover-bar">移動滑鼠至 K 線圖上檢視逐日價量與法人明細</div>
          <div class="split-chart-stage" id="split-main-chart"></div>
          <div class="split-sub-stage" id="split-sub-charts"></div>
          <div class="grid two-col" id="split-m4-cards" style="margin-top:12px;"></div>
          <div class="grid two-col" style="margin-top:12px;">
            <div class="sub-panel">
              <h4 class="subhead" style="margin-bottom:6px;">⏱️ 當日 09:00–13:30 分時走勢（5分K ＋ 昨收基準）</h4>
              <div id="split-intraday-box"></div>
            </div>
            <div class="sub-panel">
              <h4 class="subhead" style="margin-bottom:4px;">🏛️ 近 60 日三大法人＋自營逐日買賣超明細（張）</h4>
              <div class="small dim" id="split-chips-status" style="margin-bottom:6px;">盤後官方公告（TWSE／TPEx）；盤中無官方即時法人流，顯示前一交易日＋即時價量參考。</div>
              <div id="split-chips-summary" class="mono small" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:6px;"></div>
              <div class="scroll" style="max-height:240px;">
                <table>
                  <thead><tr><th class="l">日期</th><th>外資</th><th>投信</th><th>自營</th><th>合計</th></tr></thead>
                  <tbody id="split-chips-tbody"></tbody>
                </table>
              </div>
            </div>
          </div>
          </div>
          {wb_panes}
        </div>
      </div>
    </div>

    <div id="wl-view-wall" style="display:none;">
      <div class="wall-toolbar small dim" style="margin-bottom:10px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;">
        <span>點擊任一張個股卡片，立即開啟該股「左右分欄大 K 線與籌碼副圖」</span>
        <div class="filter-group no-print" id="wall-chart-mode">
          <button type="button" class="btn primary" data-wall-mode="intraday">當日分時走勢</button>
          <button type="button" class="btn" data-wall-mode="kline20">近20日K線</button>
        </div>
      </div>
      <div class="wall-grid" id="wl-wall-grid"></div>
    </div>
    """
    return switcher, panes


def render_screener_pro_mode_tabs_and_panes(
    screener: Optional[MarketScreenerResult],
    watchlist_codes: set[str],
) -> tuple[str, str]:
    """M3：回傳 (02 區塊三模式切換列 HTML, 自由條件選股器＋官方處置/注意排雷牆 HTML)。"""
    disp_list: list[RegulatoryAlertItem] = list(screener.disposal_list) if screener else []
    not_list: list[RegulatoryAlertItem] = list(screener.notice_list) if screener else []
    cand_cnt = len(screener.all_candidates) if screener else 0

    mode_tabs = f"""
    <div class="tab-bar no-print" id="scr-mode-tabs">
      <span class="small dim" style="font-weight:600;">🧭 選股與排雷模式：</span>
      <button type="button" class="btn primary" data-scr-mode="curated">🎯 官方精選與產業 Top 35</button>
      <button type="button" class="btn" data-scr-mode="twin">🧬 同體質基因掃描 ({cand_cnt:,} 檔比對)</button>
      <button type="button" class="btn" data-scr-mode="builder">🎛️ 自由條件選股器 (全市場 {cand_cnt:,} 檔)</button>
      <button type="button" class="btn" data-scr-mode="alerts">🚨 官方處置股 ({len(disp_list)}) / 注意股 ({len(not_list)})</button>
    </div>
    """

    # 計算處置/注意與自選股重疊警示
    wl_upper = {c.upper() for c in watchlist_codes}
    overlap_disp = [x for x in disp_list if x.code.upper() in wl_upper]
    overlap_not = [x for x in not_list if x.code.upper() in wl_upper]
    if overlap_disp or overlap_not:
        ov_lines = []
        for x in overlap_disp:
            ov_lines.append(f"🚫 <b>{_e(x.code)} {_e(x.name)}</b>：現行處置股（{_e(x.measures)} · {_e(x.period)}）")
        for x in overlap_not:
            ov_lines.append(f"⚠️ <b>{_e(x.code)} {_e(x.name)}</b>：最新注意股（累計 {x.count} 次 · {_e(x.reason[:60])}）")
        overlap_banner = (
            '<div class="alert-card" style="margin-bottom:12px;">'
            "<b>🚨 自選股命中官方處置／注意警示！</b><br>"
            + "<br>".join(ov_lines)
            + "</div>"
        )
    else:
        overlap_banner = (
            '<div class="ok-box" style="margin-bottom:12px;">'
            f"✓ 已比對您目前 {len(wl_upper)} 檔自選股與證交所／櫃買中心最新官方名單，<b>無任何處置股或注意股重疊</b>。"
            "</div>"
        )

    disp_rows = ""
    for x in disp_list:
        in_wl = x.code.upper() in wl_upper
        wl_tag = ' <span class="badge bad">自選命中</span>' if in_wl else ""
        disp_rows += (
            f'<tr class="{"alert-hit-row" if in_wl else ""}">'
            f'<td class="l"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="{_e(x.code)}" data-stock-name="{_e(x.name)}" data-stock-market="{_e(x.market)}" title="點擊在右欄即時顯示詳細資料"><b>{_e(x.name)}</b></a> <span class="mono dim small">{_e(x.code)}.{_e(x.market)}</span>{wl_tag}</td>'
            f'<td class="mono">{_e(x.period or "–")}</td>'
            f'<td><span class="badge bad">{_e(x.measures or "處置")}</span></td>'
            f'<td class="l small">{_e(x.reason or "–")}</td>'
            f'<td class="mono dim">{_e(x.announce_date)}</td>'
            f"</tr>"
        )

    not_rows = ""
    for x in not_list:
        in_wl = x.code.upper() in wl_upper
        wl_tag = ' <span class="badge warn">自選命中</span>' if in_wl else ""
        close_txt = f"{x.close:.2f}" if x.close is not None else "–"
        not_rows += (
            f'<tr class="{"alert-hit-row" if in_wl else ""}">'
            f'<td class="l"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="{_e(x.code)}" data-stock-name="{_e(x.name)}" data-stock-market="{_e(x.market)}" title="點擊在右欄即時顯示詳細資料"><b>{_e(x.name)}</b></a> <span class="mono dim small">{_e(x.code)}.{_e(x.market)}</span>{wl_tag}</td>'
            f'<td class="mono">{close_txt}</td>'
            f'<td class="mono"><span class="badge warn">累計 {x.count} 次</span></td>'
            f'<td class="l small">{_e(x.reason or "–")}</td>'
            f'<td class="mono dim">{_e(x.announce_date)}</td>'
            f"</tr>"
        )

    builder_and_alerts = f"""
    <div id="scr-pane-builder" style="display:none;">
      <div class="scr-builder-layout">
        <div class="sub-panel scr-filter-sidebar">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
            <h4 class="subhead" style="margin:0;">🎛️ 自訂選股條件</h4>
            <button type="button" class="btn" id="cs-reset-btn" style="padding:3px 9px;font-size:14px;">重設</button>
          </div>
          <div class="small dim" style="margin-bottom:6px;">一鍵精選策略：</div>
          <div class="filter-group" id="cs-preset-btns" style="margin-bottom:10px;">
            <button type="button" class="btn" data-cs-preset="value_div">💎 低PE高殖利率</button>
            <button type="button" class="btn" data-cs-preset="rev_chips">🚀 營收爆發+土洋同買</button>
            <button type="button" class="btn" data-cs-preset="trust_streak">🏦 投信連3日買超</button>
            <button type="button" class="btn" data-cs-preset="foreign_streak">🌍 外資連3日買超</button>
            <button type="button" class="btn" data-cs-preset="momentum">⚡ 高成交強勢股</button>
          </div>
          <div class="cs-logic-row" style="margin-bottom:10px;">
            <span class="small dim">多條件邏輯：</span>
            <label class="cs-radio"><input type="radio" name="cs-logic" value="AND" checked> 全部符合 (AND)</label>
            <label class="cs-radio"><input type="radio" name="cs-logic" value="OR"> 符合任一 (OR)</label>
          </div>

          <div class="cs-group-title">📘 基本面條件</div>
          <div class="cs-checks" id="cs-checks-box">
            <label><input type="checkbox" value="pe_lt_15"> 本益比 PE &lt; 15 倍</label>
            <label><input type="checkbox" value="pe_lt_20" checked> 本益比 PE &lt; 20 倍</label>
            <label><input type="checkbox" value="pe_lt_30"> 本益比 PE &lt; 30 倍</label>
            <label><input type="checkbox" value="dy_gt_4"> 現金殖利率 ≥ 4%</label>
            <label><input type="checkbox" value="dy_gt_5"> 現金殖利率 ≥ 5%</label>
            <label><input type="checkbox" value="pb_lt_1_5"> 股價淨值比 PB ≤ 1.5</label>
            <label><input type="checkbox" value="yoy_gt_15"> 月營收 YoY ≥ +15%</label>
            <label><input type="checkbox" value="yoy_gt_30"> 月營收 YoY ≥ +30%</label>
            <label><input type="checkbox" value="cum_yoy_gt_10"> 累計營收 YoY ≥ +10%</label>
            <label><input type="checkbox" value="mom_gt_0"> 月營收 MoM &gt; 0%</label>

            <div class="cs-group-title">🏛️ 籌碼面條件（近 5 日官方法人）</div>
            <label><input type="checkbox" value="trust_s3"> 投信連續 3 日買超</label>
            <label><input type="checkbox" value="for_s3"> 外資連續 3 日買超</label>
            <label><input type="checkbox" value="for_5d_500"> 外資 5 日買超 ≥ 500 張</label>
            <label><input type="checkbox" value="trust_5d_200"> 投信 5 日買超 ≥ 200 張</label>
            <label><input type="checkbox" value="both_buy" checked> 土洋同買（外資&gt;0 且 投信&gt;0）</label>
            <label><input type="checkbox" value="whale_50"> 🐋 集保 400 張以上大戶 ≥ 50%</label>
            <label><input type="checkbox" value="short_ratio_10"> 🔥 券資比 ≥ 10%（高軋空潛力）</label>

            <div class="cs-group-title">⚡ 價量與官方排雷</div>
            <label><input type="checkbox" value="turn_gt_50" checked> 日成交額 ≥ 5,000 萬</label>
            <label><input type="checkbox" value="turn_gt_200"> 日成交額 ≥ 2 億元</label>
            <label><input type="checkbox" value="pct_gt_0"> 今日收紅 (&gt; 0%)</label>
            <label><input type="checkbox" value="pct_gt_3"> 今日強漲 (≥ +3%)</label>
            <label><input type="checkbox" value="limit_up"> 漲停鎖死股</label>
            <label><input type="checkbox" value="no_alert" checked> 排除處置 / 注意 / 重訊紅旗</label>
          </div>
        </div>

        <div class="scr-builder-results">
          <div class="cs-res-toolbar">
            <div class="mono small" id="cs-result-summary">載入全市場資料中...</div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
              <input type="text" id="cs-search-input" placeholder="篩代號/名稱/產業" style="width:170px;padding:5px 9px;font-size:15px;">
              <select id="cs-sort-select" style="width:175px;padding:5px 9px;font-size:15px;">
                <option value="turnover">依成交額由高到低</option>
                <option value="pct_desc">依漲跌幅由高到低</option>
                <option value="pe_asc">依本益比由低到高</option>
                <option value="dy_desc">依殖利率由高到低</option>
                <option value="yoy_desc">依月營收YoY由高到低</option>
                <option value="foreign_desc">依5日外資買超排序</option>
                <option value="trust_desc">依5日投信買超排序</option>
              </select>
            </div>
          </div>
          <div class="scroll" style="max-height:560px;">
            <table>
              <thead>
                <tr>
                  <th class="l">標的 / 官方產業</th><th>建議 / 風險</th><th>收盤</th><th>漲跌</th><th>成交額(百萬)</th>
                  <th>PE / PB</th><th>殖利率</th><th>月營收YoY</th><th>5日外資 / 投信(張)</th><th class="no-print">操作</th>
                </tr>
              </thead>
              <tbody id="cs-result-tbody"></tbody>
            </table>
          </div>
        </div>
      </div>
    </div>

    <div id="scr-pane-twin" style="display:none;">
      <div class="sub-panel" style="margin-bottom:10px;">
        <div class="twin-ctrl-top">
          <div style="flex:1;min-width:260px;">
            <div style="font-weight:700;font-size:15px;margin-bottom:4px;">🧬 輸入標竿強勢股（例如：台達電 2308），全市場掃描「同體質基因」潛力股並排比較</div>
            <div class="small dim">從 <b>營收成長、PE/PB/殖利率估值、外資/投信籌碼共識、日成交額規模、官方產業與題材</b> 5 大維度精算 0~100% 體質相似度（純真實數據，絕不補假值）。</div>
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            <input type="text" id="twin-anchor-input" placeholder="輸入代號或股名，如 2308 或 台達電" style="width:240px;">
            <button type="button" class="btn primary" id="twin-scan-btn">🔍 開始同體質掃描</button>
          </div>
        </div>
        <div id="twin-suggest-menu" class="wl-suggest-menu" style="display:none;"></div>
        <div class="twin-hot-row" id="twin-hot-anchors"></div>
        <div class="twin-filter-bar" id="twin-filter-bar">
          <label><input type="checkbox" id="twin-lagging-cb"> 🚀 還沒大漲（今日漲幅低於標竿且未漲停 · 找補漲）</label>
          <label><input type="checkbox" id="twin-same-ind-cb"> 🏷️ 限同官方產業</label>
          <label><input type="checkbox" id="twin-liq-cb"> 💧 只看機構主流 (≥5億/5千張)</label>
          <label><input type="checkbox" id="twin-chips-pos-cb"> 🏦 同獲近5日法人淨買超</label>
          <label><input type="checkbox" id="twin-safe-cb" checked> 🛡️ 排除處置／注意／紅旗</label>
        </div>
      </div>

      <div class="sub-panel twin-anchor-card" id="twin-anchor-card" style="display:none;margin-bottom:10px;"></div>

      <div class="sub-panel" id="twin-compare-box" style="display:none;margin-bottom:10px;">
        <div class="sec-head" style="margin-bottom:8px;">
          <div>
            <h4 class="subhead" style="margin:0;">⚖️ 標竿股 vs 同體質候選並排比較表</h4>
            <div class="small dim" id="twin-compare-hint">預設自動對照相似度最高 2 檔，也可勾選下方表格任選最多 3 檔並排 PK</div>
          </div>
          <button type="button" class="btn" id="twin-clear-cmp-btn" style="padding:3px 9px;font-size:14.5px;">重設對照</button>
        </div>
        <div class="scroll" id="twin-compare-table-wrap"></div>
      </div>

      <div class="sub-panel">
        <div class="cs-res-toolbar">
          <span class="small" id="twin-result-summary">請於上方輸入或點選任一標竿股開始全市場同體質掃描</span>
        </div>
        <div class="scroll" style="max-height:540px;">
          <table>
            <thead>
              <tr>
                <th style="width:48px;">對照</th>
                <th style="min-width:105px;">體質相似度</th>
                <th class="l" style="min-width:165px;">標的 / 產業</th>
                <th>收盤 / 漲跌</th>
                <th>日成交額</th>
                <th>PE / PB / 殖利率</th>
                <th>月營收YoY / 累計</th>
                <th>5日外資/投信(張)</th>
                <th class="l" style="min-width:190px;">共同體質亮點 & 差異</th>
                <th class="no-print">操作</th>
              </tr>
            </thead>
            <tbody id="twin-result-tbody"></tbody>
          </table>
        </div>
      </div>
    </div>

    <div id="scr-pane-alerts" style="display:none;">
      {overlap_banner}
      <div class="grid" style="gap:14px;">
        <div class="sub-panel">
          <h4 class="subhead">🚫 現行官方處置股（共 {len(disp_list)} 檔｜上市＋上櫃，已濾除權證）</h4>
          <div class="small dim" style="margin-bottom:8px;">嚴格驗證處置起迄日，僅列出尚未期滿之現行處置標的（5分盤／20分盤／預收款券）。</div>
          <div class="scroll" style="max-height:380px;">
            <table>
              <thead><tr><th class="l" style="min-width:170px;">標的</th><th style="min-width:190px;">處置期間</th><th style="min-width:105px;">措施</th><th class="l" style="min-width:180px;">原因</th><th style="min-width:105px;">公告日</th></tr></thead>
              <tbody>{disp_rows or '<tr><td colspan="5" class="l dim">今日無現行處置個股</td></tr>'}</tbody>
            </table>
          </div>
        </div>
        <div class="sub-panel">
          <h4 class="subhead">⚠️ 最新官方注意股（共 {len(not_list)} 檔｜上市＋上櫃，已濾除權證）</h4>
          <div class="small dim" style="margin-bottom:8px;">證交所／櫃買中心最新交易日公布注意交易資訊之高波動／異常警示個股。</div>
          <div class="scroll" style="max-height:380px;">
            <table>
              <thead><tr><th class="l" style="min-width:170px;">標的</th><th style="min-width:80px;">收盤</th><th style="min-width:95px;">累計</th><th class="l" style="min-width:340px;">注意交易資訊</th><th style="min-width:105px;">公告日</th></tr></thead>
              <tbody>{not_rows or '<tr><td colspan="5" class="l dim">最新交易日無注意個股</td></tr>'}</tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
    """
    return mode_tabs, builder_and_alerts


PRO_VIEWS_CSS = r"""
/* === 雲端即時燈號 ＋ 完整資料獲得時間 ＋ K線/MACD 詳細彈窗 === */
.cloud-status-bar { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 12px 16px; margin-top: 12px; }
.csb-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.csb-lamp-wrap { display: inline-flex; align-items: center; gap: 9px; flex-wrap: wrap; }
.csb-lamp-text { font-weight: 700; font-size: 16px; }
.csb-actions { display: flex; gap: 7px; align-items: center; flex-wrap: wrap; }
.lamp-dot { width: 12px; height: 12px; border-radius: 50%; display: inline-block; flex-shrink: 0; }
.lamp-dot.green { background: #22c55e; box-shadow: 0 0 0 4px rgba(34,197,94,0.22); }
.lamp-dot.yellow { background: #f59e0b; box-shadow: 0 0 0 4px rgba(245,158,11,0.25); animation: lampPulse 1.3s ease-in-out infinite; }
.lamp-dot.red { background: #ef4444; box-shadow: 0 0 0 4px rgba(239,68,68,0.25); }
.lamp-dot.idle { background: #64748b; }
@keyframes lampPulse { 0%, 100% { transform: scale(1); opacity: 1; } 50% { transform: scale(1.22); opacity: 0.55; } }
.ts-strip { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 9px; padding-top: 9px; border-top: 1px solid var(--border); }
.ts-pill { font-size: 14px; padding: 3px 10px; border-radius: 999px; background: var(--sub); border: 1px solid var(--border); display: inline-flex; gap: 6px; align-items: center; }
td.kline-cell, td.macd-cell { cursor: pointer; transition: background 0.12s; border-radius: 6px; }
td.kline-cell:hover, td.macd-cell:hover { background: var(--accent-soft); outline: 1px solid rgba(96,165,250,0.45); }
.chart-modal-box { max-width: 1180px; }
#cm-tf-btns .btn, #split-tf-btns .btn { padding: 3px 8px; font-size: 14.5px; }

/* === M1 大盤籌碼儀表板 === */
.mkt-card-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px; }
.macro-strip { margin-top: 10px; padding: 10px 12px; background: var(--sub); border: 1px solid var(--border); border-radius: 10px; }
.macro-card { background: var(--surface); }
.tdcc-bar-track { display: flex; height: 12px; border-radius: 999px; overflow: hidden; background: var(--chip); margin: 8px 0 6px; }
.tdcc-s-retail { background: #34d399; }
.tdcc-s-mid { background: #60a5fa; }
.tdcc-s-w400 { background: #fbbf24; }
.tdcc-s-w1000 { background: #f87171; }
.mkt-card { background: var(--sub); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
.mkt-card-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
.mkt-lbl { font-size: 14.5px; color: var(--muted); font-weight: 600; }
.mkt-val { font-size: 22px; font-weight: 700; line-height: 1.25; margin-top: 2px; }
.mkt-chg { font-size: 15px; margin-top: 4px; }
.mkt-spark { width: 96px; height: 30px; flex-shrink: 0; }
.mkt-card.clickable-card { cursor: pointer; transition: border-color 0.15s, transform 0.12s, box-shadow 0.15s; }
.mkt-card.clickable-card:hover { border-color: var(--accent-hi); transform: translateY(-1px); box-shadow: 0 6px 18px rgba(59,130,246,0.16); }
.mkt-zoom-hint { font-size: 14px; opacity: 0.45; margin-left: 3px; transition: opacity 0.15s; }
.mkt-card.clickable-card:hover .mkt-zoom-hint { opacity: 1; }
.mm-kpi-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-bottom: 10px; }
@media (max-width: 820px) { .mm-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.mm-kpi { background: var(--sub); border: 1px solid var(--border); border-radius: 8px; padding: 8px 11px; }
.mm-kpi .lbl { font-size: 14.5px; color: var(--muted); }
.mm-kpi .val { font-size: 16.5px; font-weight: 700; margin-top: 2px; }
.mm-range-track { height: 6px; border-radius: 999px; background: var(--chip); position: relative; margin-top: 5px; }
.mm-range-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--down), var(--warn), var(--up)); }
.mm-range-dot { position: absolute; top: -3px; width: 12px; height: 12px; border-radius: 50%; background: #fff; border: 2px solid var(--accent); transform: translateX(-50%); }
.sec-idx-strip { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; padding: 10px 12px; background: var(--sub); border: 1px solid var(--border); border-radius: 9px; }
.sec-idx-pill { font-size: 14.5px; padding: 3px 10px; border-radius: 999px; background: var(--surface); border: 1px solid var(--border); }
.sec-idx-name { color: var(--muted); margin-right: 5px; font-weight: 600; }
.fc-strip { display: flex; flex-wrap: wrap; gap: 14px; align-items: center; margin-top: 10px; padding: 9px 14px; background: var(--sub); border: 1px solid var(--border); border-radius: 9px; font-size: 15.5px; }
.mkt-two-col { grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr); gap: 12px; }
@media (max-width: 980px) { .mkt-two-col { grid-template-columns: 1fr; } }
.br-kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-bottom: 12px; }
.br-kpi { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; text-align: center; }
.br-kpi.up-bg { background: var(--up-soft); border-color: rgba(248,113,113,0.28); }
.br-kpi.down-bg { background: var(--down-soft); border-color: rgba(52,211,153,0.28); }
.br-kpi-num { font-size: 21px; font-weight: 700; margin-top: 2px; }
.br-chart { display: grid; grid-template-columns: repeat(11, minmax(0, 1fr)); gap: 5px; align-items: end; height: 185px; padding: 8px 4px 2px; background: var(--surface); border: 1px solid var(--border); border-radius: 9px; }
.br-col { display: flex; flex-direction: column; align-items: center; height: 100%; justify-content: flex-end; }
.br-cnt { font-size: 14px; color: var(--ink-2); margin-bottom: 3px; }
.br-bar-wrap { width: 100%; height: 128px; display: flex; align-items: flex-end; justify-content: center; }
.br-bar { width: 78%; border-radius: 4px 4px 0 0; min-height: 3px; }
.b-up { background: var(--up); }
.b-flat { background: var(--muted); opacity: 0.7; }
.b-down { background: var(--down); }
.br-lbl { font-size: 13.5px; color: var(--muted); margin-top: 5px; white-space: nowrap; }
.br-ratio-labels { display: flex; justify-content: space-between; margin: 10px 0 4px; }
.br-ratio-track { display: flex; height: 10px; border-radius: 999px; overflow: hidden; background: var(--chip); }

/* === 底部大盤常駐條 === */
body.has-bottom-ticker main { padding-bottom: 92px; }
body.has-bottom-ticker .toast { bottom: 58px; }
.scroll, .split-list, .scr-filter-sidebar { scrollbar-width: thin; scrollbar-color: rgba(148,163,184,0.35) transparent; }
.bottom-ticker { position: fixed; bottom: 0; left: 0; right: 0; z-index: 45; background: var(--glass); border-top: 1px solid var(--border-strong); backdrop-filter: blur(12px); display: flex; align-items: center; justify-content: space-between; padding: 7px 16px; gap: 10px; }
.bt-inner { display: flex; gap: 16px; overflow-x: auto; white-space: nowrap; font-size: 14.5px; align-items: center; scrollbar-width: none; }
.bt-inner::-webkit-scrollbar { display: none; }
.bt-item { display: inline-flex; gap: 5px; align-items: center; }
.bt-close { padding: 2px 8px; font-size: 14px; flex-shrink: 0; }

/* === M2 左右分欄自選股看盤室 & 多圖走勢牆 === */
.split-desk { display: grid; grid-template-columns: 280px minmax(0, 1fr); gap: 14px; align-items: start; }
@media (max-width: 980px) { .split-desk { grid-template-columns: 1fr; } }
.split-left { background: var(--sub); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
.split-left-head { padding: 9px 12px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; font-weight: 600; }
.split-list { max-height: 760px; overflow-y: auto; }
.split-row { padding: 10px 12px; border-bottom: 1px solid var(--border); cursor: pointer; display: flex; justify-content: space-between; align-items: center; gap: 6px; transition: background 0.12s; }
.split-row:hover { background: var(--chip); }
.split-row.active { background: var(--accent-soft); border-left: 3px solid var(--accent-hi); }
.split-right { background: var(--sub); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; min-width: 0; }
.split-hdr { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; padding-bottom: 10px; border-bottom: 1px solid var(--border); }
.split-stats-strip { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 6px; font-size: 14.5px; color: var(--ink-2); }
.split-ctrl-bar { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin: 10px 0 8px; }
.split-ctrl-bar .btn { padding: 4px 10px; font-size: 14.5px; }
.split-toggles { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; font-size: 14.5px; color: var(--ink-2); }
.split-toggles label { display: inline-flex; align-items: center; gap: 4px; cursor: pointer; }
.split-toggles input[type="checkbox"] { width: auto; margin: 0; }
.split-hover-bar { padding: 6px 10px; background: var(--surface); border: 1px solid var(--border); border-radius: 7px; margin-bottom: 8px; color: var(--ink-2); }
.split-chart-stage { background: var(--surface); border: 1px solid var(--border); border-radius: 9px; padding: 6px 8px; }
.split-chart-stage svg { width: 100%; height: auto; max-height: 195px; display: block; }
.split-sub-stage svg { width: 100%; height: auto; max-height: 62px; display: block; }
.split-sub-card { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 6px 8px; margin-top: 8px; }
.mkt-gate-strip { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 10px; }
@media (max-width: 960px) { .mkt-gate-strip { grid-template-columns: 1fr; } }
.mkt-gate-pill { display: flex; align-items: center; gap: 7px; padding: 7px 11px; border-radius: 9px; background: var(--sub); border: 1px solid var(--border); color: var(--ink); cursor: pointer; text-align: left; font: inherit; transition: border-color 0.14s ease, background 0.14s ease, transform 0.12s ease; min-width: 0; }
.mkt-gate-pill:hover { border-color: var(--accent-hi); background: var(--accent-soft); transform: translateY(-1px); }
.mkt-gate-pill .mgp-title { font-size: 14.5px; font-weight: 700; white-space: nowrap; flex-shrink: 0; }
.mkt-gate-pill .badge { font-size: 13.5px; padding: 1px 6px; flex-shrink: 0; }
.mkt-gate-pill .mgp-meta { font-size: 14px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; flex: 1 1 auto; }
.mkt-gate-pill .mgp-more { font-size: 13.5px; color: var(--accent-hi); font-weight: 600; white-space: nowrap; flex-shrink: 0; }
.mkt-gate-modal-box { max-width: 960px; width: 94vw; }
.mkt-gate-pane { display: none; }
.mkt-gate-pane.active { display: block; }
.mkt-gate-pane > .sub-panel { margin-top: 0 !important; }
.sc-kline-stage svg { width: 100%; height: auto; max-height: 195px; display: block; }
.sc-macd-stage svg { width: 100%; height: auto; max-height: 82px; display: block; }
.sc-blade60m-stage svg { width: 100%; height: auto; max-height: 205px; display: block; }
.sc-chart-panel .split-sub-card { padding: 5px 8px; margin-top: 6px; }
.sc-chart-panel .sc-hover-bar, .sc-chart-panel .sc-blade60m-hover { font-size: 14px; margin-bottom: 4px; }
.wall-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(275px, 1fr)); gap: 12px; }
.wall-card { background: var(--sub); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; cursor: pointer; transition: border-color 0.14s, transform 0.14s; }
.wall-card:hover { border-color: var(--accent-hi); transform: translateY(-1px); }
.wall-card-top { display: flex; justify-content: space-between; align-items: baseline; gap: 6px; }
.wall-price { font-size: 22px; font-weight: 700; margin: 2px 0 6px; }
.wall-svg-box { background: var(--surface); border: 1px solid var(--border); border-radius: 7px; padding: 4px; margin-bottom: 6px; }
.wall-svg-box svg { width: 100%; height: 64px; display: block; }

/* === M3 自由條件選股器 & 排雷牆 === */
.scr-builder-layout { display: grid; grid-template-columns: 310px minmax(0, 1fr); gap: 14px; align-items: start; }
@media (max-width: 980px) { .scr-builder-layout { grid-template-columns: 1fr; } }
.scr-filter-sidebar { max-height: 640px; overflow-y: auto; }
.cs-group-title { font-size: 14.5px; font-weight: 700; color: var(--accent-hi); margin: 10px 0 5px; padding-top: 6px; border-top: 1px solid var(--border); }
.cs-checks { display: flex; flex-direction: column; gap: 5px; font-size: 15px; }
.cs-checks label { display: flex; align-items: center; gap: 7px; cursor: pointer; color: var(--ink-2); }
.cs-checks input[type="checkbox"] { width: auto; margin: 0; }
.cs-logic-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 14.5px; }
.cs-radio { display: inline-flex; align-items: center; gap: 4px; cursor: pointer; }
.cs-radio input { width: auto; margin: 0; }
.cs-res-toolbar { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.alert-hit-row { background: var(--up-soft); }

/* === 同體質基因掃描與並排比較 === */
.twin-ctrl-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; margin-bottom: 8px; }
.twin-hot-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 6px 0 8px; }
.twin-hot-chip { padding: 3px 9px; font-size: 14.5px; border-radius: 999px; }
.twin-filter-bar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding-top: 8px; border-top: 1px solid var(--border); font-size: 14.5px; color: var(--ink-2); }
.twin-filter-bar label { display: inline-flex; align-items: center; gap: 5px; cursor: pointer; }
.twin-filter-bar input[type="checkbox"] { width: auto; margin: 0; }
.twin-anchor-card { border-left: 4px solid var(--accent-hi); background: var(--accent-soft); }
.twin-anchor-grid { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 8px; margin-top: 8px; }
@media (max-width: 900px) { .twin-anchor-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
.twin-anchor-cell { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 6px 9px; }
.twin-anchor-cell .lbl { font-size: 13.5px; color: var(--muted); }
.twin-anchor-cell .val { font-size: 14.5px; font-weight: 700; margin-top: 2px; }
.twin-sim-wrap { display: flex; flex-direction: column; align-items: flex-end; gap: 3px; }
.twin-sim-track { width: 76px; height: 6px; border-radius: 999px; background: var(--chip); overflow: hidden; border: 1px solid var(--border); }
.twin-sim-fill { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg, #3b82f6, #10b981); }
.twin-sim-fill.hi { background: linear-gradient(90deg, #f59e0b, #ef4444); }
.twin-dim-mini { display: flex; gap: 4px; flex-wrap: wrap; margin-top: 3px; }
.twin-dim-pill { font-size: 14.5px; padding: 0 4px; border-radius: 4px; background: var(--chip); color: var(--muted); border: 1px solid var(--border); }
.twin-cmp-table th.is-anchor, .twin-cmp-table td.is-anchor { background: var(--accent-soft); }
"""


PRO_VIEWS_JS = r"""
  // ======================== 雲端排程即時燈號同步（GitHub Actions 公開 API） ========================
  var cloudPanelEl = document.getElementById("cloud-status-panel");
  var cloudPollTimer = null;

  function fmtTaipeiIso(isoStr) {
    if (!isoStr) return "";
    var dt = new Date(isoStr);
    if (isNaN(dt.getTime())) return String(isoStr);
    try {
      var parts = new Intl.DateTimeFormat("sv-SE", {
        timeZone: "Asia/Taipei",
        year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
      }).format(dt);
      return parts.replace("T", " ");
    } catch (e) {
      var tw = new Date(dt.getTime() + 8 * 3600 * 1000);
      return tw.toISOString().slice(0, 19).replace("T", " ");
    }
  }

  function parseTaipeiLocalMs(str) {
    if (!str) return 0;
    var iso = String(str).trim().replace(" ", "T") + "+08:00";
    var ms = Date.parse(iso);
    return isNaN(ms) ? 0 : ms;
  }

  function checkCloudWorkflowStatus(isManual) {
    if (!cloudPanelEl) return;
    var repo = cloudPanelEl.getAttribute("data-repo") || "changhus/tw-stock-radar";
    var genStr = cloudPanelEl.getAttribute("data-generated-at") || "";
    var genMs = parseTaipeiLocalMs(genStr);
    var dotEl = document.getElementById("cloud-lamp-dot");
    var txtEl = document.getElementById("cloud-lamp-text");
    var timeEl = document.getElementById("cloud-lamp-time");
    var linkEl = document.getElementById("cloud-run-link");
    var reloadBtn = document.getElementById("cloud-reload-btn");
    var apiUrl = "https://api.github.com/repos/" + repo + "/actions/workflows/daily_radar.yml/runs?per_page=1";

    fetch(apiUrl, { headers: { "Accept": "application/vnd.github+json" }, cache: "no-store" })
      .then(function(r) { return r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status)); })
      .then(function(data) {
        var runs = (data && Array.isArray(data.workflow_runs)) ? data.workflow_runs : [];
        if (!runs.length) {
          if (dotEl) dotEl.className = "lamp-dot idle";
          if (txtEl) txtEl.textContent = "尚無雲端排程紀錄";
          return;
        }
        var run = runs[0];
        if (linkEl && run.html_url) linkEl.href = run.html_url;
        var st = String(run.status || "");
        var conc = String(run.conclusion || "");
        if (st === "in_progress" || st === "queued" || st === "waiting") {
          var startMs = Date.parse(run.run_started_at || run.created_at || "");
          var sec = isNaN(startMs) ? 0 : Math.max(0, Math.floor((Date.now() - startMs) / 1000));
          var durTxt = Math.floor(sec / 60) + "分" + String(sec % 60).padStart(2, "0") + "秒";
          if (dotEl) dotEl.className = "lamp-dot yellow";
          if (txtEl) txtEl.textContent = "🟡 雲端掃描更新中（已執行 " + durTxt + "，完成將自動亮綠燈）";
          if (timeEl) timeEl.textContent = "開始於 " + fmtTaipeiIso(run.run_started_at || run.created_at);
          if (reloadBtn) reloadBtn.style.display = "none";
          clearTimeout(cloudPollTimer);
          cloudPollTimer = setTimeout(function() { checkCloudWorkflowStatus(false); }, 20000);
        } else if (conc === "success") {
          clearTimeout(cloudPollTimer);
          var doneStr = fmtTaipeiIso(run.updated_at);
          var doneMs = Date.parse(run.updated_at || "");
          if (dotEl) dotEl.className = "lamp-dot green";
          if (txtEl) txtEl.textContent = "🟢 雲端掃描已完成（最新資料已就緒）";
          if (timeEl) timeEl.textContent = "最近雲端完成：" + doneStr;
          if (reloadBtn && !isNaN(doneMs) && genMs > 0 && doneMs > genMs + 90000) {
            reloadBtn.style.display = "";
          } else if (reloadBtn) {
            reloadBtn.style.display = "none";
          }
          if (isManual) showToast("雲端狀態已更新：🟢 已完成 (" + doneStr + ")");
        } else {
          clearTimeout(cloudPollTimer);
          if (dotEl) dotEl.className = "lamp-dot red";
          if (txtEl) txtEl.textContent = "🔴 上次雲端排程未完成（" + (conc || st) + "）";
          if (timeEl) timeEl.textContent = fmtTaipeiIso(run.updated_at);
        }
      })
      .catch(function() {
        if (dotEl) dotEl.className = "lamp-dot green";
        if (txtEl) txtEl.textContent = "🟢 本份報表已完整產出（離線檢視中）";
        if (timeEl) timeEl.textContent = "產出於 " + genStr;
      });
  }

  var cloudCheckBtn = document.getElementById("cloud-check-btn");
  if (cloudCheckBtn) cloudCheckBtn.addEventListener("click", function() { checkCloudWorkflowStatus(true); });
  var cloudReloadBtn = document.getElementById("cloud-reload-btn");
  if (cloudReloadBtn) cloudReloadBtn.addEventListener("click", function() { window.location.reload(); });
  if (cloudPanelEl) checkCloudWorkflowStatus(false);

  // ======================== M1：底部大盤條 + 6 大熱股排行切換 ========================
  if (document.getElementById("bottom-ticker-bar")) {
    document.body.classList.add("has-bottom-ticker");
    var btHide = document.getElementById("bt-hide-btn");
    if (btHide) {
      btHide.addEventListener("click", function() {
        var bar = document.getElementById("bottom-ticker-bar");
        if (bar) bar.style.display = "none";
        document.body.classList.remove("has-bottom-ticker");
      });
    }
  }

  var hotTabsEl = document.getElementById("hot-rank-tabs");
  if (hotTabsEl && typeof HOT_RANKINGS === "object" && HOT_RANKINGS) {
    hotTabsEl.addEventListener("click", function(e) {
      var btn = e.target.closest("button[data-hot-tab]");
      if (!btn) return;
      var key = btn.getAttribute("data-hot-tab");
      hotTabsEl.querySelectorAll("button[data-hot-tab]").forEach(function(b) {
        b.classList.toggle("primary", b === btn);
      });
      var list = HOT_RANKINGS[key] || [];
      var tb = document.getElementById("hot-rank-tbody");
      if (!tb) return;
      if (!list.length) {
        tb.innerHTML = '<tr><td colspan="6" class="dim" style="text-align:center;">此分類無符合標的</td></tr>';
        return;
      }
      tb.innerHTML = list.map(function(h, idx) {
        var pctHtml = fmtSignedHtml(h.pct_change, true);
        var luBadge = h.is_limit_up ? ' <span class="badge bad">漲停</span>' : (h.is_limit_down ? ' <span class="badge ok">跌停</span>' : '');
        return '<tr>' +
          '<td class="mono dim">' + (idx + 1) + '</td>' +
          '<td class="l"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="' + escHtml(h.code) + '" data-stock-name="' + escHtml(h.name) + '" data-stock-market="' + escHtml(h.market || "TW") + '" title="點擊開啟互動 K 線 / MACD 與法人籌碼視窗"><b>' + escHtml(h.name) + '</b></a> <span class="mono dim small">' + escHtml(h.code) + '</span>' + luBadge +
          '<div class="small dim">' + escHtml(h.industry || "") + '</div></td>' +
          '<td class="mono"><b>' + Number(h.close).toFixed(2) + '</b></td>' +
          '<td class="mono">' + pctHtml + '</td>' +
          '<td class="mono dim">' + Number(h.volume_lots || 0).toLocaleString() + '張<div class="small">' + Math.round(Number(h.turnover_m || 0)).toLocaleString() + '百萬</div></td>' +
          '<td class="no-print"><button type="button" class="btn quick-add-btn" data-code="' + escHtml(h.code) + '" data-name="' + escHtml(h.name) + '" data-market="' + escHtml(h.market || "TW") + '">＋自選</button></td>' +
          '</tr>';
      }).join("");
      if (typeof syncAllQuickAddButtons === "function") syncAllQuickAddButtons();
    });
  }

  // ======================== M2：三視圖切換 + 左右分欄大 K 線 + 多圖走勢牆 ========================
  var wlViewMode = "table";
  var splitActiveCode = null;
  var splitBarsCount = 22;
  var splitTfKey = "1m";
  var wallChartMode = "intraday";

  function getVisibleWatchlistCodes() {
    var out = [];
    document.querySelectorAll("#overview-tbody tr[data-wl-code]").forEach(function(tr) {
      var code = tr.getAttribute("data-wl-code");
      var grps = getItemGroups(code, tr.getAttribute("data-wl-groups"));
      if (activeWlOwner === "all" || grps.indexOf(activeWlOwner) >= 0) {
        if (STOCK_SERIES && STOCK_SERIES[code]) out.push(code);
      }
    });
    return out;
  }

  function calcSma(values, period) {
    var out = [];
    var sum = 0;
    for (var i = 0; i < values.length; i++) {
      sum += values[i];
      if (i >= period) sum -= values[i - period];
      out.push(i >= period - 1 ? (sum / period) : null);
    }
    return out;
  }

  function buildIntradaySvg(bars, prevClose, w, h) {
    if (!bars || bars.length < 2) {
      return '<div class="small dim" style="padding:18px;text-align:center;">尚無當日 5 分 K 資料</div>';
    }
    var prices = bars.map(function(b) { return Number(b[1]); }).filter(function(x) { return isFinite(x) && x > 0; });
    if (!prices.length) return '<div class="small dim" style="padding:18px;text-align:center;">無有效分時報價</div>';
    var ref = (prevClose && prevClose > 0) ? Number(prevClose) : prices[0];
    var lo = Math.min.apply(null, prices.concat([ref]));
    var hi = Math.max.apply(null, prices.concat([ref]));
    var span = Math.max(hi - lo, ref * 0.005, 1e-4);
    var padL = 8, padR = 50, padT = 14, padB = 20;
    var plotW = w - padL - padR, plotH = h - padT - padB;
    var yOf = function(p) { return padT + (1 - (p - lo) / span) * plotH; };
    var step = plotW / Math.max(bars.length - 1, 1);
    var lastP = prices[prices.length - 1];
    var col = lastP >= ref ? "var(--up)" : "var(--down)";
    var pts = [];
    for (var i = 0; i < bars.length; i++) {
      pts.push((padL + i * step).toFixed(1) + "," + yOf(Number(bars[i][1])).toFixed(1));
    }
    var refY = yOf(ref);
    var areaPts = padL.toFixed(1) + "," + refY.toFixed(1) + " " + pts.join(" ") + " " + (padL + (bars.length - 1) * step).toFixed(1) + "," + refY.toFixed(1);
    var hiY = padT + 9;
    var loY = h - padB;
    var refLblY = refY + 4;
    var showRefLbl = (refLblY - hiY >= 13) && (loY - refLblY >= 13);
    var labels = [
      '<text x="' + (w - padR + 4) + '" y="' + hiY + '" fill="var(--up)" font-size="13.5" font-family="var(--font-mono)">' + hi.toFixed(2) + '</text>',
      showRefLbl ? ('<text x="' + (w - padR + 4) + '" y="' + refLblY.toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + ref.toFixed(2) + '</text>') : '',
      '<text x="' + (w - padR + 4) + '" y="' + loY + '" fill="var(--down)" font-size="13.5" font-family="var(--font-mono)">' + lo.toFixed(2) + '</text>',
      '<text x="' + padL + '" y="' + (h - 4) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml(bars[0][0]) + '</text>',
      (h >= 120 ? ('<text x="' + (padL + plotW * 0.5 - 16).toFixed(1) + '" y="' + (h - 4) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml(bars[Math.floor(bars.length / 2)][0]) + '</text>') : ''),
      '<text x="' + (padL + plotW - 34).toFixed(1) + '" y="' + (h - 4) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml(bars[bars.length - 1][0]) + '</text>'
    ];
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" aria-label="Intraday 5m">' +
      '<line x1="' + padL + '" x2="' + (w - padR) + '" y1="' + refY.toFixed(1) + '" y2="' + refY.toFixed(1) + '" stroke="var(--muted)" stroke-dasharray="3,3" stroke-width="1"/>' +
      '<polygon points="' + areaPts + '" fill="' + col + '" fill-opacity="0.16"/>' +
      '<polyline fill="none" stroke="' + col + '" stroke-width="1.8" points="' + pts.join(" ") + '"/>' +
      labels.join("") + '</svg>';
  }

  function renderSplitLeftList() {
    var listEl = document.getElementById("split-stock-list");
    var cntEl = document.getElementById("split-list-cnt");
    if (!listEl) return;
    var codes = getVisibleWatchlistCodes();
    if (cntEl) cntEl.textContent = codes.length + " 檔";
    // 非自選股（由初篩點進）：不重設為第一檔，右欄照常顯示，左欄頂部加一列「目前檢視」
    var extraCode = null;
    if (splitActiveCode && codes.indexOf(splitActiveCode) < 0 && STOCK_SERIES && STOCK_SERIES[splitActiveCode]) {
      extraCode = splitActiveCode;
    } else if (!splitActiveCode || codes.indexOf(splitActiveCode) < 0) {
      splitActiveCode = codes[0];
    }
    var extraHtml = "";
    if (extraCode) {
      var xp = STOCK_SERIES[extraCode];
      extraHtml = '<div class="split-row active" data-sp-code="' + escHtml(extraCode) + '">' +
        '<div><div><b>' + escHtml(xp.name || extraCode) + '</b> <span class="mono dim small">' + escHtml(extraCode) + '</span> <span class="badge accent" style="font-size:14px;padding:1px 5px;">目前檢視 · 非自選</span></div>' +
        '<div class="small dim" style="margin-top:2px;">' + badgeHtmlJs(xp.action || "觀望") + ' <span class="mono">分 ' + Number(xp.score || 0).toFixed(1) + '</span> <button type="button" class="btn quick-add-btn" data-code="' + escHtml(extraCode) + '" data-name="' + escHtml(xp.name || extraCode) + '" data-market="' + escHtml(xp.market || "TW") + '" style="padding:1px 8px;font-size:14px;">＋自選</button></div></div>' +
        '<div style="text-align:right;"><div class="mono"><b>' + Number(xp.close || 0).toFixed(2) + '</b></div>' +
        '<div class="mono small">' + fmtSignedHtml(xp.pct, true) + '</div></div>' +
        '</div>';
    }
    if (!codes.length) {
      listEl.innerHTML = extraHtml + '<div class="small dim" style="padding:16px;">此分組尚無自選股</div>';
      return;
    }
    listEl.innerHTML = extraHtml + codes.map(function(code) {
      var p = STOCK_SERIES[code];
      var isAct = code === splitActiveCode;
      var alBadges = (p.alerts || []).map(function(a) {
        return a.type === "disposal" ? '<span class="badge bad" style="font-size:14px;padding:1px 5px;">處置</span>' : '<span class="badge warn" style="font-size:14px;padding:1px 5px;">注意</span>';
      }).join(" ");
      return '<div class="split-row ' + (isAct ? "active" : "") + '" data-sp-code="' + escHtml(code) + '">' +
        '<div><div><b>' + escHtml(p.name || code) + '</b> <span class="mono dim small">' + escHtml(code) + '</span> ' + alBadges + '</div>' +
        '<div class="small dim" style="margin-top:2px;">' + badgeHtmlJs(p.action || "觀望") + ' <span class="mono">分 ' + Number(p.score || 0).toFixed(1) + '</span></div></div>' +
        '<div style="text-align:right;"><div class="mono"><b>' + Number(p.close || 0).toFixed(2) + '</b></div>' +
        '<div class="mono small">' + fmtSignedHtml(p.pct, true) + '</div></div>' +
        '</div>';
    }).join("");
  }

  function renderSplitRightPane(code) {
    var p = (STOCK_SERIES && STOCK_SERIES[code]) ? STOCK_SERIES[code] : null;
    if (!p) return;
    splitActiveCode = code;

    // 1. Header with detailed OHLC, amplitude %, volume ratio %
    var hdr = document.getElementById("split-stock-header");
    var prevC = p.prev_close || p.close;
    var amp = (p.day_high && p.day_low && prevC > 0) ? ((p.day_high - p.day_low) / prevC * 100) : null;
    var volDiff = (p.prev_vol_lots && p.prev_vol_lots > 0) ? ((p.vol_lots - p.prev_vol_lots) / p.prev_vol_lots * 100) : null;
    var alertHtml = (p.alerts || []).map(function(a) {
      return a.type === "disposal"
        ? '<span class="badge bad">🚫 處置股 ' + escHtml(a.period || a.measures || "") + '</span>'
        : '<span class="badge warn">⚠️ 注意股(' + escHtml(a.count || 1) + '次)</span>';
    }).join(" ");
    if (hdr) {
      // 三刀流（60 分 K）：張飛藍／關羽綠／劉備橘；資料來自 STOCK_SERIES[code].tech_60m（伺服器端注入）
      var bladeHtml = "";
      var t60 = p.tech_60m || null;
      if (t60) {
        var fNum = function(v) { return (v === null || v === undefined) ? "–" : Number(v).toFixed(2); };
        var fCls = (t60.formation === "多方排列") ? "ok" : (t60.formation === "空方排列" ? "bad" : (t60.formation === "糾結" ? "accent" : ""));
        bladeHtml =
          '<div class="small mono" style="margin-top:6px;display:flex;gap:8px;flex-wrap:wrap;align-items:center;">' +
          '<span class="badge ' + fCls + '">三刀流（60分K）· ' + escHtml(t60.formation || "資料不足") + '</span>' +
          '<span>張飛 <b style="color:#3B82F6;">' + fNum(t60.ma20) + '</b></span>' +
          '<span>關羽 <b style="color:#22C55E;">' + fNum(t60.ma60) + '</b></span>' +
          '<span>劉備 <b style="color:#F59E0B;">' + fNum(t60.ma240) + '</b></span>' +
          '<span class="dim">' + escHtml(t60.last_bar || "") + ' · ' + Number(t60.bars_count || 0) + '根</span>' +
          (t60.reclaimed_ma240 ? '<span class="badge ok">收復小橘</span>' : '') +
          (t60.broke_ma60 ? '<span class="badge bad">跌破小綠</span>' : '') +
          '</div>';
      } else {
        bladeHtml = '<div class="small dim mono" style="margin-top:6px;">三刀流（60分K）：資料不足</div>';
      }
      hdr.innerHTML =
        '<div>' +
        '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
        '<h3 style="margin:0;font-size:22px;">' + escHtml(p.name || code) + ' <span class="mono dim">' + escHtml(code) + '.' + escHtml(p.market || "TW") + '</span></h3>' +
        badgeHtmlJs(p.action || "觀望") + ' ' + riskBadgeJs(p.risk_level || "medium") + ' ' + alertHtml +
        '</div>' +
        '<div class="split-stats-strip mono">' +
        '<span>開 <b>' + (p.day_open ? Number(p.day_open).toFixed(2) : "–") + '</b></span>' +
        '<span>高 <b class="up">' + (p.day_high ? Number(p.day_high).toFixed(2) : "–") + '</b></span>' +
        '<span>低 <b class="down">' + (p.day_low ? Number(p.day_low).toFixed(2) : "–") + '</b></span>' +
        '<span>振幅 <b>' + (amp !== null ? amp.toFixed(2) + "%" : "–") + '</b></span>' +
        '<span>量 <b>' + Number(p.vol_lots || 0).toLocaleString() + '</b> 張</span>' +
        '<span>量增減 <b>' + (volDiff !== null ? fmtSignedHtml(volDiff, true) : "–") + '</b></span>' +
        '<span>PE <b>' + (p.pe ? Number(p.pe).toFixed(1) : "–") + '</b></span>' +
        '</div>' + bladeHtml + '</div>' +
        '<div style="text-align:right;">' +
        '<div class="mono" style="font-size:26px;font-weight:700;">' + Number(p.close || 0).toFixed(2) + '</div>' +
        '<div class="mono">' + fmtSignedHtml(p.pct, true) + '</div>' +
        '</div>';
    }

    var allOhlc = p.ohlc || [];
    var allDates = p.dates || [];
    var allVols = p.vols || [];
    var allMacd = p.macd || [];
    var totalLen = allOhlc.length;
    var startIdx = sliceStartByTf(allDates, totalLen, splitTfKey, splitBarsCount);
    var ohlc = allOhlc.slice(startIdx);
    var dates = allDates.slice(startIdx);
    var vols = allVols.slice(startIdx);
    var macd = allMacd.slice(startIdx);

    // Build exact date-keyed institutional chips lookup map
    var chipsMap = {};
    (p.chips_daily || []).forEach(function(r) { chipsMap[r[0]] = r; });

    var showMa = !document.getElementById("sp-chk-ma") || document.getElementById("sp-chk-ma").checked;
    var showVp = !document.getElementById("sp-chk-vp") || document.getElementById("sp-chk-vp").checked;
    var showVol = !document.getElementById("sp-chk-vol") || document.getElementById("sp-chk-vol").checked;
    var showFor = !document.getElementById("sp-chk-foreign") || document.getElementById("sp-chk-foreign").checked;
    var showTr = !document.getElementById("sp-chk-trust") || document.getElementById("sp-chk-trust").checked;
    var showMargin = !document.getElementById("sp-chk-margin") || document.getElementById("sp-chk-margin").checked;
    var showMacd = document.getElementById("sp-chk-macd") && document.getElementById("sp-chk-macd").checked;
    var showDealer = document.getElementById("sp-chk-dealer") && document.getElementById("sp-chk-dealer").checked;

    // 2. Main Interactive Big K-Line + Volume Profile SVG (compact 50% height for comfortable split-pane reading)
    var mainBox = document.getElementById("split-main-chart");
    var W = 860, H = 160, padL = 12, padT = 14, padB = 18;
    var vpW = showVp ? 128 : 0;
    var axisW = 58;
    var plotW = W - padL - axisW - vpW;
    var plotH = H - padT - padB;

    if (mainBox && ohlc.length) {
      var closesAll = allOhlc.map(function(b) { return b[3]; });
      var ma5All = calcSma(closesAll, 5).slice(startIdx);
      var ma20All = calcSma(closesAll, 20).slice(startIdx);
      var ma60All = calcSma(closesAll, 60).slice(startIdx);

      var lo = ohlc[0][2], hi = ohlc[0][1], hiIdx = 0, loIdx = 0;
      ohlc.forEach(function(b, i) {
        if (b[2] < lo) { lo = b[2]; loIdx = i; }
        if (b[1] > hi) { hi = b[1]; hiIdx = i; }
      });
      var padSpan = Math.max((hi - lo) * 0.06, hi * 0.005);
      lo -= padSpan; hi += padSpan;
      var span = Math.max(hi - lo, 1e-4);
      var yOf = function(v) { return padT + (1 - (v - lo) / span) * plotH; };
      var step = plotW / ohlc.length;
      var bw = Math.max(2, Math.min(24, step * 0.56));

      var parts = [];
      // Horizontal grid lines + price labels
      for (var g = 0; g <= 4; g++) {
        var gv = lo + (span * g / 4);
        var gy = yOf(gv);
        parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + gy.toFixed(1) + '" y2="' + gy.toFixed(1) + '" stroke="var(--border)" stroke-width="1"/>');
        parts.push('<text x="' + (padL + plotW + 5) + '" y="' + (gy + 4).toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + gv.toFixed(2) + '</text>');
      }

      // Volume Profile (horizontal price-volume bars on the right)
      if (showVp) {
        var nBins = 20;
        var bins = new Array(nBins).fill(0);
        var binSize = span / nBins;
        for (var i = 0; i < ohlc.length; i++) {
          var tp = (ohlc[i][1] + ohlc[i][2] + ohlc[i][3]) / 3;
          var bi = Math.max(0, Math.min(nBins - 1, Math.floor((tp - lo) / binSize)));
          bins[bi] += (vols[i] || 1);
        }
        var maxBin = Math.max.apply(null, bins) || 1;
        var pocBin = bins.indexOf(maxBin);
        var vpX = padL + plotW + axisW + 4;
        var vpMaxW = vpW - 10;
        for (var bIdx = 0; bIdx < nBins; bIdx++) {
          var bTopY = yOf(lo + (bIdx + 1) * binSize);
          var bBotY = yOf(lo + bIdx * binSize);
          var bH = Math.max(2, bBotY - bTopY - 1.5);
          var bW = Math.max(2, (bins[bIdx] / maxBin) * vpMaxW);
          var isPoc = bIdx === pocBin;
          parts.push('<rect x="' + vpX + '" y="' + bTopY.toFixed(1) + '" width="' + bW.toFixed(1) + '" height="' + bH.toFixed(1) + '" fill="' + (isPoc ? "var(--warn)" : "var(--accent-hi)") + '" fill-opacity="' + (isPoc ? "0.75" : "0.35") + '" rx="1.5"/>');
        }
        var pocPrice = lo + (pocBin + 0.5) * binSize;
        var pocY = yOf(pocPrice);
        parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + pocY.toFixed(1) + '" y2="' + pocY.toFixed(1) + '" stroke="var(--warn)" stroke-dasharray="4,3" stroke-width="1.1" stroke-opacity="0.7"/>');
        parts.push('<text x="' + vpX + '" y="' + (padT - 4) + '" fill="var(--warn)" font-size="13.5" font-family="var(--font-mono)">分價量 POC ' + pocPrice.toFixed(1) + '</text>');
      }

      // Candlesticks
      for (var ci = 0; ci < ohlc.length; ci++) {
        var bar = ohlc[ci];
        var cx = padL + (ci + 0.5) * step;
        var cCol = bar[3] >= bar[0] ? "var(--up)" : "var(--down)";
        var yH = yOf(bar[1]), yL = yOf(bar[2]);
        var yTop = yOf(Math.max(bar[0], bar[3])), yBot = yOf(Math.min(bar[0], bar[3]));
        var bh = Math.max(1.5, yBot - yTop);
        parts.push('<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + yH.toFixed(1) + '" y2="' + yL.toFixed(1) + '" stroke="' + cCol + '" stroke-width="1.2"/>');
        parts.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + bh.toFixed(1) + '" fill="' + cCol + '" rx="0.6"/>');
      }

      // Moving Averages
      if (showMa) {
        function drawMa(arr, color) {
          var pts = [];
          for (var m = 0; m < arr.length; m++) {
            if (arr[m] !== null && isFinite(arr[m])) {
              pts.push((padL + (m + 0.5) * step).toFixed(1) + "," + yOf(arr[m]).toFixed(1));
            }
          }
          if (pts.length >= 2) parts.push('<polyline fill="none" stroke="' + color + '" stroke-width="1.4" points="' + pts.join(" ") + '"/>');
        }
        drawMa(ma5All, "#38bdf8");
        drawMa(ma20All, "#fbbf24");
        drawMa(ma60All, "#c084fc");
        parts.push('<text x="' + padL + '" y="' + (padT - 4) + '" font-size="13.5" font-family="var(--font-mono)" fill="#38bdf8">MA5</text>');
        parts.push('<text x="' + (padL + 36) + '" y="' + (padT - 4) + '" font-size="13.5" font-family="var(--font-mono)" fill="#fbbf24">MA20</text>');
        parts.push('<text x="' + (padL + 78) + '" y="' + (padT - 4) + '" font-size="13.5" font-family="var(--font-mono)" fill="#c084fc">MA60</text>');
      }

      // Period High / Low annotations
      var hx = padL + (hiIdx + 0.5) * step;
      var lx = padL + (loIdx + 0.5) * step;
      parts.push('<text x="' + Math.min(padL + plotW - 60, Math.max(padL, hx - 22)).toFixed(1) + '" y="' + Math.max(padT + 10, yOf(ohlc[hiIdx][1]) - 4).toFixed(1) + '" fill="var(--up)" font-size="13.5" font-family="var(--font-mono)">高 ' + ohlc[hiIdx][1].toFixed(2) + '</text>');
      parts.push('<text x="' + Math.min(padL + plotW - 60, Math.max(padL, lx - 22)).toFixed(1) + '" y="' + Math.min(H - padB - 2, yOf(ohlc[loIdx][2]) + 12).toFixed(1) + '" fill="var(--down)" font-size="13.5" font-family="var(--font-mono)">低 ' + ohlc[loIdx][2].toFixed(2) + '</text>');

      // X-axis date ticks (5 ticks)
      var tickN = Math.min(5, dates.length);
      for (var t = 0; t < tickN; t++) {
        var ti = Math.floor(t * (dates.length - 1) / Math.max(tickN - 1, 1));
        var tx = padL + (ti + 0.5) * step;
        parts.push('<text x="' + Math.min(padL + plotW - 54, Math.max(padL, tx - 22)).toFixed(1) + '" y="' + (H - 5) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml((dates[ti] || "").slice(5)) + '</text>');
      }

      // Crosshair line + transparent hit overlay
      parts.push('<line id="sp-cross-v" x1="-10" x2="-10" y1="' + padT + '" y2="' + (H - padB) + '" stroke="var(--accent-hi)" stroke-dasharray="3,3" stroke-width="1" style="display:none;"/>');
      parts.push('<rect id="sp-hit-zone" x="' + padL + '" y="' + padT + '" width="' + plotW + '" height="' + plotH + '" fill="transparent" style="cursor:crosshair;"/>');

      mainBox.innerHTML = '<svg id="sp-main-svg" viewBox="0 0 ' + W + ' ' + H + '">' + parts.join("") + '</svg>';

      var hitEl = document.getElementById("sp-hit-zone");
      var svgEl = document.getElementById("sp-main-svg");
      var crossV = document.getElementById("sp-cross-v");
      var hoverBar = document.getElementById("split-hover-bar");
      if (hitEl && svgEl && hoverBar) {
        function updateHoverAt(idx) {
          if (idx < 0 || idx >= ohlc.length) return;
          var b = ohlc[idx];
          var dt = dates[idx] || "";
          var vL = vols[idx] || 0;
          var prevCloseIdx = (idx > 0) ? ohlc[idx - 1][3] : ((startIdx > 0) ? allOhlc[startIdx - 1][3] : b[0]);
          var dayPct = prevCloseIdx > 0 ? ((b[3] - prevCloseIdx) / prevCloseIdx * 100) : 0;
          var ch = chipsMap[dt];
          var mc = macd[idx];
          var mcTxt = mc ? (" ｜ MACD DIF " + Number(mc[0]).toFixed(2) + " / DEA " + Number(mc[1]).toFixed(2) + " / 柱 " + Number(mc[2]).toFixed(2)) : "";
          var chTxt = ch ? (" ｜ 外資 " + fmtSignedHtml(ch[1], false) + " ｜ 投信 " + fmtSignedHtml(ch[2], false) + " ｜ 自營 " + fmtSignedHtml(ch[3], false) + " ｜ 合計 " + fmtSignedHtml(ch[4], false) + " 張") : "";
          hoverBar.innerHTML = '<b>' + escHtml(dt) + '</b> ｜ 開 ' + b[0].toFixed(2) + ' 高 ' + b[1].toFixed(2) + ' 低 ' + b[2].toFixed(2) + ' 收 <b>' + b[3].toFixed(2) + '</b> (' + fmtSignedHtml(dayPct, true) + ') ｜ 量 ' + Number(vL).toLocaleString() + ' 張' + mcTxt + chTxt;
          if (crossV) {
            var cx = padL + (idx + 0.5) * step;
            crossV.setAttribute("x1", cx.toFixed(1));
            crossV.setAttribute("x2", cx.toFixed(1));
            crossV.style.display = "";
          }
        }
        updateHoverAt(ohlc.length - 1);
        hitEl.addEventListener("mousemove", function(ev) {
          var rect = svgEl.getBoundingClientRect();
          var relX = ((ev.clientX - rect.left) / rect.width) * W - padL;
          var idx = Math.max(0, Math.min(ohlc.length - 1, Math.floor(relX / step)));
          updateHoverAt(idx);
        });
      }
    }

    // 3. Synchronized Sub-Charts (Volume, Foreign, Trust, MACD)
    var subHost = document.getElementById("split-sub-charts");
    if (subHost) {
      var subHtml = [];
      var sW = 860, sH = 44, sPadL = 12, sPadT = 10, sPadB = 4;
      var sPlotW = sW - sPadL - axisW - vpW;
      var sPlotH = sH - sPadT - sPadB;
      var sStep = sPlotW / Math.max(ohlc.length, 1);
      var sBw = Math.max(2, Math.min(20, sStep * 0.56));

      if (showVol && vols.length) {
        var maxV = Math.max.apply(null, vols) || 1;
        var vBars = [];
        for (var vi = 0; vi < vols.length; vi++) {
          var vx = sPadL + (vi + 0.5) * sStep;
          var vh = Math.max(1.5, (vols[vi] / maxV) * sPlotH);
          var vCol = ohlc[vi][3] >= ohlc[vi][0] ? "var(--up)" : "var(--down)";
          vBars.push('<rect x="' + (vx - sBw / 2).toFixed(1) + '" y="' + (sH - sPadB - vh).toFixed(1) + '" width="' + sBw.toFixed(1) + '" height="' + vh.toFixed(1) + '" fill="' + vCol + '" fill-opacity="0.72"/>');
        }
        subHtml.push(
          '<div class="split-sub-card"><div class="small mono dim" style="margin-bottom:2px;">成交量（張）· 最大 ' + maxV.toLocaleString() + ' 張</div>' +
          '<svg viewBox="0 0 ' + sW + ' ' + sH + '">' + vBars.join("") + '</svg></div>'
        );
      }

      function renderChipSub(title, colIdx) {
        var vals = dates.map(function(d) { return chipsMap[d] ? Number(chipsMap[d][colIdx]) : 0; });
        var hasAny = dates.some(function(d) { return !!chipsMap[d]; });
        if (!hasAny) return;
        var sumV = vals.reduce(function(a, b) { return a + b; }, 0);
        var maxA = Math.max.apply(null, vals.map(Math.abs)) || 1;
        var midY = sPadT + sPlotH / 2;
        var halfH = sPlotH / 2;
        var shapes = ['<line x1="' + sPadL + '" x2="' + (sPadL + sPlotW) + '" y1="' + midY.toFixed(1) + '" y2="' + midY.toFixed(1) + '" stroke="rgba(255,255,255,0.2)" stroke-width="1"/>'];
        for (var i = 0; i < vals.length; i++) {
          if (!vals[i]) continue;
          var cx = sPadL + (i + 0.5) * sStep;
          var bh = Math.max(1.5, (Math.abs(vals[i]) / maxA) * halfH);
          var yT = vals[i] >= 0 ? (midY - bh) : midY;
          shapes.push('<rect x="' + (cx - sBw / 2).toFixed(1) + '" y="' + yT.toFixed(1) + '" width="' + sBw.toFixed(1) + '" height="' + bh.toFixed(1) + '" fill="' + (vals[i] >= 0 ? "var(--up)" : "var(--down)") + '" fill-opacity="0.82"/>');
        }
        subHtml.push(
          '<div class="split-sub-card"><div class="small mono" style="margin-bottom:2px;">' + escHtml(title) + ' · 區間累計 ' + fmtSignedHtml(sumV, false) + ' 張</div>' +
          '<svg viewBox="0 0 ' + sW + ' ' + sH + '">' + shapes.join("") + '</svg></div>'
        );
      }

      if (showFor) renderChipSub("外資每日買賣超", 1);
      if (showTr) renderChipSub("投信每日買賣超", 2);
      if (showDealer) renderChipSub("自營商每日買賣超", 3);

      if (showMargin && p.margin && Array.isArray(p.margin.daily) && p.margin.daily.length) {
        var mMap = {};
        p.margin.daily.forEach(function(r) { mMap[r[0]] = r; });
        var mBals = dates.map(function(d) { return mMap[d] ? Number(mMap[d][1]) : null; });
        var validM = mBals.filter(function(x) { return x !== null; });
        if (validM.length >= 2) {
          var mLo = Math.min.apply(null, validM), mHi = Math.max.apply(null, validM);
          var mSpan = Math.max(mHi - mLo, 1);
          var mPts = [];
          for (var mi2 = 0; mi2 < mBals.length; mi2++) {
            if (mBals[mi2] === null) continue;
            var mx2 = sPadL + (mi2 + 0.5) * sStep;
            var my2 = sPadT + (1 - (mBals[mi2] - mLo) / mSpan) * sPlotH;
            mPts.push(mx2.toFixed(1) + "," + my2.toFixed(1));
          }
          var mArea = (sPadL + 0.5 * sStep).toFixed(1) + "," + (sH - sPadB) + " " + mPts.join(" ") + " " + (sPadL + (mBals.length - 0.5) * sStep).toFixed(1) + "," + (sH - sPadB);
          subHtml.push(
            '<div class="split-sub-card"><div class="small mono" style="margin-bottom:2px;">💳 融資餘額走勢 · 最新 <b>' + Number(p.margin.balance || 0).toLocaleString() + '</b> 張 (日 ' + fmtSignedHtml(p.margin.chg1d, false) + ' / 5日 ' + fmtSignedHtml(p.margin.chg5d, false) + ') · 券資比 <b>' + (p.margin.smr !== null && p.margin.smr !== undefined ? Number(p.margin.smr).toFixed(2) + "%" : "–") + '</b></div>' +
            '<svg viewBox="0 0 ' + sW + ' ' + sH + '"><polygon points="' + mArea + '" fill="#fbbf24" fill-opacity="0.14"/><polyline fill="none" stroke="#fbbf24" stroke-width="1.6" points="' + mPts.join(" ") + '"/></svg></div>'
          );
        }
      }

      if (showMacd && macd.length) {
        var mMax = 0;
        macd.forEach(function(b) { mMax = Math.max(mMax, Math.abs(b[0]), Math.abs(b[1]), Math.abs(b[2])); });
        if (mMax <= 1e-6) mMax = 1;
        var midM = sPadT + sPlotH / 2, halfM = sPlotH / 2;
        var ms = ['<line x1="' + sPadL + '" x2="' + (sPadL + sPlotW) + '" y1="' + midM.toFixed(1) + '" y2="' + midM.toFixed(1) + '" stroke="rgba(255,255,255,0.2)" stroke-width="1"/>'];
        var dPts = [], sPts = [];
        for (var mi = 0; mi < macd.length; mi++) {
          var mx = sPadL + (mi + 0.5) * sStep;
          var hv = macd[mi][2];
          var mh = Math.max(1.5, (Math.abs(hv) / mMax) * halfM);
          ms.push('<rect x="' + (mx - sBw / 2).toFixed(1) + '" y="' + (hv >= 0 ? midM - mh : midM).toFixed(1) + '" width="' + sBw.toFixed(1) + '" height="' + mh.toFixed(1) + '" fill="' + (hv >= 0 ? "var(--up)" : "var(--down)") + '" fill-opacity="0.76"/>');
          dPts.push(mx.toFixed(1) + "," + (midM - (macd[mi][0] / mMax) * halfM).toFixed(1));
          sPts.push(mx.toFixed(1) + "," + (midM - (macd[mi][1] / mMax) * halfM).toFixed(1));
        }
        if (dPts.length >= 2) {
          ms.push('<polyline fill="none" stroke="#60a5fa" stroke-width="1.4" points="' + dPts.join(" ") + '"/>');
          ms.push('<polyline fill="none" stroke="#fbbf24" stroke-width="1.2" points="' + sPts.join(" ") + '"/>');
        } else if (dPts.length === 1) {
          var dp = dPts[0].split(","), sp = sPts[0].split(",");
          ms.push('<circle cx="' + dp[0] + '" cy="' + dp[1] + '" r="3.5" fill="#60a5fa"/>');
          ms.push('<circle cx="' + sp[0] + '" cy="' + sp[1] + '" r="3.5" fill="#fbbf24"/>');
        }
        var lastM = macd[macd.length - 1];
        subHtml.push('<div class="split-sub-card"><div class="small mono" style="margin-bottom:2px;">MACD (12, 26, 9) · <span style="color:#60a5fa;">DIF ' + Number(lastM[0]).toFixed(2) + '</span> · <span style="color:#fbbf24;">DEA ' + Number(lastM[1]).toFixed(2) + '</span> · 柱 <span class="' + (lastM[2] >= 0 ? "up" : "down") + '">' + (lastM[2] >= 0 ? "+" : "") + Number(lastM[2]).toFixed(2) + '</span></div><svg viewBox="0 0 ' + sW + ' ' + sH + '">' + ms.join("") + '</svg></div>');
      }
      subHost.innerHTML = subHtml.join("");
    }

    // 3.5 M4 集保大戶 (TDCC) + 融資融券卡片
    var m4Box = document.getElementById("split-m4-cards");
    if (m4Box) {
      var td = p.tdcc;
      var mg = p.margin;
      var tdHtml = '<div class="sub-panel"><h4 class="subhead" style="margin-bottom:4px;">🐋 集保大戶持股分級（TDCC 官方' + (td && td.date ? (" · " + escHtml(td.date)) : "") + '）</h4>';
      if (td) {
        var w400Only = Math.max(0, Number(td.w400 || 0) - Number(td.w1000 || 0));
        var wowTxt = (td.w400_wow !== null && td.w400_wow !== undefined) ? (' · 週增減 ' + fmtSignedHtml(td.w400_wow, true)) : ' · 週趨勢累積中';
        tdHtml += '<div class="small mono">總股東 <b>' + Number(td.holders || 0).toLocaleString() + '</b> 人 ｜ 400張以上大戶 <b class="up">' + Number(td.w400 || 0).toFixed(2) + '%</b> (' + Number(td.w400_h || 0).toLocaleString() + '人)' + wowTxt + '</div>' +
          '<div class="tdcc-bar-track">' +
          '<div class="tdcc-s-retail" style="width:' + Number(td.retail || 0).toFixed(1) + '%" title="散戶 <10張"></div>' +
          '<div class="tdcc-s-mid" style="width:' + Number(td.mid || 0).toFixed(1) + '%" title="中實戶 10~400張"></div>' +
          '<div class="tdcc-s-w400" style="width:' + w400Only.toFixed(1) + '%" title="大戶 400~1000張"></div>' +
          '<div class="tdcc-s-w1000" style="width:' + Number(td.w1000 || 0).toFixed(1) + '%" title="超級大戶 ≥1000張"></div></div>' +
          '<div class="small mono" style="display:flex;gap:10px;flex-wrap:wrap;">' +
          '<span style="color:#34d399;">■ 散戶&lt;10張 ' + Number(td.retail || 0).toFixed(1) + '%</span>' +
          '<span style="color:#60a5fa;">■ 中實戶 ' + Number(td.mid || 0).toFixed(1) + '%</span>' +
          '<span style="color:#fbbf24;">■ 400~1000張 ' + w400Only.toFixed(1) + '%</span>' +
          '<span style="color:#f87171;">■ ≥1000張 ' + Number(td.w1000 || 0).toFixed(1) + '%</span></div>';
      } else {
        tdHtml += '<div class="small dim">尚無此標的集保分級資料</div>';
      }
      tdHtml += '</div>';

      var mgHtml = '<div class="sub-panel"><h4 class="subhead" style="margin-bottom:4px;">💳 融資融券與券資比（官方' + (mg && mg.date ? (" · " + escHtml(mg.date)) : "") + '）</h4>';
      if (mg) {
        var smrVal = (mg.smr !== null && mg.smr !== undefined) ? (Number(mg.smr).toFixed(2) + "%") : "–";
        var utilVal = (mg.util !== null && mg.util !== undefined) ? (Number(mg.util).toFixed(2) + "%") : "–";
        mgHtml += '<div class="kv-grid">' +
          '<div><span class="lbl">融資餘額</span><b class="mono">' + Number(mg.balance || 0).toLocaleString() + ' 張</b> <span class="small mono">(' + fmtSignedHtml(mg.chg1d, false) + ')</span></div>' +
          '<div><span class="lbl">融資5日增減</span><b class="mono">' + fmtSignedHtml(mg.chg5d, false) + ' 張</b></div>' +
          '<div><span class="lbl">融券餘額</span><b class="mono">' + Number(mg.short_bal || 0).toLocaleString() + ' 張</b> <span class="small mono">(' + fmtSignedHtml(mg.short_chg1d, false) + ')</span></div>' +
          '<div><span class="lbl">券資比 / 使用率</span><b class="mono ' + ((mg.smr || 0) >= 10 ? "up" : "") + '">' + smrVal + '</b> <span class="small dim mono">/ ' + utilVal + '</span></div>' +
          '</div>';
      } else {
        mgHtml += '<div class="small dim">此標的未開放信用交易或暫無融資融券資料</div>';
      }
      mgHtml += '</div>';
      m4Box.innerHTML = tdHtml + mgHtml;
    }

    // 4. Intraday 5m chart
    var intraBox = document.getElementById("split-intraday-box");
    if (intraBox) intraBox.innerHTML = buildIntradaySvg(p.intraday || [], p.prev_close, 420, 96);

    // 5. Recent 60-day institutional + dealer detail table & multi-horizon summary
    var chTb = document.getElementById("split-chips-tbody");
    var chSum = document.getElementById("split-chips-summary");
    var chSt = document.getElementById("split-chips-status");
    if (chTb) {
      var allDaily = Array.isArray(p.chips_daily) ? p.chips_daily : [];
      var rec60 = allDaily.slice(-60).reverse();
      if (chSt) {
        var latestDt = rec60.length ? String(rec60[0][0] || "") : "";
        var nowTpe = new Date(Date.now() + 8 * 3600 * 1000);
        var tpeYmd = nowTpe.toISOString().slice(0, 10);
        var isIntradayTpe = (nowTpe.getUTCDay() >= 1 && nowTpe.getUTCDay() <= 5) && (nowTpe.getUTCHours() * 60 + nowTpe.getUTCMinutes() < 15 * 60 + 30);
        if (latestDt && latestDt === tpeYmd) {
          chSt.innerHTML = '✅ <b>當日盤後官方公告</b>（' + escHtml(latestDt) + ' · TWSE／TPEx 三大法人＋自營）';
        } else if (isIntradayTpe) {
          chSt.innerHTML = '⏱️ 盤中無官方即時法人流（約 15:30 公告）；下方為最新公告日 <b>' + escHtml(latestDt || "–") + '</b> 官方籌碼，盤中請搭配左側即時價量／分時走勢。';
        } else {
          chSt.innerHTML = '🏛️ 最新官方公告日：<b>' + escHtml(latestDt || "–") + '</b>（共 ' + rec60.length + ' 交易日）';
        }
      }
      if (chSum) {
        if (allDaily.length) {
          var sumWin = function(n) {
            var sl = allDaily.slice(-n);
            var f = 0, t = 0, d = 0, tot = 0;
            sl.forEach(function(r) { f += Number(r[1] || 0); t += Number(r[2] || 0); d += Number(r[3] || 0); tot += Number(r[4] || 0); });
            return { n: sl.length, f: f, t: t, d: d, tot: tot };
          };
          var w1 = sumWin(1), w5 = sumWin(5), w20 = sumWin(20), w60 = sumWin(60);
          chSum.innerHTML = [
            ["最新1日", w1],
            ["近5日", w5],
            ["近20日", w20],
            ["近" + w60.n + "日", w60]
          ].map(function(pair) {
            var lbl = pair[0], o = pair[1];
            return '<span class="badge" style="padding:3px 7px;"><b>' + lbl + '</b> 外' + fmtSignedHtml(o.f, false) + ' 投' + fmtSignedHtml(o.t, false) + ' 自' + fmtSignedHtml(o.d, false) + ' 合' + fmtSignedHtml(o.tot, false) + '</span>';
          }).join("");
        } else {
          chSum.innerHTML = "";
        }
      }
      if (!rec60.length) {
        chTb.innerHTML = '<tr><td colspan="5" class="dim" style="text-align:center;">查無三大法人逐日明細</td></tr>';
      } else {
        chTb.innerHTML = rec60.map(function(r) {
          return '<tr><td class="l mono">' + escHtml(r[0]) + '</td>' +
            '<td class="mono">' + fmtSignedHtml(r[1], false) + '</td>' +
            '<td class="mono">' + fmtSignedHtml(r[2], false) + '</td>' +
            '<td class="mono">' + fmtSignedHtml(r[3], false) + '</td>' +
            '<td class="mono"><b>' + fmtSignedHtml(r[4], false) + '</b></td></tr>';
        }).join("");
      }
    }
    if (typeof window.renderActiveWorkbenchTab === "function") {
      window.renderActiveWorkbenchTab(code);
    }
  }

  function renderWallGrid() {
    var grid = document.getElementById("wl-wall-grid");
    if (!grid) return;
    var codes = getVisibleWatchlistCodes();
    if (!codes.length) {
      grid.innerHTML = '<div class="small dim">此分組尚無自選股</div>';
      return;
    }
    grid.innerHTML = codes.map(function(code) {
      var p = STOCK_SERIES[code];
      var svgHtml = (wallChartMode === "intraday" && p.intraday && p.intraday.length >= 2)
        ? buildIntradaySvg(p.intraday, p.prev_close, 260, 74)
        : buildMiniKlineSvgJs((p.ohlc || []).slice(-20));
      var f5 = (p.tf && p.tf["5d"]) ? p.tf["5d"].foreign_lots : null;
      var t5 = (p.tf && p.tf["5d"]) ? p.tf["5d"].trust_lots : null;
      var chipTag = (f5 !== null && t5 !== null)
        ? ((f5 > 0 && t5 > 0) ? '<span class="badge bad">土洋同買</span>' : (t5 > 0 ? '<span class="badge accent">投信買超</span>' : (f5 > 0 ? '<span class="badge warn">外資買超</span>' : '<span class="badge">法人觀望/賣超</span>')))
        : "";
      return '<div class="wall-card" data-wall-code="' + escHtml(code) + '">' +
        '<div class="wall-card-top"><div><b>' + escHtml(p.name || code) + '</b> <span class="mono dim small">' + escHtml(code) + '</span></div>' + badgeHtmlJs(p.action || "觀望") + '</div>' +
        '<div class="wall-price mono">' + Number(p.close || 0).toFixed(2) + ' <span style="font-size:15px;">' + fmtSignedHtml(p.pct, true) + '</span></div>' +
        '<div class="wall-svg-box">' + svgHtml + '</div>' +
        '<div class="small mono dim">開 ' + (p.day_open ? Number(p.day_open).toFixed(1) : "–") + ' · 高 ' + (p.day_high ? Number(p.day_high).toFixed(1) : "–") + ' · 低 ' + (p.day_low ? Number(p.day_low).toFixed(1) : "–") + ' · 量 ' + Number(p.vol_lots || 0).toLocaleString() + '張</div>' +
        '<div style="margin-top:6px;display:flex;gap:5px;flex-wrap:wrap;">' + chipTag + ' <span class="badge">綜合分 ' + Number(p.score || 0).toFixed(1) + '</span></div>' +
        '</div>';
    }).join("");
  }

  function switchWlView(mode, focusCode) {
    wlViewMode = mode;
    var tabs = document.getElementById("wl-view-tabs");
    if (tabs) {
      tabs.querySelectorAll("button[data-wl-view]").forEach(function(b) {
        b.classList.toggle("primary", b.getAttribute("data-wl-view") === mode);
      });
    }
    var pTable = document.getElementById("wl-view-table");
    var pSplit = document.getElementById("wl-view-split");
    var pWall = document.getElementById("wl-view-wall");
    if (pTable) pTable.style.display = mode === "table" ? "" : "none";
    if (pSplit) pSplit.style.display = mode === "split" ? "" : "none";
    if (pWall) pWall.style.display = mode === "wall" ? "" : "none";
    if (focusCode) splitActiveCode = focusCode;
    if (mode === "split") {
      renderSplitLeftList();
      if (splitActiveCode) renderSplitRightPane(splitActiveCode);
      var pSplitEl = document.getElementById("wl-view-split");
      if (pSplitEl) pSplitEl.scrollIntoView({ behavior: "instant", block: "start" });
    } else if (mode === "wall") {
      renderWallGrid();
    }
  }

  // 左右分欄即時詳細資料的唯一入口（取代 77a326e 跳轉）：自選與初篩點股票皆走這裡。
  // 左欄為自選列表、右欄即時顯示該股詳細資料；再點另一檔直接換掉，不用捲動、不用關閉。
  function openStockInSplit(code) {
    var c = String(code || "").trim().toUpperCase();
    if (!c) return;
    switchWlView("split", c);
  }
  window.openStockInSplit = openStockInSplit;

  var wlViewTabsEl = document.getElementById("wl-view-tabs");
  if (wlViewTabsEl) {
    wlViewTabsEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-wl-view]");
      if (b) switchWlView(b.getAttribute("data-wl-view"));
    });
  }

  var splitListHost = document.getElementById("split-stock-list");
  if (splitListHost) {
    splitListHost.addEventListener("click", function(e) {
      var row = e.target.closest(".split-row[data-sp-code]");
      if (!row) return;
      var code = row.getAttribute("data-sp-code");
      splitActiveCode = code;
      renderSplitLeftList();
      renderSplitRightPane(code);
    });
  }

  var splitTfEl = document.getElementById("split-tf-btns");
  if (splitTfEl) {
    splitTfEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-sp-bars]");
      if (!b) return;
      splitBarsCount = parseInt(b.getAttribute("data-sp-bars"), 10) || 22;
      splitTfKey = b.getAttribute("data-sp-key") || "1m";
      splitTfEl.querySelectorAll("button[data-sp-bars]").forEach(function(btn) { btn.classList.toggle("primary", btn === b); });
      if (splitActiveCode) renderSplitRightPane(splitActiveCode);
    });
  }

  // ======================== 點擊 K 線 / MACD 彈出互動詳細視窗（全 16 週期） ========================
  var cmModalEl = document.getElementById("chart-detail-modal");
  var cmActiveCode = null;
  var cmTfKey = "1m";
  var cmBarsCount = 22;

  function renderChartDetailModal() {
    if (!cmModalEl || !cmActiveCode || !STOCK_SERIES || !STOCK_SERIES[cmActiveCode]) return;
    var code = cmActiveCode;
    var p = STOCK_SERIES[code];
    var hdrEl = document.getElementById("cm-header-left");
    if (hdrEl) {
      hdrEl.innerHTML =
        '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
        '<h2 style="margin:0;font-size:21px;">📊 ' + escHtml(p.name || code) + ' <span class="mono dim">' + escHtml(code) + '.' + escHtml(p.market || "TW") + '</span></h2>' +
        '<span class="mono" style="font-size:20px;font-weight:700;">' + Number(p.close || 0).toFixed(2) + '</span>' +
        '<span class="mono">' + fmtSignedHtml(p.pct, true) + '</span>' +
        badgeHtmlJs(p.action || "觀望") + ' ' + riskBadgeJs(p.risk_level || "medium") +
        '</div>';
    }
    var cmBtns = document.getElementById("cm-tf-btns");
    if (cmBtns) {
      cmBtns.querySelectorAll("button[data-cm-key]").forEach(function(btn) {
        btn.classList.toggle("primary", btn.getAttribute("data-cm-key") === cmTfKey);
      });
    }

    var allOhlc = p.ohlc || [];
    var allDates = p.dates || [];
    var allVols = p.vols || [];
    var allMacd = p.macd || [];
    var startIdx = sliceStartByTf(allDates, allOhlc.length, cmTfKey, cmBarsCount);
    var ohlc = allOhlc.slice(startIdx);
    var dates = allDates.slice(startIdx);
    var vols = allVols.slice(startIdx);
    var macd = allMacd.slice(startIdx);
    var klStage = document.getElementById("cm-kline-stage");
    var mcStage = document.getElementById("cm-macd-stage");
    var hoverBar = document.getElementById("cm-hover-bar");

    renderInteractiveKMacdInto({
      p: p,
      startIdx: startIdx,
      ohlc: ohlc,
      dates: dates,
      vols: vols,
      macd: macd,
      klStage: klStage,
      mcStage: mcStage,
      hoverBar: hoverBar,
      W: 980,
      H: 290,
      mH: 150,
      uid: "cm"
    });

    // Period metrics summary strip
    var stStrip = document.getElementById("cm-stats-strip");
    if (stStrip) {
      var m = (p.tf && p.tf[cmTfKey]) ? p.tf[cmTfKey] : null;
      if (m) {
        var chTxt = (m.foreign_lots !== null && m.foreign_lots !== undefined)
          ? ("外資 " + fmtSignedHtml(m.foreign_lots, false) + " / 投信 " + fmtSignedHtml(m.trust_lots, false) + " 張")
          : '<span class="dim">無該週期完整籌碼</span>';
        stStrip.innerHTML = '區間指標（<b>' + escHtml(m.label || cmTfKey) + '</b>）：漲跌 ' + fmtSignedHtml(m.pct_change, true) + ' ｜ 乖離 ' + fmtSignedHtml(m.bias_pct, true) + ' ｜ 上方套牢 ' + Math.round(Number(m.overhead_pct || 0)) + '% ｜ 法人 ' + chTxt + ' ｜ 綜合分 <b>' + Number(m.score || 0).toFixed(1) + '</b> ｜ 風報比 <b>' + (m.rr !== null && m.rr !== undefined ? Number(m.rr).toFixed(2) + "x" : "–") + '</b>';
      } else {
        stStrip.innerHTML = '顯示區間：近 ' + ohlc.length + ' 個交易日（' + escHtml(dates[0] || "") + ' ~ ' + escHtml(dates[dates.length - 1] || "") + '）';
      }
    }
  }

  function renderInteractiveKMacdInto(opts) {
    var p = opts.p, startIdx = opts.startIdx, ohlc = opts.ohlc, dates = opts.dates, vols = opts.vols, macd = opts.macd;
    var klStage = opts.klStage, mcStage = opts.mcStage, hoverBar = opts.hoverBar;
    if (!klStage || !ohlc.length) return;
    var allOhlc = p.ohlc || [];
    var chipsMap = {};
    (p.chips_daily || []).forEach(function(r) { chipsMap[r[0]] = r; });

    var W = opts.W || 980, H = opts.H || 260, mH = opts.mH || 130, uid = opts.uid || "k";
    var padL = 14, padT = 20, padB = 24, axisW = 58, vpW = 120;
    var plotW = W - padL - axisW - vpW, plotH = H - padT - padB;
    var closesAll = allOhlc.map(function(b) { return b[3]; });
    var ma5 = calcSma(closesAll, 5).slice(startIdx);
    var ma20 = calcSma(closesAll, 20).slice(startIdx);
    var ma60 = calcSma(closesAll, 60).slice(startIdx);
    var lo = ohlc[0][2], hi = ohlc[0][1];
    ohlc.forEach(function(b) { if (b[2] < lo) lo = b[2]; if (b[1] > hi) hi = b[1]; });
    var padSpan = Math.max((hi - lo) * 0.08, hi * 0.006);
    lo -= padSpan; hi += padSpan;
    var span = Math.max(hi - lo, 1e-4);
    var yOf = function(v) { return padT + (1 - (v - lo) / span) * plotH; };
    var step = plotW / ohlc.length;
    var bw = Math.max(2, Math.min(26, step * 0.54));

    var parts = [];
    for (var g = 0; g <= 4; g++) {
      var gv = lo + (span * g / 4), gy = yOf(gv);
      parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + gy.toFixed(1) + '" y2="' + gy.toFixed(1) + '" stroke="var(--border)" stroke-width="1"/>');
      parts.push('<text x="' + (padL + plotW + 5) + '" y="' + (gy + 4).toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + gv.toFixed(2) + '</text>');
    }
    var nBins = 18, bins = new Array(nBins).fill(0), binSize = span / nBins;
    for (var vi = 0; vi < ohlc.length; vi++) {
      var tp = (ohlc[vi][1] + ohlc[vi][2] + ohlc[vi][3]) / 3;
      var bi = Math.max(0, Math.min(nBins - 1, Math.floor((tp - lo) / binSize)));
      bins[bi] += (vols[vi] || 1);
    }
    var maxBin = Math.max.apply(null, bins) || 1, pocBin = bins.indexOf(maxBin);
    var vpX = padL + plotW + axisW + 4, vpMaxW = vpW - 10;
    for (var bIdx = 0; bIdx < nBins; bIdx++) {
      var bTopY = yOf(lo + (bIdx + 1) * binSize), bBotY = yOf(lo + bIdx * binSize);
      var bH = Math.max(2, bBotY - bTopY - 1.5), bW = Math.max(2, (bins[bIdx] / maxBin) * vpMaxW);
      var isPoc = bIdx === pocBin;
      parts.push('<rect x="' + vpX + '" y="' + bTopY.toFixed(1) + '" width="' + bW.toFixed(1) + '" height="' + bH.toFixed(1) + '" fill="' + (isPoc ? "var(--warn)" : "var(--accent-hi)") + '" fill-opacity="' + (isPoc ? "0.75" : "0.35") + '" rx="1.5"/>');
    }
    var pocP = lo + (pocBin + 0.5) * binSize;
    parts.push('<text x="' + vpX + '" y="' + (padT - 5) + '" fill="var(--warn)" font-size="13.5" font-family="var(--font-mono)">POC ' + pocP.toFixed(1) + '</text>');

    for (var ci = 0; ci < ohlc.length; ci++) {
      var bar = ohlc[ci], cx = padL + (ci + 0.5) * step;
      var col = bar[3] >= bar[0] ? "var(--up)" : "var(--down)";
      var yTop = yOf(Math.max(bar[0], bar[3])), yBot = yOf(Math.min(bar[0], bar[3]));
      parts.push('<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + yOf(bar[1]).toFixed(1) + '" y2="' + yOf(bar[2]).toFixed(1) + '" stroke="' + col + '" stroke-width="1.3"/>');
      parts.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(2, yBot - yTop).toFixed(1) + '" fill="' + col + '" rx="0.8"/>');
    }
    function drawMa(arr, color) {
      var pts = [];
      for (var m = 0; m < arr.length; m++) if (arr[m] !== null && isFinite(arr[m])) pts.push((padL + (m + 0.5) * step).toFixed(1) + "," + yOf(arr[m]).toFixed(1));
      if (pts.length >= 2) parts.push('<polyline fill="none" stroke="' + color + '" stroke-width="1.4" points="' + pts.join(" ") + '"/>');
    }
    drawMa(ma5, "#38bdf8"); drawMa(ma20, "#fbbf24"); drawMa(ma60, "#c084fc");
    parts.push('<text x="' + padL + '" y="' + (padT - 5) + '" font-size="13.5" font-family="var(--font-mono)" fill="#38bdf8">MA5</text>');
    parts.push('<text x="' + (padL + 36) + '" y="' + (padT - 5) + '" font-size="13.5" font-family="var(--font-mono)" fill="#fbbf24">MA20</text>');
    parts.push('<text x="' + (padL + 78) + '" y="' + (padT - 5) + '" font-size="13.5" font-family="var(--font-mono)" fill="#c084fc">MA60</text>');

    var tickN = Math.min(6, dates.length);
    for (var t = 0; t < tickN; t++) {
      var ti = tickN === 1 ? 0 : Math.floor(t * (dates.length - 1) / (tickN - 1));
      var tx = padL + (ti + 0.5) * step;
      parts.push('<text x="' + Math.min(padL + plotW - 56, Math.max(padL, tx - 24)).toFixed(1) + '" y="' + (H - 5) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml((dates[ti] || "").slice(5)) + '</text>');
    }
    var crossKId = uid + "-cross-k", crossMId = uid + "-cross-m", hitKId = uid + "-hit-k", hitMId = uid + "-hit-m", kSvgId = uid + "-k-svg", mSvgId = uid + "-m-svg";
    parts.push('<line id="' + crossKId + '" x1="-10" x2="-10" y1="' + padT + '" y2="' + (H - padB) + '" stroke="var(--accent-hi)" stroke-dasharray="3,3" stroke-width="1" style="display:none;"/>');
    parts.push('<rect id="' + hitKId + '" x="' + padL + '" y="' + padT + '" width="' + plotW + '" height="' + plotH + '" fill="transparent" style="cursor:crosshair;"/>');
    klStage.innerHTML = '<svg id="' + kSvgId + '" viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block;border-radius:8px;background:var(--surface);border:1px solid var(--border);">' + parts.join("") + '</svg>';

    if (mcStage && macd.length) {
      var mPadT = 14, mPadB = 14, mPlotH = mH - mPadT - mPadB;
      var mMax = 0;
      macd.forEach(function(b) { mMax = Math.max(mMax, Math.abs(b[0]), Math.abs(b[1]), Math.abs(b[2])); });
      if (mMax <= 1e-6) mMax = 1;
      var midM = mPadT + mPlotH / 2, halfM = mPlotH / 2;
      var ms = [
        '<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + midM.toFixed(1) + '" y2="' + midM.toFixed(1) + '" stroke="var(--border-strong)" stroke-width="1"/>',
        '<text x="' + (padL + plotW + 5) + '" y="' + (mPadT + 9) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">+' + mMax.toFixed(2) + '</text>',
        '<text x="' + (padL + plotW + 5) + '" y="' + (midM + 4).toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">0.00</text>',
        '<text x="' + (padL + plotW + 5) + '" y="' + (mH - mPadB) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">-' + mMax.toFixed(2) + '</text>'
      ];
      var dPts = [], sPts = [];
      for (var mi = 0; mi < macd.length; mi++) {
        var mx = padL + (mi + 0.5) * step, hv = macd[mi][2];
        var mh = Math.max(2, (Math.abs(hv) / mMax) * halfM);
        ms.push('<rect x="' + (mx - bw / 2).toFixed(1) + '" y="' + (hv >= 0 ? midM - mh : midM).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + mh.toFixed(1) + '" fill="' + (hv >= 0 ? "var(--up)" : "var(--down)") + '" fill-opacity="0.78" rx="0.6"/>');
        dPts.push(mx.toFixed(1) + "," + (midM - (macd[mi][0] / mMax) * halfM).toFixed(1));
        sPts.push(mx.toFixed(1) + "," + (midM - (macd[mi][1] / mMax) * halfM).toFixed(1));
      }
      if (dPts.length >= 2) {
        ms.push('<polyline fill="none" stroke="#60a5fa" stroke-width="1.6" points="' + dPts.join(" ") + '"/>');
        ms.push('<polyline fill="none" stroke="#fbbf24" stroke-width="1.4" points="' + sPts.join(" ") + '"/>');
      } else if (dPts.length === 1) {
        var dp1 = dPts[0].split(","), sp1 = sPts[0].split(",");
        ms.push('<circle cx="' + dp1[0] + '" cy="' + dp1[1] + '" r="4" fill="#60a5fa"/>');
        ms.push('<circle cx="' + sp1[0] + '" cy="' + sp1[1] + '" r="4" fill="#fbbf24"/>');
      }
      ms.push('<line id="' + crossMId + '" x1="-10" x2="-10" y1="' + mPadT + '" y2="' + (mH - mPadB) + '" stroke="var(--accent-hi)" stroke-dasharray="3,3" stroke-width="1" style="display:none;"/>');
      ms.push('<rect id="' + hitMId + '" x="' + padL + '" y="' + mPadT + '" width="' + plotW + '" height="' + mPlotH + '" fill="transparent" style="cursor:crosshair;"/>');
      var lastM = macd[macd.length - 1];
      mcStage.innerHTML =
        '<div class="split-sub-card"><div class="small mono" style="margin-bottom:4px;">📈 MACD (12, 26, 9) · <span style="color:#60a5fa;">DIF ' + Number(lastM[0]).toFixed(2) + '</span> · <span style="color:#fbbf24;">DEA ' + Number(lastM[1]).toFixed(2) + '</span> · 柱狀(OSC) <b class="' + (lastM[2] >= 0 ? "up" : "down") + '">' + (lastM[2] >= 0 ? "+" : "") + Number(lastM[2]).toFixed(2) + '</b></div>' +
        '<svg id="' + mSvgId + '" viewBox="0 0 ' + W + ' ' + mH + '" style="width:100%;height:auto;display:block;">' + ms.join("") + '</svg></div>';
    }

    function updateHover(idx) {
      if (idx < 0 || idx >= ohlc.length) return;
      var b = ohlc[idx], dt = dates[idx] || "", vL = vols[idx] || 0;
      var prevC = (idx > 0) ? ohlc[idx - 1][3] : ((startIdx > 0) ? allOhlc[startIdx - 1][3] : b[0]);
      var dPct = prevC > 0 ? ((b[3] - prevC) / prevC * 100) : 0;
      var mc = macd[idx];
      var ch = chipsMap[dt];
      var mcStr = mc ? (' ｜ <span style="color:#60a5fa;">DIF ' + Number(mc[0]).toFixed(2) + '</span> / <span style="color:#fbbf24;">DEA ' + Number(mc[1]).toFixed(2) + '</span> / 柱 <b class="' + (mc[2] >= 0 ? "up" : "down") + '">' + (mc[2] >= 0 ? "+" : "") + Number(mc[2]).toFixed(2) + '</b>') : "";
      var chStr = ch ? (" ｜ 外 " + fmtSignedHtml(ch[1], false) + " / 投 " + fmtSignedHtml(ch[2], false) + " / 自 " + fmtSignedHtml(ch[3], false) + " / 合 " + fmtSignedHtml(ch[4], false) + " 張") : "";
      if (hoverBar) {
        hoverBar.innerHTML = '<b>' + escHtml(dt) + '</b> ｜ 開 ' + b[0].toFixed(2) + ' 高 ' + b[1].toFixed(2) + ' 低 ' + b[2].toFixed(2) + ' 收 <b>' + b[3].toFixed(2) + '</b> (' + fmtSignedHtml(dPct, true) + ') ｜ 量 ' + Number(vL).toLocaleString() + ' 張' + mcStr + chStr;
      }
      var cx = (padL + (idx + 0.5) * step).toFixed(1);
      var ck = document.getElementById(crossKId), cm = document.getElementById(crossMId);
      if (ck) { ck.setAttribute("x1", cx); ck.setAttribute("x2", cx); ck.style.display = ""; }
      if (cm) { cm.setAttribute("x1", cx); cm.setAttribute("x2", cx); cm.style.display = ""; }
    }
    updateHover(ohlc.length - 1);
    [[hitKId, kSvgId], [hitMId, mSvgId]].forEach(function(pair) {
      var hEl = document.getElementById(pair[0]), refSvg = document.getElementById(pair[1]);
      if (hEl && refSvg) {
        hEl.addEventListener("mousemove", function(ev) {
          var rect = refSvg.getBoundingClientRect();
          var relX = ((ev.clientX - rect.left) / rect.width) * W - padL;
          updateHover(Math.max(0, Math.min(ohlc.length - 1, Math.floor(relX / step))));
        });
      }
    });
  }

  // 60 分 K 三刀流圖（個股卡片「60分 · 三刀流」頁籤）：K 線＋張飛 20MA 藍／關羽 60MA 綠／劉備 240MA 橘。
  // 均線序列來自伺服器端引擎 build_60m_chart() 注入的 STOCK_SERIES[code].chart_60m，此處只繪圖、絕不重算。
  // 日線 MA20／MA60 不是三刀流，絕不在此混用。資料不足時顯示「資料不足」，不編數字。
  function renderBlade60mChart(panelEl) {
    if (!panelEl || !STOCK_SERIES) return;
    var code = panelEl.getAttribute("data-sc-code");
    var p = STOCK_SERIES[code];
    var stage = panelEl.querySelector(".sc-blade60m-stage");
    var hoverBar = panelEl.querySelector(".sc-blade60m-hover");
    if (!stage || !p) return;
    var ch = p.chart_60m || null;
    if (!ch || !Array.isArray(ch.ohlc) || !ch.ohlc.length) {
      stage.innerHTML = '<div class="small dim" style="padding:18px;text-align:center;">60 分 K 資料不足，無法繪製三刀流（需 60 分 K 歷史；樣本不足時不編造數值）</div>';
      if (hoverBar) hoverBar.innerHTML = "";
      return;
    }
    var ohlc = ch.ohlc, dates = ch.dates || [], vols = ch.volumes || [];
    var ma20 = ch.ma20 || [], ma60 = ch.ma60 || [], ma240 = ch.ma240 || [];
    var W = 1120, H = 165, padL = 14, padT = 18, padB = 22, axisW = 58;
    var plotW = W - padL - axisW, plotH = H - padT - padB;
    var lo = ohlc[0][2], hi = ohlc[0][1];
    ohlc.forEach(function(b) { if (b[2] < lo) lo = b[2]; if (b[1] > hi) hi = b[1]; });
    [ma20, ma60, ma240].forEach(function(arr) {
      arr.forEach(function(v) { if (v !== null && isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; } });
    });
    var padSpan = Math.max((hi - lo) * 0.08, hi * 0.006);
    lo -= padSpan; hi += padSpan;
    var span = Math.max(hi - lo, 1e-4);
    var yOf = function(v) { return padT + (1 - (v - lo) / span) * plotH; };
    var step = plotW / ohlc.length;
    var bw = Math.max(2, Math.min(26, step * 0.54));
    var parts = [];
    for (var g = 0; g <= 4; g++) {
      var gv = lo + (span * g / 4), gy = yOf(gv);
      parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + gy.toFixed(1) + '" y2="' + gy.toFixed(1) + '" stroke="var(--border)" stroke-width="1"/>');
      parts.push('<text x="' + (padL + plotW + 5) + '" y="' + (gy + 4).toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + gv.toFixed(2) + '</text>');
    }
    for (var ci = 0; ci < ohlc.length; ci++) {
      var bar = ohlc[ci], cx = padL + (ci + 0.5) * step;
      var col = bar[3] >= bar[0] ? "var(--up)" : "var(--down)";
      var yTop = yOf(Math.max(bar[0], bar[3])), yBot = yOf(Math.min(bar[0], bar[3]));
      parts.push('<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + yOf(bar[1]).toFixed(1) + '" y2="' + yOf(bar[2]).toFixed(1) + '" stroke="' + col + '" stroke-width="1.3"/>');
      parts.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(2, yBot - yTop).toFixed(1) + '" fill="' + col + '" rx="0.8"/>');
    }
    function drawBladeMa(arr, color) {
      var pts = [];
      for (var m = 0; m < arr.length; m++) if (arr[m] !== null && isFinite(arr[m])) pts.push((padL + (m + 0.5) * step).toFixed(1) + "," + yOf(arr[m]).toFixed(1));
      if (pts.length >= 2) parts.push('<polyline fill="none" stroke="' + color + '" stroke-width="1.6" points="' + pts.join(" ") + '"/>');
    }
    drawBladeMa(ma20, "#3B82F6"); drawBladeMa(ma60, "#22C55E"); drawBladeMa(ma240, "#F59E0B");
    parts.push('<text x="' + padL + '" y="' + (padT - 5) + '" font-size="13.5" font-family="var(--font-mono)" fill="#3B82F6">張飛20MA</text>');
    parts.push('<text x="' + (padL + 76) + '" y="' + (padT - 5) + '" font-size="13.5" font-family="var(--font-mono)" fill="#22C55E">關羽60MA</text>');
    parts.push('<text x="' + (padL + 152) + '" y="' + (padT - 5) + '" font-size="13.5" font-family="var(--font-mono)" fill="#F59E0B">劉備240MA</text>');
    var tickN = Math.min(6, dates.length);
    for (var t = 0; t < tickN; t++) {
      var ti = tickN === 1 ? 0 : Math.floor(t * (dates.length - 1) / (tickN - 1));
      var tx = padL + (ti + 0.5) * step;
      parts.push('<text x="' + Math.min(padL + plotW - 56, Math.max(padL, tx - 24)).toFixed(1) + '" y="' + (H - 5) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml((dates[ti] || "")) + '</text>');
    }
    var uid = "b60-" + code;
    parts.push('<line id="' + uid + '-cross" x1="-10" x2="-10" y1="' + padT + '" y2="' + (H - padB) + '" stroke="var(--accent-hi)" stroke-dasharray="3,3" stroke-width="1" style="display:none;"/>');
    parts.push('<rect id="' + uid + '-hit" x="' + padL + '" y="' + padT + '" width="' + plotW + '" height="' + plotH + '" fill="transparent" style="cursor:crosshair;"/>');
    stage.innerHTML = '<svg id="' + uid + '-svg" viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block;border-radius:8px;background:var(--surface);border:1px solid var(--border);">' + parts.join("") + '</svg>';
    function fmtBlade(v) { return (v === null || v === undefined || !isFinite(v)) ? "–" : Number(v).toFixed(2); }
    function updateBladeHover(idx) {
      if (idx < 0 || idx >= ohlc.length) return;
      var b = ohlc[idx], dt = dates[idx] || "";
      var prevC = (idx > 0) ? ohlc[idx - 1][3] : b[0];
      var dPct = prevC > 0 ? ((b[3] - prevC) / prevC * 100) : 0;
      if (hoverBar) {
        hoverBar.innerHTML = '<b>' + escHtml(dt) + '</b> ｜ 開 ' + b[0].toFixed(2) + ' 高 ' + b[1].toFixed(2) + ' 低 ' + b[2].toFixed(2) + ' 收 <b>' + b[3].toFixed(2) + '</b> (' + fmtSignedHtml(dPct, true) + ') ｜ 量 ' + Number(vols[idx] || 0).toLocaleString() + ' 張 ｜ <span style="color:#3B82F6;">張飛 ' + fmtBlade(ma20[idx]) + '</span> / <span style="color:#22C55E;">關羽 ' + fmtBlade(ma60[idx]) + '</span> / <span style="color:#F59E0B;">劉備 ' + fmtBlade(ma240[idx]) + '</span>';
      }
      var ck = document.getElementById(uid + "-cross");
      if (ck) { var cx = (padL + (idx + 0.5) * step).toFixed(1); ck.setAttribute("x1", cx); ck.setAttribute("x2", cx); ck.style.display = ""; }
    }
    updateBladeHover(ohlc.length - 1);
    var hEl = document.getElementById(uid + "-hit"), refSvg = document.getElementById(uid + "-svg");
    if (hEl && refSvg) {
      hEl.addEventListener("mousemove", function(ev) {
        var rect = refSvg.getBoundingClientRect();
        var relX = ((ev.clientX - rect.left) / rect.width) * W - padL;
        updateBladeHover(Math.max(0, Math.min(ohlc.length - 1, Math.floor(relX / step))));
      });
    }
  }

  function switchScChartView(panelEl, view) {
    if (!panelEl) return;
    var isBlade = view === "blade60m";
    panelEl.querySelectorAll("button[data-sc-view]").forEach(function(btn) {
      btn.classList.toggle("primary", btn.getAttribute("data-sc-view") === view);
    });
    var dailyWrap = panelEl.querySelector(".sc-daily-wrap");
    var bladeWrap = panelEl.querySelector(".sc-blade60m-wrap");
    if (dailyWrap) dailyWrap.style.display = isBlade ? "none" : "";
    if (bladeWrap) bladeWrap.style.display = isBlade ? "" : "none";
    if (isBlade && panelEl.getAttribute("data-sc-blade60m-rendered") !== "1") {
      renderBlade60mChart(panelEl);
      panelEl.setAttribute("data-sc-blade60m-rendered", "1");
    }
  }

  function renderStockCardChart(panelEl, tfKey, nBars) {
    if (!panelEl || !STOCK_SERIES) return;
    var code = panelEl.getAttribute("data-sc-code");
    var p = STOCK_SERIES[code];
    if (!p || !Array.isArray(p.ohlc) || !p.ohlc.length) return;
    var bars = nBars || 22;
    var startIdx = sliceStartByTf(p.dates || [], p.ohlc.length, tfKey || "1m", bars);
    panelEl.setAttribute("data-sc-active-key", tfKey || "1m");
    panelEl.setAttribute("data-sc-active-bars", String(bars));
    panelEl.querySelectorAll(".sc-tf-btns button[data-sc-key]").forEach(function(btn) {
      btn.classList.toggle("primary", btn.getAttribute("data-sc-key") === (tfKey || "1m"));
    });
    renderInteractiveKMacdInto({
      p: p,
      startIdx: startIdx,
      ohlc: p.ohlc.slice(startIdx),
      dates: (p.dates || []).slice(startIdx),
      vols: (p.vols || []).slice(startIdx),
      macd: (p.macd || []).slice(startIdx),
      klStage: panelEl.querySelector(".sc-kline-stage"),
      mcStage: panelEl.querySelector(".sc-macd-stage"),
      hoverBar: panelEl.querySelector(".sc-hover-bar"),
      W: 1120,
      H: 158,
      mH: 74,
      uid: "sc-" + code
    });
  }

  document.querySelectorAll(".sc-chart-panel[data-sc-code]").forEach(function(panelEl) {
    renderStockCardChart(panelEl, "1m", 22);
    panelEl.addEventListener("click", function(e) {
      var vb = e.target.closest("button[data-sc-view]");
      if (vb) {
        switchScChartView(panelEl, vb.getAttribute("data-sc-view") || "daily");
        return;
      }
      var tb = e.target.closest("button[data-sc-key]");
      if (tb) {
        renderStockCardChart(panelEl, tb.getAttribute("data-sc-key") || "1m", parseInt(tb.getAttribute("data-sc-bars"), 10) || 22);
        return;
      }
      var mb = e.target.closest(".sc-open-modal-btn");
      if (mb) {
        var c = panelEl.getAttribute("data-sc-code");
        var ak = panelEl.getAttribute("data-sc-active-key") || "1m";
        var ab = parseInt(panelEl.getAttribute("data-sc-active-bars"), 10) || 22;
        openChartDetailModal(c, ak, ab);
      }
    });
  });

  document.addEventListener("keydown", function(e) {
    if (e.key === "Escape" && cmModalEl && cmModalEl.classList.contains("open")) {
      cmModalEl.classList.remove("open");
    }
  });

  function syncChartModalExtraActions(code, name, market) {
    var box = document.getElementById("cm-extra-actions");
    if (!box) return;
    var c = String(code || "").toUpperCase();
    var html = '<button type="button" class="btn quick-add-btn" data-code="' + escHtml(c) + '" data-name="' + escHtml(name || c) + '" data-market="' + escHtml(market || "TW") + '">＋ 加自選</button>';
    box.innerHTML = html;
    if (typeof syncAllQuickAddButtons === "function") syncAllQuickAddButtons();
  }

  function renderChartDetailLoadingState(code, metaOpt) {
    var c = String(code || "").toUpperCase();
    var cand = (typeof findMarketRowByCode === "function") ? findMarketRowByCode(c) : null;
    var dir = (typeof lookupLocalDir === "function") ? lookupLocalDir(c) : null;
    var nm = (metaOpt && metaOpt.name) || (cand && cand.n) || (dir && dir.name) || c;
    var mkt = (metaOpt && metaOpt.market) || (cand && cand.m) || (dir && dir.market) || "TW";
    var hdrEl = document.getElementById("cm-header-left");
    if (hdrEl) {
      var priceBit = (cand && cand.p > 0) ? ('<span class="mono" style="font-size:20px;font-weight:700;">' + Number(cand.p).toFixed(2) + '</span><span class="mono">' + fmtSignedHtml(cand.pct, true) + '</span>') : '';
      var indBit = (cand && cand.i) ? ('<span class="badge accent">' + escHtml(cand.i) + '</span>') : '';
      hdrEl.innerHTML =
        '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
        '<h2 style="margin:0;font-size:21px;">📊 ' + escHtml(nm) + ' <span class="mono dim">' + escHtml(c) + '.' + escHtml(mkt) + '</span></h2>' +
        priceBit + indBit + '</div>';
    }
    syncChartModalExtraActions(c, nm, mkt);
    var hoverBar = document.getElementById("cm-hover-bar");
    if (hoverBar) hoverBar.innerHTML = '⏳ 正在向官方 FinMind 即時載入 <b>' + escHtml(nm) + ' (' + escHtml(c) + ')</b> 1 年互動 K 線、MACD 與三大法人籌碼…';
    var klStage = document.getElementById("cm-kline-stage");
    var mcStage = document.getElementById("cm-macd-stage");
    if (klStage) klStage.innerHTML = '<div style="padding:36px 16px;text-align:center;" class="dim">⏳ 即時載入 <b>' + escHtml(nm) + ' ' + escHtml(c) + '</b> 1 年 K 線圖中，通常約 1 秒內完成…</div>';
    if (mcStage) mcStage.innerHTML = '';
    var stStrip = document.getElementById("cm-stats-strip");
    if (stStrip) {
      if (cand) {
        var peS = (cand.pe !== null && cand.pe !== undefined) ? Number(cand.pe).toFixed(1) : "–";
        var pbS = (cand.pb !== null && cand.pb !== undefined) ? Number(cand.pb).toFixed(2) : "–";
        var dyS = (cand.dy !== null && cand.dy !== undefined) ? Number(cand.dy).toFixed(1) + "%" : "–";
        var yoyS = (cand.yoy !== null && cand.yoy !== undefined) ? fmtSignedHtml(cand.yoy, true) : "–";
        var tmS = cand.tm ? (Number(cand.tm) / 100).toFixed(2) + "億" : "–";
        stStrip.innerHTML = '全市場快照（' + escHtml(cand.i || "") + '）：成交額 <b>' + tmS + '</b> ｜ PE / PB <b>' + peS + ' / ' + pbS + '</b> ｜ 殖利率 <b>' + dyS + '</b> ｜ 月營收YoY ' + yoyS + ' ｜ 5日法人 ' + fmtSignedHtml(cand.f5, false) + ' / ' + fmtSignedHtml(cand.t5, false) + ' 張';
      } else {
        stStrip.textContent = '正在載入標的量化指標與法人籌碼…';
      }
    }
  }

  function openChartDetailModal(code, tfKey, nBars, metaOpt) {
    if (!cmModalEl || !code) return;
    var c = String(code || "").trim().toUpperCase();
    cmActiveCode = c;
    cmTfKey = tfKey || "1m";
    cmBarsCount = nBars || 22;
    cmModalEl.classList.add("open");
    var hasSeries = !!(STOCK_SERIES && STOCK_SERIES[c] && Array.isArray(STOCK_SERIES[c].ohlc) && STOCK_SERIES[c].ohlc.length);
    if (hasSeries) {
      renderChartDetailModal();
      syncChartModalExtraActions(c, STOCK_SERIES[c].name, STOCK_SERIES[c].market);
      return;
    }
    renderChartDetailLoadingState(c, metaOpt);
    if (typeof fetchSingleLocalStock === "function") {
      fetchSingleLocalStock(c, false).then(function() {
        if (!cmModalEl.classList.contains("open") || cmActiveCode !== c) return;
        if (STOCK_SERIES && STOCK_SERIES[c] && Array.isArray(STOCK_SERIES[c].ohlc) && STOCK_SERIES[c].ohlc.length) {
          renderChartDetailModal();
          syncChartModalExtraActions(c, STOCK_SERIES[c].name, STOCK_SERIES[c].market);
        } else {
          var klStage = document.getElementById("cm-kline-stage");
          if (klStage) {
            klStage.innerHTML = '<div style="padding:28px 16px;text-align:center;" class="dim">暫時無法從官方 FinMind 取得 <b>' + escHtml(c) + '</b> K 線資料（可能離線或暫時限速）<div style="margin-top:10px;"><button type="button" class="btn primary" id="cm-retry-fetch-btn">↻ 重新載入 K 線</button></div></div>';
            var rb = document.getElementById("cm-retry-fetch-btn");
            if (rb) rb.addEventListener("click", function() { openChartDetailModal(c, cmTfKey, cmBarsCount, metaOpt); });
          }
        }
      });
    }
  }

  var closeCmBtn = document.getElementById("close-cm-btn");
  if (closeCmBtn && cmModalEl) closeCmBtn.addEventListener("click", function() { cmModalEl.classList.remove("open"); });
  if (cmModalEl) cmModalEl.addEventListener("click", function(e) { if (e.target === cmModalEl) cmModalEl.classList.remove("open"); });

  var cmTfBtnsEl = document.getElementById("cm-tf-btns");
  if (cmTfBtnsEl) {
    cmTfBtnsEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-cm-key]");
      if (!b) return;
      cmTfKey = b.getAttribute("data-cm-key") || "1m";
      cmBarsCount = parseInt(b.getAttribute("data-cm-bars"), 10) || 22;
      renderChartDetailModal();
    });
  }

  var cmOpenTmBtn = document.getElementById("cm-open-tm-btn");
  if (cmOpenTmBtn) {
    cmOpenTmBtn.addEventListener("click", function() {
      if (cmModalEl) cmModalEl.classList.remove("open");
      if (typeof window.openStockInWorkbench === "function" && cmActiveCode) {
        window.openStockInWorkbench(cmActiveCode, "timemachine");
      }
    });
  }

  var cmOpenWbBtn = document.getElementById("cm-open-wb-btn");
  if (cmOpenWbBtn) {
    cmOpenWbBtn.addEventListener("click", function() {
      if (cmModalEl) cmModalEl.classList.remove("open");
      if (typeof window.openStockInWorkbench === "function" && cmActiveCode) {
        window.openStockInWorkbench(cmActiveCode, "lab");
      }
    });
  }

  var cmOpenSplitBtn = document.getElementById("cm-open-split-btn");
  if (cmOpenSplitBtn) {
    cmOpenSplitBtn.addEventListener("click", function() {
      if (cmModalEl) cmModalEl.classList.remove("open");
      splitTfKey = cmTfKey;
      splitBarsCount = cmBarsCount;
      if (splitTfEl) {
        splitTfEl.querySelectorAll("button[data-sp-key]").forEach(function(btn) {
          btn.classList.toggle("primary", btn.getAttribute("data-sp-key") === splitTfKey);
        });
      }
      switchWlView("split", cmActiveCode);
    });
  }

  // 常駐回到頂端按鈕（保留）
  var backToTopBtn = document.getElementById("back-to-top-btn");
  if (backToTopBtn) {
    backToTopBtn.addEventListener("click", function() {
      window.scrollTo({ top: 0, behavior: "instant" });
    });
  }
  // 點股票 → 左右分欄即時詳細資料（取代 77a326e 的跳轉做法）：
  // 01 總覽表、03 持股帳本、02 初篩表、一鍵買／賣清單皆走同一入口。
  // 左欄是自選列表、右欄即時顯示該股詳細資料；再點另一檔直接換掉，
  // 不用捲動到最下方、不用關閉。初篩股若尚未載入 1 年 K 線，先即時補抓，
  // 補抓失敗才退回互動視窗。
  document.addEventListener("click", function(e) {
    var stockLink = e.target.closest("a.wl-stock-link[data-stock-code]");
    if (!stockLink) return;
    e.preventDefault();
    var sCode = String(stockLink.getAttribute("data-stock-code") || "").trim().toUpperCase();
    if (!sCode) return;
    var sName = stockLink.getAttribute("data-stock-name") || "";
    var sMarket = stockLink.getAttribute("data-stock-market") || "";
    var isFromScreener = stockLink.classList.contains("scr-stock-link");
    var activeTfBtn0 = document.querySelector("#master-tf-tabs button.primary[data-tf-key]");
    var curKey0 = activeTfBtn0 ? activeTfBtn0.getAttribute("data-tf-key") : "1m";
    var curBars0 = activeTfBtn0 ? (parseInt(activeTfBtn0.getAttribute("data-tf-bars"), 10) || 22) : 22;
    if (!isFromScreener || (STOCK_SERIES && STOCK_SERIES[sCode])) {
      openStockInSplit(sCode);
      return;
    }
    if (typeof fetchSingleLocalStock === "function") {
      fetchSingleLocalStock(sCode, false).then(function() {
        if (STOCK_SERIES && STOCK_SERIES[sCode]) {
          openStockInSplit(sCode);
        } else {
          openChartDetailModal(sCode, curKey0, curBars0, { name: sName, market: sMarket });
        }
      });
      return;
    }
    openChartDetailModal(sCode, curKey0, curBars0, { name: sName, market: sMarket });
  });

  var ovTbodyClick = document.getElementById("overview-tbody");
  if (ovTbodyClick) {
    ovTbodyClick.addEventListener("click", function(e) {
      var cell = e.target.closest("td.kline-cell, td.macd-cell");
      if (!cell) return;
      var code = cell.getAttribute("data-code");
      if (!code) return;
      var activeTfBtn = document.querySelector("#master-tf-tabs button.primary[data-tf-key]");
      var curKey = activeTfBtn ? activeTfBtn.getAttribute("data-tf-key") : "1m";
      var curBars = activeTfBtn ? (parseInt(activeTfBtn.getAttribute("data-tf-bars"), 10) || 22) : 22;
      openChartDetailModal(code, curKey, curBars);
    });
  }

  var splitTogglesEl = document.getElementById("split-layer-toggles");
  if (splitTogglesEl) {
    splitTogglesEl.addEventListener("change", function() {
      if (splitActiveCode) renderSplitRightPane(splitActiveCode);
    });
  }

  var wallModeEl = document.getElementById("wall-chart-mode");
  if (wallModeEl) {
    wallModeEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-wall-mode]");
      if (!b) return;
      wallChartMode = b.getAttribute("data-wall-mode");
      wallModeEl.querySelectorAll("button[data-wall-mode]").forEach(function(btn) { btn.classList.toggle("primary", btn === b); });
      renderWallGrid();
    });
  }

  var wallGridEl = document.getElementById("wl-wall-grid");
  if (wallGridEl) {
    wallGridEl.addEventListener("click", function(e) {
      var card = e.target.closest(".wall-card[data-wall-code]");
      if (!card) return;
      switchWlView("split", card.getAttribute("data-wall-code"));
    });
  }

  // 當上方自選股分組頁籤切換時，同步刷新分欄清單與多圖牆
  var wlTabsSyncEl = document.getElementById("wl-owner-tabs");
  if (wlTabsSyncEl) {
    wlTabsSyncEl.addEventListener("click", function() {
      setTimeout(function() {
        if (wlViewMode === "split") {
          renderSplitLeftList();
          if (splitActiveCode) renderSplitRightPane(splitActiveCode);
        } else if (wlViewMode === "wall") {
          renderWallGrid();
        }
      }, 0);
    });
  }

  // ======================== M3：四模式切換 + 同體質基因掃描 + 全市場自由條件選股器 ========================
  var scrModeTabsEl = document.getElementById("scr-mode-tabs");
  function switchScreenerMode(mode) {
    if (!scrModeTabsEl) return;
    scrModeTabsEl.querySelectorAll("button[data-scr-mode]").forEach(function(btn) {
      btn.classList.toggle("primary", btn.getAttribute("data-scr-mode") === mode);
    });
    var pCur = document.getElementById("scr-pane-curated");
    var pTwn = document.getElementById("scr-pane-twin");
    var pBld = document.getElementById("scr-pane-builder");
    var pAlt = document.getElementById("scr-pane-alerts");
    if (pCur) pCur.style.display = mode === "curated" ? "" : "none";
    if (pTwn) pTwn.style.display = mode === "twin" ? "" : "none";
    if (pBld) pBld.style.display = mode === "builder" ? "" : "none";
    if (pAlt) pAlt.style.display = mode === "alerts" ? "" : "none";
    if (mode === "builder") runCustomScreener();
    if (mode === "twin") initAndRunTwinScanner();
  }
  if (scrModeTabsEl) {
    scrModeTabsEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-scr-mode]");
      if (!b) return;
      switchScreenerMode(b.getAttribute("data-scr-mode"));
    });
  }

  // ======================== 同體質基因掃描引擎（5維相似度 + 並排比較） ========================
  var twinAnchorCode = "";
  var twinCompareCodes = [];
  var twinLastMatches = [];
  var twinLastAnchor = null;

  function twinRbfSim(a, b, scale) {
    if (!scale || scale <= 0) return 0;
    var z = (a - b) / scale;
    return Math.exp(-0.5 * z * z);
  }
  function twinClamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function twinSectorCluster(ind) {
    var s = String(ind || "");
    if (/(半導體|電子|電腦|光電|通信|資訊|數位)/.test(s)) return "tech";
    if (s.indexOf("金融") >= 0) return "finance";
    if (/(航運|鋼鐵|塑膠|化學|水泥|油電|營造|電機|汽車)/.test(s)) return "industrial";
    if (s.indexOf("生技") >= 0) return "biotech";
    return "other";
  }

  function findCandidateForTwin(rawQuery) {
    if (!Array.isArray(ALL_MARKET_CANDIDATES) || !ALL_MARKET_CANDIDATES.length) return null;
    var q = String(rawQuery || "").trim();
    if (!q) return null;
    var codeU = q.toUpperCase().replace(/\.TWO$|\.TW$/i, "");
    var exactCode = ALL_MARKET_CANDIDATES.find(function(r) { return String(r.c || "").toUpperCase() === codeU; });
    if (exactCode) return exactCode;
    var normQ = (typeof normalizeTwSearchTextJs === "function") ? normalizeTwSearchTextJs(q) : q.toLowerCase();
    var exactName = ALL_MARKET_CANDIDATES.find(function(r) {
      var rn = (typeof normalizeTwSearchTextJs === "function") ? normalizeTwSearchTextJs(r.n || "") : String(r.n || "").toLowerCase();
      return rn === normQ;
    });
    if (exactName) return exactName;
    var starts = ALL_MARKET_CANDIDATES.find(function(r) {
      var rn = (typeof normalizeTwSearchTextJs === "function") ? normalizeTwSearchTextJs(r.n || "") : String(r.n || "").toLowerCase();
      return rn.indexOf(normQ) === 0 || String(r.c || "").toUpperCase().indexOf(codeU) === 0;
    });
    if (starts) return starts;
    var contains = ALL_MARKET_CANDIDATES.find(function(r) {
      var rn = (typeof normalizeTwSearchTextJs === "function") ? normalizeTwSearchTextJs(r.n || "") : String(r.n || "").toLowerCase();
      return rn.indexOf(normQ) >= 0;
    });
    return contains || null;
  }

  function computeTwinMatchJs(anchor, cand) {
    var aTh = Array.isArray(anchor.th) ? anchor.th : [];
    var bTh = Array.isArray(cand.th) ? cand.th : [];

    var gParts = [];
    if (anchor.yoy !== null && anchor.yoy !== undefined && cand.yoy !== null && cand.yoy !== undefined) {
      gParts.push(twinRbfSim(twinClamp(Number(anchor.yoy), -60, 180), twinClamp(Number(cand.yoy), -60, 180), 45));
    }
    if (anchor.cyoy !== null && anchor.cyoy !== undefined && cand.cyoy !== null && cand.cyoy !== undefined) {
      gParts.push(twinRbfSim(twinClamp(Number(anchor.cyoy), -60, 180), twinClamp(Number(cand.cyoy), -60, 180), 40));
    }
    if (anchor.mom !== null && anchor.mom !== undefined && cand.mom !== null && cand.mom !== undefined) {
      gParts.push(twinRbfSim(twinClamp(Number(anchor.mom), -50, 100), twinClamp(Number(cand.mom), -50, 100), 35));
    }
    var gScore = gParts.length ? (gParts.reduce(function(s, x) { return s + x; }, 0) / gParts.length) : null;

    var vParts = [];
    if (anchor.pe > 0 && cand.pe > 0) vParts.push(twinRbfSim(Math.log(anchor.pe), Math.log(cand.pe), 0.48));
    if (anchor.pb > 0 && cand.pb > 0) vParts.push(twinRbfSim(Math.log(anchor.pb), Math.log(cand.pb), 0.58));
    if (anchor.dy !== null && anchor.dy !== undefined && cand.dy !== null && cand.dy !== undefined) {
      vParts.push(twinRbfSim(twinClamp(Number(anchor.dy), 0, 15), twinClamp(Number(cand.dy), 0, 15), 2.4));
    }
    var vScore = vParts.length ? (vParts.reduce(function(s, x) { return s + x; }, 0) / vParts.length) : null;

    var aVol = Math.max(Number(anchor.vl || 0), 500);
    var bVol = Math.max(Number(cand.vl || 0), 500);
    var afR = twinClamp(Number(anchor.f5 || 0) / aVol, -2.5, 2.5);
    var bfR = twinClamp(Number(cand.f5 || 0) / bVol, -2.5, 2.5);
    var atR = twinClamp(Number(anchor.t5 || 0) / aVol, -2.5, 2.5);
    var btR = twinClamp(Number(cand.t5 || 0) / bVol, -2.5, 2.5);
    var aNet = Number(anchor.f5 || 0) + Number(anchor.t5 || 0);
    var bNet = Number(cand.f5 || 0) + Number(cand.t5 || 0);
    var dirAlign = ((aNet > 0 && bNet > 0) || (aNet < 0 && bNet < 0)) ? 0.95 : ((aNet === 0 && bNet === 0) ? 0.75 : 0.15);
    var cScore = (twinRbfSim(afR, bfR, 0.65) + twinRbfSim(atR, btR, 0.45) + dirAlign) / 3.0;

    var aTm = Math.log(Math.max(Number(anchor.tm || 0), 1) + 1) / Math.LN10;
    var bTm = Math.log(Math.max(Number(cand.tm || 0), 1) + 1) / Math.LN10;
    var lScore = twinRbfSim(aTm, bTm, 0.78);

    var sharedThemes = aTh.filter(function(t) { return t && t !== "其他" && bTh.indexOf(t) >= 0; });
    var sScore = 0.16;
    if (anchor.i && cand.i && anchor.i === cand.i) sScore = 1.0;
    else if (sharedThemes.length) sScore = 0.78;
    else if (twinSectorCluster(anchor.i) === twinSectorCluster(cand.i) && twinSectorCluster(anchor.i) !== "other") sScore = 0.52;

    var wTerms = [[sScore, 0.18], [cScore, 0.20], [lScore, 0.14]];
    if (gScore !== null) wTerms.push([gScore, 0.26]);
    if (vScore !== null) wTerms.push([vScore, 0.22]);
    var totW = 0, totVal = 0;
    wTerms.forEach(function(pair) { totVal += pair[0] * pair[1]; totW += pair[1]; });
    var simPct = Math.round((totVal / Math.max(totW, 1e-6)) * 1000) / 10;

    var highlights = [];
    if (anchor.i && cand.i && anchor.i === cand.i) highlights.push("同產業(" + cand.i + ")");
    else if (sharedThemes.length) highlights.push("同題材(" + sharedThemes.slice(0, 2).join("/") + ")");
    if (gScore !== null && gScore >= 0.72 && Number(cand.yoy || 0) > 10) highlights.push("營收成長相近(YoY " + (Number(cand.yoy) > 0 ? "+" : "") + Number(cand.yoy).toFixed(1) + "%)");
    if (vScore !== null && vScore >= 0.72 && cand.pe > 0) highlights.push("估值區間相近(PE " + Number(cand.pe).toFixed(1) + ")");
    if (Number(anchor.f5 || 0) > 0 && Number(anchor.t5 || 0) > 0 && Number(cand.f5 || 0) > 0 && Number(cand.t5 || 0) > 0) highlights.push("同獲土洋同買");
    else if (aNet > 0 && bNet > 0) highlights.push("同獲法人淨買");
    if (lScore >= 0.78 && Number(cand.tm || 0) >= 500) highlights.push("同屬機構主流規模");

    var diffs = [];
    var lagDiff = Math.round((Number(anchor.pct || 0) - Number(cand.pct || 0)) * 100) / 100;
    if (lagDiff >= 2.0 && !cand.lu) diffs.push("落後標竿 " + lagDiff.toFixed(1) + "%（潛在補漲）");
    if (anchor.pe > 0 && cand.pe > 0 && cand.pe < anchor.pe * 0.85) diffs.push("PE更便宜(" + Number(cand.pe).toFixed(1) + ")");
    if (anchor.yoy !== null && cand.yoy !== null && Number(cand.yoy) > Number(anchor.yoy) + 10) diffs.push("營收更強(" + (Number(cand.yoy) > 0 ? "+" : "") + Number(cand.yoy).toFixed(1) + "%)");

    return {
      cand: cand,
      sim: simPct,
      dims: {
        g: gScore !== null ? Math.round(gScore * 100) : null,
        v: vScore !== null ? Math.round(vScore * 100) : null,
        c: Math.round(cScore * 100),
        l: Math.round(lScore * 100),
        s: Math.round(sScore * 100)
      },
      highlights: highlights.length ? highlights.slice(0, 3) : ["多維財報／量能體質相近"],
      diffs: diffs.slice(0, 2),
      lagDiff: lagDiff
    };
  }

  function renderTwinHotAnchorChips() {
    var box = document.getElementById("twin-hot-anchors");
    if (!box || !Array.isArray(ALL_MARKET_CANDIDATES) || !ALL_MARKET_CANDIDATES.length) return;
    var picks = [];
    var seen = {};
    function pushRow(r, tag) {
      if (!r || seen[r.c]) return;
      seen[r.c] = true;
      picks.push({ r: r, tag: tag });
    }
    var surging = ALL_MARKET_CANDIDATES.filter(function(r) {
      return !r.disp && !r.rf && Number(r.tm || 0) >= 300 && (r.lu || Number(r.pct || 0) >= 4.0);
    }).sort(function(a, b) {
      if (!!b.lu !== !!a.lu) return b.lu ? 1 : -1;
      return (Number(b.pct || 0) - Number(a.pct || 0)) || (Number(b.tm || 0) - Number(a.tm || 0));
    });
    surging.slice(0, 4).forEach(function(r) {
      pushRow(r, r.lu ? "漲停" : ("+" + Number(r.pct || 0).toFixed(1) + "%"));
    });
    ["2308", "2330", "3231", "2454"].forEach(function(code) {
      if (picks.length >= 7) return;
      var hit = ALL_MARKET_CANDIDATES.find(function(r) { return r.c === code; });
      if (hit) pushRow(hit, (Number(hit.pct || 0) >= 0 ? "+" : "") + Number(hit.pct || 0).toFixed(1) + "%");
    });
    if (!picks.length) {
      ALL_MARKET_CANDIDATES.slice(0, 5).forEach(function(r) {
        pushRow(r, (Number(r.pct || 0) >= 0 ? "+" : "") + Number(r.pct || 0).toFixed(1) + "%");
      });
    }
    box.innerHTML = '<span class="small dim" style="font-weight:600;">🔥 強勢／熱門標竿快選：</span>' +
      picks.map(function(item) {
        var isAct = (item.r.c === twinAnchorCode);
        return '<button type="button" class="btn twin-hot-chip' + (isAct ? ' primary' : '') + '" data-twin-pick="' + escHtml(item.r.c) + '">' +
          escHtml(item.r.n) + ' <span class="mono">' + escHtml(item.r.c) + '</span> <span class="small">' + escHtml(item.tag) + '</span></button>';
      }).join("");
  }

  function renderTwinCompareBox() {
    var box = document.getElementById("twin-compare-box");
    var wrap = document.getElementById("twin-compare-table-wrap");
    if (!box || !wrap || !twinLastAnchor) {
      if (box) box.style.display = "none";
      return;
    }
    var peerMatches = twinCompareCodes.map(function(code) {
      return twinLastMatches.find(function(m) { return m.cand.c === code; });
    }).filter(Boolean);
    if (!peerMatches.length) {
      box.style.display = "none";
      return;
    }
    box.style.display = "";
    var a = twinLastAnchor;
    var ths = '<th class="l" style="min-width:120px;">比較維度</th>' +
      '<th class="is-anchor" style="min-width:165px;">🎯 標竿：' + escHtml(a.n) + ' ' + escHtml(a.c) + '</th>' +
      peerMatches.map(function(m) {
        return '<th style="min-width:165px;"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="' + escHtml(m.cand.c) + '" data-stock-name="' + escHtml(m.cand.n) + '" data-stock-market="' + escHtml(m.cand.m) + '">' + escHtml(m.cand.n) + '</a> ' + escHtml(m.cand.c) + ' <span class="badge ok">' + m.sim.toFixed(1) + '%</span></th>';
      }).join("");
    function mkRow(lbl, aHtml, peerFn) {
      return '<tr><td class="l"><b>' + lbl + '</b></td><td class="mono is-anchor">' + aHtml + '</td>' +
        peerMatches.map(function(m) { return '<td class="mono">' + peerFn(m) + '</td>'; }).join("") + '</tr>';
    }
    var rows = [
      mkRow("5維相似度拆解", '<span class="badge accent">基準 100%</span>', function(m) {
        return '<b>' + m.sim.toFixed(1) + '%</b><div class="twin-dim-mini" style="justify-content:flex-end;">' +
          (m.dims.g !== null ? '<span class="twin-dim-pill">長' + m.dims.g + '</span>' : '') +
          (m.dims.v !== null ? '<span class="twin-dim-pill">估' + m.dims.v + '</span>' : '') +
          '<span class="twin-dim-pill">籌' + m.dims.c + '</span>' +
          '<span class="twin-dim-pill">量' + m.dims.l + '</span>' +
          '<span class="twin-dim-pill">產' + m.dims.s + '</span></div>';
      }),
      mkRow("類別 / 題材",
        (typeof renderScrThemeIndustryHtmlJs === "function") ? renderScrThemeIndustryHtmlJs(a.th || [], a.i || "", a.c) : escHtml(a.i || "–"),
        function(m) {
          return (typeof renderScrThemeIndustryHtmlJs === "function") ? renderScrThemeIndustryHtmlJs(m.cand.th || [], m.cand.i || "", m.cand.c) : escHtml(m.cand.i || "–");
        }),
      mkRow("收盤 / 今日漲跌", Number(a.p || 0).toFixed(2) + ' ' + fmtSignedHtml(a.pct, true) + (a.lu ? ' <span class="badge bad">漲停</span>' : ''), function(m) {
        var lagTag = (m.lagDiff >= 2 && !m.cand.lu) ? '<div class="small" style="color:var(--accent-hi);">落後 ' + m.lagDiff.toFixed(1) + '% 補漲空間</div>' : '';
        return Number(m.cand.p || 0).toFixed(2) + ' ' + fmtSignedHtml(m.cand.pct, true) + lagTag;
      }),
      mkRow("日成交額 (億)", (Number(a.tm || 0) / 100).toFixed(2) + ' 億', function(m) {
        return (Number(m.cand.tm || 0) / 100).toFixed(2) + ' 億';
      }),
      mkRow("PE / PB / 殖利率",
        (a.pe ? Number(a.pe).toFixed(1) : '–') + ' / ' + (a.pb ? Number(a.pb).toFixed(2) : '–') + ' / ' + (a.dy !== null && a.dy !== undefined ? Number(a.dy).toFixed(1) + '%' : '–'),
        function(m) {
          var r = m.cand;
          var cheap = (a.pe > 0 && r.pe > 0 && r.pe < a.pe * 0.85) ? ' <span class="badge ok">更便宜</span>' : '';
          return (r.pe ? Number(r.pe).toFixed(1) : '–') + ' / ' + (r.pb ? Number(r.pb).toFixed(2) : '–') + ' / ' + (r.dy !== null && r.dy !== undefined ? Number(r.dy).toFixed(1) + '%' : '–') + cheap;
        }),
      mkRow("月營收YoY / 累計",
        (a.yoy !== null && a.yoy !== undefined ? fmtSignedHtml(a.yoy, true) : '–') + ' / ' + (a.cyoy !== null && a.cyoy !== undefined ? fmtSignedHtml(a.cyoy, true) : '–'),
        function(m) {
          var r = m.cand;
          return (r.yoy !== null && r.yoy !== undefined ? fmtSignedHtml(r.yoy, true) : '–') + ' / ' + (r.cyoy !== null && r.cyoy !== undefined ? fmtSignedHtml(r.cyoy, true) : '–');
        }),
      mkRow("5日外資 / 投信(張)", fmtSignedHtml(a.f5, false) + ' / ' + fmtSignedHtml(a.t5, false), function(m) {
        return fmtSignedHtml(m.cand.f5, false) + ' / ' + fmtSignedHtml(m.cand.t5, false);
      }),
      mkRow("共同體質亮點", '<span class="small dim">基準標竿體質</span>', function(m) {
        return '<div class="l small">' + escHtml(m.highlights.join("；")) + (m.diffs.length ? '<div style="color:var(--accent-hi);">✦ ' + escHtml(m.diffs.join("；")) + '</div>' : '') + '</div>';
      })
    ];
    wrap.innerHTML = '<table class="twin-cmp-table"><thead><tr>' + ths + '</tr></thead><tbody>' + rows.join("") + '</tbody></table>';
  }

  function runTwinScanner(anchorCodeOrQuery, preserveCompare, forcedCompareCodes) {
    var tb = document.getElementById("twin-result-tbody");
    var sumEl = document.getElementById("twin-result-summary");
    var cardEl = document.getElementById("twin-anchor-card");
    if (!tb || !Array.isArray(ALL_MARKET_CANDIDATES) || !ALL_MARKET_CANDIDATES.length) {
      if (sumEl) sumEl.textContent = "目前報表尚無全市場候選資料可供比對。";
      return;
    }
    var inp = document.getElementById("twin-anchor-input");
    var q = (anchorCodeOrQuery !== undefined && anchorCodeOrQuery !== null) ? String(anchorCodeOrQuery).trim() : (inp ? inp.value.trim() : twinAnchorCode);
    var anchor = findCandidateForTwin(q);
    if (!anchor) {
      if (cardEl) cardEl.style.display = "none";
      var cmpBox0 = document.getElementById("twin-compare-box");
      if (cmpBox0) cmpBox0.style.display = "none";
      if (sumEl) sumEl.textContent = q ? ("查無符合「" + q + "」的全市場標的，請確認代號或股名。") : "請輸入或點選任一標竿股（如 2308 台達電）開始掃描。";
      tb.innerHTML = '<tr><td colspan="10" class="dim" style="text-align:center;padding:20px;">請選擇有效的基準標竿股</td></tr>';
      return;
    }
    var prevAnchorCode = twinAnchorCode;
    twinAnchorCode = anchor.c;
    twinLastAnchor = anchor;
    if (inp) inp.value = anchor.c + " " + anchor.n;
    renderTwinHotAnchorChips();

    var laggingOnly = !!(document.getElementById("twin-lagging-cb") && document.getElementById("twin-lagging-cb").checked);
    var sameIndOnly = !!(document.getElementById("twin-same-ind-cb") && document.getElementById("twin-same-ind-cb").checked);
    var liqOnly = !!(document.getElementById("twin-liq-cb") && document.getElementById("twin-liq-cb").checked);
    var chipsPosOnly = !!(document.getElementById("twin-chips-pos-cb") && document.getElementById("twin-chips-pos-cb").checked);
    var safeOnly = !(document.getElementById("twin-safe-cb") && !document.getElementById("twin-safe-cb").checked);

    if (cardEl) {
      cardEl.style.display = "";
      var thBadges = (typeof renderScrThemeIndustryHtmlJs === "function")
        ? renderScrThemeIndustryHtmlJs(anchor.th || [], anchor.i || "", anchor.c)
        : ((anchor.th || []).slice(0, 2).map(function(t) { return '<span class="badge accent">' + escHtml(t) + '</span>'; }).join(" "));
      cardEl.innerHTML =
        '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">' +
        '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;"><span class="badge ok">🎯 基準標竿 DNA</span> <a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="' + escHtml(anchor.c) + '" data-stock-name="' + escHtml(anchor.n) + '" data-stock-market="' + escHtml(anchor.m) + '" style="font-size:17px;"><b>' + escHtml(anchor.n) + ' ' + escHtml(anchor.c) + '.' + escHtml(anchor.m) + '</b></a> ' + thBadges + (anchor.lu ? ' <span class="badge bad">🔥今日漲停</span>' : '') + '</div>' +
        '<button type="button" class="btn quick-add-btn" data-code="' + escHtml(anchor.c) + '" data-name="' + escHtml(anchor.n) + '" data-market="' + escHtml(anchor.m) + '">＋ 加自選</button>' +
        '</div>' +
        '<div class="twin-anchor-grid">' +
        '<div class="twin-anchor-cell"><div class="lbl">收盤 / 今日漲跌</div><div class="val mono">' + Number(anchor.p || 0).toFixed(2) + ' ' + fmtSignedHtml(anchor.pct, true) + '</div></div>' +
        '<div class="twin-anchor-cell"><div class="lbl">日成交額 / 量</div><div class="val mono">' + (Number(anchor.tm || 0) / 100).toFixed(2) + '億 <span class="small dim">' + Number(anchor.vl || 0).toLocaleString() + '張</span></div></div>' +
        '<div class="twin-anchor-cell"><div class="lbl">PE / PB</div><div class="val mono">' + (anchor.pe ? Number(anchor.pe).toFixed(1) : '–') + ' / ' + (anchor.pb ? Number(anchor.pb).toFixed(2) : '–') + '</div></div>' +
        '<div class="twin-anchor-cell"><div class="lbl">現金殖利率</div><div class="val mono">' + (anchor.dy !== null && anchor.dy !== undefined ? Number(anchor.dy).toFixed(1) + '%' : '–') + '</div></div>' +
        '<div class="twin-anchor-cell"><div class="lbl">月營收YoY / 累計</div><div class="val mono">' + (anchor.yoy !== null && anchor.yoy !== undefined ? fmtSignedHtml(anchor.yoy, true) : '–') + ' / ' + (anchor.cyoy !== null && anchor.cyoy !== undefined ? fmtSignedHtml(anchor.cyoy, true) : '–') + '</div></div>' +
        '<div class="twin-anchor-cell"><div class="lbl">5日外資 / 投信(張)</div><div class="val mono">' + fmtSignedHtml(anchor.f5, false) + ' / ' + fmtSignedHtml(anchor.t5, false) + '</div></div>' +
        '</div>';
    }

    var matched = [];
    ALL_MARKET_CANDIDATES.forEach(function(r) {
      if (!r || r.c === anchor.c) return;
      if (safeOnly && (r.rf || r.disp || r.not)) return;
      if (sameIndOnly && r.i !== anchor.i) return;
      if (laggingOnly && (r.lu || Number(r.pct || 0) >= Number(anchor.pct || 0))) return;
      if (liqOnly && !(Number(r.tm || 0) >= 500 || Number(r.vl || 0) >= 5000)) return;
      if (chipsPosOnly && (Number(r.f5 || 0) + Number(r.t5 || 0)) <= 0) return;
      matched.push(computeTwinMatchJs(anchor, r));
    });
    matched.sort(function(a, b) {
      return (b.sim - a.sim) || (Number(b.cand.tm || 0) - Number(a.cand.tm || 0));
    });
    twinLastMatches = matched.slice(0, 50);

    if (Array.isArray(forcedCompareCodes) && forcedCompareCodes.length) {
      var forcedClean = [];
      forcedCompareCodes.forEach(function(rawC) {
        var fc = String(rawC || "").trim().toUpperCase();
        if (!fc || fc === anchor.c || forcedClean.indexOf(fc) >= 0) return;
        var inTop = twinLastMatches.some(function(m) { return m.cand.c === fc; });
        if (!inTop) {
          var candObj = ALL_MARKET_CANDIDATES.find(function(r) { return r && String(r.c || "").toUpperCase() === fc; });
          if (candObj) {
            twinLastMatches.unshift(computeTwinMatchJs(anchor, candObj));
            inTop = true;
          }
        }
        if (inTop && forcedClean.length < 3) forcedClean.push(fc);
      });
      twinCompareCodes = forcedClean.length ? forcedClean : twinLastMatches.slice(0, 2).map(function(m) { return m.cand.c; });
    } else if (!preserveCompare || prevAnchorCode !== twinAnchorCode) {
      twinCompareCodes = twinLastMatches.slice(0, 2).map(function(m) { return m.cand.c; });
    } else {
      twinCompareCodes = twinCompareCodes.filter(function(c) {
        return twinLastMatches.some(function(m) { return m.cand.c === c; });
      });
      if (!twinCompareCodes.length && twinLastMatches.length) {
        twinCompareCodes = twinLastMatches.slice(0, 2).map(function(m) { return m.cand.c; });
      }
    }
    renderTwinCompareBox();

    if (sumEl) {
      sumEl.innerHTML = '✓ 已以 <b>' + escHtml(anchor.n) + ' (' + escHtml(anchor.c) + ')</b> 為標竿掃描全市場 <b>' + (ALL_MARKET_CANDIDATES.length - 1).toLocaleString() + '</b> 檔，篩出 <b>' + matched.length.toLocaleString() + '</b> 檔候選（顯示體質最相似 Top ' + twinLastMatches.length + '；勾選左側「對照」可並排 PK）';
    }
    if (!twinLastMatches.length) {
      tb.innerHTML = '<tr><td colspan="10" class="dim" style="text-align:center;padding:20px;">目前篩選條件下無符合之同體質候選，請放寬上方篩選勾選條件。</td></tr>';
      return;
    }
    tb.innerHTML = twinLastMatches.map(function(m) {
      var r = m.cand;
      var checked = twinCompareCodes.indexOf(r.c) >= 0 ? " checked" : "";
      var simCls = m.sim >= 82 ? " hi" : "";
      var simBadge = m.sim >= 85 ? '<span class="badge ok">極高</span>' : (m.sim >= 72 ? '<span class="badge accent">高度</span>' : '<span class="badge neutral">中度</span>');
      var lagSub = (m.lagDiff >= 2 && !r.lu) ? '<div class="small" style="color:var(--accent-hi);">落後 ' + m.lagDiff.toFixed(1) + '%</div>' : '';
      var peTxt = r.pe ? Number(r.pe).toFixed(1) : '–';
      var pbTxt = r.pb ? Number(r.pb).toFixed(2) : '–';
      var dyTxt = (r.dy !== null && r.dy !== undefined) ? (Number(r.dy).toFixed(1) + '%') : '–';
      var yoyHtml = (r.yoy !== null && r.yoy !== undefined) ? fmtSignedHtml(r.yoy, true) : '<span class="dim">–</span>';
      var cyoyHtml = (r.cyoy !== null && r.cyoy !== undefined) ? fmtSignedHtml(r.cyoy, true) : '<span class="dim">–</span>';
      return '<tr>' +
        '<td><input type="checkbox" class="twin-cmp-cb" data-twin-cmp="' + escHtml(r.c) + '"' + checked + ' style="width:auto;margin:0;cursor:pointer;" title="勾選加入上方並排比較（最多3檔）"></td>' +
        '<td class="mono"><div class="twin-sim-wrap"><div>' + simBadge + ' <b>' + m.sim.toFixed(1) + '%</b></div><div class="twin-sim-track"><span class="twin-sim-fill' + simCls + '" style="width:' + Math.min(100, Math.round(m.sim)) + '%"></span></div><div class="twin-dim-mini">' +
          (m.dims.g !== null ? '<span class="twin-dim-pill">長' + m.dims.g + '</span>' : '') +
          (m.dims.v !== null ? '<span class="twin-dim-pill">估' + m.dims.v + '</span>' : '') +
          '<span class="twin-dim-pill">籌' + m.dims.c + '</span></div></div></td>' +
        '<td class="l"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="' + escHtml(r.c) + '" data-stock-name="' + escHtml(r.n) + '" data-stock-market="' + escHtml(r.m) + '"><b>' + escHtml(r.n) + '</b></a> <span class="mono dim small">' + escHtml(r.c) + '.' + escHtml(r.m) + '</span><div class="small dim">' + escHtml(r.i || "") + '</div></td>' +
        '<td class="mono"><b>' + Number(r.p || 0).toFixed(2) + '</b><div>' + fmtSignedHtml(r.pct, true) + '</div>' + lagSub + '</td>' +
        '<td class="mono">' + (Number(r.tm || 0) / 100).toFixed(2) + '億</td>' +
        '<td class="mono">' + peTxt + ' / ' + pbTxt + '<div class="small dim">殖 ' + dyTxt + '</div></td>' +
        '<td class="mono">' + yoyHtml + '<div class="small dim">累 ' + cyoyHtml + '</div></td>' +
        '<td class="mono">' + fmtSignedHtml(r.f5, false) + ' / ' + fmtSignedHtml(r.t5, false) + '</td>' +
        '<td class="l small">' + escHtml(m.highlights.join("；")) + (m.diffs.length ? '<div style="color:var(--accent-hi);">✦ ' + escHtml(m.diffs.join("；")) + '</div>' : '') + '</td>' +
        '<td class="no-print" style="white-space:nowrap;"><button type="button" class="btn quick-add-btn" data-code="' + escHtml(r.c) + '" data-name="' + escHtml(r.n) + '" data-market="' + escHtml(r.m) + '">＋自選</button> <button type="button" class="btn wl-sort-btn" data-twin-pick="' + escHtml(r.c) + '" title="改以此股作為新標竿重掃">🎯設標竿</button></td>' +
        '</tr>';
    }).join("");
    if (typeof syncAllQuickAddButtons === "function") syncAllQuickAddButtons();
  }

  function initAndRunTwinScanner(forceCode) {
    renderTwinHotAnchorChips();
    if (forceCode) {
      runTwinScanner(forceCode, false);
      return;
    }
    if (twinAnchorCode) {
      runTwinScanner(twinAnchorCode, true);
      return;
    }
    var defaultRow = findCandidateForTwin("2308") || (Array.isArray(ALL_MARKET_CANDIDATES) && ALL_MARKET_CANDIDATES.length ? ALL_MARKET_CANDIDATES[0] : null);
    if (defaultRow) runTwinScanner(defaultRow.c, false);
  }

  var twinInpEl = document.getElementById("twin-anchor-input");
  var twinSugEl = document.getElementById("twin-suggest-menu");
  if (twinInpEl) {
    twinInpEl.addEventListener("input", function() {
      var q = twinInpEl.value.trim();
      if (!twinSugEl) return;
      if (!q || !Array.isArray(ALL_MARKET_CANDIDATES)) { twinSugEl.style.display = "none"; return; }
      var normQ = (typeof normalizeTwSearchTextJs === "function") ? normalizeTwSearchTextJs(q) : q.toLowerCase();
      var qU = q.toUpperCase();
      var hits = ALL_MARKET_CANDIDATES.filter(function(r) {
        var rn = (typeof normalizeTwSearchTextJs === "function") ? normalizeTwSearchTextJs(r.n || "") : String(r.n || "").toLowerCase();
        return String(r.c || "").toUpperCase().indexOf(qU) === 0 || rn.indexOf(normQ) >= 0;
      }).slice(0, 8);
      if (!hits.length) { twinSugEl.style.display = "none"; return; }
      twinSugEl.innerHTML = '<span class="small dim" style="align-self:center;">🔍 點選標竿：</span>' + hits.map(function(r) {
        return '<button type="button" class="wl-suggest-item" data-twin-pick="' + escHtml(r.c) + '"><b>' + escHtml(r.c) + '</b> ' + escHtml(r.n) + ' <span class="small dim">(' + escHtml(r.i || "") + ')</span></button>';
      }).join("");
      twinSugEl.style.display = "flex";
    });
    twinInpEl.addEventListener("keydown", function(e) {
      if (e.key === "Enter") {
        e.preventDefault();
        if (twinSugEl) twinSugEl.style.display = "none";
        runTwinScanner(twinInpEl.value, false);
      }
    });
  }
  var twinScanBtn = document.getElementById("twin-scan-btn");
  if (twinScanBtn) {
    twinScanBtn.addEventListener("click", function() {
      if (twinSugEl) twinSugEl.style.display = "none";
      runTwinScanner(twinInpEl ? twinInpEl.value : "", false);
    });
  }
  var twinFilterBarEl = document.getElementById("twin-filter-bar");
  if (twinFilterBarEl) {
    twinFilterBarEl.addEventListener("change", function() {
      if (twinAnchorCode) runTwinScanner(twinAnchorCode, true);
    });
  }
  var twinClearCmpBtn = document.getElementById("twin-clear-cmp-btn");
  if (twinClearCmpBtn) {
    twinClearCmpBtn.addEventListener("click", function() {
      twinCompareCodes = twinLastMatches.slice(0, 2).map(function(m) { return m.cand.c; });
      runTwinScanner(twinAnchorCode, true);
    });
  }
  var twinPaneEl = document.getElementById("scr-pane-twin");
  if (twinPaneEl) {
    twinPaneEl.addEventListener("click", function(e) {
      var pickBtn = e.target.closest("button[data-twin-pick]");
      if (pickBtn) {
        if (twinSugEl) twinSugEl.style.display = "none";
        runTwinScanner(pickBtn.getAttribute("data-twin-pick"), false);
        return;
      }
    });
    twinPaneEl.addEventListener("change", function(e) {
      var cb = e.target.closest("input[data-twin-cmp]");
      if (!cb) return;
      var code = cb.getAttribute("data-twin-cmp");
      var idx = twinCompareCodes.indexOf(code);
      if (cb.checked) {
        if (idx < 0) {
          if (twinCompareCodes.length >= 3) {
            twinCompareCodes.shift();
          }
          twinCompareCodes.push(code);
        }
      } else if (idx >= 0) {
        twinCompareCodes.splice(idx, 1);
      }
      twinPaneEl.querySelectorAll("input[data-twin-cmp]").forEach(function(el) {
        el.checked = twinCompareCodes.indexOf(el.getAttribute("data-twin-cmp")) >= 0;
      });
      renderTwinCompareBox();
    });
  }
  document.addEventListener("click", function(e) {
    var jmp = e.target.closest("button[data-twin-jump]");
    if (!jmp) return;
    var code = jmp.getAttribute("data-twin-jump");
    switchScreenerMode("twin");
    runTwinScanner(code, false);
    var scrSec = document.getElementById("screener");
    if (scrSec) scrSec.scrollIntoView({ behavior: "smooth" });
  });

  var CS_COND_EVAL = {
    pe_lt_15: function(r) { return r.pe !== null && r.pe > 0 && r.pe < 15; },
    pe_lt_20: function(r) { return r.pe !== null && r.pe > 0 && r.pe < 20; },
    pe_lt_30: function(r) { return r.pe !== null && r.pe > 0 && r.pe < 30; },
    dy_gt_4: function(r) { return r.dy !== null && r.dy >= 4.0; },
    dy_gt_5: function(r) { return r.dy !== null && r.dy >= 5.0; },
    pb_lt_1_5: function(r) { return r.pb !== null && r.pb > 0 && r.pb <= 1.5; },
    yoy_gt_15: function(r) { return r.yoy !== null && r.yoy >= 15.0; },
    yoy_gt_30: function(r) { return r.yoy !== null && r.yoy >= 30.0; },
    cum_yoy_gt_10: function(r) { return r.cyoy !== null && r.cyoy >= 10.0; },
    mom_gt_0: function(r) { return r.mom !== null && r.mom > 0; },
    trust_s3: function(r) { return (r.ts || 0) >= 3; },
    for_s3: function(r) { return (r.fs || 0) >= 3; },
    for_5d_500: function(r) { return (r.f5 || 0) >= 500; },
    trust_5d_200: function(r) { return (r.t5 || 0) >= 200; },
    both_buy: function(r) { return (r.f5 || 0) > 0 && (r.t5 || 0) > 0; },
    whale_50: function(r) { return r.w400 !== null && r.w400 !== undefined && r.w400 >= 50.0; },
    short_ratio_10: function(r) { return r.smr !== null && r.smr !== undefined && r.smr >= 10.0; },
    turn_gt_50: function(r) { return (r.tm || 0) >= 50; },
    turn_gt_200: function(r) { return (r.tm || 0) >= 200; },
    pct_gt_0: function(r) { return (r.pct || 0) > 0; },
    pct_gt_3: function(r) { return (r.pct || 0) >= 3.0; },
    limit_up: function(r) { return !!r.lu; },
    no_alert: function(r) { return !r.rf && !r.disp && !r.not; }
  };

  var CS_PRESETS = {
    value_div: ["pe_lt_15", "dy_gt_5", "turn_gt_50", "no_alert"],
    rev_chips: ["yoy_gt_15", "both_buy", "turn_gt_50", "no_alert"],
    trust_streak: ["trust_s3", "turn_gt_50", "no_alert"],
    foreign_streak: ["for_s3", "turn_gt_50", "no_alert"],
    momentum: ["pct_gt_3", "turn_gt_200", "no_alert"]
  };

  function runCustomScreener() {
    var tb = document.getElementById("cs-result-tbody");
    var sumEl = document.getElementById("cs-result-summary");
    if (!tb || !Array.isArray(ALL_MARKET_CANDIDATES)) return;
    var checksBox = document.getElementById("cs-checks-box");
    var activeKeys = [];
    if (checksBox) {
      checksBox.querySelectorAll('input[type="checkbox"]:checked').forEach(function(cb) { activeKeys.push(cb.value); });
    }
    var logicRadio = document.querySelector('input[name="cs-logic"]:checked');
    var logicMode = logicRadio ? logicRadio.value : "AND";
    var qEl = document.getElementById("cs-search-input");
    var q = qEl ? String(qEl.value || "").trim().toLowerCase() : "";
    var sortEl = document.getElementById("cs-sort-select");
    var sortKey = sortEl ? sortEl.value : "turnover";

    // 若同時勾選「排除處置/注意/紅旗」與其他條件，於 OR 模式下仍保持排雷為硬濾網避免誤混入雷股
    var hardNoAlert = activeKeys.indexOf("no_alert") >= 0;
    var testKeys = activeKeys.filter(function(k) { return k !== "no_alert"; });

    var matched = ALL_MARKET_CANDIDATES.filter(function(r) {
      if (q) {
        var hay = (r.c + " " + r.n + " " + r.i).toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      if (hardNoAlert && !CS_COND_EVAL.no_alert(r)) return false;
      if (!testKeys.length) return true;
      if (logicMode === "OR") {
        return testKeys.some(function(k) { return CS_COND_EVAL[k] && CS_COND_EVAL[k](r); });
      }
      return testKeys.every(function(k) { return CS_COND_EVAL[k] && CS_COND_EVAL[k](r); });
    });

    matched.sort(function(a, b) {
      if (sortKey === "pct_desc") return (b.pct || 0) - (a.pct || 0);
      if (sortKey === "pe_asc") return (a.pe === null ? 9999 : a.pe) - (b.pe === null ? 9999 : b.pe);
      if (sortKey === "dy_desc") return (b.dy === null ? -1 : b.dy) - (a.dy === null ? -1 : a.dy);
      if (sortKey === "yoy_desc") return (b.yoy === null ? -9999 : b.yoy) - (a.yoy === null ? -9999 : a.yoy);
      if (sortKey === "foreign_desc") return (b.f5 || 0) - (a.f5 || 0);
      if (sortKey === "trust_desc") return (b.t5 || 0) - (a.t5 || 0);
      return (b.tm || 0) - (a.tm || 0);
    });

    var shown = matched.slice(0, 80);
    if (sumEl) {
      sumEl.textContent = "全市場 " + ALL_MARKET_CANDIDATES.length.toLocaleString() + " 檔中命中 " + matched.length.toLocaleString() + " 檔（顯示前 " + shown.length + " 檔 · 邏輯 " + logicMode + "）";
    }
    if (!shown.length) {
      tb.innerHTML = '<tr><td colspan="10" class="dim" style="text-align:center;padding:24px;">目前條件組合查無符合股票，請放寬條件或切換為 OR 邏輯。</td></tr>';
      return;
    }
    function renderCustomCandRiskHtml(r) {
      var codeU = String(r.c || "").toUpperCase();
      var tm = Number(r.tm || 0);
      var f5 = Number(r.f5 || 0), t5 = Number(r.t5 || 0), net5 = f5 + t5;
      var pct = Number(r.pct || 0);
      var isLowLiq = (tm < 100);
      var isCyc = (typeof isCyclicalIndustryJs === "function") ? isCyclicalIndustryJs(r.i || "", r.n || "") : false;
      var rLvl2 = "low";
      if (r.disp || r.rf || r.not || pct <= -4.5 || (isLowLiq && net5 < 0) || (r.smr !== null && r.smr >= 25)) rLvl2 = "high";
      else if (isLowLiq || isCyc || Math.abs(pct) >= 5.5 || net5 < 0 || (r.fs || 0) <= -3 || (r.pe !== null && r.pe > 26)) rLvl2 = "medium";
      var pack = (typeof STOCK_SERIES === "object" && STOCK_SERIES && STOCK_SERIES[codeU]) ? STOCK_SERIES[codeU] : null;
      if (pack) {
        var m1 = (pack.tf && pack.tf["1m"]) ? pack.tf["1m"] : null;
        var act = (m1 && m1.action) || pack.action || "觀望";
        var rLvl1 = (m1 && m1.risk_level) || pack.risk_level || "medium";
        var rLvl = (typeof mergeConservativeRiskJs === "function") ? mergeConservativeRiskJs(rLvl1, rLvl2) : rLvl1;
        if (act === "減碼" || act === "避開") {
          rLvl = (typeof mergeConservativeRiskJs === "function") ? mergeConservativeRiskJs(rLvl, act === "避開" ? "high" : "medium") : rLvl;
        }
        var aHtml = (typeof badgeHtmlJs === "function") ? badgeHtmlJs(act) : ('<span class="badge">' + escHtml(act) + '</span>');
        var rHtml = (typeof riskBadgeJs === "function") ? riskBadgeJs(rLvl) : ('<span class="badge">' + escHtml(rLvl) + '</span>');
        var sHtml = (typeof sigBadgesHtmlJs === "function") ? sigBadgesHtmlJs(pack.sig_tags) : "";
        return '<div>' + aHtml + ' ' + rHtml + '</div>' + sHtml;
      }
      var tags = [];
      if (r.disp) tags.push({ key: "3esc", short: "處置股", reason: "官方現行處置股" });
      else if (r.not) tags.push({ key: "3esc", short: "注意股", reason: "官方最新注意股" });
      if (rLvl2 !== "high" && !isLowLiq && pct >= 0 && net5 > 0 && ((f5 > 0 && t5 > 0) || (r.ts || 0) >= 2 || (r.fs || 0) >= 2)) {
        tags.push({ key: "5add", short: "5加", reason: "近5日法人偏多且當日維持強勢" });
      }
      if (rLvl2 !== "high" && pct > 0 && net5 > 0) tags.push({ key: "wkup", short: "周上", reason: "收紅且5日法人淨買超" });
      if (rLvl2 !== "high" && !isLowLiq && r.pe !== null && r.pe > 0 && r.pe <= 22 && r.dy !== null && r.dy >= (isCyc ? 5.0 : 3.5)) {
        tags.push({ key: "long", short: "長投", reason: "估值合理且殖利率達標" });
      }
      if (isLowLiq) tags.push({ key: "lowliq", short: "低量", reason: "日成交額 < 1 億，慎防滑價" });
      if (isCyc) tags.push({ key: "cyc", short: "循環", reason: "景氣循環／入帳型產業" });
      if (net5 < 0 || (r.fs || 0) <= -3) tags.push({ key: "chweak", short: "籌弱", reason: "近5日法人賣超或外資連賣" });
      var rHtml2 = (typeof riskBadgeJs === "function") ? riskBadgeJs(rLvl2) : ('<span class="badge">' + escHtml(rLvl2) + '</span>');
      var sHtml2 = (typeof sigBadgesHtmlJs === "function") ? sigBadgesHtmlJs(tags) : "";
      return '<div>' + rHtml2 + '</div>' + sHtml2;
    }
    tb.innerHTML = shown.map(function(r) {
      var alTag = r.disp ? ' <span class="badge bad">處置</span>' : (r.not ? ' <span class="badge warn">注意</span>' : '');
      var peTxt = r.pe !== null ? Number(r.pe).toFixed(1) : "–";
      var pbTxt = r.pb !== null ? Number(r.pb).toFixed(2) : "–";
      var dyTxt = r.dy !== null ? Number(r.dy).toFixed(1) + "%" : "–";
      var yoyHtml = r.yoy !== null ? fmtSignedHtml(r.yoy, true) : '<span class="dim">–</span>';
      var kBtn = (STOCK_SERIES && STOCK_SERIES[r.c])
        ? ' <button type="button" class="btn" data-jump-split="' + escHtml(r.c) + '" style="padding:3px 8px;font-size:14px;">🖥️K線</button>'
        : '';
      var w400Sub = (r.w400 !== null && r.w400 !== undefined) ? (' · 🐋大戶 ' + Number(r.w400).toFixed(0) + '%') : '';
      var smrSub = (r.smr !== null && r.smr !== undefined && r.smr >= 10) ? (' · 🔥券資比 ' + Number(r.smr).toFixed(1) + '%') : '';
      return '<tr>' +
        '<td class="l"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="' + escHtml(r.c) + '" data-stock-name="' + escHtml(r.n) + '" data-stock-market="' + escHtml(r.m) + '" title="點擊開啟互動 K 線 / MACD 與法人籌碼視窗"><b>' + escHtml(r.n) + '</b></a> <span class="mono dim small">' + escHtml(r.c) + '.' + escHtml(r.m) + '</span>' + alTag +
        '<div class="small dim">' + escHtml(r.i) + w400Sub + smrSub + '</div></td>' +
        '<td class="col-act">' + renderCustomCandRiskHtml(r) + '</td>' +
        '<td class="mono"><b>' + Number(r.p).toFixed(2) + '</b></td>' +
        '<td class="mono">' + fmtSignedHtml(r.pct, true) + '</td>' +
        '<td class="mono dim">' + Math.round(Number(r.tm || 0)).toLocaleString() + '</td>' +
        '<td class="mono">' + peTxt + ' / ' + pbTxt + '</td>' +
        '<td class="mono">' + dyTxt + '</td>' +
        '<td class="mono">' + yoyHtml + '</td>' +
        '<td class="mono">' + fmtSignedHtml(r.f5, false) + ' / ' + fmtSignedHtml(r.t5, false) + '</td>' +
        '<td class="no-print"><button type="button" class="btn quick-add-btn" data-code="' + escHtml(r.c) + '" data-name="' + escHtml(r.n) + '" data-market="' + escHtml(r.m) + '">＋自選</button>' + kBtn + '</td>' +
        '</tr>';
    }).join("");
    if (typeof syncAllQuickAddButtons === "function") syncAllQuickAddButtons();
  }

  var csBoxEl = document.getElementById("cs-checks-box");
  if (csBoxEl) csBoxEl.addEventListener("change", runCustomScreener);
  document.querySelectorAll('input[name="cs-logic"]').forEach(function(rad) { rad.addEventListener("change", runCustomScreener); });
  var csSearchEl = document.getElementById("cs-search-input");
  if (csSearchEl) csSearchEl.addEventListener("input", runCustomScreener);
  var csSortEl = document.getElementById("cs-sort-select");
  if (csSortEl) csSortEl.addEventListener("change", runCustomScreener);

  var csPresetsEl = document.getElementById("cs-preset-btns");
  if (csPresetsEl && csBoxEl) {
    csPresetsEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-cs-preset]");
      if (!b) return;
      var keys = CS_PRESETS[b.getAttribute("data-cs-preset")] || [];
      csBoxEl.querySelectorAll('input[type="checkbox"]').forEach(function(cb) {
        cb.checked = keys.indexOf(cb.value) >= 0;
      });
      var andRad = document.querySelector('input[name="cs-logic"][value="AND"]');
      if (andRad) andRad.checked = true;
      runCustomScreener();
      showToast("已套用策略：" + b.textContent.trim());
    });
  }

  var csResetEl = document.getElementById("cs-reset-btn");
  if (csResetEl && csBoxEl) {
    csResetEl.addEventListener("click", function() {
      csBoxEl.querySelectorAll('input[type="checkbox"]').forEach(function(cb) {
        cb.checked = (cb.value === "no_alert" || cb.value === "turn_gt_50");
      });
      if (csSearchEl) csSearchEl.value = "";
      runCustomScreener();
    });
  }

  document.addEventListener("click", function(e) {
    var jb = e.target.closest("button[data-jump-split]");
    if (!jb) return;
    var code = jb.getAttribute("data-jump-split");
    switchWlView("split", code);
    var ov = document.getElementById("overview");
    if (ov) ov.scrollIntoView({ behavior: "smooth" });
  });

  // ======================== 週期區間切分（短天期交易日 / 週月年日曆回溯） ========================
  function sliceStartByTf(datesArr, totalLen, tfKey, fallbackBars) {
    if (!totalLen) return 0;
    var calMap = {
      "2w": 14, "3w": 21, "4w": 28,
      "1m": 30, "1.5m": 45, "2m": 60,
      "2.5m": 75, "3m": 90, "3.5m": 105,
      "4m": 120, "4.5m": 135, "5m": 150,
      "5.5m": 165, "6m": 180, "6.5m": 195,
      "7m": 210, "8m": 240, "9m": 270,
      "10m": 300, "11m": 330, "1y": 365,
      "13m": 390, "14m": 420
    };
    var calDays = calMap[tfKey];
    if (calDays && Array.isArray(datesArr) && datesArr.length === totalLen) {
      var lastIso = String(datesArr[totalLen - 1] || "").slice(0, 10);
      var endDt = new Date(lastIso + "T00:00:00");
      if (!isNaN(endDt.getTime())) {
        endDt.setDate(endDt.getDate() - calDays);
        var cutIso = endDt.toISOString().slice(0, 10);
        for (var i = 0; i < totalLen; i++) {
          if (String(datesArr[i] || "").slice(0, 10) >= cutIso) return i;
        }
        return 0;
      }
    }
    return Math.max(0, totalLen - Math.max(1, fallbackBars || 22));
  }

  // ======================== 00 區大盤／期貨／匯率／VIX／美債／美元指數 放大互動詳細視窗 ========================
  var mmModalEl = document.getElementById("mkt-detail-modal");
  var mmActiveSym = null;
  var mmTfKey = "1m";
  var mmBarsCount = 22;
  var mmChartStyle = "kline";

  var MKT_REF_LEVELS = {
    "^VIX": [
      { v: 15, label: "15 低恐慌界線", col: "var(--down)" },
      { v: 20, label: "20 警戒線", col: "var(--warn)" },
      { v: 30, label: "30 極度恐慌線", col: "var(--up)" }
    ],
    "^TNX": [
      { v: 4.0, label: "4.0% 中性界線", col: "var(--warn)" },
      { v: 4.5, label: "4.5% 估值壓抑線", col: "var(--up)" }
    ],
    "DX-Y.NYB": [
      { v: 100, label: "100 強弱分界", col: "var(--warn)" },
      { v: 105, label: "105 強勢美元壓力", col: "var(--up)" }
    ]
  };

  function getMarketInsightHtml(sym, item, ma20, pos52) {
    var notes = [];
    if (sym === "^VIX") {
      notes.push("<b>VIX 恐慌指數解讀</b>：&lt;15 代表市場平靜偏多；15～20 為常態區間；20～30 代表波動放大須留意拉回風險；&gt;30 屬極度恐慌（短線易出現急殺與恐慌低點）。目前讀數 <b>" + Number(item.close).toFixed(2) + "</b>（" + escHtml(item.note || "") + "）。");
    } else if (sym === "^TNX") {
      notes.push("<b>美國 10 年期公債殖利率解讀</b>：無風險利率基準；&ge;4.5% 時高本益比成長股／AI 科技股估值易受壓抑，&lt;4.0% 則有利資金回流股市。目前 <b>" + Number(item.close).toFixed(3) + "%</b>（" + escHtml(item.note || "") + "）。");
    } else if (sym === "DX-Y.NYB") {
      notes.push("<b>美元指數 DXY 解讀</b>：衡量美元對一籃子主要貨幣強弱；&ge;105 強勢美元通常伴隨外資保守與台幣貶值壓力，&lt;100 弱勢美元則有利外資回補台股等新興市場。目前 <b>" + Number(item.close).toFixed(2) + "</b>。");
    } else if (sym === "TWD=X") {
      notes.push("<b>美元／台幣匯率解讀</b>：數值上升代表台幣貶值（外資偏向匯出，不利大型權值股，但有利出口電子股匯兌）；數值下降代表台幣升值（外資熱錢流入）。");
    } else if (sym === "TX_position" || sym === "TX_after_market") {
      var fc = (typeof MARKET_FUTURES_CHIPS === "object" && MARKET_FUTURES_CHIPS) ? MARKET_FUTURES_CHIPS : null;
      var fcTxt = fc ? (" ｜ 最新三大法人台指期淨未平倉 (" + escHtml(fc.trade_date || "") + ")：外資 <b>" + Number(fc.foreign_net_oi || 0).toLocaleString() + "</b> 口 (日 " + fmtSignedHtml(fc.foreign_daily_net, false) + ")、投信 <b>" + Number(fc.trust_net_oi || 0).toLocaleString() + "</b> 口、自營 <b>" + Number(fc.dealer_net_oi || 0).toLocaleString() + "</b> 口。") : "";
      notes.push("<b>台指期領先指標解讀</b>：日盤反映台股現貨開盤至收盤情緒，夜盤（15:00～次日 05:00）即時反應歐美股市波動，為隔日台股跳空開盤之最直接風向球。" + fcTxt);
    } else if (sym === "TAIEX" || sym === "TPEX") {
      notes.push("<b>" + escHtml(item.name) + " 解讀</b>：" + (sym === "TAIEX" ? "反映台灣上市大型權值股（台積電、鴻海、聯發科等）整體趨勢" : "反映上櫃中小型成長股與內資主力熱度") + (item.turnover_b ? ("；最新官方成交金額 <b>" + Number(item.turnover_b).toLocaleString() + " 億</b>") : "") + "。");
    } else {
      notes.push("<b>美股期貨風向解讀</b>：小那斯達克 (NQ=F) 與台股科技／半導體連動度最高，小標普 (ES=F) 與小道瓊 (YM=F) 反映美股整體風險情緒。");
    }
    if (ma20 !== null && isFinite(ma20) && ma20 > 0) {
      var above = item.close >= ma20;
      notes.push("均線位置：目前位於月線 (MA20: " + ma20.toFixed(sym === "^TNX" ? 3 : 2) + ") <b>" + (above ? "之上（偏多結構）" : "之下（偏弱整理）") + "</b>，處於近 1 年區間的 <b>" + Math.round(pos52) + "%</b> 水位。");
    }
    return notes.join("<br>");
  }

  function renderMarketDetailModal() {
    if (!mmModalEl || !mmActiveSym || typeof MARKET_INDEX_SERIES !== "object" || !MARKET_INDEX_SERIES || !MARKET_INDEX_SERIES[mmActiveSym]) return;
    var sym = mmActiveSym;
    var item = MARKET_INDEX_SERIES[sym];
    var isTnx = sym === "^TNX";
    var digits = isTnx ? 3 : 2;
    var suffix = isTnx ? "%" : "";

    var allOhlc = Array.isArray(item.ohlc) && item.ohlc.length ? item.ohlc : (Array.isArray(item.sparkline) ? item.sparkline.map(function(v) { return [v, v, v, v]; }) : []);
    var allDates = Array.isArray(item.dates) && item.dates.length === allOhlc.length ? item.dates : allOhlc.map(function(_, i) { return "D" + (i + 1); });
    var allVols = Array.isArray(item.vols) && item.vols.length === allOhlc.length ? item.vols : allOhlc.map(function() { return 0; });
    var allCloses = allOhlc.map(function(b) { return Number(b[3]); });
    var allMacd = (typeof computeMacdSeriesJs === "function") ? computeMacdSeriesJs(allCloses) : [];

    // Header
    var hdrEl = document.getElementById("mm-header-left");
    if (hdrEl) {
      var cls = item.pct_change > 0 ? "up" : (item.pct_change < 0 ? "down" : "");
      var chgSign = item.change > 0 ? "+" : "";
      var noteBadge = item.note ? (' <span class="badge accent">' + escHtml(item.note) + '</span>') : "";
      var turnBadge = item.turnover_b ? (' <span class="badge">成交 ' + Number(item.turnover_b).toLocaleString() + ' 億</span>') : "";
      hdrEl.innerHTML =
        '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
        '<h2 style="margin:0;font-size:21px;">📊 ' + escHtml(item.name) + ' <span class="mono dim small">' + escHtml(sym) + '</span></h2>' +
        '<span class="mono ' + cls + '" style="font-size:21px;font-weight:700;">' + Number(item.close).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits }) + suffix + '</span>' +
        '<span class="mono ' + cls + '">' + chgSign + Number(item.change).toFixed(digits) + ' (' + fmtSignedHtml(item.pct_change, true) + ')</span>' +
        noteBadge + turnBadge +
        '</div>';
    }

    // Active buttons state
    var tfBox = document.getElementById("mm-tf-btns");
    if (tfBox) {
      tfBox.querySelectorAll("button[data-mm-key]").forEach(function(btn) {
        btn.classList.toggle("primary", btn.getAttribute("data-mm-key") === mmTfKey);
      });
    }
    var stBox = document.getElementById("mm-style-btns");
    if (stBox) {
      stBox.querySelectorAll("button[data-mm-style]").forEach(function(btn) {
        btn.classList.toggle("primary", btn.getAttribute("data-mm-style") === mmChartStyle);
      });
    }

    if (!allOhlc.length) return;
    var startIdx = sliceStartByTf(allDates, allOhlc.length, mmTfKey, mmBarsCount);
    var ohlc = allOhlc.slice(startIdx);
    var dates = allDates.slice(startIdx);
    var vols = allVols.slice(startIdx);
    var macd = allMacd.slice(startIdx);

    // Compute rich period + 52W stats
    var refIdx = startIdx > 0 ? (startIdx - 1) : 0;
    var refClose = allOhlc[refIdx][3];
    var curClose = ohlc[ohlc.length - 1][3];
    var perDiff = curClose - refClose;
    var perPct = refClose > 0 ? (perDiff / refClose * 100) : 0;

    var pHi = ohlc[0][1], pLo = ohlc[0][2], pHiDt = dates[0], pLoDt = dates[0];
    ohlc.forEach(function(b, i) {
      if (b[1] > pHi) { pHi = b[1]; pHiDt = dates[i]; }
      if (b[2] < pLo) { pLo = b[2]; pLoDt = dates[i]; }
    });
    var yHi = allOhlc[0][1], yLo = allOhlc[0][2];
    allOhlc.forEach(function(b) { if (b[1] > yHi) yHi = b[1]; if (b[2] < yLo) yLo = b[2]; });
    var pos52 = (yHi > yLo) ? Math.max(0, Math.min(100, (curClose - yLo) / (yHi - yLo) * 100)) : 50;

    var ma5Arr = calcSma(allCloses, 5), ma20Arr = calcSma(allCloses, 20), ma60Arr = calcSma(allCloses, 60);
    var lastMa5 = ma5Arr[ma5Arr.length - 1], lastMa20 = ma20Arr[ma20Arr.length - 1], lastMa60 = ma60Arr[ma60Arr.length - 1];
    var bias20 = (lastMa20 && lastMa20 > 0) ? ((curClose - lastMa20) / lastMa20 * 100) : null;

    function retForKey(k, fb) {
      var si = sliceStartByTf(allDates, allOhlc.length, k, fb);
      var ri = si > 0 ? si - 1 : 0;
      var rc = allOhlc[ri][3];
      return rc > 0 ? ((curClose - rc) / rc * 100) : null;
    }
    var r5d = retForKey("5d", 5), r1m = retForKey("1m", 22), r3m = retForKey("3m", 63), r1y = retForKey("1y", 250);

    var kpiEl = document.getElementById("mm-kpi-strip");
    if (kpiEl) {
      kpiEl.innerHTML =
        '<div class="mm-kpi"><div class="lbl">所選區間漲跌（' + escHtml(dates[0] || "") + ' ~ ' + escHtml(dates[dates.length - 1] || "") + ' · ' + ohlc.length + '日）</div>' +
        '<div class="val mono">' + fmtSignedHtml(perPct, true) + ' <span class="small dim">(' + (perDiff >= 0 ? "+" : "") + perDiff.toFixed(digits) + suffix + ')</span></div></div>' +
        '<div class="mm-kpi"><div class="lbl">區間最高 / 最低</div>' +
        '<div class="val mono"><span class="up">' + pHi.toFixed(digits) + suffix + '</span> / <span class="down">' + pLo.toFixed(digits) + suffix + '</span></div>' +
        '<div class="small mono dim">高 ' + escHtml((pHiDt || "").slice(5)) + ' · 低 ' + escHtml((pLoDt || "").slice(5)) + '</div></div>' +
        '<div class="mm-kpi"><div class="lbl">近 1 年區間水位（' + Math.round(pos52) + '%）</div>' +
        '<div class="small mono" style="display:flex;justify-content:space-between;"><span>低 ' + yLo.toFixed(digits) + suffix + '</span><span>高 ' + yHi.toFixed(digits) + suffix + '</span></div>' +
        '<div class="mm-range-track"><div class="mm-range-fill" style="width:' + pos52.toFixed(1) + '%"></div><div class="mm-range-dot" style="left:' + pos52.toFixed(1) + '%"></div></div></div>' +
        '<div class="mm-kpi"><div class="lbl">均線結構 &amp; 月線乖離</div>' +
        '<div class="small mono">MA5 <b>' + (lastMa5 !== null ? lastMa5.toFixed(digits) : "–") + '</b> · MA20 <b>' + (lastMa20 !== null ? lastMa20.toFixed(digits) : "–") + '</b> · MA60 <b>' + (lastMa60 !== null ? lastMa60.toFixed(digits) : "–") + '</b></div>' +
        '<div class="small mono">距 MA20 乖離：<b>' + fmtSignedHtml(bias20, true) + '</b></div></div>' +
        '<div class="mm-kpi"><div class="lbl">短中長期報酬對照</div>' +
        '<div class="small mono">5日 ' + fmtSignedHtml(r5d, true) + ' ｜ 1月 ' + fmtSignedHtml(r1m, true) + '</div>' +
        '<div class="small mono">3月 ' + fmtSignedHtml(r3m, true) + ' ｜ 1年 ' + fmtSignedHtml(r1y, true) + '</div></div>' +
        '<div class="mm-kpi"><div class="lbl">資料來源與最新日期</div>' +
        '<div class="val mono" style="font-size:15px;">' + escHtml(item.trade_date || dates[dates.length - 1] || "") + '</div>' +
        '<div class="small dim">共載入 ' + allOhlc.length + ' 筆真實日線歷史</div></div>';
    }

    // Main Chart SVG (K-Line or Area Line + MA5/20/60 + Macro Threshold Reference Lines)
    var W = 980, H = 280, padL = 14, padT = 22, padB = 24, axisW = 72;
    var plotW = W - padL - axisW, plotH = H - padT - padB;
    var lo = ohlc[0][2], hi = ohlc[0][1];
    ohlc.forEach(function(b) { if (b[2] < lo) lo = b[2]; if (b[1] > hi) hi = b[1]; });
    var refs = MKT_REF_LEVELS[sym] || [];
    refs.forEach(function(rf) { if (rf.v < lo && (lo - rf.v) < (hi - lo) * 0.6) lo = rf.v; if (rf.v > hi && (rf.v - hi) < (hi - lo) * 0.6) hi = rf.v; });
    var padSpan = Math.max((hi - lo) * 0.1, Math.abs(hi) * 0.004, 1e-4);
    lo -= padSpan; hi += padSpan;
    var span = Math.max(hi - lo, 1e-4);
    var yOf = function(v) { return padT + (1 - (v - lo) / span) * plotH; };
    var step = plotW / ohlc.length;
    var bw = Math.max(2, Math.min(26, step * 0.56));

    var parts = [];
    for (var g = 0; g <= 4; g++) {
      var gv = lo + (span * g / 4), gy = yOf(gv);
      parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + gy.toFixed(1) + '" y2="' + gy.toFixed(1) + '" stroke="var(--border)" stroke-width="1"/>');
      parts.push('<text x="' + (padL + plotW + 6) + '" y="' + (gy + 4).toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + gv.toFixed(digits) + suffix + '</text>');
    }
    // Macro threshold lines (VIX 15/20/30, TNX 4.0/4.5, DXY 100/105)
    refs.forEach(function(rf) {
      if (rf.v >= lo && rf.v <= hi) {
        var ry = yOf(rf.v);
        parts.push('<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + ry.toFixed(1) + '" y2="' + ry.toFixed(1) + '" stroke="' + rf.col + '" stroke-dasharray="4,4" stroke-width="1.2" opacity="0.7"/>');
        parts.push('<text x="' + (padL + 6) + '" y="' + (ry - 4).toFixed(1) + '" fill="' + rf.col + '" font-size="13.5" font-family="var(--font-mono)">' + escHtml(rf.label) + '</text>');
      }
    });

    if (mmChartStyle === "line") {
      var lPts = [];
      for (var li = 0; li < ohlc.length; li++) {
        lPts.push((padL + (li + 0.5) * step).toFixed(1) + "," + yOf(ohlc[li][3]).toFixed(1));
      }
      var lCol = perDiff >= 0 ? "var(--up)" : "var(--down)";
      if (lPts.length >= 2) {
        var areaPoly = (padL + 0.5 * step).toFixed(1) + "," + (H - padB) + " " + lPts.join(" ") + " " + (padL + (ohlc.length - 0.5) * step).toFixed(1) + "," + (H - padB);
        parts.push('<polygon points="' + areaPoly + '" fill="' + lCol + '" fill-opacity="0.16"/>');
        parts.push('<polyline fill="none" stroke="' + lCol + '" stroke-width="2.1" points="' + lPts.join(" ") + '"/>');
      } else if (lPts.length === 1) {
        var lp0 = lPts[0].split(",");
        parts.push('<circle cx="' + lp0[0] + '" cy="' + lp0[1] + '" r="4.5" fill="' + lCol + '"/>');
      }
    } else {
      for (var ci = 0; ci < ohlc.length; ci++) {
        var bar = ohlc[ci], cx = padL + (ci + 0.5) * step;
        var col = bar[3] >= bar[0] ? "var(--up)" : "var(--down)";
        var yTop = yOf(Math.max(bar[0], bar[3])), yBot = yOf(Math.min(bar[0], bar[3]));
        parts.push('<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + yOf(bar[1]).toFixed(1) + '" y2="' + yOf(bar[2]).toFixed(1) + '" stroke="' + col + '" stroke-width="1.3"/>');
        parts.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(2, yBot - yTop).toFixed(1) + '" fill="' + col + '" rx="0.8"/>');
      }
    }

    function drawMmMa(arr, color) {
      var sl = arr.slice(startIdx), pts = [];
      for (var m = 0; m < sl.length; m++) if (sl[m] !== null && isFinite(sl[m])) pts.push((padL + (m + 0.5) * step).toFixed(1) + "," + yOf(sl[m]).toFixed(1));
      if (pts.length >= 2) parts.push('<polyline fill="none" stroke="' + color + '" stroke-width="1.35" points="' + pts.join(" ") + '"/>');
    }
    drawMmMa(ma5Arr, "#38bdf8"); drawMmMa(ma20Arr, "#fbbf24"); drawMmMa(ma60Arr, "#c084fc");
    parts.push('<text x="' + padL + '" y="' + (padT - 6) + '" font-size="13.5" font-family="var(--font-mono)" fill="#38bdf8">MA5</text>');
    parts.push('<text x="' + (padL + 36) + '" y="' + (padT - 6) + '" font-size="13.5" font-family="var(--font-mono)" fill="#fbbf24">MA20</text>');
    parts.push('<text x="' + (padL + 78) + '" y="' + (padT - 6) + '" font-size="13.5" font-family="var(--font-mono)" fill="#c084fc">MA60</text>');

    var tickN = Math.min(6, dates.length);
    for (var t = 0; t < tickN; t++) {
      var ti = tickN === 1 ? 0 : Math.floor(t * (dates.length - 1) / (tickN - 1));
      var tx = padL + (ti + 0.5) * step;
      parts.push('<text x="' + Math.min(padL + plotW - 56, Math.max(padL, tx - 24)).toFixed(1) + '" y="' + (H - 5) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">' + escHtml((dates[ti] || "").slice(5)) + '</text>');
    }
    parts.push('<line id="mm-cross-k" x1="-10" x2="-10" y1="' + padT + '" y2="' + (H - padB) + '" stroke="var(--accent-hi)" stroke-dasharray="3,3" stroke-width="1" style="display:none;"/>');
    parts.push('<rect id="mm-hit-k" x="' + padL + '" y="' + padT + '" width="' + plotW + '" height="' + plotH + '" fill="transparent" style="cursor:crosshair;"/>');
    var mainStage = document.getElementById("mm-main-stage");
    if (mainStage) mainStage.innerHTML = '<svg id="mm-k-svg" viewBox="0 0 ' + W + ' ' + H + '">' + parts.join("") + '</svg>';

    // Optional Volume / Turnover sub-chart
    var volStage = document.getElementById("mm-vol-stage");
    var maxV = Math.max.apply(null, vols.map(function(x) { return Number(x) || 0; })) || 0;
    var volUnit = (sym === "TAIEX" || sym === "TPEX") ? "億" : "口";
    if (volStage) {
      if (maxV > 0) {
        var vH = 84, vPadT = 16, vPadB = 10, vPlotH = vH - vPadT - vPadB;
        var vs = [];
        for (var vi = 0; vi < vols.length; vi++) {
          var vx = padL + (vi + 0.5) * step;
          var vh = Math.max(1.5, ((Number(vols[vi]) || 0) / maxV) * vPlotH);
          var vcol = ohlc[vi][3] >= ohlc[vi][0] ? "var(--up)" : "var(--down)";
          vs.push('<rect x="' + (vx - bw / 2).toFixed(1) + '" y="' + (vH - vPadB - vh).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + vh.toFixed(1) + '" fill="' + vcol + '" fill-opacity="0.65" rx="0.5"/>');
        }
        vs.push('<line id="mm-cross-v" x1="-10" x2="-10" y1="' + vPadT + '" y2="' + (vH - vPadB) + '" stroke="var(--accent-hi)" stroke-dasharray="3,3" stroke-width="1" style="display:none;"/>');
        vs.push('<rect id="mm-hit-v" x="' + padL + '" y="' + vPadT + '" width="' + plotW + '" height="' + vPlotH + '" fill="transparent" style="cursor:crosshair;"/>');
        volStage.innerHTML = '<div class="split-sub-card"><div class="small mono" style="margin-bottom:2px;">成交量能 · 最新 <b>' + Number(vols[vols.length - 1] || 0).toLocaleString() + ' ' + volUnit + '</b></div><svg id="mm-v-svg" viewBox="0 0 ' + W + ' ' + vH + '">' + vs.join("") + '</svg></div>';
      } else {
        volStage.innerHTML = "";
      }
    }

    // Dedicated MACD sub-chart
    var mcStage = document.getElementById("mm-macd-stage");
    if (mcStage && macd.length) {
      var mH = 135, mPadT = 18, mPadB = 20, mPlotH = mH - mPadT - mPadB;
      var mMax = 0;
      macd.forEach(function(b) { mMax = Math.max(mMax, Math.abs(b[0]), Math.abs(b[1]), Math.abs(b[2])); });
      if (mMax <= 1e-6) mMax = 1;
      var midM = mPadT + mPlotH / 2, halfM = mPlotH / 2;
      var ms = [
        '<line x1="' + padL + '" x2="' + (padL + plotW) + '" y1="' + midM.toFixed(1) + '" y2="' + midM.toFixed(1) + '" stroke="rgba(255,255,255,0.22)" stroke-width="1"/>',
        '<text x="' + (padL + plotW + 6) + '" y="' + (mPadT + 9) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">+' + mMax.toFixed(2) + '</text>',
        '<text x="' + (padL + plotW + 6) + '" y="' + (midM + 4).toFixed(1) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">0.00</text>',
        '<text x="' + (padL + plotW + 6) + '" y="' + (mH - mPadB) + '" fill="var(--muted)" font-size="13.5" font-family="var(--font-mono)">-' + mMax.toFixed(2) + '</text>'
      ];
      var dPts = [], sPts = [];
      for (var mi = 0; mi < macd.length; mi++) {
        var mx = padL + (mi + 0.5) * step, hv = macd[mi][2];
        var mh = Math.max(2, (Math.abs(hv) / mMax) * halfM);
        ms.push('<rect x="' + (mx - bw / 2).toFixed(1) + '" y="' + (hv >= 0 ? midM - mh : midM).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + mh.toFixed(1) + '" fill="' + (hv >= 0 ? "var(--up)" : "var(--down)") + '" fill-opacity="0.78" rx="0.6"/>');
        dPts.push(mx.toFixed(1) + "," + (midM - (macd[mi][0] / mMax) * halfM).toFixed(1));
        sPts.push(mx.toFixed(1) + "," + (midM - (macd[mi][1] / mMax) * halfM).toFixed(1));
      }
      if (dPts.length >= 2) {
        ms.push('<polyline fill="none" stroke="#60a5fa" stroke-width="1.6" points="' + dPts.join(" ") + '"/>');
        ms.push('<polyline fill="none" stroke="#fbbf24" stroke-width="1.4" points="' + sPts.join(" ") + '"/>');
      } else if (dPts.length === 1) {
        var dp1 = dPts[0].split(","), sp1 = sPts[0].split(",");
        ms.push('<circle cx="' + dp1[0] + '" cy="' + dp1[1] + '" r="4" fill="#60a5fa"/>');
        ms.push('<circle cx="' + sp1[0] + '" cy="' + sp1[1] + '" r="4" fill="#fbbf24"/>');
      }
      ms.push('<line id="mm-cross-m" x1="-10" x2="-10" y1="' + mPadT + '" y2="' + (mH - mPadB) + '" stroke="var(--accent-hi)" stroke-dasharray="3,3" stroke-width="1" style="display:none;"/>');
      ms.push('<rect id="mm-hit-m" x="' + padL + '" y="' + mPadT + '" width="' + plotW + '" height="' + mPlotH + '" fill="transparent" style="cursor:crosshair;"/>');
      var lastM = macd[macd.length - 1];
      mcStage.innerHTML = '<div class="split-sub-card"><div class="small mono" style="margin-bottom:3px;">📈 MACD (12, 26, 9) · <span style="color:#60a5fa;">DIF ' + Number(lastM[0]).toFixed(2) + '</span> · <span style="color:#fbbf24;">DEA ' + Number(lastM[1]).toFixed(2) + '</span> · 柱狀 <b class="' + (lastM[2] >= 0 ? "up" : "down") + '">' + (lastM[2] >= 0 ? "+" : "") + Number(lastM[2]).toFixed(2) + '</b></div><svg id="mm-m-svg" viewBox="0 0 ' + W + ' ' + mH + '">' + ms.join("") + '</svg></div>';
    }

    var hoverBar = document.getElementById("mm-hover-bar");
    function updateMmHover(idx) {
      if (idx < 0 || idx >= ohlc.length) return;
      var b = ohlc[idx], dt = dates[idx] || "", vVal = Number(vols[idx] || 0);
      var prevC = idx > 0 ? ohlc[idx - 1][3] : (startIdx > 0 ? allOhlc[startIdx - 1][3] : b[0]);
      var dChg = b[3] - prevC;
      var dPct = prevC > 0 ? (dChg / prevC * 100) : 0;
      var mc = macd[idx];
      var vStr = maxV > 0 ? (" ｜ 量 " + vVal.toLocaleString() + " " + volUnit) : "";
      var mStr = mc ? (' ｜ <span style="color:#60a5fa;">DIF ' + Number(mc[0]).toFixed(2) + '</span> / <span style="color:#fbbf24;">DEA ' + Number(mc[1]).toFixed(2) + '</span> / 柱 <b class="' + (mc[2] >= 0 ? "up" : "down") + '">' + (mc[2] >= 0 ? "+" : "") + Number(mc[2]).toFixed(2) + '</b>') : "";
      if (hoverBar) {
        hoverBar.innerHTML = '<b>' + escHtml(dt) + '</b> ｜ 開 ' + b[0].toFixed(digits) + suffix + ' 高 ' + b[1].toFixed(digits) + suffix + ' 低 ' + b[2].toFixed(digits) + suffix + ' 收 <b>' + b[3].toFixed(digits) + suffix + '</b> (' + fmtSignedHtml(dPct, true) + ')' + vStr + mStr;
      }
      var cx = (padL + (idx + 0.5) * step).toFixed(1);
      ["mm-cross-k", "mm-cross-v", "mm-cross-m"].forEach(function(cid) {
        var el = document.getElementById(cid);
        if (el) { el.setAttribute("x1", cx); el.setAttribute("x2", cx); el.style.display = ""; }
      });
    }
    updateMmHover(ohlc.length - 1);
    [["mm-hit-k", "mm-k-svg"], ["mm-hit-v", "mm-v-svg"], ["mm-hit-m", "mm-m-svg"]].forEach(function(pair) {
      var hEl = document.getElementById(pair[0]), rSvg = document.getElementById(pair[1]);
      if (hEl && rSvg) {
        hEl.addEventListener("mousemove", function(ev) {
          var rect = rSvg.getBoundingClientRect();
          var relX = ((ev.clientX - rect.left) / rect.width) * W - padL;
          updateMmHover(Math.max(0, Math.min(ohlc.length - 1, Math.floor(relX / step))));
        });
      }
    });

    var insEl = document.getElementById("mm-insight-box");
    if (insEl) insEl.innerHTML = getMarketInsightHtml(sym, item, lastMa20, pos52);
  }

  function openMarketDetailModal(sym) {
    if (!mmModalEl || typeof MARKET_INDEX_SERIES !== "object" || !MARKET_INDEX_SERIES || !MARKET_INDEX_SERIES[sym]) return;
    mmActiveSym = sym;
    mmTfKey = "1m";
    mmBarsCount = 22;
    mmChartStyle = (sym === "^VIX" || sym === "^TNX" || sym === "DX-Y.NYB" || sym === "TWD=X") ? "line" : "kline";
    mmModalEl.classList.add("open");
    renderMarketDetailModal();
  }

  var closeMmBtn = document.getElementById("close-mm-btn");
  if (closeMmBtn && mmModalEl) closeMmBtn.addEventListener("click", function() { mmModalEl.classList.remove("open"); });
  if (mmModalEl) mmModalEl.addEventListener("click", function(e) { if (e.target === mmModalEl) mmModalEl.classList.remove("open"); });
  var mmTfEl = document.getElementById("mm-tf-btns");
  if (mmTfEl) {
    mmTfEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-mm-key]");
      if (!b) return;
      mmTfKey = b.getAttribute("data-mm-key") || "1m";
      mmBarsCount = parseInt(b.getAttribute("data-mm-bars"), 10) || 22;
      renderMarketDetailModal();
    });
  }
  var mmStyleEl = document.getElementById("mm-style-btns");
  if (mmStyleEl) {
    mmStyleEl.addEventListener("click", function(e) {
      var b = e.target.closest("button[data-mm-style]");
      if (!b) return;
      mmChartStyle = b.getAttribute("data-mm-style") || "kline";
      renderMarketDetailModal();
    });
  }
  document.addEventListener("click", function(e) {
    var gateBtn = e.target.closest("button[data-gate-open]");
    if (gateBtn) {
      var gm = document.getElementById("mkt-gate-modal");
      var key = gateBtn.getAttribute("data-gate-open");
      if (gm && key) {
        gm.querySelectorAll("button[data-gate-tab]").forEach(function(tb) {
          tb.classList.toggle("primary", tb.getAttribute("data-gate-tab") === key);
        });
        gm.querySelectorAll(".mkt-gate-pane[data-gate-pane]").forEach(function(pn) {
          pn.classList.toggle("active", pn.getAttribute("data-gate-pane") === key);
        });
        gm.classList.add("open");
      }
      return;
    }
    var gateTab = e.target.closest("#mkt-gate-modal-tabs button[data-gate-tab]");
    if (gateTab) {
      var gm2 = document.getElementById("mkt-gate-modal");
      var k2 = gateTab.getAttribute("data-gate-tab");
      if (gm2 && k2) {
        gm2.querySelectorAll("button[data-gate-tab]").forEach(function(tb) {
          tb.classList.toggle("primary", tb.getAttribute("data-gate-tab") === k2);
        });
        gm2.querySelectorAll(".mkt-gate-pane[data-gate-pane]").forEach(function(pn) {
          pn.classList.toggle("active", pn.getAttribute("data-gate-pane") === k2);
        });
      }
      return;
    }
    if (e.target.closest("#close-mkt-gate-btn")) {
      var gm3 = document.getElementById("mkt-gate-modal");
      if (gm3) gm3.classList.remove("open");
      return;
    }
    if (e.target && e.target.id === "mkt-gate-modal") {
      e.target.classList.remove("open");
      return;
    }
    var card = e.target.closest(".mkt-card[data-mkt-sym]");
    if (!card) return;
    openMarketDetailModal(card.getAttribute("data-mkt-sym"));
  });
  document.addEventListener("keydown", function(e) {
    if (e.key === "Escape") {
      if (mmModalEl && mmModalEl.classList.contains("open")) mmModalEl.classList.remove("open");
      var gmEsc = document.getElementById("mkt-gate-modal");
      if (gmEsc && gmEsc.classList.contains("open")) gmEsc.classList.remove("open");
    }
  });
"""
