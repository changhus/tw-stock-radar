from __future__ import annotations
import datetime
import html
import json
import math
import os
from pathlib import Path
from typing import Optional
from radar.engines.chart_analytics import (
    compute_chip_heat_zones,
    compute_six_axis_radar_and_lights,
    compute_volume_energy_20d,
)
from radar.engines.scoring import compute_constitution_signals, compute_sector_concentration
from radar.engines.screener import SCREENER_THEME_ORDER, classify_screener_themes
from radar.engines.time_machine import build_stock_time_machine_pack
from radar.fetchers.registry import BUILTIN_FALLBACK_REGISTRY, infer_security_type
from radar.reporters.portfolio_m5 import (
    PORTFOLIO_M5_CSS,
    PORTFOLIO_M5_JS,
    render_m5_pnl_calendar_box,
    render_m5_portfolio_pro_controls,
)
from radar.reporters.pro_views import (
    PRO_VIEWS_CSS,
    PRO_VIEWS_JS,
    _render_sparkline_svg,
    render_bottom_ticker_bar,
    render_chart_detail_modal,
    render_cloud_status_and_timestamps_bar,
    render_market_dashboard_section,
    render_market_detail_modal,
    render_screener_pro_mode_tabs_and_panes,
    render_tf_buttons_html,
    render_watchlist_view_switcher_and_panes,
)
from radar.reporters.pro_workbench import PRO_WORKBENCH_CSS, PRO_WORKBENCH_JS
from radar.schemas import (
    BacktestReport,
    BladeFormationType,
    BLADE_COLORS,
    BoboCaoTag,
    DividendRecord,
    GlobalMarketQuote,
    HoldingLot,
    MarketDashboardData,
    MarketScreenerResult,
    PortfolioSummary,
    RealizedTrade,
    StockReportRecord,
    TechSnapshot60m,
    WatchlistItem,
)


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _js_json(val: object) -> str:
    return (
        json.dumps(val, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _fmt_pct(val: Optional[float], digits: int = 2) -> str:
    if val is None:
        return '<span class="dim">–</span>'
    cls = "up" if val > 0 else ("down" if val < 0 else "")
    sign = "+" if val > 0 else ""
    return f'<span class="{cls}">{sign}{val:.{digits}f}%</span>'


def _short_industry_label(raw_ind: str, code: str = "") -> str:
    """精簡官方產業／ETF 類別標籤（專供 01 看盤室「標的 / 類股量能」顯示）。"""
    c = (code or "").strip().upper()
    if c.startswith("00"):
        return "債券ETF" if c.endswith("B") else "ETF"
    s = (raw_ind or "").strip()
    mapping = {
        "電腦及週邊設備業": "電腦週邊",
        "電腦及週邊設備": "電腦週邊",
        "電子零組件業": "電子零組件",
        "半導體業": "半導體",
        "金融保險業": "金融保險",
        "通信網路業": "通信網路",
        "生技醫療業": "生技醫療",
        "其他電子業": "其他電子",
        "電子通路業": "電子通路",
        "資訊服務業": "資訊服務",
        "光電業": "光電",
        "航運業": "航運",
        "鋼鐵工業": "鋼鐵",
        "塑膠工業": "塑膠",
        "化學工業": "化學",
        "汽車工業": "汽車",
        "水泥工業": "水泥",
        "食品工業": "食品",
        "橡膠工業": "橡膠",
        "造紙工業": "造紙",
        "紡織纖維": "紡織",
        "油電燃氣業": "油電燃氣",
        "文化創意業": "文創",
        "其他業": "其他",
    }
    if s in mapping:
        return mapping[s]
    if s.endswith("工業") and len(s) > 3:
        s = s[:-2]
    elif s.endswith("業") and len(s) > 2:
        s = s[:-1]
    return s or "個股"


def _render_scr_theme_industry_html(theme_tags: list[str], industry: str, code: str = "") -> str:
    """02 區題材與官方產業去重複呈現：避免出現「半導體 ＋ 半導體業」重複顯示。"""
    short_ind = _short_industry_label(industry, code)
    has_real_ind = bool(short_ind and short_ind not in ("其他", "個股"))
    clean_tags: list[str] = []
    for raw_t in theme_tags or []:
        t = str(raw_t or "").strip()
        if not t:
            continue
        if t == "其他" and has_real_ind:
            continue
        if any(t == ex or (len(t) >= 2 and (t in ex or ex in t)) for ex in clean_tags):
            continue
        clean_tags.append(t)
    if not clean_tags:
        clean_tags = [short_ind if has_real_ind else "其他"]
    shown = clean_tags[:2]
    tip_ind = (industry or short_ind or "").strip()
    badges_html = " ".join(
        f'<span class="badge accent" title="官方產業：{_esc(tip_ind)}">{_esc(t)}</span>'
        for t in shown
    )
    ind_covered = (not has_real_ind) or any(
        short_ind == t or (len(short_ind) >= 2 and (short_ind in t or t in short_ind))
        for t in shown
    )
    sub_html = "" if ind_covered else f'<div class="dim scr-ind-sub" title="{_esc(tip_ind)}">{_esc(short_ind)}</div>'
    return f'<div class="scr-cat-wrap">{badges_html}{sub_html}</div>'


def _compact_scr_reason_label(reason: str) -> str:
    """精簡 02 區篩選依據單項文字，避免把旁邊欄位已顯示的長串張數重複擠成直條。"""
    s = str(reason or "").strip()
    if not s:
        return ""
    s = s.replace("月營收YoY ", "營收").replace("月營收YoY", "營收").replace("累計營收", "累計")
    if "(" in s and "張)" in s:
        s = s.split("(", 1)[0].strip()
    return s


def _render_scr_reasons_html(reasons: list[str]) -> str:
    """將 02 區篩選依據以精簡橫向膠囊呈現，完整說明保留於滑鼠懸停 title。"""
    full_tip = "；".join(str(x) for x in (reasons or []) if x)
    chips: list[str] = []
    for item in reasons or []:
        short_r = _compact_scr_reason_label(item)
        if not short_r:
            continue
        tone = (
            " warn"
            if any(k in short_r for k in ("淨賣", "賣超", "對作", "破線", "技弱", "連跌"))
            else (" ok" if ("同買" in short_r or "主買" in short_r) else "")
        )
        chips.append(f'<span class="scr-r-chip{tone}">{_esc(short_r)}</span>')
    if not chips:
        return '<span class="dim">–</span>'
    return f'<div class="scr-reason-chips" title="{_esc(full_tip)}">{"".join(chips)}</div>'


def _render_wl_target_meta_html(
    code: str,
    industry: str,
    vol_lots: Optional[int],
    vol_ma5_lots: Optional[int],
    today_pct: Optional[float],
) -> str:
    """產出 01 標的名稱下方的「股票類別 ＋ 依今日漲跌著色之成交張數短桿」。"""
    cat_lbl = _short_industry_label(industry, code)
    vl = max(0, int(vol_lots or 0))
    vma5 = max(0, int(vol_ma5_lots or 0))
    pct = float(today_pct) if today_pct is not None else 0.0
    tone = "up" if pct > 0 else ("down" if pct < 0 else "flat")
    if vl >= 10000:
        vol_txt = f"{vl / 10000:.1f}萬張"
    elif vl > 0:
        vol_txt = f"{vl:,}張"
    else:
        vol_txt = "–"
    if vl > 0 and vma5 > 0:
        vr = vl / vma5
        bar_pct = min(100, max(12, int(round(vr * 45.0))))
        vol_tip = f"今日成交 {vl:,} 張｜5日均量 {vma5:,} 張（量比 {vr:.2f}x）｜配色依今日漲跌（紅漲／綠跌／灰平）"
    elif vl > 0:
        bar_pct = min(100, max(14, int(round(math.log10(vl + 1.0) * 22.0))))
        vol_tip = f"今日成交 {vl:,} 張｜配色依今日漲跌（紅漲／綠跌／灰平）"
    else:
        bar_pct = 0
        vol_tip = "尚無今日成交量資料"
    return (
        f'<div class="wl-meta-row">'
        f'<span class="wl-cat-tag" title="股票類別：{_esc(industry or cat_lbl)}">{_esc(cat_lbl)}</span>'
        f'<span class="wl-vol-chip {tone}" title="{_esc(vol_tip)}">'
        f'<span class="wl-vol-track"><span class="wl-vol-fill {tone}" style="width:{bar_pct}%"></span></span>'
        f'<span class="wl-vol-txt mono {tone}">{_esc(vol_txt)}</span>'
        f'</span></div>'
    )


def _render_scr_target_meta_html(
    code: str,
    theme_tags: list[str],
    industry: str,
    turnover_m: float,
    volume_lots: int,
    pct_change: Optional[float],
    is_inst_liquid: bool = False,
) -> str:
    """產出 02 標的名稱下方與 01 完全一致之「類別標籤 ＋ 依今日漲跌著色之成交額短桿」。"""
    short_ind = _short_industry_label(industry, code)
    has_real_ind = bool(short_ind and short_ind not in ("其他", "個股"))
    primary_lbl = short_ind
    for raw_t in (theme_tags or []):
        t = str(raw_t or "").strip()
        if t and not (t == "其他" and has_real_ind):
            primary_lbl = t
            break
    if not primary_lbl:
        primary_lbl = "其他"
    tm = max(0.0, float(turnover_m or 0.0))
    tm_b = tm / 100.0
    vl = max(0, int(volume_lots or 0))
    pct = float(pct_change) if pct_change is not None else 0.0
    tone = "up" if pct > 0 else ("down" if pct < 0 else "flat")
    bar_pct = min(100, max(12, int(round(math.log10(tm + 1.0) * 25.0)))) if tm > 0 else 0
    tm_txt = f"{tm_b:.2f}億" if tm > 0 else "–"
    tm_flag = (
        ' <span class="badge sig-lowliq" style="padding:0 4px;font-size:16px;">低量</span>'
        if (tm < 100.0 and vl < 1000)
        else ""
    )
    liq_note = "機構主流流動性" if (is_inst_liquid or tm >= 500.0 or vl >= 5000) else "一般流動性"
    vol_tip = f"日成交額 {tm_b:.2f} 億（約 {vl:,} 張）｜{liq_note}｜配色依今日漲跌（紅漲／綠跌／灰平）"
    return (
        f'<div class="wl-meta-row">'
        f'<span class="wl-cat-tag" title="官方產業：{_esc(industry or primary_lbl)}">{_esc(primary_lbl)}</span>'
        f'<span class="wl-vol-chip {tone}" title="{_esc(vol_tip)}">'
        f'<span class="wl-vol-track"><span class="wl-vol-fill {tone}" style="width:{bar_pct}%"></span></span>'
        f'<span class="wl-vol-txt mono {tone}">{_esc(tm_txt)}</span>{tm_flag}'
        f'</span></div>'
    )


def _calc_streak_from_vals(vals: list[int]) -> int:
    """從依日期遞增排列的淨買賣超陣列計算最新連買（正）或連賣（負）日數。"""
    if not vals:
        return 0
    last = int(vals[-1] or 0)
    if last == 0:
        return 0
    sign = 1 if last > 0 else -1
    cnt = 0
    for v in reversed(vals):
        iv = int(v or 0)
        if (sign > 0 and iv > 0) or (sign < 0 and iv < 0):
            cnt += 1
        else:
            break
    return cnt * sign


def _fmt_streak_lbl(prefix: str, streak: int) -> str:
    if streak > 0:
        return f"{prefix}連買{streak}日"
    if streak < 0:
        return f"{prefix}連賣{abs(streak)}日"
    return f"{prefix}連0日"


def _fmt_lots_comma(val: Optional[int]) -> str:
    if val is None:
        return '<span class="dim">–</span>'
    iv = int(val)
    cls = "up" if iv > 0 else ("down" if iv < 0 else "dim")
    txt = f"{iv:+,d}" if iv != 0 else "0"
    return f'<span class="{cls}">{txt}</span>'


def _render_stock_chips_panel_html(code: str, chips: Optional[object]) -> str:
    """產出個股「三大法人籌碼動向」零重複整合卡：
    頂部精簡連買賣狀態列 ＋ 上下兩段免橫捲緊湊矩陣（1~10日 / 11~20日 外資・投信・自營商・合計累計）＋ 可展開逐日單日明細。
    """
    if chips is None:
        return '<div class="small dim">查無近期三大法人資料</div>'
    daily = list(getattr(chips, "daily_records", None) or [])
    daily_sorted = sorted(daily, key=lambda d: str(getattr(d, "date", "") or ""))
    n_avail = len(daily_sorted)

    def _agg(days: int) -> Optional[tuple[int, int, int, int]]:
        if n_avail >= 1:
            if days > n_avail:
                return None
            sub = daily_sorted[-days:]
            return (
                sum(int(getattr(d, "foreign_lots", 0) or 0) for d in sub),
                sum(int(getattr(d, "trust_lots", 0) or 0) for d in sub),
                sum(int(getattr(d, "dealer_lots", 0) or 0) for d in sub),
                sum(int(getattr(d, "total_lots", 0) or 0) for d in sub),
            )
        if days == 1:
            return (
                int(getattr(chips, "foreign_1d_lots", 0) or 0),
                int(getattr(chips, "trust_1d_lots", 0) or 0),
                int(getattr(chips, "dealer_1d_lots", 0) or 0),
                int(getattr(chips, "total_1d_lots", 0) or 0),
            )
        if days == 5:
            return (
                int(getattr(chips, "foreign_5d_lots", 0) or 0),
                int(getattr(chips, "trust_5d_lots", 0) or 0),
                int(getattr(chips, "dealer_5d_lots", 0) or 0),
                int(getattr(chips, "total_5d_lots", 0) or 0),
            )
        return None

    f_st = int(getattr(chips, "foreign_streak_days", 0) or 0)
    t_st = int(getattr(chips, "trust_streak_days", 0) or 0)
    d_st = _calc_streak_from_vals([int(getattr(x, "dealer_lots", 0) or 0) for x in daily_sorted])
    tot_st = _calc_streak_from_vals([int(getattr(x, "total_lots", 0) or 0) for x in daily_sorted])

    def _st_pill(prefix: str, st: int) -> str:
        cls = "up-soft" if st > 0 else ("down-soft" if st < 0 else "")
        return f'<span class="sc-st-pill {cls}">{_fmt_streak_lbl(prefix, st)}</span>'

    streak_strip = (
        '<div class="sc-chips-streak-bar">'
        f'{_st_pill("合計", tot_st)}{_st_pill("外資", f_st)}{_st_pill("投信", t_st)}{_st_pill("自營", d_st)}'
        '<span class="sc-chips-unit dim">單位：張（近 N 日累計）</span>'
        '</div>'
    )

    def _build_tier_table(day_nums: list[int], hi_days: set[int]) -> str:
        ths = "".join(
            f'<th class="{"sc-ch-hi" if d in hi_days else ""}">{"20日(月)" if d == 20 else f"{d}日"}</th>'
            for d in day_nums
        )
        agg_cols = [(d, _agg(d)) for d in day_nums]
        rows_def = [("外資", 0, False), ("投信", 1, False), ("自營商", 2, False), ("合計", 3, True)]
        body_rows: list[str] = []
        for r_lbl, r_idx, is_tot in rows_def:
            tds: list[str] = []
            for d, vals in agg_cols:
                hi_cls = " sc-ch-hi" if d in hi_days else ""
                if vals is None:
                    tds.append(f'<td class="mono dim{hi_cls}">–</td>')
                else:
                    cell_h = _fmt_lots_comma(vals[r_idx])
                    tds.append(f'<td class="mono{hi_cls}">{"<b>" + cell_h + "</b>" if is_tot else cell_h}</td>')
            tr_cls = ' class="sc-ch-tot-row"' if is_tot else ""
            body_rows.append(
                f'<tr{tr_cls}><td class="l sc-ch-row-lbl">{"<b>" + r_lbl + "</b>" if is_tot else r_lbl}</td>{"".join(tds)}</tr>'
            )
        return (
            '<div class="sc-chips-tier">'
            '<table class="sc-chips-matrix">'
            f'<thead><tr><th class="l sc-ch-row-lbl">法人</th>{ths}</tr></thead>'
            f'<tbody>{"".join(body_rows)}</tbody>'
            '</table></div>'
        )

    tier_1 = _build_tier_table(list(range(1, 11)), {1, 5})
    tier_2 = _build_tier_table(list(range(11, 21)), {20})

    daily_20 = list(reversed(daily_sorted[-20:])) if daily_sorted else []
    if daily_20:
        d_rows = "".join(
            f'<tr>'
            f'<td class="l mono">{_esc(str(getattr(d, "date", "") or ""))}</td>'
            f'<td class="mono">{_fmt_lots_comma(int(getattr(d, "foreign_lots", 0) or 0))}</td>'
            f'<td class="mono">{_fmt_lots_comma(int(getattr(d, "trust_lots", 0) or 0))}</td>'
            f'<td class="mono">{_fmt_lots_comma(int(getattr(d, "dealer_lots", 0) or 0))}</td>'
            f'<td class="mono"><b>{_fmt_lots_comma(int(getattr(d, "total_lots", 0) or 0))}</b></td>'
            f'</tr>'
            for d in daily_20
        )
        daily_details_html = (
            f'<details class="sc-chips-daily-det">'
            f'<summary>展開近 {len(daily_20)} 個交易日逐日單日明細</summary>'
            f'<div class="scroll sc-chips-daily-scroll">'
            f'<table class="sc-chips-daily-tbl">'
            f'<thead><tr><th class="l">日期</th><th>外資(張)</th><th>投信(張)</th><th>自營商(張)</th><th>三大法人合計</th></tr></thead>'
            f'<tbody>{d_rows}</tbody></table></div></details>'
        )
    else:
        daily_details_html = ""

    return (
        f'<div class="sc-chips-panel" data-sc-chips-code="{_esc(code)}">'
        f'{streak_strip}'
        f'{tier_1}'
        f'{tier_2}'
        f'{daily_details_html}'
        f'</div>'
    )


def _fmt_lots(val: Optional[int]) -> str:
    if val is None:
        return '<span class="dim">–</span>'
    cls = "up" if val > 0 else ("down" if val < 0 else "")
    return f'<span class="{cls}">{val:+d}</span>'


def _fmt_ntd_pnl(val: Optional[int]) -> str:
    if val is None:
        return '<span class="dim">–</span>'
    cls = "up" if val > 0 else ("down" if val < 0 else "")
    return f'<span class="{cls}">{val:+,}</span>'


def _render_mini_kline_svg(bars: list[list[float]]) -> str:
    if not bars:
        return '<span class="dim">–</span>'
    lo = min(b[2] for b in bars)
    hi = max(b[1] for b in bars)
    span = max(hi - lo, abs(hi) * 0.005, 1e-6)
    w, h, pad = 112, 32, 2
    step = (w - pad * 2) / len(bars)
    bw = max(2.0, step * 0.65)
    shapes: list[str] = []
    for i, (o, hi_p, lo_p, c) in enumerate(bars):
        cx = pad + (i + 0.5) * step
        col = "var(--up)" if c >= o else "var(--down)"
        y_hi = pad + (1.0 - (hi_p - lo) / span) * (h - pad * 2)
        y_lo = pad + (1.0 - (lo_p - lo) / span) * (h - pad * 2)
        y_top = pad + (1.0 - (max(o, c) - lo) / span) * (h - pad * 2)
        y_bot = pad + (1.0 - (min(o, c) - lo) / span) * (h - pad * 2)
        bh = max(1.5, y_bot - y_top)
        shapes.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{y_hi:.1f}" y2="{y_lo:.1f}" stroke="{col}" stroke-width="1"/>')
        shapes.append(f'<rect x="{cx - bw / 2:.1f}" y="{y_top:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="0.6" fill="{col}"/>')
    return f'<svg class="kline" viewBox="0 0 {w} {h}" aria-label="Mini K-Line">{"".join(shapes)}</svg>'


def _render_mini_macd_svg(bars: list[list[float]]) -> str:
    """紅正綠負迷你 MACD 柱狀體＋DIF/DEA 雙線 SVG（台股紅漲綠跌配色）。"""
    if not bars:
        return '<span class="dim">–</span>'
    vals = [x for b in bars for x in b]
    max_abs = max((abs(v) for v in vals), default=0.0)
    if max_abs <= 1e-9:
        max_abs = 1.0
    w, h, pad = 112, 32, 2
    mid_y = h / 2.0
    half_h = (h - pad * 2) / 2.0
    step = (w - pad * 2) / len(bars)
    bw = max(1.8, step * 0.62)
    shapes: list[str] = [
        f'<line x1="{pad}" x2="{w - pad}" y1="{mid_y:.1f}" y2="{mid_y:.1f}" stroke="rgba(255,255,255,0.18)" stroke-width="0.8"/>'
    ]
    dif_pts: list[str] = []
    sig_pts: list[str] = []
    for i, (dif_v, sig_v, hist_v) in enumerate(bars):
        cx = pad + (i + 0.5) * step
        col = "var(--up)" if hist_v >= 0 else "var(--down)"
        bh = max(1.2, abs(hist_v) / max_abs * half_h)
        y_top = (mid_y - bh) if hist_v >= 0 else mid_y
        shapes.append(f'<rect x="{cx - bw / 2:.1f}" y="{y_top:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="0.5" fill="{col}" fill-opacity="0.78"/>')
        dy = mid_y - (dif_v / max_abs) * half_h
        sy = mid_y - (sig_v / max_abs) * half_h
        dif_pts.append(f"{cx:.1f},{dy:.1f}")
        sig_pts.append(f"{cx:.1f},{sy:.1f}")
    if len(dif_pts) >= 2:
        shapes.append(f'<polyline fill="none" stroke="#60a5fa" stroke-width="1.2" points="{" ".join(dif_pts)}"/>')
        shapes.append(f'<polyline fill="none" stroke="#fbbf24" stroke-width="1.0" points="{" ".join(sig_pts)}"/>')
    return f'<svg class="kline" viewBox="0 0 {w} {h}" aria-label="Mini MACD">{"".join(shapes)}</svg>'


def _action_badge(action: str) -> str:
    tone_map = {
        "分批低接": "ok",
        "建議加碼": "ok",
        "續抱": "accent",
        "建議續抱": "accent",
        "觀望": "neutral",
        "減碼": "warn",
        "避開": "bad",
    }
    cls = tone_map.get(action, "neutral")
    return f'<span class="badge {cls}">{_esc(action)}</span>'


def _risk_badge(level: str) -> str:
    label_map = {"low": ("低風險", "ok"), "medium": ("中風險", "warn"), "high": ("高風險", "bad")}
    lbl, cls = label_map.get(level, (level, "neutral"))
    return f'<span class="badge {cls}">{lbl}</span>'


def _constitution_badges_html(tags: list[dict[str, str]], inline: bool = False) -> str:
    if not tags:
        return ""
    cls_map = {
        "gold": "sig-gold",
        "5add": "sig-5add",
        "wkup": "sig-wkup",
        "3esc": "sig-3esc",
        "long": "sig-long",
        "wait": "sig-wait",
        "knife": "sig-knife",
        "lowliq": "sig-lowliq",
        "cyc": "sig-cyc",
        "chweak": "sig-chweak",
        "chdiv": "sig-chdiv",
        "techweak": "sig-techweak",
        "revweak": "sig-revweak",
        "trap_reg": "sig-trap-block",
        "trap_pledge": "sig-trap-block",
        "trap_margin": "sig-trap-warn",
        "trap_pledge_w": "sig-trap-warn",
        "trap_broker": "sig-trap-warn",
        "trap_fake": "sig-trap-warn",
        "trap_daytrade": "sig-trap-warn",
        "trap_insider": "sig-trap-warn",
        "trap_sbl": "sig-trap-warn",
    }
    pills: list[str] = []
    for t in tags:
        key = str(t.get("key") or "")
        short = str(t.get("short") or t.get("label") or "")
        reason = str(t.get("reason") or t.get("tip") or t.get("label") or short)
        if not short or key == "knife":
            continue
        cls = str(t.get("cls") or cls_map.get(key, "accent"))
        pills.append(f'<span class="badge {cls}" title="{_esc(reason)}">{_esc(short)}</span>')
    if not pills:
        return ""
    if inline:
        return " " + " ".join(pills)
    return '<div class="sig-tag-row">' + "".join(pills) + "</div>"


def _render_anti_trap_detail_html(anti_trap: object) -> str:
    """渲染個股詳情卡片之「🛡️ 反養套殺籌碼風控與黑名單分點」面板（v2.0：0–1 小數轉百分比、直接標示質押月份）。"""
    if anti_trap is None:
        return ""
    sev = str(getattr(anti_trap, "severity", "none") or "none").lower()
    flags = list(getattr(anti_trap, "risk_tags", None) or getattr(anti_trap, "flags", None) or [])
    reasons = list(getattr(anti_trap, "reasons", None) or [])
    traces = list(getattr(anti_trap, "blacklist_broker_traces", None) or [])

    m_util_dec = getattr(anti_trap, "margin_utilization_rate", None)
    m_util = round(float(m_util_dec) * 100.0, 2) if m_util_dec is not None else None
    m_5d_dec = getattr(anti_trap, "margin_5d_change", None)
    m_5d = round(float(m_5d_dec) * 100.0, 1) if m_5d_dec is not None else None

    dir_r = getattr(anti_trap, "director_pledge_ratio", None)
    pledge = round(float(dir_r) * 100.0, 1) if dir_r is not None else None
    rel_r = getattr(anti_trap, "related_pledge_ratio", None)
    chair_rel_r = getattr(anti_trap, "chairman_related_pledge_ratio", None)
    eff_rel = max([v for v in (rel_r, chair_rel_r) if v is not None], default=None)

    df_obj = getattr(anti_trap, "data_freshness", None)
    df_pledge = (
        getattr(df_obj, "pledge_month", None)
        if (df_obj is not None and not isinstance(df_obj, dict))
        else (df_obj.get("pledge_month") if isinstance(df_obj, dict) else None)
    )
    pledge_dt = str(df_pledge or getattr(anti_trap, "pledge_month", None) or "").strip()
    risk_dt = str(getattr(anti_trap, "risk_data_date", None) or "").strip()

    dt_dec = getattr(anti_trap, "daytrade_ratio", None)
    dt_pct = round(float(dt_dec) * 100.0, 1) if dt_dec is not None else None
    n5 = int(getattr(anti_trap, "notice_count_5d", 0) or 0)
    n10 = int(getattr(anti_trap, "notice_count_10d", n5) or n5)
    n_reasons = list(getattr(anti_trap, "notice_reasons", None) or [])
    is_disp = bool(getattr(anti_trap, "is_disposal", False))
    penalty = float(getattr(anti_trap, "score_penalty", 0.0) or 0.0)

    if sev == "none" and not flags and m_util is None and pledge is None and eff_rel is None and dt_pct is None:
        return ""

    tone_cls = "anti-trap-box block" if sev == "block" else ("anti-trap-box warn" if sev == "warn" else "anti-trap-box ok")
    status_pill = (
        '<span class="badge sig-trap-block">⛔ 注意／處置一票否決 (BLOCK)</span>'
        if sev == "block"
        else ('<span class="badge sig-trap-warn">⚠️ 籌碼風控警示 (WARN)</span>' if sev == "warn" else '<span class="badge ok">✅ 反養套殺檢查通過</span>')
    )
    pen_txt = f' <span class="mono small up">扣分 -{penalty:.0f}</span>' if penalty > 0 else ""
    date_meta = f'資料日期：{risk_dt or "–"}' + (f'（質押：{pledge_dt}）' if pledge_dt else '')

    ins_lots = getattr(anti_trap, "insider_transfer_sell_lots", None)
    ins_method = getattr(anti_trap, "insider_transfer_method", None)
    sbl_bal = getattr(anti_trap, "sbl_balance_lots", None)
    sbl_net = getattr(anti_trap, "sbl_net_change_lots", None)
    cl_s = f'({"、".join(n_reasons[:2])})' if n_reasons else ""
    metrics_parts = [
        f'處置/注意(5日/10日)：<b>{"處置中" if is_disp else f"{n5}/{n10}次"}{_esc(cl_s)}</b>',
        f'融資使用率：<b>{f"{m_util:.2f}%" if m_util is not None else "無資料"}</b>' + (f' (5日 {m_5d:+.1f}%)' if m_5d is not None else ""),
        f'董監本人質押：<b>{f"{pledge:.1f}%" if pledge is not None else "無資料"}</b>' + (f' / 關係人 <b>{eff_rel * 100:.1f}%</b>' if eff_rel is not None else "") + (f' ({_esc(pledge_dt)})' if pledge_dt else ""),
        f'當沖比：<b>{f"{dt_pct:.1f}%" if dt_pct is not None else "無資料"}</b>',
    ]
    if ins_lots is not None and int(ins_lots) > 0:
        metrics_parts.append(f'內部人申讓：<b>{int(ins_lots):,}張</b>' + (f' ({_esc(str(ins_method))})' if ins_method else ""))
    if sbl_bal is not None:
        net_s = f' ({int(sbl_net):+,}張)' if sbl_net is not None else ""
        metrics_parts.append(f'借券賣出餘額：<b>{int(sbl_bal):,}張</b>{net_s}')
    metrics_parts.append(f'<span class="dim">{_esc(date_meta)}</span>')
    traces_html = ""
    if traces:
        t_items = []
        for tr in traces[:3]:
            dt_s = str(tr.get("date") or "")[5:10]
            bk = str(tr.get("broker") or "")
            rk = tr.get("rank")
            lots = int(tr.get("net_buy_lots") or 0)
            vr = tr.get("vol_ratio_pct")
            vr_s = f" ({float(vr):.1f}%)" if vr is not None else ""
            t_items.append(f'<span class="badge sig-trap-warn">🕵️ {_esc(dt_s)} {_esc(bk)} 第{rk}名 +{lots:,}張{vr_s}</span>')
        traces_html = '<div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:5px;">' + "".join(t_items) + "</div>"

    reasons_html = ""
    if reasons:
        reasons_html = '<ul class="bullet-list" style="margin-top:5px;">' + "".join(f"<li>{_esc(x)}</li>" for x in reasons) + "</ul>"

    return (
        f'<div class="{tone_cls}" style="margin-top:10px;">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">'
        f'<b>🛡️ 反養套殺籌碼風控與黑名單分點監控</b><div>{status_pill}{pen_txt}</div></div>'
        f'<div class="small mono dim" style="margin-top:4px;">{" ｜ ".join(metrics_parts)}</div>'
        f'{traces_html}{reasons_html}</div>'
    )


def _render_mustbuy_alert_html(mustbuy: object) -> str:
    """STK-09 強勢警示（未回測）面板：A/B 分開呈現，與 anti_trap 並列、永不覆蓋；
    BLOCK 時灰顯。payload display 項含 text/greyed_out/type/level。"""
    if mustbuy is None:
        return ""
    get = (lambda k, d=None: mustbuy.get(k, d)) if isinstance(mustbuy, dict) else (lambda k, d=None: getattr(mustbuy, k, d))
    display = list(get("display") or [])
    if not display:
        return ""
    label = str(get("label") or "強勢警示（未回測）")
    at_status = str(get("anti_trap_status") or "unknown")
    greyed = bool(get("greyed_out"))
    rows = []
    for d in display:
        if not isinstance(d, dict):
            continue
        level = str(d.get("level") or "")
        badge_cls = "ok" if level == "confirmed" else "warn"
        level_txt = "確認" if level == "confirmed" else "觀察"
        style = ' style="opacity:0.45;filter:grayscale(1);"' if d.get("greyed_out") else ""
        rows.append(
            f'<div class="small mono"{style}>'
            f'<span class="badge {badge_cls}">{_esc(d.get("type") or "")}型 · {level_txt}</span> '
            f'{_esc(d.get("text") or "")}</div>'
        )
    if not rows:
        return ""
    panel_style = ' style="opacity:0.6;"' if greyed else ""
    return (
        f'<div class="sub-panel"{panel_style} style="margin-top:10px;">'
        f'<h4 class="subhead">⚡ {_esc(label)}（STK-09，anti_trap={_esc(at_status)} 並列、不放行）</h4>'
        + "".join(rows)
        + "</div>"
    )


def _factor_bar(label: str, score: float) -> str:
    w = max(4.0, min(100.0, score))
    return (
        f'<div class="bar-row"><span>{_esc(label)}</span>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{w:.1f}%"></div></div>'
        f'<span class="bar-num">{score:.1f}</span></div>'
    )


def _render_blade_line_html(t60: Optional[TechSnapshot60m]) -> str:
    """三刀流（60 分 K）單行顯示：張飛藍／關羽綠／劉備橘固定色，樣本不足顯示「資料不足」。"""
    if t60 is None:
        return '<div class="small mono dim">三刀流（60分K）：資料不足</div>'
    fmt = lambda v: f"{v:.2f}" if v is not None else "–"
    form_cls = {"多方排列": "ok", "空方排列": "bad", "糾結": "accent"}.get(t60.formation, "")
    badges = f'<span class="badge {form_cls}">三刀流 · {_esc(t60.formation)}</span>'
    if t60.reclaimed_ma240:
        badges += ' <span class="badge ok">收復小橘</span>'
    if t60.broke_ma60:
        badges += ' <span class="badge bad">跌破小綠</span>'
    return (
        f'<div class="small mono" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">'
        f"{badges}"
        f'<span>張飛 <b style="color:{BLADE_COLORS["ma20"]};">{fmt(t60.ma20)}</b></span>'
        f'<span>關羽 <b style="color:{BLADE_COLORS["ma60"]};">{fmt(t60.ma60)}</b></span>'
        f'<span>劉備 <b style="color:{BLADE_COLORS["ma240"]};">{fmt(t60.ma240)}</b></span>'
        f'<span class="dim">{_esc(t60.last_bar)} · {t60.bars_count}根 · 240MA ≈ 季線</span>'
        f"</div>"
    )


def _render_blade60m_reading_html(t60: Optional[TechSnapshot60m]) -> str:
    """60 分 K 三刀流判讀文字（伺服器端依引擎快照產生，絕不把日線 MA20/MA60 寫成三刀流）。

    確認順序：跌破小綠（關羽 60MA）不做多／收復小橘（劉備 240MA）空方結束／
    多頭排列（收盤＞張飛＞關羽＞劉備）做多；糾結觀望。樣本不足顯示「資料不足」。
    """
    if t60 is None:
        return '<span class="dim">三刀流（60分K）：資料不足（60 分 K 未抓到或樣本不足）</span>'
    form_txt = {
        "多方排列": "多頭排列：收盤＞張飛＞關羽＞劉備，可做多（仍需停損與風報比）",
        "空方排列": "空頭排列：收盤＜張飛＜關羽＜劉備，不做多",
        "糾結": "糾結觀望：陣型亂了就收兵",
        "資料不足": "資料不足：60 分 K 未滿 240 根，劉備 240MA（≈季線）尚未成形",
    }.get(t60.formation, f"{_esc(t60.formation)}")
    form_cls = {"多方排列": "ok", "空方排列": "bad", "糾結": "accent"}.get(t60.formation, "")
    signals = f'<span class="badge {form_cls}">三刀流 · {_esc(t60.formation)}</span>'
    if t60.reclaimed_ma240:
        signals += ' <span class="badge ok">收復小橘：空方結束</span>'
    if t60.broke_ma60:
        signals += ' <span class="badge bad">跌破小綠：不做多</span>'
    fmt = lambda v: f"{v:.2f}" if v is not None else "–"
    return (
        f"{signals}"
        f'<span>張飛 <b style="color:{BLADE_COLORS["ma20"]};">{fmt(t60.ma20)}</b></span>'
        f'<span>關羽 <b style="color:{BLADE_COLORS["ma60"]};">{fmt(t60.ma60)}</b></span>'
        f'<span>劉備 <b style="color:{BLADE_COLORS["ma240"]};">{fmt(t60.ma240)}</b></span>'
        f'<span class="dim">{_esc(form_txt)}</span>'
    )


def _render_blade_cell_html(
    formation: Optional[str],
    reclaimed_ma240: bool = False,
    broke_ma60: bool = False,
) -> str:
    """三刀流（60 分 K）表格儲存格：陣型徽章＋收復小橘／跌破小綠訊號。

    只吃 60 分 K 快照的陣型與旗標（ScreenerPick／ActionListPick 的 blade_*
    欄位或 TechSnapshot60m），絕不把日線 MA20／MA60 寫成三刀流。
    formation 為 None 或「資料不足」時誠實顯示「資料不足」。
    """
    if not formation or formation == "資料不足":
        return '<span class="dim">資料不足</span>'
    form_cls = {"多方排列": "ok", "空方排列": "bad", "糾結": "accent"}.get(formation, "")
    out = f'<span class="badge blade-pill {form_cls}" title="三刀流 · {_esc(formation)}">{_esc(formation.replace("排列", ""))}</span>'
    if reclaimed_ma240:
        out += ' <span class="badge blade-sub ok">收復小橘</span>'
    if broke_ma60:
        out += ' <span class="badge blade-sub bad">跌破小綠</span>'
    return out


def _render_blade_cell_from_snapshot(t60: Optional[TechSnapshot60m]) -> str:
    """自選股總表用：直接吃記錄上的 TechSnapshot60m。"""
    if t60 is None:
        return _render_blade_cell_html(None)
    return _render_blade_cell_html(t60.formation, t60.reclaimed_ma240, t60.broke_ma60)


def _render_bobo_badge_html(tag: Optional[BoboCaoTag]) -> str:
    """馬克羊心法「波波操」個股標籤：三層閘門（市場／季節／個股）全過才顯示
    「🌊 波波操」徽章；未通過或資料不足時不顯示徽章（不以缺資料冒充訊號）。
    title 帶三層閘門通過原因；季節性與籌碼訊號是歷史傾向，不是保證。
    """
    if tag is None or not tag.tagged:
        return ""
    reasons = "；".join(tag.reasons or [])
    title = _esc(reasons) if reasons else "波波操：市場／季節／個股三層閘門皆通過"
    return f' <span class="badge ok" title="{title}">🌊 波波操</span>'


def _render_bobo_detail_line_html(tag: Optional[BoboCaoTag]) -> str:
    """01 詳情窗格用波波操閘門狀態行：符合者顯示徽章＋原因；未符合者顯示
    三層閘門各自通過與否（缺資料誠實標示，不編數字）。"""
    if tag is None:
        return ""
    if tag.tagged:
        reasons = "；".join(tag.reasons or [])
        return (
            f'<div class="small" style="margin-top:6px;">🌊 <b>波波操</b> '
            f'<span class="badge ok">符合三層閘門</span> '
            f'<span class="dim">{_esc(reasons)}</span></div>'
        )
    gates = (
        f"市場{'✓' if tag.market_gate_passed else '✗'}／"
        f"季節{'✓' if tag.season_gate_passed else '✗'}／"
        f"個股{'✓' if tag.stock_gate_passed else '✗'}"
    )
    return (
        f'<div class="small dim" style="margin-top:6px;">🌊 波波操：未符合'
        f'（{gates}；{tag.data_status}）</div>'
    )


def _render_action_lists_html(screener: Optional[MarketScreenerResult]) -> str:
    """一鍵選／一鍵賣清單（02 區頂部）。買進須三層皆過；賣出僅限持股、任一觸發即列入。

    宇宙（與 DSA 對照時最易混淆處，標頭明寫）：買進＝全市場加碼精選 ∩ 自選股
    （60 分 K 只對自選股計算，且須通過初篩加碼軌道）；賣出＝持股。
    兩表各包一層 <details>：標頭顯示數量與宇宙，列數 ≤ 5 預設展開，> 5 預設收合。
    """
    if screener is None or (not screener.buy_list and not screener.sell_list):
        return (
            '<div class="sub-panel" id="action-lists-box" style="margin-bottom:12px;">'
            '<h4 class="subhead" style="margin-bottom:6px;">🎯 一鍵選／一鍵賣清單</h4>'
            '<div class="small dim">目前無符合條件的買進或賣出標的。買進需三層皆過：'
            "市場層低位區達「恐慌區」或「投降日」＋個股層三刀流收復小橘或多頭排列且日線站上 MA20／MA60"
            "＋風險層停損明確且風險報酬比 ≥ 1.5；買進宇宙為全市場加碼精選與自選股的交集，賣出清單僅列持股。</div>"
            "</div>"
        )

    def _rows(picks, is_buy: bool) -> str:
        rows = ""
        for p in picks:
            close_txt = f"{p.close:.2f}" if p.close is not None else "–"
            score_txt = f"{p.score:.1f}" if p.score is not None else "–"
            rr_txt = f"{p.risk_reward:.2f}" if p.risk_reward is not None else "–"
            stop_txt = f"{p.stop_loss:.2f}" if p.stop_loss is not None else "–"
            tgt_txt = f"{p.target_price:.2f}" if p.target_price is not None else "–"
            roi_txt = f"{p.unrealized_roi_pct:+.1f}%" if p.unrealized_roi_pct is not None else "–"
            blade_txt = _render_blade_cell_html(p.blade_formation, p.blade_reclaimed_ma240, p.blade_broke_ma60)
            reasons = "<br>".join(_esc(x) for x in p.reasons)
            if is_buy:
                extra = f'<td class="mono">{stop_txt}</td><td class="mono">{tgt_txt}</td><td class="mono">{rr_txt}</td>'
            else:
                extra = f'<td class="mono">{roi_txt}</td>'
            rows += (
                f'<tr><td class="l"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" '
                f'data-stock-code="{_esc(p.code)}" data-stock-name="{_esc(p.name)}" data-stock-market="{_esc(p.market)}">'
                f"<b>{_esc(p.name)}</b></a> <span class=\"mono dim small\">{_esc(p.code)}.{_esc(p.market)}</span></td>"
                f'<td class="mono"><b>{close_txt}</b></td>'
                f'<td class="mono">{score_txt}</td>'
                f'<td class="l small">{blade_txt}</td>'
                f"{extra}"
                f'<td class="l small">{reasons}</td></tr>'
            )
        return rows

    buy_html = ""
    if screener.buy_list:
        buy_open = " open" if len(screener.buy_list) <= 5 else ""
        buy_html = (
            f'<details{buy_open} style="margin-bottom:10px;">'
            f'<summary style="cursor:pointer;font-weight:600;font-size:16px;padding:4px 0;">一鍵買進（{len(screener.buy_list)} 檔）· 宇宙：全市場加碼精選 ∩ 自選股</summary>'
            '<div class="scroll" style="max-height:300px;"><table>'
            "<thead><tr><th class=\"l\">買進標的</th><th>收盤</th><th>評分</th><th class=\"l\">三刀流（60分K）</th><th>停損</th><th>目標</th><th>風報比</th><th class=\"l\">通過條件</th></tr></thead>"
            f"<tbody>{_rows(screener.buy_list, True)}</tbody></table></div>"
            "</details>"
        )
    sell_html = ""
    if screener.sell_list:
        sell_open = " open" if len(screener.sell_list) <= 5 else ""
        sell_html = (
            f'<details{sell_open}>'
            f'<summary style="cursor:pointer;font-weight:600;font-size:16px;padding:4px 0;">一鍵賣出（{len(screener.sell_list)} 檔）· 宇宙：持股</summary>'
            '<div class="scroll" style="max-height:300px;"><table>'
            "<thead><tr><th class=\"l\">賣出標的（持股）</th><th>現價</th><th>評分</th><th class=\"l\">三刀流（60分K）</th><th>未實現報酬率</th><th class=\"l\">觸發條件</th></tr></thead>"
            f"<tbody>{_rows(screener.sell_list, False)}</tbody></table></div>"
            "</details>"
        )
    return (
        '<div class="sub-panel" id="action-lists-box" style="margin-bottom:12px;">'
        f'<h4 class="subhead" style="margin-bottom:6px;">🎯 一鍵選／一鍵賣清單（買進 {len(screener.buy_list)} 檔／賣出 {len(screener.sell_list)} 檔）</h4>'
        '<div class="small dim" style="margin-bottom:8px;">買進：市場層低位區「恐慌區／投降日」＋個股層三刀流收復小橘或多頭排列、日線站上 MA20／MA60、評分達標＋風險層停損明確、風險報酬比 ≥ 1.5（收盤價代理估算）。賣出：僅限持股，任一觸發即列入。'
        "低位區門檻為百分位暫定值、尚未驗證為台股底部指標，詳見 00 區低位區區塊。</div>"
        f"{buy_html}{sell_html}"
        "</div>"
    )


def _render_global_markets_section(global_markets: Optional[list[GlobalMarketQuote]]) -> str:
    if not global_markets:
        return ""
    us_quotes = [q for q in global_markets if q.region == "US"]
    in_quotes = [q for q in global_markets if q.region == "IN"]

    def _quote_cards(quotes: list[GlobalMarketQuote]) -> str:
        cells: list[str] = []
        for q in quotes:
            cls = "up" if q.pct_change > 0 else ("down" if q.pct_change < 0 else "")
            sign = "+" if q.pct_change > 0 else ""
            chg_sign = "+" if q.change > 0 else ""
            spark = _render_sparkline_svg(q.sparkline, q.pct_change >= 0) if q.sparkline else ""
            has_series = bool(q.ohlc_1y or q.sparkline)
            click_cls = " clickable-card" if has_series else ""
            sym_attr = f' data-mkt-sym="{_esc(q.symbol)}"' if has_series else ""
            zoom_hint = ' <span class="mkt-zoom-hint">🔍</span>' if has_series else ""
            tip_attr = ' title="點擊放大檢視 1 年完整走勢、均線、MACD 與區間統計"' if has_series else ""
            sym_badge = "" if (q.symbol.upper() in q.name.upper()) else f' <span class="mono dim mkt-sym-sub">{_esc(q.symbol)}</span>'
            cells.append(
                f'<div class="mkt-card{click_cls}"{sym_attr}{tip_attr}>'
                f'<div class="mkt-card-top"><div style="min-width:0;flex:1 1 auto;">'
                f'<div class="mkt-lbl">{_esc(q.name)}{sym_badge}{zoom_hint}</div>'
                f'<div class="mkt-val mono {cls}">{q.close:,.2f}</div>'
                f'</div>{spark}</div>'
                f'<div class="mkt-chg mono"><span class="{cls}">{chg_sign}{q.change:,.2f}</span> (<span class="{cls}">{sign}{q.pct_change:.2f}%</span>)</div>'
                f'<div class="small dim mono mkt-extra" style="margin-top:2px;">{_esc(q.trade_date)}</div>'
                f'</div>'
            )
        return "".join(cells)

    blocks: list[str] = []
    if us_quotes:
        blocks.append(
            f'<div class="sub-panel">'
            f'<h4 class="subhead" style="margin:0 0 8px;">🇺🇸 前一日重要美股與科技權值收盤</h4>'
            f'<div class="global-mkt-grid">{_quote_cards(us_quotes)}</div>'
            f'</div>'
        )
    if in_quotes:
        blocks.append(
            f'<div class="sub-panel">'
            f'<h4 class="subhead" style="margin:0 0 8px;">🇮🇳 前一日印度股市主要指數收盤</h4>'
            f'<div class="global-mkt-grid">{_quote_cards(in_quotes)}</div>'
            f'</div>'
        )
    return f"""
    <section class="panel" id="global-markets">
      <div class="sec-head">
        <div>
          <h2 style="margin:0;">🌐 國際股市前日收盤總覽（美股 ＋ 印度股市）</h2>
          <div class="small dim">與大盤同步視覺與字級（台股紅漲綠跌 · 點擊任一卡片可放大檢視 1 年完整走勢與 MACD）</div>
        </div>
        <span class="badge accent mono">前一個國際交易日</span>
      </div>
      <div class="grid" style="gap:10px;">{"".join(blocks)}</div>
    </section>
    """


def _render_screener_section(
    screener: Optional[MarketScreenerResult],
    watchlist_codes: Optional[set[str]] = None,
    wl_risk_tags_map: Optional[dict[str, tuple[str, list[dict[str, str]]]]] = None,
) -> str:
    has_any_scr = screener is not None and bool(
        screener.add_picks
        or screener.hold_picks
        or screener.watch_picks
        or screener.all_candidates
        or screener.disposal_list
        or screener.notice_list
    )
    if not has_any_scr or screener is None:
        return f"""
        <section class="panel" id="screener">
          <div class="sec-head">
            <h2>02 · 全市場趨勢績優股雷達、自由選股器與官方處置／注意排雷</h2>
            <span class="badge">尚無篩選資料</span>
          </div>
          {_render_action_lists_html(screener)}
          <div class="small dim">請執行 <code>run_daily_no_ai.bat</code>、<code>run_daily_radar.bat</code> 或 <code>run_screener.bat</code> 自動掃描全台股上市櫃 1,800+ 檔標的。</div>
        </section>
        """

    scr_mode_tabs, scr_pro_panes = render_screener_pro_mode_tabs_and_panes(
        screener,
        watchlist_codes=watchlist_codes or set(),
    )

    all_picks = list(screener.add_picks) + list(screener.hold_picks) + list(screener.watch_picks)
    # 漏斗會計：universe = 紅旗剔除 + 未通過流動性 + 通過流動性；三數皆顯示才對得上。
    failed_liq = max(0, screener.universe_scanned - screener.red_flag_excluded - screener.passed_liquidity)
    theme_counts: dict[str, int] = {t: 0 for t in SCREENER_THEME_ORDER}
    rows_html: list[str] = []
    for scr_idx, p in enumerate(all_picks, start=1):
        _is_at_blk = bool(p.recommendation == "風控迴避" or (p.anti_trap is not None and p.anti_trap.severity == "block"))
        cat_key = "watch" if _is_at_blk else ("add" if p.recommendation == "建議加碼" else ("hold" if p.recommendation == "建議續抱" else "watch"))
        disp_rec = "⛔ 風控迴避" if _is_at_blk else ("初篩強勢" if p.recommendation == "建議加碼" else ("穩健續抱" if p.recommendation == "建議續抱" else (p.recommendation or "趨勢觀察")))
        rec_cls = "sig-trap-block" if _is_at_blk else ("ok" if cat_key == "add" else ("accent" if cat_key == "hold" else "neutral"))
        tags = p.theme_tags if p.theme_tags else ["其他"]
        for t in tags:
            theme_counts[t] = theme_counts.get(t, 0) + 1
        themes_attr = "|" + "|".join(tags) + "|"
        scr_meta_html = _render_scr_target_meta_html(
            p.code,
            tags,
            p.industry,
            p.turnover_m,
            p.volume_lots,
            p.pct_change,
            p.is_inst_liquid,
        )
        pe_txt = f"{p.pe_ratio:.1f}" if p.pe_ratio is not None else "–"
        pb_txt = f"{p.pb_ratio:.2f}" if p.pb_ratio is not None else "–"
        dy_txt = f"{p.dividend_yield_pct:.1f}%" if p.dividend_yield_pct is not None else "–"
        yoy_html = _fmt_pct(p.rev_yoy_pct, 1) if p.rev_yoy_pct is not None else '<span class="dim">–</span>'
        cum_yoy_sub = (
            f'<div class="uni-sub dim">累 {_fmt_pct(p.rev_cum_yoy_pct, 1)}</div>'
            if p.rev_cum_yoy_pct is not None
            else ""
        )
        reasons_html = _render_scr_reasons_html(p.reasons)
        wl_override = (wl_risk_tags_map or {}).get(p.code.upper())
        _r_rank = {"low": 1, "medium": 2, "high": 3}
        if wl_override:
            _best_r = max(_r_rank.get(wl_override[0], 0), _r_rank.get(p.risk_level or "low", 0))
            eff_risk_lvl = "high" if _best_r >= 3 else ("medium" if _best_r == 2 else "low")
            eff_sig_tags = wl_override[1]
            if any(t.get("key") in ("knife", "3esc") for t in eff_sig_tags) and eff_risk_lvl == "low":
                eff_risk_lvl = "medium"
        else:
            eff_risk_lvl = p.risk_level or "medium"
            eff_sig_tags = p.sig_tags or []
        scr_score_tip = f"02 初篩評分 {p.score:.1f}（{disp_rec}）｜近5日外資 {p.foreign_5d_lots:+,} 張 / 投信 {p.trust_5d_lots:+,} 張｜依據：{'；'.join(p.reasons)}"
        scr_kline_html = (
            f'<div class="spark-frame">{_render_mini_kline_svg(p.kline_20d)}</div>'
            if p.kline_20d
            else '<span class="dim">–</span>'
        )
        scr_macd_html = (
            f'<div class="spark-frame">{_render_mini_macd_svg(p.macd_20d)}</div>'
            if p.macd_20d
            else '<span class="dim">–</span>'
        )
        rows_html.append(
            f'<tr data-scr-code="{_esc(p.code)}" data-scr-cat="{cat_key}" data-scr-themes="{_esc(themes_attr)}">'
            f'<td class="tf-rank"><div class="wl-rank-wrap"><button type="button" class="wl-pin-dot scr-pin-dot" data-scr-pin-code="{_esc(p.code)}" title="固定此標的在 02 最上方，方便對照其他標的或一鍵同體質掃描（再點解鎖）" aria-label="固定 {_esc(p.code)}"></button><span class="rank-num {"top" if scr_idx <= 2 else ""}">{scr_idx}</span></div></td>'
            f'<td class="l col-target col-scr-name"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="{_esc(p.code)}" data-stock-name="{_esc(p.name)}" data-stock-market="{_esc(p.market)}" title="點擊在右欄即時顯示詳細資料"><b>{_esc(p.name)}</b></a> <span class="mono dim code-sub">{_esc(p.code)}.{_esc(p.market)}</span>{scr_meta_html}</td>'
            f'<td class="mono tf-close col-scr-px"><div class="px-main">{p.close:.2f}</div><div class="today-chg">{_fmt_pct(p.pct_change)}</div></td>'
            f'<td class="kline-cell scr-spark-cell" data-stock-code="{_esc(p.code)}" data-stock-name="{_esc(p.name)}" data-stock-market="{_esc(p.market)}" title="近 20 日真實 K 線走勢（點擊開右欄大圖）">{scr_kline_html}</td>'
            f'<td class="macd-cell scr-spark-cell" data-stock-code="{_esc(p.code)}" data-stock-name="{_esc(p.name)}" data-stock-market="{_esc(p.market)}" title="近 20 日 MACD (12,26,9) 動能（點擊開右欄大圖）">{scr_macd_html}</td>'
            f'<td class="mono col-scr-yoy"><div>{yoy_html}</div>{cum_yoy_sub}</td>'
            f'<td class="mono col-scr-val"><div>{pe_txt} <span class="dim">/</span> {pb_txt}</div><div class="uni-sub dim">殖 {dy_txt}</div></td>'
            f'<td class="l col-scr-reasons">{reasons_html}</td>'
            f'<td class="mono tf-score col-scr-score score-hover-cell" data-scr-score-code="{_esc(p.code)}" aria-label="{_esc(scr_score_tip)}"><b>{p.score:.1f}</b></td>'
            f'<td class="l tf-blade col-scr-blade">{_render_blade_cell_html(p.blade_formation, p.blade_reclaimed_ma240, p.blade_broke_ma60)}{_render_bobo_badge_html(p.bobo_cao)}</td>'
            f'<td class="mono tf-chips col-chips col-scr-chips"><div>{_fmt_lots_comma(p.foreign_5d_lots)} / {_fmt_lots_comma(p.trust_5d_lots)}</div><div class="uni-sub dim">自 {_fmt_lots_comma(p.dealer_5d_lots)} · 合 {_fmt_lots_comma(p.total_5d_lots or (p.foreign_5d_lots + p.trust_5d_lots + p.dealer_5d_lots))}張</div></td>'
            f'<td class="tf-act col-act"><div><span class="badge {rec_cls}" title="財報／籌碼初篩入選，買進前請至 01 確認風報比 ≥ 1.5x 與支撐位">{_esc(disp_rec)}</span> {_risk_badge(eff_risk_lvl)}</div><span class="risk-badge-container" data-code="{_esc(p.code)}">{_constitution_badges_html(eff_sig_tags)}</span></td>'
            f'<td class="no-print col-ops col-scr-ops"><button type="button" class="btn quick-add-btn" data-code="{_esc(p.code)}" data-name="{_esc(p.name)}" data-market="{_esc(p.market)}">+ 自選</button> <button type="button" class="btn wl-sort-btn" data-twin-jump="{_esc(p.code)}" title="以 {_esc(p.name)} 為標竿，全市場掃描同體質相似股並比較">🧬</button></td>'
            f'</tr>'
        )

    ind_tabs = [f'<button type="button" class="btn primary" data-scr-industry="all">🌐 全部精選 ({len(all_picks)})</button>']
    for ind_name, ind_list in (screener.industry_top_picks or {}).items():
        ind_tabs.append(
            f'<button type="button" class="btn" data-scr-industry="{_esc(ind_name)}">🏷️ {_esc(ind_name)} ({len(ind_list)})</button>'
        )

    notes_li = "".join(f"<li>{_esc(n)}</li>" for n in screener.notes)
    action_lists_html = _render_action_lists_html(screener)
    return f"""
    <section class="panel" id="screener">
      <div class="sec-head">
        <div>
          <h2 style="margin:0;">02 · 全市場趨勢績優股雷達、自由選股器與官方處置／注意排雷</h2>
          <div class="small dim mono">全市場掃描 {screener.universe_scanned} 檔 · 通過流動性 {screener.passed_liquidity} 檔 · 未通過流動性 {failed_liq} 檔 · 處置與紅旗排雷剔除 {screener.red_flag_excluded} 檔 · 現行處置 {len(screener.disposal_list)} / 注意 {len(screener.notice_list)} 檔</div>
        </div>
      </div>
      {scr_mode_tabs}
      {action_lists_html}
      <div id="scr-pane-curated">
        <div class="warn-box" style="padding:7px 11px;font-size:16px;margin-bottom:8px;">
          🛡️ <b>防誤判提醒</b>：本表僅為「財報＋法人初篩候選」，並非直接下單明牌！買進前請務必先加入 01 自選股，確認同時符合三道安全閥（<b>綜合分 ≥ 60 ＋ 風報比 ≥ 1.5x ＋ 成交額 ≥ 5 億或 ≥ 5,000 張</b>）再分批低接。
        </div>
        <div class="sec-head" style="margin-bottom:6px;gap:8px;flex-wrap:wrap;">
          <span class="small dim">全市場精選最高 100 檔，橫捲或展開下方官方產業標籤可切換各產業 Top 35 初篩名單</span>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <div class="filter-group no-print" id="scr-filter-group">
              <button type="button" class="btn primary" data-scr-filter="all">全部</button>
              <button type="button" class="btn" data-scr-filter="add">🔥 初篩強勢</button>
              <button type="button" class="btn" data-scr-filter="hold">🛡️ 穩健續抱</button>
              <button type="button" class="btn" data-scr-filter="watch">👀 趨勢觀察</button>
              <button type="button" class="btn" id="scr-liq-only-btn" title="只顯示日成交金額 ≥ 5 億元 或 成交量 ≥ 5,000 張的機構主流流動性標的">💧 只看機構主流 (≥5億/5千張)</button>
            </div>
            <div class="no-print" style="display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <button type="button" class="btn primary" id="scr-export-dsa-json-btn" title="匯出標準 radar_dsa_bridge.v1 JSON 檔（含目前精選 100 檔／所選產業 Top 35、評分、財報籌碼與處置注意排雷清單），可直接匯入 DSA 進行雙引擎比對">📤 匯出 DSA 比對檔 (JSON)</button>
              <button type="button" class="btn" id="scr-export-csv-btn" title="將目前顯示的初篩名單匯出為 Excel CSV（UTF-8 BOM）">📤 匯出 CSV</button>
              <span class="small dim" id="scr-export-status" style="white-space:nowrap;"></span>
            </div>
          </div>
        </div>
        <div class="scr-ind-ribbon no-print" id="scr-ind-ribbon">
          <div class="tab-bar uni-slim-bar" id="scr-industry-tabs">
            {"".join(ind_tabs)}
          </div>
          <button type="button" class="btn scr-ind-expand-btn" id="scr-ind-expand-btn" title="展開或收合全部官方產業標籤">展開全部 ▾</button>
        </div>
        <div class="tab-bar uni-slim-bar no-print" id="scr-chips-days-bar">
          <span class="tf-bar-lbl">🏦法人日數</span>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="1">1日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="2">2日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="3">3日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="4">4日</button>
          <button type="button" class="btn scr-chip-day-btn primary" data-scr-chips-days="5">5日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="7">7日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="10">10日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="14">14日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="15">15日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="20">20日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="30">30日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="40">40日</button>
          <button type="button" class="btn scr-chip-day-btn" data-scr-chips-days="60">60日</button>
          <span class="tf-bar-sep" aria-hidden="true"></span>
          <span class="scr-chips-status-inline dim" id="scr-chips-status">✓ 已精算近 5 日三大法人籌碼（點擊表頭排序）</span>
        </div>
        <div class="sub-panel no-print scr-pin-bar" id="scr-pin-bar" style="display:none;"></div>
        <div class="scroll">
          <table class="radar-unified-table">
            <thead id="scr-thead">
              <tr>
                <th class="col-rank" title="序號與固定鎖定小圓點">#</th>
                <th class="l col-target col-scr-name"><span class="th-sort" data-scr-sort="code" title="點擊依代號排序">標的<span class="sort-ind">⇅</span></span><span class="dim">/</span><span class="th-sort" data-scr-sort="industry" title="點擊依類別／產業排序">類股<span class="sort-ind">⇅</span></span><span class="dim">·</span><span class="th-sort" data-scr-sort="tm" title="點擊依日成交金額(億元)排序；建議優先挑選 ≥ 5 億主流股">量能<span class="sort-ind">⇅</span></span></th>
                <th class="col-scr-px"><span class="th-sort" data-scr-sort="close" title="點擊依現價排序">現價<span class="sort-ind">⇅</span></span><span class="dim">/</span><span class="th-sort" data-scr-sort="pct" title="點擊依今日漲跌幅排序">漲跌<span class="sort-ind">⇅</span></span></th>
                <th class="th-sort col-spark" data-scr-sort="kline" title="點擊依近 20 日 K 線區間漲跌幅排序">20日K線<span class="sort-ind">⇅</span></th>
                <th class="th-sort col-spark" data-scr-sort="macd" title="點擊依最新 MACD 柱狀動能排序">20日MACD<span class="sort-ind">⇅</span></th>
                <th class="th-sort col-scr-yoy" data-scr-sort="yoy" title="點擊依月營收 YoY 排序（下方顯示累計營收 YoY）">營收YoY<span class="sort-ind">⇅</span></th>
                <th class="col-scr-val"><span class="th-sort" data-scr-sort="pe" title="點擊依本益比 PE 排序（格式 PE / PB）">估值<span class="sort-ind">⇅</span></span><span class="dim">/</span><span class="th-sort" data-scr-sort="dy" title="點擊依殖利率排序">殖利率<span class="sort-ind">⇅</span></span></th>
                <th class="l th-sort col-scr-reasons" data-scr-sort="reasons" title="點擊依篩選依據項數排序">篩選依據<span class="sort-ind">⇅</span></th>
                <th class="th-sort sort-active col-scr-score" data-scr-sort="score" title="02 初篩評分 = 財報估值成長基礎分 ＋ 所選交易日數之法人籌碼動態加減分（點選上方 1~60 日時即時連動；移至任一分數可看拆解）">評分<span class="sort-ind">▼</span></th>
                <th class="l th-sort col-blade col-scr-blade" data-scr-sort="blade" title="點擊依 60 分 K 三刀流強度排序（多方排列+收復小橘 ＞ 多方排列 ＞ 糾結 ＞ 空方排列 ＞ 資料不足沉底）">三刀流（60分K）<span class="sort-ind">⇅</span></th>
                <th id="scr-chips-th" class="th-sort col-chips col-scr-chips" data-scr-sort="chips" title="點擊依所選交易日數之三大法人（外資+投信+自營）合計排序"><span id="scr-chips-th-lbl">5日外/投/自(張)</span><span class="sort-ind">⇅</span></th>
                <th class="col-act th-sort" data-scr-sort="rec" title="點擊依初篩分級、風險等級與體質訊號（黃金買/5加/周上/長投/低量/循環/籌弱）綜合排序">初篩 / 風險<span class="sort-ind">⇅</span></th>
                <th class="no-print col-ops col-scr-ops">操作</th>
              </tr>
            </thead>
            <tbody id="scr-tbody">{"".join(rows_html)}</tbody>
          </table>
        </div>
      </div>
      {scr_pro_panes}
      <ul class="bullet-list dim small" style="margin-top:8px;">{notes_li}</ul>
    </section>
    """


def _render_portfolio_section(portfolio: Optional[PortfolioSummary]) -> str:
    has_any = portfolio is not None and bool(portfolio.rows or portfolio.realized_rows or portfolio.dividends)
    tot_cost = portfolio.total_cost if portfolio else 0
    tot_mv = portfolio.total_market_value if portfolio else 0
    tot_exit_cost = (portfolio.total_est_sell_fees + portfolio.total_est_sell_tax) if portfolio else 0
    tot_unr = portfolio.total_unrealized_net_pnl if portfolio else 0
    tot_real = portfolio.total_realized_net_pnl if portfolio else 0
    tot_div = portfolio.total_cash_dividends if portfolio else 0
    tot_with_div = portfolio.total_pnl_with_dividends if portfolio else 0
    tot_ret_with_div = _fmt_pct(portfolio.total_return_with_dividends_pct) if portfolio else '<span class="dim">–</span>'
    as_of = portfolio.as_of_date if portfolio else datetime.date.today().isoformat()

    owner_rows_html: list[str] = []
    if portfolio and portfolio.owner_stats:
        for st in portfolio.owner_stats:
            owner_rows_html.append(
                f'<tr>'
                f'<td class="l"><b>{_esc(st.owner)}</b> <span class="small dim">({st.holding_count}持股 / {st.realized_count}賣出 / {st.dividend_count}配息)</span></td>'
                f'<td class="mono">{st.holding_cost:,}</td>'
                f'<td class="mono">{st.holding_market_value:,}</td>'
                f'<td class="mono"><b>{_fmt_ntd_pnl(st.unrealized_net_pnl)}</b></td>'
                f'<td class="mono"><b>{_fmt_ntd_pnl(st.realized_net_pnl)}</b></td>'
                f'<td class="mono up">+{st.total_cash_dividends:,}</td>'
                f'<td class="mono"><b>{_fmt_ntd_pnl(st.total_pnl_with_dividends)}</b></td>'
                f'<td class="mono"><b>{_fmt_pct(st.total_return_with_dividends_pct)}</b></td>'
                f'</tr>'
            )

    rows_html: list[str] = []
    if portfolio:
        for row in portfolio.rows:
            lot = row.lot
            type_lbl = {"stock": "個股(0.3%稅)", "etf": "ETF(0.1%稅)", "bond_etf": "債券ETF(0%稅)"}.get(lot.security_type, lot.security_type)
            fee_tag = "自動" if row.buy_fee_is_auto else "實付"
            cur_p_txt = f"{row.current_price:.2f}" if row.current_price is not None else "–"
            mv_txt = f"{row.market_value:,}" if row.market_value is not None else "–"
            sf_txt = f"{row.est_sell_fee:,}" if row.est_sell_fee is not None else "–"
            st_txt = f"{row.est_sell_tax:,}" if row.est_sell_tax is not None else "–"
            days_txt = f"{row.holding_days}天" if row.holding_days is not None else "–"
            rows_html.append(
                f'<tr data-pf-owner="{_esc(lot.owner)}">'
                f'<td class="l"><span class="badge accent">{_esc(lot.owner)}</span><div class="mono small dim">{_esc(lot.buy_date)} ({days_txt})</div></td>'
                f'<td class="l"><b>{_esc(lot.name)}</b> <span class="mono dim small">{_esc(lot.code)}.{_esc(lot.market)}</span>'
                f'<div class="small dim">{type_lbl}{(" · " + _esc(lot.note)) if lot.note else ""}</div></td>'
                f'<td class="mono">{lot.shares:,}<div class="small dim">{lot.shares / 1000:.2f}張</div></td>'
                f'<td class="mono">{lot.buy_price:.2f}<div class="small dim" title="理論零損益 {row.breakeven_price:.2f}；掛保本價賣出淨損益 {row.breakeven_tick_net_pnl:+,} 元">保本掛單 <b>{(row.breakeven_tick_price or row.breakeven_price):.2f}</b></div></td>'
                f'<td class="mono">{row.buy_fee_used:,}<div class="small dim">{fee_tag}({lot.fee_discount}折)</div></td>'
                f'<td class="mono">{row.total_cost:,}</td>'
                f'<td class="mono"><b>{cur_p_txt}</b><div class="small dim">市值 {mv_txt}</div></td>'
                f'<td class="mono dim">{sf_txt} / {st_txt}</td>'
                f'<td class="mono"><b>{_fmt_ntd_pnl(row.unrealized_net_pnl)}</b></td>'
                f'<td class="mono"><b>{_fmt_pct(row.net_roi_pct)}</b></td>'
                f'<td class="pf-risk-cell"><span class="dim">–</span></td>'
                f'</tr>'
            )

    empty_hint = (
        ""
        if has_any
        else '<div class="small dim" style="margin-bottom:10px;">尚未記錄持股、賣出或配息。點擊上方按鈕或下方表單即可登錄，系統會依購買者即時精算未實現、已實現與含息總報酬率。</div>'
    )

    return f"""
    <section class="panel" id="portfolio">
      <div class="sec-head">
        <div>
          <h2 style="margin:0;">03 · 多購買者持股帳本（未實現＋已實現賣出＋現金股利＋含息總報酬率）</h2>
          <div class="small dim mono" id="pf-meta-line">基準日 {as_of} · 持股 {portfolio.lot_count if portfolio else 0} 筆 · 已實現 {len(portfolio.realized_rows) if portfolio else 0} 筆 · 配息 {len(portfolio.dividends) if portfolio else 0} 筆</div>
        </div>
        <div class="actions no-print">
          <button type="button" class="btn primary" data-open-pf="1">💼 管理持股紀錄</button>
          <button type="button" class="btn" id="pf-export-book-btn">⬇️ 匯出完整帳本 YAML</button>
        </div>
      </div>
      {empty_hint}
      {render_m5_portfolio_pro_controls()}
      {render_m5_pnl_calendar_box()}
      <div class="filter-group no-print" id="pf-owner-tabs" style="margin-bottom:12px;"></div>
      <div class="budget-guard-bar no-print" id="pf-budget-guard-bar">
        <div class="bgb-top">
          <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
            <b>💰 總資金預算與現金水位護欄</b>
            <label class="small" style="display:inline-flex;align-items:center;gap:4px;">總預算(萬)<input type="number" id="pf-budget-wan" min="10" step="10" value="300" style="width:76px;padding:3px 6px;font-size:16px;"></label>
            <label class="small" style="display:inline-flex;align-items:center;gap:4px;">核心標的<input type="text" id="pf-core-codes" value="2330,0050" placeholder="2330,0050" style="width:128px;padding:3px 6px;font-size:16px;"></label>
          </div>
          <div class="small mono" id="pf-budget-summary">計算中...</div>
        </div>
        <div class="budget-track"><div class="budget-fill" id="pf-budget-fill" style="width:0%;"></div></div>
        <div class="small" id="pf-budget-alert" style="margin-top:4px;"></div>
      </div>
      <div class="price-strip pf-amt" id="pf-kpi-strip" style="margin-bottom:12px;">
        <div class="p-cell"><div class="lbl">持股成本 / 現值</div><div class="val mono">NT$ {tot_cost:,} / {tot_mv:,}</div></div>
        <div class="p-cell"><div class="lbl">未實現淨損益 (扣稅費 {tot_exit_cost:,})</div><div class="val mono">NT$ {_fmt_ntd_pnl(tot_unr)}</div></div>
        <div class="p-cell"><div class="lbl">已實現賣出淨損益</div><div class="val mono">NT$ {_fmt_ntd_pnl(tot_real)}</div></div>
        <div class="p-cell"><div class="lbl">累計現金股利配息</div><div class="val mono up">NT$ +{tot_div:,}</div></div>
        <div class="p-cell"><div class="lbl">含息總損益 / 總報酬率</div><div class="val mono">NT$ {_fmt_ntd_pnl(tot_with_div)} ({tot_ret_with_div})</div></div>
      </div>

      <div class="sub-panel" style="margin-bottom:12px;">
        <h4 class="subhead">👥 依購買者績效統計總表（未實現 ＋ 已實現 ＋ 現金股利）</h4>
        <div class="scroll pf-amt">
          <table>
            <thead>
              <tr>
                <th class="l">購買者</th><th>持股成本</th><th>目前市值</th><th>未實現損益</th>
                <th>已實現損益</th><th>現金股利</th><th>含息總損益</th><th>含息總報酬率</th>
              </tr>
            </thead>
            <tbody id="pf-owner-stats-tbody">{"".join(owner_rows_html) or '<tr><td colspan="8" class="l dim">尚無購買者紀錄</td></tr>'}</tbody>
          </table>
        </div>
      </div>

      <div class="filter-group no-print" id="pf-subtabs" style="margin-bottom:10px;">
        <button type="button" class="btn primary" data-pf-tab="holdings">📦 目前持股（未實現）</button>
        <button type="button" class="btn" data-pf-tab="realized">💰 已實現賣出紀錄</button>
        <button type="button" class="btn" data-pf-tab="dividends">🎁 現金股利配息紀錄</button>
      </div>

      <div id="pf-pane-holdings">
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th class="l">購買者 / 購入日</th><th class="l">標的 / 稅別</th><th>股數</th><th title="下方保本掛單已依台股官方升降單位(Tick Size)進位，確保扣除手續費與證交稅後不倒賠">買價 / 保本掛單</th>
                <th>購入手續費</th><th>投入總成本</th><th>現價 / 市值</th><th>賣出費 / 證交稅</th>
                <th>未實現淨損益</th><th>淨報酬%</th><th>風險值</th>
              </tr>
            </thead>
            <tbody id="pf-holdings-tbody">{"".join(rows_html) or '<tr><td colspan="11" class="l dim">目前尚無持股紀錄</td></tr>'}</tbody>
          </table>
        </div>
      </div>

      <div id="pf-pane-realized" style="display:none;">
        <div class="sub-panel no-print" style="margin-bottom:10px;">
          <h4 class="subhead">➕ 新增已實現賣出紀錄（自動精算買賣手續費與證交稅）</h4>
          <div class="pf-form-grid">
            <label class="fld">購買者<input id="rz-owner" value="自選股1" placeholder="自選股1"></label>
            <label class="fld">股票代號<input id="rz-code" placeholder="例: 2330"></label>
            <label class="fld">股票名稱<input id="rz-name" placeholder="自動帶入"></label>
            <label class="fld">股數(1張=1000)<input id="rz-shares" type="number" min="1" value="1000"></label>
            <label class="fld">買進日期<input id="rz-buy-date" type="date"></label>
            <label class="fld">買進價格<input id="rz-buy-price" type="number" step="0.01" placeholder="例: 950"></label>
            <label class="fld">賣出日期<input id="rz-sell-date" type="date"></label>
            <label class="fld">賣出價格<input id="rz-sell-price" type="number" step="0.01" placeholder="例: 1080"></label>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <input id="rz-note" placeholder="備註（選填，例：達目標價獲利了結）" style="max-width:360px;">
            <button type="button" class="btn primary" id="rz-add-btn">＋ 新增已實現賣出</button>
          </div>
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th class="l">購買者 / 期間</th><th class="l">標的</th><th>股數</th><th>買價 → 賣價</th>
                <th>投入成本</th><th>賣出淨入帳</th><th>手續費+稅</th><th>已實現淨損益</th><th>報酬%</th><th class="no-print">操作</th>
              </tr>
            </thead>
            <tbody id="pf-realized-tbody"><tr><td colspan="10" class="l dim">尚無已實現賣出紀錄</td></tr></tbody>
          </table>
        </div>
      </div>

      <div id="pf-pane-dividends" style="display:none;">
        <div class="sub-panel no-print" style="margin-bottom:10px;">
          <h4 class="subhead">➕ 新增現金股利配息紀錄（自動計入含息總報酬率）</h4>
          <div class="pf-form-grid">
            <label class="fld">購買者<input id="dv-owner" value="自選股1" placeholder="自選股1"></label>
            <label class="fld">股票代號<input id="dv-code" placeholder="例: 2330"></label>
            <label class="fld">股票名稱<input id="dv-name" placeholder="自動帶入"></label>
            <label class="fld">除息日期<input id="dv-date" type="date"></label>
            <label class="fld">每股現金股利(元)<input id="dv-cps" type="number" step="0.01" placeholder="例: 4.5"></label>
            <label class="fld">參與股數<input id="dv-shares" type="number" min="1" value="1000"></label>
            <label class="fld">備註(選填)<input id="dv-note" placeholder="例：2026 Q3 季配"></label>
            <div style="display:flex;align-items:end;"><button type="button" class="btn primary" id="dv-add-btn" style="width:100%;">＋ 新增配息紀錄</button></div>
          </div>
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th class="l">購買者 / 除息日</th><th class="l">標的</th><th>每股配息</th><th>參與股數</th>
                <th>實領現金股利</th><th class="l">備註</th><th class="no-print">操作</th>
              </tr>
            </thead>
            <tbody id="pf-dividends-tbody"><tr><td colspan="7" class="l dim">尚無現金股利配息紀錄</td></tr></tbody>
          </table>
        </div>
      </div>
    </section>
    """


def _render_backtest_section(backtest: Optional[BacktestReport]) -> str:
    if backtest is None:
        return """
        <section class="panel" id="backtest">
          <div class="sec-head">
            <h2>04 · T+5 / T+10 公開帳本真實績效回測</h2>
            <span class="badge">待執行</span>
          </div>
          <div class="small dim">雙擊 <code>run_backtest.bat</code> 即可驗證 <code>signals_ledger.jsonl</code> 的真實績效。</div>
        </section>
        """

    h5 = backtest.horizons.get("5")
    h10 = backtest.horizons.get("10")
    primary = h5 or h10

    kpi_html = ""
    if primary:
        kpi_html = f"""
        <div class="price-strip" style="margin-bottom:12px;">
          <div class="p-cell"><div class="lbl">T+{primary.horizon} 已到期 / 待到期</div><div class="val mono">{primary.evaluated_count} / {primary.pending_count} 筆</div></div>
          <div class="p-cell"><div class="lbl">一字漲停不可成交</div><div class="val mono">{primary.untradable_count} 筆</div></div>
          <div class="p-cell"><div class="lbl">缺資料</div><div class="val mono">{primary.missing_count} 筆</div></div>
          <div class="p-cell"><div class="lbl">T+{primary.horizon} 平均淨報酬 (扣成本)</div><div class="val mono">{_fmt_pct(primary.avg_net_return_pct)}</div></div>
          <div class="p-cell"><div class="lbl">相對加權指數超額</div><div class="val mono">{_fmt_pct(primary.avg_excess_return_pct)}</div></div>
          <div class="p-cell"><div class="lbl">勝率 / 跑贏大盤率</div><div class="val mono">{f"{primary.win_rate_pct}%" if primary.win_rate_pct is not None else "–"} / {f"{primary.beat_benchmark_rate_pct}%" if primary.beat_benchmark_rate_pct is not None else "–"}</div></div>
        </div>
        """

    horizon_rows = ""
    for h_key, summ in backtest.horizons.items():
        horizon_rows += (
            f'<tr>'
            f'<td class="l mono"><b>T+{_esc(h_key)}</b></td>'
            f'<td class="mono">{summ.total_signals}</td>'
            f'<td class="mono">{summ.evaluated_count}</td>'
            f'<td class="mono">{summ.pending_count}</td>'
            f'<td class="mono">{summ.untradable_count}</td>'
            f'<td class="mono">{summ.missing_count}</td>'
            f'<td class="mono">{_fmt_pct(summ.avg_gross_return_pct)}</td>'
            f'<td class="mono">{_fmt_pct(summ.avg_net_return_pct)}</td>'
            f'<td class="mono">{_fmt_pct(summ.avg_benchmark_return_pct)}</td>'
            f'<td class="mono"><b>{_fmt_pct(summ.avg_excess_return_pct)}</b></td>'
            f'<td class="mono">{f"{summ.win_rate_pct}%" if summ.win_rate_pct is not None else "–"}</td>'
            f'</tr>'
        )

    trade_rows = ""
    if primary and primary.trades:
        status_map = {
            "evaluated": '<span class="badge ok">已驗真</span>',
            "pending": '<span class="badge accent">待到期</span>',
            "untradable_limit_up": '<span class="badge warn">漲停不可成交</span>',
            "missing_data": '<span class="badge bad">缺資料</span>',
        }
        for t in primary.trades[:20]:
            trade_rows += (
                f'<tr>'
                f'<td class="l mono">{_esc(t.trade_date)}</td>'
                f'<td class="l"><b>{_esc(t.name)}</b> <span class="mono dim">{_esc(t.code)}</span></td>'
                f'<td>{_action_badge(t.final_action)}</td>'
                f'<td>{status_map.get(t.status, t.status)}</td>'
                f'<td class="mono">{f"{t.entry_date} ({t.entry_open})" if t.entry_open else "–"}</td>'
                f'<td class="mono">{f"{t.exit_date} ({t.exit_close})" if t.exit_close else (f"剩 {t.remaining_trading_days} 日" if t.remaining_trading_days else "–")}</td>'
                f'<td class="mono">{_fmt_pct(t.net_return_pct)}</td>'
                f'<td class="mono">{_fmt_pct(t.excess_return_pct)}</td>'
                f'</tr>'
            )

    notes_li = "".join(f"<li>{_esc(n)}</li>" for n in backtest.notes)
    trade_table = (
        f'<div class="scroll" style="margin-top:10px;"><table><thead><tr>'
        f'<th class="l">訊號日</th><th class="l">標的</th><th>當時建議</th><th>狀態</th>'
        f'<th>次日開盤進場</th><th>T+{primary.horizon} 退出 / 進度</th><th>淨報酬</th><th>超額報酬</th>'
        f'</tr></thead><tbody>{trade_rows}</tbody></table></div>'
        if trade_rows
        else '<div class="small dim" style="margin-top:8px;">尚無訊號明細。</div>'
    )

    has_eval = bool(primary and primary.evaluated_count > 0)
    pending_n = primary.pending_count if primary else 0
    details_open = " open" if has_eval else ""
    details_summary = (
        f"📋 展開檢視訊號驗真明細（已到期 {primary.evaluated_count} 筆 · 待到期 {pending_n} 筆"
        f"{' · 明細僅列最新 20 筆' if primary.total_signals > 20 else ''}）"
        if primary
        else "📋 展開檢視訊號明細"
    )
    guide_box = (
        '<div class="sub-panel small" style="margin-bottom:10px;line-height:1.6;">'
        '💡 <b>這個區塊做什麼用？</b>這是本系統的<b>「自我測謊成績單（公開驗真帳本）」</b>——每天收盤會自動鎖死當日喊出的建議，'
        '待滿 <b>5 個交易日（T+5）</b> 與 <b>10 個交易日（T+10）</b> 後，自動以次日開盤進場、到期收盤出場並扣除台股稅費，'
        '檢驗系統喊的話到底準不準、有沒有打敗大盤（絕不馬後炮）。'
        + (
            f'<br>⏳ 目前剛累積 <b>{backtest.unique_signal_days} 個交易日</b>，尚有 <b>{pending_n} 筆</b>待滿 5 個交易日後才會自動跳出勝率與報酬率；平時可先收合不佔版面。'
            if not has_eval
            else ""
        )
        + "</div>"
    )

    return f"""
    <section class="panel" id="backtest">
      <div class="sec-head">
        <div>
          <h2 style="margin:0;">04 · 系統準確度公開驗真帳本（T+5 / T+10 成績單）</h2>
          <div class="small dim">次日開盤進場（next_open 口徑）· 自動扣台股手續費與證交稅對照加權指數</div>
        </div>
        <span class="badge accent">累計 {backtest.ledger_records_total} 筆 · {backtest.unique_signal_days} 個交易日</span>
      </div>
      {guide_box}
      {kpi_html}
      <details id="bt-details-wrap"{details_open} style="margin-top:8px;">
        <summary style="cursor:pointer;font-weight:600;font-size:16px;color:var(--accent-hi);padding:4px 0;">{details_summary}</summary>
        <div class="scroll" style="margin-top:8px;">
          <table>
            <thead>
              <tr>
                <th class="l">視窗</th><th>總訊號</th><th>已到期</th><th>待到期</th><th>不可成交</th><th>缺資料</th>
                <th>毛報酬</th><th>扣成本淨報酬</th><th>同期大盤</th><th>淨超額報酬</th><th>勝率</th>
              </tr>
            </thead>
            <tbody>{horizon_rows}</tbody>
          </table>
        </div>
        {trade_table}
        <ul class="bullet-list dim small" style="margin-top:10px;">{notes_li}</ul>
      </details>
    </section>
    """


def render_html_report(
    records: list[StockReportRecord],
    generated_at: str,
    model_id: str,
    elapsed_sec: float,
    watchlist_items: Optional[list[WatchlistItem]] = None,
    backtest: Optional[BacktestReport] = None,
    screener: Optional[MarketScreenerResult] = None,
    portfolio: Optional[PortfolioSummary] = None,
    holdings_lots: Optional[list[HoldingLot]] = None,
    realized_trades: Optional[list[RealizedTrade]] = None,
    dividends: Optional[list[DividendRecord]] = None,
    default_fee_discount: float = 0.6,
    reconcile_notes: Optional[list[str]] = None,
    security_directory: Optional[dict[str, list[str]]] = None,
    market_prices: Optional[dict[str, float]] = None,
    global_markets: Optional[list[GlobalMarketQuote]] = None,
    market_dashboard: Optional[MarketDashboardData] = None,
    us_series_1y: Optional[dict[str, dict[str, object]]] = None,
    anti_trap_status: str = "ok",
    anti_trap_source_status: Optional[dict[str, dict[str, object]]] = None,
) -> str:
    trade_dates = [r.tech.date for r in records if r.tech is not None]
    trade_date = max(trade_dates) if trade_dates else datetime.date.today().strftime("%Y-%m-%d")

    valid_records = [r for r in records if r.tech and r.factors and r.risk]
    avg_score = round(sum(r.risk.adjusted_score for r in valid_records) / len(valid_records), 1) if valid_records else 0.0
    total_red_flags = sum(len(r.risk.red_flags) for r in valid_records)
    # 排雷卡片以「檔」為單位（一檔一卡），KPI 必須計檔數才能對上卡片數；
    # 紅旗「件」數保留在 title 供核對。
    red_flag_records = sum(1 for r in valid_records if r.risk.red_flags)
    strata_pass = sum(1 for r in records if r.ai_mode == "strata_verified")
    total_foreign_5d = sum(r.chips.foreign_5d_lots for r in valid_records if r.chips is not None)
    total_trust_5d = sum(r.chips.trust_5d_lots for r in valid_records if r.chips is not None)

    wl_payload = [
        it.model_dump()
        for it in (watchlist_items if watchlist_items is not None else [r.item for r in records])
    ]
    lots_payload = [
        lot.model_dump()
        for lot in (holdings_lots if holdings_lots is not None else ([row.lot for row in portfolio.rows] if portfolio else []))
    ]
    realized_payload = [
        t.model_dump()
        for t in (realized_trades if realized_trades is not None else ([r.trade for r in portfolio.realized_rows] if portfolio else []))
    ]
    dividends_payload = [
        d.model_dump()
        for d in (dividends if dividends is not None else (list(portfolio.dividends) if portfolio else []))
    ]
    cand_ind_map: dict[str, str] = {}
    cand_tm_map: dict[str, float] = {}
    if screener and screener.all_candidates:
        for c_row in screener.all_candidates:
            cu = c_row.code.upper()
            if c_row.industry:
                cand_ind_map[cu] = c_row.industry
            if c_row.turnover_m > 0:
                cand_tm_map[cu] = c_row.turnover_m

    stock_series_payload: dict[str, dict[str, object]] = {}
    sig_tags_map: dict[str, list[dict[str, str]]] = {}
    for r in records:
        cu_code = r.item.code.upper()
        official_ind = cand_ind_map.get(cu_code) or (r.valuation.industry if (r.valuation and r.valuation.industry) else "")
        sig_tags = (
            list(r.constitution_tags)
            if r.constitution_tags
            else compute_constitution_signals(
                tech=r.tech,
                factors=r.factors,
                risk=r.risk,
                chips=r.chips,
                valuation=r.valuation,
                revenue=r.revenue,
                tf_metrics=r.tf_metrics,
                code=r.item.code,
                rr=(r.signal_gate.computed_rr if r.signal_gate else None),
                industry=official_ind,
                name=r.item.name,
            )
        )
        sig_tags_map[r.item.code] = sig_tags
        ohlc_src = r.ohlc_1y if r.ohlc_1y else r.kline_20d
        vols_src = r.volumes_1y or []
        eff_vol = max(r.tech.volume_lots, r.tech.vol_ma5_lots) if r.tech else 0
        est_tm = cand_tm_map.get(cu_code) or (round(r.tech.close * eff_vol * 1000.0 / 1e6, 2) if r.tech else 0.0)
        radar_obj = None
        if r.tech and r.factors and r.risk:
            m1_pct = None
            if r.tf_metrics and "1m" in r.tf_metrics and r.tf_metrics["1m"].get("pct_change") is not None:
                try:
                    m1_pct = float(r.tf_metrics["1m"]["pct_change"])
                except (TypeError, ValueError):
                    m1_pct = None
            radar_obj = compute_six_axis_radar_and_lights(
                momentum=r.factors.momentum,
                stability=r.factors.stability,
                chips=r.factors.chips,
                value=r.factors.value,
                adjusted_score=r.risk.adjusted_score,
                close=r.tech.close,
                ma5=r.tech.ma5,
                ma20=r.tech.ma20,
                ma60=r.tech.ma60,
                turnover_m=est_tm,
                vol_ma5_lots=r.tech.vol_ma5_lots,
                risk_level=r.risk.risk_level,
                inst_5d_lots=((r.chips.foreign_5d_lots + r.chips.trust_5d_lots) if r.chips else None),
                pct_20d=m1_pct,
            )
        energy_obj = compute_volume_energy_20d(ohlc_src, vols_src) if (ohlc_src and vols_src) else None
        heat_obj = compute_chip_heat_zones(ohlc_src, vols_src) if (ohlc_src and vols_src) else None
        chips_daily_arr = (
            [
                [d.date, d.foreign_lots, d.trust_lots, d.dealer_lots, d.total_lots]
                for d in r.chips.daily_records
            ]
            if r.chips and r.chips.daily_records
            else []
        )
        alerts_arr = [
            {
                "type": a.alert_type,
                "period": a.period,
                "measures": a.measures,
                "count": a.count,
                "reason": a.reason,
            }
            for a in (r.regulatory_alerts or [])
        ]
        margin_obj = None
        if r.margin is not None:
            margin_obj = {
                "date": r.margin.latest_date,
                "balance": r.margin.margin_balance,
                "chg1d": r.margin.margin_change_1d,
                "chg5d": r.margin.margin_change_5d,
                "util": r.margin.margin_utilization_pct,
                "short_bal": r.margin.short_balance,
                "short_chg1d": r.margin.short_change_1d,
                "smr": r.margin.short_margin_ratio_pct,
                "daily": [
                    [m.date, m.margin_balance, m.margin_change, m.short_balance, m.short_change]
                    for m in r.margin.daily_records
                ],
            }
        tdcc_obj = None
        if r.tdcc is not None:
            tdcc_obj = {
                "date": r.tdcc.latest_date,
                "holders": r.tdcc.total_holders,
                "retail": r.tdcc.retail_under10_pct,
                "mid": r.tdcc.mid_10_400_pct,
                "w400": r.tdcc.whale_400_pct,
                "w1000": r.tdcc.whale_1000_pct,
                "w400_h": r.tdcc.whale_400_holders,
                "w1000_h": r.tdcc.whale_1000_holders,
                "w400_wow": r.tdcc.whale_400_wow_diff,
                "w1000_wow": r.tdcc.whale_1000_wow_diff,
            }
        tm_pack = r.time_machine
        if tm_pack is None and r.tech is not None and len(ohlc_src) >= 21:
            _tm_sl = (r.ai_draft.stop_loss if (r.ai_draft and r.ai_draft.stop_loss) else (r.factors.ref_stop_loss if r.factors else None))
            _tm_tp = (r.ai_draft.target_price if (r.ai_draft and r.ai_draft.target_price) else (r.factors.ref_target_price if r.factors else None))
            tm_pack = build_stock_time_machine_pack(
                ohlc_1y=ohlc_src,
                dates_1y=r.ohlc_dates_1y,
                entry=r.tech.close,
                stop=_tm_sl,
                target=_tm_tp,
                support_20d=r.tech.support_20d,
                atr14=r.tech.atr14,
                is_etf=r.item.code.upper().startswith("00"),
                is_disposal=any(a.alert_type == "disposal" and a.is_active for a in (r.regulatory_alerts or [])),
                is_notice=any(a.alert_type == "notice" for a in (r.regulatory_alerts or [])),
                has_red_flag=bool(r.risk and r.risk.red_flags),
            )
        stock_series_payload[r.item.code] = {
            "code": r.item.code,
            "name": r.item.name,
            "market": r.item.market,
            "close": r.tech.close if r.tech else 0.0,
            "pct": r.tech.pct_change if r.tech else 0.0,
            "atr14": r.tech.atr14 if r.tech else None,
            "support_20d": r.tech.support_20d if r.tech else None,
            "ref_stop": (r.ai_draft.stop_loss if (r.ai_draft and r.ai_draft.stop_loss) else (r.factors.ref_stop_loss if r.factors else None)),
            "ref_target": (r.ai_draft.target_price if (r.ai_draft and r.ai_draft.target_price) else (r.factors.ref_target_price if r.factors else None)),
            "tm": tm_pack,
            "prev_close": r.prev_close,
            "day_open": r.day_open,
            "day_high": r.day_high,
            "day_low": r.day_low,
            "vol_lots": r.tech.volume_lots if r.tech else 0,
            "vol_ma5_lots": r.tech.vol_ma5_lots if r.tech else 0,
            "prev_vol_lots": r.prev_volume_lots,
            "pe": r.valuation.pe_ratio if r.valuation else None,
            "pb": r.valuation.pb_ratio if r.valuation else None,
            "dy": r.valuation.dividend_yield_pct if r.valuation else None,
            "rev_ym": r.revenue.year_month if r.revenue else None,
            "rev_yoy": r.revenue.yoy_pct if r.revenue else None,
            "rev_mom": r.revenue.mom_pct if r.revenue else None,
            "turnover_m": est_tm,
            "industry": official_ind,
            "factors": (
                {
                    "momentum": r.factors.momentum,
                    "stability": r.factors.stability,
                    "chips": r.factors.chips,
                    "value": r.factors.value,
                    "composite": r.factors.composite_score,
                    "vol_20d": r.factors.volatility_20d_pct,
                    "mdd_20d": r.factors.max_drawdown_20d_pct,
                    "overhead": r.factors.overhead_supply_pct,
                }
                if r.factors
                else None
            ),
            "radar": radar_obj,
            "energy_20d": energy_obj,
            "heat_zones": heat_obj,
            "action": r.signal_gate.final_action if r.signal_gate else "觀望",
            "risk_level": r.risk.risk_level if r.risk else "medium",
            "risk_score": r.risk.risk_score if r.risk else 0.0,
            "risk_penalty": r.risk.risk_penalty if r.risk else 0.0,
            "risk_flags": list(r.risk.risk_flags[:4]) if r.risk else [],
            "red_flags": list(r.risk.red_flags[:3]) if r.risk else [],
            "red_flag_capped": bool(r.risk.red_flag_capped) if r.risk else False,
            "score": r.risk.adjusted_score if r.risk else 0.0,
            "ohlc": ohlc_src,
            "dates": r.ohlc_dates_1y,
            "vols": r.volumes_1y,
            "macd": r.macd_1y,
            "intraday": r.intraday_5m,
            "tech_60m": r.tech_60m.model_dump() if r.tech_60m else None,
            "bobo_cao": r.bobo_cao.model_dump() if r.bobo_cao else None,
            "anti_trap": r.anti_trap.model_dump() if r.anti_trap else None,
            "chart_60m": r.chart_60m.model_dump() if r.chart_60m else None,
            "chips_daily": chips_daily_arr,
            "margin": margin_obj,
            "tdcc": tdcc_obj,
            "alerts": alerts_arr,
            "sig_tags": sig_tags,
            "tf": r.tf_metrics,
        }
    hot_rankings_payload: dict[str, list[dict[str, object]]] = {}
    market_index_series_payload: dict[str, dict[str, object]] = {}
    market_futures_chips_payload: Optional[dict[str, object]] = None
    if market_dashboard:
        if market_dashboard.hot_rankings:
            for rk, items_h in market_dashboard.hot_rankings.items():
                hot_rankings_payload[rk] = [x.model_dump() for x in items_h]
        for mq_item in list(market_dashboard.major_indices or []) + list(market_dashboard.macro_indicators or []):
            market_index_series_payload[mq_item.symbol] = {
                "symbol": mq_item.symbol,
                "name": mq_item.name,
                "category": mq_item.category,
                "trade_date": mq_item.trade_date,
                "close": mq_item.close,
                "change": mq_item.change,
                "pct_change": mq_item.pct_change,
                "turnover_b": mq_item.turnover_b,
                "note": mq_item.note,
                "sparkline": mq_item.sparkline,
                "ohlc": mq_item.ohlc_1y,
                "dates": mq_item.dates_1y,
                "vols": mq_item.volumes_1y,
            }
        if market_dashboard.futures_chips is not None:
            market_futures_chips_payload = market_dashboard.futures_chips.model_dump()
    if global_markets:
        for gq in global_markets:
            if gq.symbol not in market_index_series_payload:
                market_index_series_payload[gq.symbol] = {
                    "symbol": gq.symbol,
                    "name": gq.name,
                    "category": "global_us" if gq.region == "US" else "global_in",
                    "trade_date": gq.trade_date,
                    "close": gq.close,
                    "change": gq.change,
                    "pct_change": gq.pct_change,
                    "turnover_b": None,
                    "note": "美股前日收盤" if gq.region == "US" else "印度股市前日收盤",
                    "sparkline": gq.sparkline,
                    "ohlc": gq.ohlc_1y,
                    "dates": gq.dates_1y,
                    "vols": gq.volumes_1y,
                }
    all_candidates_payload: list[dict[str, object]] = []
    if screener and screener.all_candidates:
        for c_row in screener.all_candidates:
            all_candidates_payload.append(
                {
                    "c": c_row.code,
                    "n": c_row.name,
                    "m": c_row.market,
                    "i": c_row.industry,
                    "p": c_row.close,
                    "pct": c_row.pct_change,
                    "vl": c_row.volume_lots,
                    "tm": c_row.turnover_m,
                    "pe": c_row.pe_ratio,
                    "pb": c_row.pb_ratio,
                    "dy": c_row.dividend_yield_pct,
                    "mom": c_row.rev_mom_pct,
                    "yoy": c_row.rev_yoy_pct,
                    "cyoy": c_row.rev_cum_yoy_pct,
                    "f5": c_row.foreign_5d_lots,
                    "t5": c_row.trust_5d_lots,
                    "fs": c_row.foreign_streak_days,
                    "ts": c_row.trust_streak_days,
                    "rf": c_row.has_red_flag,
                    "disp": c_row.is_disposal,
                    "not": c_row.is_notice,
                    "lu": c_row.is_limit_up,
                    "w400": c_row.whale_400_pct,
                    "smr": c_row.short_margin_ratio_pct,
                    "th": classify_screener_themes(c_row.code, c_row.name, c_row.industry),
                }
            )
    screener_industry_payload: dict[str, list[dict[str, object]]] = {}
    screener_bridge_meta_payload: dict[str, object] = {
        "generated_at": "",
        "trade_date": trade_date,
        "universe_scanned": 0,
        "passed_liquidity": 0,
        "red_flag_excluded": 0,
        "disposal_codes": [],
        "notice_codes": [],
        "notes": [],
        "anti_trap_status": anti_trap_status,
        "anti_trap_source_status": dict(anti_trap_source_status or {}),
    }
    if screener is not None:
        screener_industry_payload["all"] = [
            p.model_dump()
            for p in (list(screener.add_picks) + list(screener.hold_picks) + list(screener.watch_picks))
        ]
        for ind_name, picks in (screener.industry_top_picks or {}).items():
            screener_industry_payload[ind_name] = [p.model_dump() for p in picks]
        screener_bridge_meta_payload = {
            "generated_at": screener.generated_at,
            "trade_date": trade_date,
            "universe_scanned": int(screener.universe_scanned or 0),
            "passed_liquidity": int(screener.passed_liquidity or 0),
            "red_flag_excluded": int(screener.red_flag_excluded or 0),
            "disposal_codes": sorted({
                f"{str(a.code).strip().upper()}.{'TWO' if str(a.market).upper() == 'TWO' else 'TW'}"
                for a in (screener.disposal_list or [])
                if getattr(a, "is_active", True) and a.code
            }),
            "notice_codes": sorted({
                f"{str(a.code).strip().upper()}.{'TWO' if str(a.market).upper() == 'TWO' else 'TW'}"
                for a in (screener.notice_list or [])
                if getattr(a, "is_active", True) and a.code
            }),
            "notes": list(screener.notes or []),
            "anti_trap_status": anti_trap_status,
            "anti_trap_source_status": dict(anti_trap_source_status or {}),
        }

    # 內嵌全台股簡稱字典（靜態 HTML 也能離線 0ms 自動查出任何代號之官方名稱與上市/上櫃別）
    embedded_dir: dict[str, list[str]] = {}
    for code, meta in BUILTIN_FALLBACK_REGISTRY.items():
        embedded_dir[code] = [meta["name"], meta["market"], infer_security_type(code)]
    if security_directory:
        embedded_dir.update(security_directory)
    for r in records:
        if r.item.name and r.item.name.upper() != r.item.code.upper():
            embedded_dir.setdefault(r.item.code.upper(), [r.item.name, r.item.market, infer_security_type(r.item.code)])

    # 內嵌已知現價表（自選股 + 持股 + 全市場 1,800+ 檔收盤價）
    known_prices: dict[str, float] = {}
    if market_prices:
        for k, v in market_prices.items():
            if v is not None and v > 0:
                known_prices[str(k).upper()] = round(float(v), 2)
    for r in valid_records:
        if r.tech is not None:
            known_prices[r.item.code.upper()] = r.tech.close
    if portfolio:
        for row in portfolio.rows:
            if row.current_price is not None:
                known_prices[row.lot.code.upper()] = row.current_price

    reconcile_banner = ""
    if reconcile_notes:
        reconcile_banner = (
            '<div class="ok-box" style="margin-top:12px;">🔧 <b>官方主檔自動校正</b>：'
            + _esc("；".join(reconcile_notes))
            + "</div>"
        )

    exposures = compute_sector_concentration(records)
    over_buckets = [e.bucket for e in exposures if e.overconcentrated]
    sector_bars = "".join(
        f'<div class="bar-row"><span style="white-space:nowrap;">{_esc(e.bucket)}</span>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{min(100.0, max(6.0, e.share_pct)):.1f}%;background:{"var(--warn)" if e.overconcentrated else "var(--accent-hi)"}"></div></div>'
        f'<span class="bar-num">{e.count} ({e.share_pct:.0f}%)</span></div>'
        for e in exposures
    )
    sector_warn_html = (
        f'<div class="warn-box" style="margin-top:8px;margin-bottom:0;">⚠️ 產業集中提醒：<b>{_esc("、".join(over_buckets))}</b> 佔自選股達 50% 以上，建議適度分散不同產業桶。</div>'
        if over_buckets
        else '<div class="small dim" style="margin-top:6px;">✓ 自選股產業桶分佈均衡，無單一板塊過度擁擠。</div>'
    )

    red_flag_cards: list[str] = []
    for r in valid_records:
        if r.risk and r.risk.red_flags:
            red_flag_cards.append(
                f'<div class="alert-card"><b>{_esc(r.item.code)} {_esc(r.item.name)}</b> '
                f'<span class="badge bad">紅旗封頂</span>'
                f'<div class="small" style="margin-top:4px;">{_esc("；".join(r.risk.red_flags))}</div></div>'
            )
    anti_trap_health_banner = ""
    if anti_trap_status != "ok":
        degraded = [
            f"{k}={v.get('status')}"
            for k, v in (anti_trap_source_status or {}).items()
            if isinstance(v, dict) and v.get("status") not in (None, "ok")
        ]
        deg_txt = "、".join(degraded) if degraded else anti_trap_status
        b_cls = "bad" if anti_trap_status == "unavailable" else "warn"
        b_lbl = "反養套殺關鍵風控資料不足（一鍵買進已阻斷）" if anti_trap_status == "unavailable" else "反養套殺部分輔助來源缺漏（已降級標示）"
        anti_trap_health_banner = (
            f'<div class="alert-card" data-anti-trap-status="{_esc(anti_trap_status)}" style="margin-bottom:8px;">'
            f'<b>🛡️ {b_lbl}</b> <span class="badge {b_cls}">{_esc(anti_trap_status.upper())}</span>'
            f'<div class="small" style="margin-top:4px;">異常／缺漏來源：{_esc(deg_txt)}</div></div>'
        )
    mine_body = anti_trap_health_banner + (
        "".join(red_flag_cards)
        if red_flag_cards
        else f'<div class="ok-box">✓ 已完成 {len(valid_records)} 檔自選股之官方重訊與財經新聞排雷，未檢出未解決之減持 / 搜索 / 違約 / 裁罰 / 下市紅旗。</div>'
    )

    overview_rows: list[str] = []
    sorted_records = sorted(
        records,
        key=lambda r: (r.risk.adjusted_score if r.risk else -1.0),
        reverse=True,
    )
    for idx, r in enumerate(sorted_records, start=1):
        grps = list(r.item.groups) if r.item.groups else [r.item.group or "自選股1"]
        grps_attr = "|" + "|".join(grps) + "|"
        grp_badges = " ".join(f'<span class="badge accent">{_esc(g)}</span>' for g in grps)
        if not r.tech or not r.factors or not r.risk:
            overview_rows.append(
                f'<tr data-wl-code="{_esc(r.item.code)}" data-wl-groups="{_esc(grps_attr)}"><td class="tf-rank"><div class="wl-rank-wrap"><button type="button" class="wl-pin-dot" data-pin-code="{_esc(r.item.code)}" title="鎖定此標的固定在上方，不隨表頭排序變動（再點解鎖）" aria-label="鎖定 {_esc(r.item.code)}"></button><span class="rank-num">{idx}</span></div></td><td class="l col-target"><b>{_esc(r.item.name)}</b> <span class="mono dim small">{_esc(r.item.code)}.{_esc(r.item.market)}</span></td>'
                f'<td colspan="11" class="l dim">DataGate 阻斷：{_esc("; ".join(r.data_gate.blocking_errors))}</td>'
                f'<td class="col-ops no-print"><button type="button" class="btn wl-row-btn wl-edit-grp-btn" data-code="{_esc(r.item.code)}" title="編輯或移動所屬自選分組">✏️編輯</button> <button type="button" class="btn danger wl-row-btn wl-row-remove-btn" data-code="{_esc(r.item.code)}" title="從自選股移除">移除</button></td></tr>'
            )
            continue
        act = r.signal_gate.final_action if r.signal_gate else "觀望"
        rr_val = r.signal_gate.computed_rr if (r.signal_gate and r.signal_gate.computed_rr is not None) else None
        rr_txt = f'{rr_val:.2f}x' if rr_val is not None else "–"
        rr_hint = ""
        if rr_val is not None:
            eff_vol_py = max(r.tech.volume_lots, r.tech.vol_ma5_lots)
            est_tm_py = r.tech.close * eff_vol_py * 1000.0 / 1e6
            if r.risk.adjusted_score >= 60.0 and rr_val >= 1.5 and r.risk.risk_level != "high" and not r.risk.red_flag_capped and (est_tm_py >= 500.0 or eff_vol_py >= 5000):
                rr_hint = '<div class="uni-sub" style="color:var(--down);font-weight:700;">🎯黃金</div>'
            elif r.risk.adjusted_score >= 60.0 and rr_val < 1.5:
                rr_hint = '<div class="uni-sub" style="color:var(--warn);">⏳等拉回</div>'
            elif rr_val >= 1.5 and (r.risk.adjusted_score < 50.0 or r.risk.risk_level == "high" or r.risk.red_flag_capped):
                rr_hint = '<div class="uni-sub up" style="font-weight:700;">🔪接刀</div>'
        m1 = r.tf_metrics.get("1m") if r.tf_metrics else None
        pct_init = float(m1["pct_change"]) if (m1 and m1.get("pct_change") is not None) else r.tech.pct_change
        bias_init = float(m1["bias_pct"]) if (m1 and m1.get("bias_pct") is not None) else r.tech.bias_ma5_pct
        f_init = int(m1["foreign_lots"]) if (m1 and m1.get("foreign_lots") is not None) else (r.chips.foreign_5d_lots if r.chips else None)
        t_init = int(m1["trust_lots"]) if (m1 and m1.get("trust_lots") is not None) else (r.chips.trust_5d_lots if r.chips else None)
        ch_days_init = int(m1["chips_days"]) if (m1 and m1.get("chips_days") is not None) else (5 if r.chips else 0)
        ch_exact_init = bool(m1.get("chips_exact", True)) if m1 else False
        f5_html = _fmt_lots(f_init)
        t5_html = _fmt_lots(t_init)
        if f_init is not None or t_init is not None:
            ch_sum_init = (f_init or 0) + (t_init or 0)
            ch_sub_note = f"合 {_fmt_lots(ch_sum_init)}張" if (ch_exact_init or ch_days_init == 0) else f"合 {_fmt_lots(ch_sum_init)}張·{ch_days_init}日"
            ch_note = f'<div class="uni-sub dim">{ch_sub_note}</div>'
        else:
            ch_note = ""
        ov_txt = f"{r.factors.overhead_supply_pct:.0f}%" if r.factors.overhead_supply_pct is not None else "–"
        pe_txt = f"{r.valuation.pe_ratio:.1f}" if (r.valuation and r.valuation.pe_ratio is not None) else "–"
        dy_txt = f"{r.valuation.dividend_yield_pct:.1f}%" if (r.valuation and r.valuation.dividend_yield_pct is not None) else "–"
        macd_20 = r.macd_1y[-22:] if r.macd_1y else []
        bias_html = _fmt_pct(bias_init, 1)
        reg_badges = ""
        for al in (r.regulatory_alerts or []):
            if al.alert_type == "disposal" and al.is_active:
                reg_badges += ' <span class="badge bad" title="' + _esc(al.period or al.measures) + '">🚫處置</span>'
            elif al.alert_type == "notice":
                reg_badges += f' <span class="badge warn" title="{_esc(al.reason[:60])}">⚠️注意</span>'
        cu_ov = r.item.code.upper()
        ov_ind = cand_ind_map.get(cu_ov) or (r.valuation.industry if (r.valuation and r.valuation.industry) else "")
        meta_row_html = _render_wl_target_meta_html(
            r.item.code,
            ov_ind,
            r.tech.volume_lots,
            r.tech.vol_ma5_lots,
            r.tech.pct_change,
        )
        ov_score_tip = (
            f"{r.item.name} ({r.item.code}) 綜合分 {r.risk.adjusted_score:.1f}｜"
            f"動能(30%) {r.factors.momentum:.1f} · 穩定(20%) {r.factors.stability:.1f} · "
            f"籌碼(25%) {r.factors.chips:.1f} · 估值(25%) {r.factors.value:.1f}｜"
            f"原分 {r.factors.composite_score:.1f} − 風險扣分 {r.risk.risk_penalty:.1f}"
        )
        overview_rows.append(
            f'<tr data-wl-code="{_esc(r.item.code)}" data-wl-groups="{_esc(grps_attr)}">'
            f'<td class="tf-rank"><div class="wl-rank-wrap"><button type="button" class="wl-pin-dot" data-pin-code="{_esc(r.item.code)}" title="鎖定此標的固定在上方，不隨表頭排序變動（再點解鎖）" aria-label="鎖定 {_esc(r.item.code)}"></button><span class="rank-num {"top" if idx <= 2 else ""}">{idx}</span></div></td>'
            f'<td class="l col-target"><a href="javascript:void(0)" class="wl-stock-link" data-stock-code="{_esc(r.item.code)}" title="點擊在右欄即時顯示詳細資料"><b>{_esc(r.item.name)}</b></a> <span class="mono dim code-sub">{_esc(r.item.code)}.{_esc(r.item.market)}</span>{reg_badges}'
            f'{meta_row_html}</td>'
            f'<td class="mono tf-close"><div class="px-main">{r.tech.close:.2f}</div><div class="today-chg">今 {_fmt_pct(r.tech.pct_change)}</div></td>'
            f'<td class="mono tf-pct">{_fmt_pct(pct_init)}</td>'
            f'<td class="kline-cell" data-code="{_esc(r.item.code)}" title="點擊開啟詳細 K 線與 MACD 互動視窗"><div class="spark-frame">{_render_mini_kline_svg(r.ohlc_1y[-22:] if r.ohlc_1y else r.kline_20d)}</div></td>'
            f'<td class="macd-cell" data-code="{_esc(r.item.code)}" title="點擊開啟詳細 K 線與 MACD 互動視窗"><div class="spark-frame">{_render_mini_macd_svg(macd_20)}</div></td>'
            f'<td class="mono col-bias-ov"><div class="tf-bias">{bias_html}</div><div class="uni-sub dim">套 <span class="tf-ov">{ov_txt}</span></div></td>'
            f'<td class="mono tf-pe"><div>{pe_txt}</div><div class="uni-sub dim">殖 {dy_txt}</div></td>'
            f'<td class="mono tf-rr"><div>{rr_txt}</div>{rr_hint}</td>'
            f'<td class="mono tf-score score-hover-cell" data-ov-score-code="{_esc(r.item.code)}" aria-label="{_esc(ov_score_tip)}"><b>{r.risk.adjusted_score:.1f}</b></td>'
            f'<td class="l tf-blade">{_render_blade_cell_from_snapshot(r.tech_60m)}{_render_bobo_badge_html(r.bobo_cao)}</td>'
            f'<td class="mono tf-chips col-chips"><div>{f5_html} / {t5_html}</div>{ch_note}</td>'
            f'<td class="tf-act col-act"><div>{_action_badge(act)} {_risk_badge(r.risk.risk_level)}</div><span class="risk-badge-container" data-code="{_esc(r.item.code)}">{_constitution_badges_html(sig_tags_map.get(r.item.code, []))}</span></td>'
            f'<td class="col-ops no-print"><button type="button" class="btn wl-row-btn wl-edit-grp-btn" data-code="{_esc(r.item.code)}" title="編輯或移動所屬自選分組">編輯</button> <button type="button" class="btn danger wl-row-btn wl-row-remove-btn" data-code="{_esc(r.item.code)}" title="從自選股移除">移除</button></td>'
            f'</tr>'
        )

    detail_cards: list[str] = []
    for r in sorted_records:
        if not r.tech or not r.factors or not r.risk:
            continue
        act = r.signal_gate.final_action if r.signal_gate else "觀望"
        conf = r.ai_draft.confidence if r.ai_draft else "中"
        buy_lo = r.ai_draft.buy_low if (r.ai_draft and r.ai_draft.buy_low) else r.factors.ref_buy_low
        buy_hi = r.ai_draft.buy_high if (r.ai_draft and r.ai_draft.buy_high) else r.factors.ref_buy_high
        sl = r.ai_draft.stop_loss if r.ai_draft else r.factors.ref_stop_loss
        tp = r.ai_draft.target_price if r.ai_draft else r.factors.ref_target_price
        rr = r.signal_gate.computed_rr if r.signal_gate else None

        override_html = (
            f'<div class="warn-box">⚠️ <b>守門員強制覆寫</b>：{_esc(r.signal_gate.override_reason)}</div>'
            if (r.signal_gate and r.signal_gate.override_reason)
            else ""
        )
        risk_flags_html = (
            " ".join(f'<span class="badge warn">{_esc(fl)}</span>' for fl in r.risk.risk_flags)
            if r.risk.risk_flags
            else '<span class="badge ok">無顯著技術/籌碼異常</span>'
        )

        if r.valuation:
            q_pills = "".join(
                f'<span class="q-pill">{_esc(q.period)}: <b>{q.eps if q.eps is not None else "–"}</b></span>'
                for q in r.valuation.quarterly_history[:6]
            )
            val_html = (
                f'<div class="kv-grid">'
                f'<div><span class="lbl">本益比 PE</span><b class="mono">{r.valuation.pe_ratio or "–"}</b></div>'
                f'<div><span class="lbl">股價淨值比 PB</span><b class="mono">{r.valuation.pb_ratio or "–"}</b></div>'
                f'<div><span class="lbl">殖利率</span><b class="mono">{f"{r.valuation.dividend_yield_pct}%" if r.valuation.dividend_yield_pct is not None else "–"}</b></div>'
                f'<div><span class="lbl">近四季 EPS</span><b class="mono">{r.valuation.trailing_eps or "–"}</b></div>'
                f'<div><span class="lbl">市值(億)</span><b class="mono">{r.valuation.market_cap_b or "–"}</b></div>'
                f'</div>'
                + (f'<div class="small dim" style="margin-top:6px;">近期單季 EPS：{q_pills}</div>' if q_pills else "")
            )
        else:
            val_html = '<div class="small dim">ETF 或查無個股估值數據</div>'

        rev_html = (
            f'<div class="small" style="margin-top:6px;">最新月營收 (<b>{_esc(r.revenue.year_month)}</b>)：'
            f'YoY {_fmt_pct(r.revenue.yoy_pct)} · MoM {_fmt_pct(r.revenue.mom_pct)} · 累計 YoY {_fmt_pct(r.revenue.cum_yoy_pct)}</div>'
            if r.revenue
            else '<div class="small dim" style="margin-top:6px;">月營收：無（ETF 或尚未申報）</div>'
        )

        m4_extra = ""
        if r.tdcc is not None:
            wow_s = f" (週 {r.tdcc.whale_400_wow_diff:+.2f}%)" if r.tdcc.whale_400_wow_diff is not None else ""
            m4_extra += (
                f'<div class="small mono" style="margin-top:6px;">🐋 <b>集保大戶</b> ({_esc(r.tdcc.latest_date)})：'
                f'400張以上 <b class="up">{r.tdcc.whale_400_pct:.1f}%</b>{wow_s} · '
                f'1000張以上 <b>{r.tdcc.whale_1000_pct:.1f}%</b> · 散戶&lt;10張 {r.tdcc.retail_under10_pct:.1f}% · 股東 {r.tdcc.total_holders:,} 人</div>'
            )
        if r.margin is not None:
            smr_s = f"{r.margin.short_margin_ratio_pct:.2f}%" if r.margin.short_margin_ratio_pct is not None else "–"
            m4_extra += (
                f'<div class="small mono" style="margin-top:4px;">💳 <b>融資融券</b> ({_esc(r.margin.latest_date)})：'
                f'融資 <b>{r.margin.margin_balance:,}</b> 張 (日 {_fmt_lots(r.margin.margin_change_1d)} / 5日 {_fmt_lots(r.margin.margin_change_5d)}) · '
                f'融券 <b>{r.margin.short_balance:,}</b> 張 · 券資比 <b>{smr_s}</b></div>'
            )
        chips_html = _render_stock_chips_panel_html(r.item.code, r.chips) + m4_extra

        if r.ai_draft:
            cat_li = "".join(f"<li>{_esc(x)}</li>" for x in r.ai_draft.catalysts) or "<li class='dim'>無顯著新增催化</li>"
            watch_li = "".join(f"<li>{_esc(x)}</li>" for x in r.ai_draft.watch_items) or "<li class='dim'>觀察月線支撐與量能</li>"
            inv_li = "".join(f"<li>{_esc(x)}</li>" for x in r.ai_draft.invalidators) or "<li class='dim'>收盤有效跌破停損防守位</li>"
            news_rows = ""
            for nv in r.ai_draft.news_verdicts:
                s_cls = "up" if nv.sentiment > 0 else ("down" if nv.sentiment < 0 else "dim")
                s_txt = "利多" if nv.sentiment > 0 else ("利空" if nv.sentiment < 0 else "中性")
                c_cls = "ok" if nv.credibility in ("官方", "已確認") else ("warn" if nv.credibility == "未證實" else "accent")
                news_rows += (
                    f'<tr><td class="mono small">{_esc(nv.news_id)}</td>'
                    f'<td><span class="badge {c_cls}">{_esc(nv.credibility)}</span></td>'
                    f'<td class="{s_cls}"><b>{s_txt}</b></td>'
                    f'<td class="l">{_esc(nv.summary)}</td></tr>'
                )
            news_score = r.signal_gate.computed_news_score if r.signal_gate else 0.0
            news_table = (
                f'<div class="scroll" style="margin-top:8px;"><table><thead><tr><th>編號</th><th>可信度</th><th>方向</th><th class="l">查證摘要（Python 確定性加權總分：{news_score:+.1f}）</th></tr></thead><tbody>{news_rows}</tbody></table></div>'
                if news_rows
                else '<div class="small dim" style="margin-top:6px;">本期無需計分之重大消息。</div>'
            )
            ai_block = (
                f'<div class="thesis-box"><div class="small dim">Strata 核心論點（耗時 {r.ai_elapsed_sec:.1f}s · 嘗試 {r.ai_attempts} 次）</div>'
                f'<div style="font-weight:700;margin:3px 0 6px;">{_esc(r.ai_draft.thesis or r.ai_draft.rationale)}</div>'
                f'<p class="prose">{_esc(r.ai_draft.rationale)}</p></div>'
                f'<div class="grid three-col" style="margin-top:10px;">'
                f'<div class="sub-panel"><h4 class="subhead">潛在催化</h4><ul class="bullet-list">{cat_li}</ul></div>'
                f'<div class="sub-panel"><h4 class="subhead">後續追蹤</h4><ul class="bullet-list">{watch_li}</ul></div>'
                f'<div class="sub-panel"><h4 class="subhead">推翻條件</h4><ul class="bullet-list">{inv_li}</ul></div>'
                f'</div>'
                f'{news_table}'
            )
        else:
            ai_block = f'<div class="warn-box">目前為純量化規則降級模式（{_esc(r.ai_error or "未啟用 Strata")}），以下價位由 ATR 與 20 日支撐壓力確定性計算。</div>'

        tech_reasons_li = "".join(f"<li>{_esc(x)}</li>" for x in r.tech.tech_reasons)
        blade_html = _render_blade_line_html(r.tech_60m)
        blade60m_reading = _render_blade60m_reading_html(r.tech_60m)
        mode_badge = '<span class="badge accent">Strata 已驗證</span>' if r.ai_mode == "strata_verified" else '<span class="badge warn">規則降級</span>'

        bias_badge = (
            f'<span class="badge bad">⚠️ MA5乖離 +{r.tech.bias_ma5_pct:.1f}% 嚴禁追高</span>'
            if r.tech.bias_ma5_pct > 5.0
            else f'<span class="badge">MA5乖離 {r.tech.bias_ma5_pct:+.1f}%</span>'
        )
        bull_badge = '<span class="badge ok">均線多頭排列</span>' if r.tech.ma_bull_aligned else ""
        b4_buy_html = "".join(f'<span class="badge ok">買點:{_esc(x)}</span>' for x in r.tech.best_four_buy)
        b4_sell_html = "".join(f'<span class="badge warn">賣點:{_esc(x)}</span>' for x in r.tech.best_four_sell)
        card_grps = list(r.item.groups) if r.item.groups else [r.item.group or "自選股1"]
        card_grps_attr = "|" + "|".join(card_grps) + "|"
        card_grp_badges = " ".join(f'<span class="badge accent">{_esc(g)}</span>' for g in card_grps)
        card_reg_badges = "".join(
            (f' <span class="badge bad">🚫處置 {_esc(a.period or a.measures)}</span>' if (a.alert_type == "disposal" and a.is_active) else f' <span class="badge warn">⚠️注意({a.count}次)</span>')
            for a in (r.regulatory_alerts or [])
        )
        card_tm_pack = stock_series_payload.get(r.item.code, {}).get("tm")
        card_tm_mc = card_tm_pack.get("mc") if isinstance(card_tm_pack, dict) else None
        card_tm_pre = card_tm_pack.get("pretrade") if isinstance(card_tm_pack, dict) else None
        card_tm_setups = card_tm_pack.get("setups") if isinstance(card_tm_pack, dict) else []
        if isinstance(card_tm_mc, dict) and card_tm_mc.get("available"):
            _tm_st = str((card_tm_pre or {}).get("status") or "PASS")
            _tm_setup_pills = "".join(
                f' <span class="badge accent" style="padding:1px 6px;font-size:16px;" title="{_esc(str(s.get("detail") or ""))}">{_esc(str(s.get("label") or ""))}</span>'
                for s in (card_tm_setups or [])
            )
            card_tm_html = (
                f'<div class="sub-panel" style="margin-top:10px;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">'
                f'<h4 class="subhead" style="margin:0;">⏱️ 萬次模擬（10,000次歷史日K重抽樣 · {int(card_tm_mc.get("horizon_days", 10))}日）'
                f' <span class="tm-gate-badge tm-gate-{_esc(_tm_st)}">{_esc(_tm_st)}</span>{_tm_setup_pills}</h4>'
                f'<button type="button" class="btn primary sc-open-tm-btn no-print" data-tm-code="{_esc(r.item.code)}" style="padding:3px 10px;font-size:16px;">⏱️ 開啟互動萬次模擬與風控</button>'
                f'</div>'
                f'<div class="small mono" style="display:flex;gap:12px;flex-wrap:wrap;align-items:center;">'
                f'<span>萬次先觸目標 <b class="up">{float(card_tm_mc.get("p_target_pct", 0)):.1f}%</b></span>'
                f'<span>萬次先觸停損 <b class="down">{float(card_tm_mc.get("p_stop_pct", 0)):.1f}%</b></span>'
                f'<span>萬次到期未觸價 <b>{float(card_tm_mc.get("p_neither_pct", 0)):.1f}%</b></span>'
                f'<span>萬次收紅勝率 <b>{float(card_tm_mc.get("p_green_pct", 0)):.1f}%</b></span>'
                f'<span>萬次平均期望 <b>{float(card_tm_mc.get("avg_R", 0)):+.3f}R</b></span>'
                f'<span>萬次到期中位價 <b>{float(card_tm_mc.get("median_close", 0)):.2f}</b>（P5 {float(card_tm_mc.get("p5_close", 0)):.1f} ~ P95 {float(card_tm_mc.get("p95_close", 0)):.1f}）</span>'
                f'<span>萬次P95最大回撤 <b class="down">{float(card_tm_mc.get("max_dd_p95_pct", 0)):.1f}%</b></span>'
                f'</div>'
                f'<div class="small dim" style="margin-top:4px;">{_esc(str(card_tm_mc.get("verdict") or ""))}</div>'
                f'</div>'
            )
        else:
            card_tm_html = ""
        detail_cards.append(f"""
        <article class="panel stock-card" id="stock-{_esc(r.item.code)}" data-wl-code="{_esc(r.item.code)}" data-wl-groups="{_esc(card_grps_attr)}">
          <div class="sec-head">
            <div>
              <h3 style="margin:0;font-size:21px;">{_esc(r.item.name)} <span class="mono dim">{_esc(r.item.code)}.{_esc(r.item.market)}</span> {card_grp_badges}{card_reg_badges}</h3>
              <div class="small dim mono">收盤 {r.tech.close:.2f} ({r.tech.pct_change:+.2f}%) · 成交 {r.tech.volume_lots} 張 (5日均 {r.tech.vol_ma5_lots}) · 日期 {r.tech.date}</div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              {_action_badge(act)}
              <span class="badge">信心度：{_esc(conf)}</span>
              {_risk_badge(r.risk.risk_level)}{_constitution_badges_html(sig_tags_map.get(r.item.code, []), inline=True)}
              {mode_badge}
            </div>
          </div>
          {override_html}
          <div class="price-strip">
            <div class="p-cell"><div class="lbl">建議分批買進區間</div><div class="val mono">{buy_lo:.2f} ~ {buy_hi:.2f}</div></div>
            <div class="p-cell"><div class="lbl">風險防守停損價</div><div class="val mono down">{sl:.2f}</div></div>
            <div class="p-cell"><div class="lbl">反彈壓力目標價</div><div class="val mono up">{tp:.2f}</div></div>
            <div class="p-cell"><div class="lbl">Python 複算風報比</div><div class="val mono">{f"{rr:.2f}x" if rr is not None else "–"}</div></div>
            <div class="p-cell"><div class="lbl">風險調整綜合分</div><div class="val mono">{r.risk.adjusted_score:.1f} / 100</div></div>
          </div>
          {card_tm_html}

          <div class="sub-panel sc-chart-panel" data-sc-code="{_esc(r.item.code)}" style="margin-top:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
              <h4 class="subhead" style="margin:0;">📈 多週期 K 線與 MACD 互動圖（1日～近1年）</h4>
              <div class="no-print" style="display:flex;gap:6px;align-items:center;">
                <button type="button" class="btn sc-open-modal-btn" data-sc-code="{_esc(r.item.code)}" style="padding:3px 10px;font-size:16px;">🔍 開啟詳細視窗</button>
              </div>
            </div>
            <div class="seg-btns no-print" style="margin-bottom:8px;">
              <button type="button" class="btn primary sc-view-btn" data-sc-view="daily">📈 日線 K 線</button>
              <button type="button" class="btn sc-view-btn" data-sc-view="blade60m">⚔️ 60分 · 三刀流</button>
            </div>
            <div class="sc-daily-wrap">
              <div class="seg-btns sc-tf-btns no-print" style="margin-bottom:8px;">{render_tf_buttons_html("data-sc-key", "data-sc-bars", default_key="1m")}</div>
              <div class="sc-hover-bar small mono dim" style="margin-bottom:6px;min-height:20px;"></div>
              <div class="sc-kline-stage" style="margin-bottom:6px;"></div>
              <div class="sc-macd-stage"></div>
            </div>
            <div class="sc-blade60m-wrap" style="display:none;">
              <div class="small mono" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:6px;">{blade60m_reading}</div>
              <div class="small dim" style="margin-bottom:6px;">60 分 K（台股 09:00–13:30 一天約 4 根完整 60 分 K＋30 分鐘尾巴）：張飛 20MA ≈ 4–5 天、關羽 60MA ≈ 13–15 天、劉備 240MA ≈ 53–60 天（季線）。三刀流只在 60 分鐘 K 線上，日線 MA20／MA60 不是三刀流。</div>
              <div class="sc-blade60m-hover small mono dim" style="margin-bottom:6px;min-height:20px;"></div>
              <div class="sc-blade60m-stage"></div>
            </div>
          </div>

          <div class="grid two-col" style="margin-top:12px;">
            <div class="sub-panel">
              <h4 class="subhead">多因子評分與風險標籤（扣分 -{r.risk.risk_penalty}）</h4>
              {_factor_bar("動能技術", r.factors.momentum)}
              {_factor_bar("波動穩定", r.factors.stability)}
              {_factor_bar("法人籌碼", r.factors.chips)}
              {_factor_bar("估值營收", r.factors.value)}
              <div style="margin-top:8px;display:flex;gap:5px;flex-wrap:wrap;">{risk_flags_html}</div>
            </div>
            <div class="sub-panel">
              <h4 class="subhead">技術面與波動結構（技術分 {r.tech.tech_score:+d}）</h4>
              <div class="small mono dim">MA5 {r.tech.ma5} · MA10 {r.tech.ma10} · MA20 {r.tech.ma20} · MA60 {r.tech.ma60 or "不足"}</div>
              {blade_html}
              {_render_bobo_detail_line_html(r.bobo_cao)}
              <div class="small mono dim" style="margin-bottom:6px;">KD({r.tech.kd_k}/{r.tech.kd_d}) · RSI14 {r.tech.rsi14} · ATR14 {r.tech.atr14} · 20日回撤 {r.factors.max_drawdown_20d_pct}% · 上方套牢 {r.factors.overhead_supply_pct}%</div>
              <div style="display:flex;gap:5px;flex-wrap:wrap;margin-bottom:6px;">{bias_badge}{bull_badge}{b4_buy_html}{b4_sell_html}</div>
              <ul class="bullet-list">{tech_reasons_li}</ul>
            </div>
          </div>

          <div class="grid two-col" style="margin-top:10px;">
            <div class="sub-panel">
              <h4 class="subhead">估值、季報 EPS 與月營收</h4>
              {val_html}
              {rev_html}
            </div>
            <div class="sub-panel">
              <h4 class="subhead">三大法人籌碼動向（截至 {r.chips.latest_date if r.chips else "–"}）</h4>
              {chips_html}
            </div>
          </div>

          {_render_anti_trap_detail_html(r.anti_trap)}
          {_render_mustbuy_alert_html(getattr(r, 'mustbuy_alert', None))}

          <div style="margin-top:12px;">{ai_block}</div>
        </article>
        """)

    wl_codes_set = {
        it.code.upper()
        for it in (watchlist_items if watchlist_items is not None else [r.item for r in records])
    }
    chips_dates = [r.chips.latest_date for r in valid_records if r.chips and r.chips.latest_date]
    margin_dates = [r.margin.latest_date for r in valid_records if r.margin and r.margin.latest_date]
    tdcc_dates = [r.tdcc.latest_date for r in valid_records if r.tdcc and r.tdcc.latest_date]
    global_dates = [q.trade_date for q in (global_markets or []) if q.trade_date]
    if market_dashboard and market_dashboard.macro_indicators:
        global_dates.extend(m.trade_date for m in market_dashboard.macro_indicators if m.trade_date)
    data_timestamps = {
        "trade_date": trade_date,
        "chips_date": max(chips_dates) if chips_dates else "–",
        "margin_date": max(margin_dates) if margin_dates else "–",
        "tdcc_date": max(tdcc_dates) if tdcc_dates else "–",
        "global_date": max(global_dates) if global_dates else "–",
    }
    cloud_status_bar = render_cloud_status_and_timestamps_bar(
        generated_at=generated_at,
        timestamps=data_timestamps,
    )
    master_tf_buttons = render_tf_buttons_html("data-tf-key", "data-tf-bars", default_key="1m", compact=True)
    chart_detail_modal = render_chart_detail_modal()
    market_detail_modal = render_market_detail_modal()
    market_dashboard_section = render_market_dashboard_section(market_dashboard)
    bottom_ticker_bar = render_bottom_ticker_bar(market_dashboard, global_markets=global_markets)
    wl_view_switcher, wl_split_and_wall = render_watchlist_view_switcher_and_panes()
    global_markets_section = _render_global_markets_section(global_markets)
    wl_risk_tags_map: dict[str, tuple[str, list[dict[str, str]]]] = {}
    for r in valid_records:
        if r.risk is not None:
            wl_risk_tags_map[r.item.code.upper()] = (r.risk.risk_level, sig_tags_map.get(r.item.code, []))
    screener_section = _render_screener_section(
        screener,
        watchlist_codes=wl_codes_set,
        wl_risk_tags_map=wl_risk_tags_map,
    )
    portfolio_section = _render_portfolio_section(portfolio)
    backtest_section = _render_backtest_section(backtest)

    return f"""<!doctype html>
<html lang="zh-Hant" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>台股本地 AI 雷達 · 量化投研日報 ({_esc(trade_date)})</title>
<script>(function(){{try{{var t=localStorage.getItem("tw_stock_radar_theme_v1");document.documentElement.setAttribute("data-theme",(t==="dark"||t==="light")?t:"light");}}catch(e){{}}}})();</script>
<style>
:root {{
  --bg: #09090b; --surface: #111115; --sub: #17171d; --ink: #f4f4f5; --ink-2: #d4d4d8;
  --muted: #8e8e9a; --border: rgba(255,255,255,0.09); --border-strong: rgba(255,255,255,0.18);
  --glass: rgba(9,9,11,0.88); --accent: #3b82f6; --accent-hi: #60a5fa; --accent-soft: rgba(59,130,246,0.14);
  --up: #f87171; --up-soft: rgba(248,113,113,0.13);
  --down: #34d399; --down-soft: rgba(52,211,153,0.13);
  --warn: #fbbf24; --warn-soft: rgba(251,191,36,0.14); --chip: rgba(255,255,255,0.06);
  --font-sans: "Microsoft JhengHei", "PingFang TC", "Inter", -apple-system, BlinkMacSystemFont, sans-serif;
  --font-mono: "JetBrains Mono", "Cascadia Mono", Consolas, monospace;
}}
:root[data-theme="light"] {{
  --bg: #f8fafc; --surface: #ffffff; --sub: #f1f5f9; --ink: #0f172a; --ink-2: #334155;
  --muted: #64748b; --border: rgba(15,23,42,0.1); --border-strong: rgba(15,23,42,0.2);
  --glass: rgba(248,250,252,0.92); --accent: #1d4ed8; --accent-hi: #2563eb; --accent-soft: rgba(37,99,235,0.1);
  --up: #dc2626; --up-soft: rgba(220,38,38,0.09);
  --down: #059669; --down-soft: rgba(5,150,105,0.1);
  --warn: #b45309; --warn-soft: rgba(180,83,9,0.1); --chip: rgba(15,23,42,0.06);
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; background: var(--bg); color: var(--ink);
  background-image: radial-gradient(ellipse 75% 300px at 50% -60px, var(--accent-soft), transparent 72%);
  font: 17.5px/1.65 var(--font-sans); -webkit-font-smoothing: antialiased;
}}
a {{ color: var(--accent-hi); text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
.topbar {{ position: sticky; top: 0; z-index: 40; background: var(--glass); border-bottom: 1px solid var(--border); backdrop-filter: blur(12px); }}
.topbar-inner {{ max-width: 1740px; margin: 0 auto; padding: 10px 20px; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: nowrap; }}
.brand {{ font-weight: 700; font-size: 18px; display: inline-flex; align-items: center; gap: 8px; white-space: nowrap; flex-shrink: 0; }}
.actions {{ display: flex; gap: 6px; align-items: center; flex-wrap: wrap; justify-content: flex-end; }}
.topbar .actions .btn {{ padding: 5px 10px; font-size: 16px; white-space: nowrap; }}
.btn {{ border: 1px solid var(--border); background: var(--surface); color: var(--ink-2); border-radius: 8px; padding: 6px 12px; font: inherit; font-size: 16px; cursor: pointer; font-weight: 500; }}
.btn:hover {{ border-color: var(--accent-hi); color: var(--ink); }}
.btn.primary {{ background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }}
.btn.primary:hover {{ opacity: 0.92; }}
.dsa-nav-btn {{ display: inline-flex; align-items: center; gap: 4px; text-decoration: none !important; color: var(--accent-hi); background: var(--accent-soft); border: 1px solid rgba(59,130,246,0.38); font-weight: 700; transition: all 0.14s ease; }}
.dsa-nav-btn:hover {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
.global-mkt-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }}
@media (max-width: 1080px) {{ .global-mkt-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
@media (max-width: 560px) {{ .global-mkt-grid {{ grid-template-columns: 1fr; }} }}
.mkt-sym-sub {{ font-size: 16px; font-weight: 500; opacity: 0.78; }}
#global-markets .mkt-lbl {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.btn.danger {{ color: var(--up); border-color: rgba(248,113,113,0.35); background: var(--up-soft); padding: 3px 10px; font-size: 16px; }}
.quick-add-btn {{ padding: 3px 10px; font-size: 16px; }}
.quick-add-btn.in-wl {{ background: var(--accent-soft); border-color: var(--accent-hi); color: var(--accent-hi); font-weight: 600; }}
.wl-row-flash {{ outline: 2px solid var(--accent-hi); background: var(--accent-soft) !important; }}
.filter-group {{ display: flex; gap: 7px; flex-wrap: wrap; align-items: center; }}
.tab-bar {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; background: var(--sub); border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; margin-bottom: 12px; }}
.uni-slim-bar, #master-tf-tabs {{ flex-wrap: nowrap; gap: 3px; padding: 4px 8px; border-radius: 9px; margin-bottom: 7px; overflow-x: auto; scrollbar-width: thin; align-items: center; }}
.uni-slim-bar .tf-bar-lbl, #master-tf-tabs .tf-bar-lbl {{ font-size: 16px; font-weight: 700; color: var(--muted); white-space: nowrap; flex-shrink: 0; margin-right: 3px; }}
.uni-slim-bar .btn, #master-tf-tabs .btn {{ padding: 2px 6.5px; font-size: 16px; line-height: 1.35; border-radius: 6px; white-space: nowrap; flex-shrink: 0; }}
.uni-slim-bar .tf-bar-sep, #master-tf-tabs .tf-bar-sep {{ width: 1px; height: 15px; background: var(--border-strong); margin: 0 4px; flex-shrink: 0; }}
#master-tf-tabs .tf-bar-actions {{ display: inline-flex; align-items: center; gap: 4px; margin-left: auto; flex-shrink: 0; }}
.scr-ind-ribbon {{ display: flex; align-items: flex-start; gap: 6px; margin-bottom: 6px; }}
.scr-ind-ribbon #scr-industry-tabs {{ flex: 1 1 auto; min-width: 0; margin-bottom: 0; }}
.scr-ind-ribbon.expanded #scr-industry-tabs {{ flex-wrap: wrap; overflow-x: visible; }}
.scr-ind-expand-btn {{ flex-shrink: 0; padding: 4px 9px; font-size: 16px; line-height: 1.35; border-radius: 8px; white-space: nowrap; background: var(--sub); color: var(--muted); }}
.scr-ind-expand-btn:hover {{ color: var(--ink); border-color: var(--accent-hi); }}
.scr-chips-status-inline {{ font-size: 16px; white-space: nowrap; margin-left: auto; flex-shrink: 0; }}
.sc-chips-panel {{ display: flex; flex-direction: column; gap: 6px; }}
.sc-chips-streak-bar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 5px; }}
.sc-st-pill {{ display: inline-flex; align-items: center; padding: 1.5px 7px; border-radius: 4px; font-size: 16px; font-weight: 600; background: var(--chip); color: var(--muted); border: 1px solid var(--border); white-space: nowrap; }}
.sc-st-pill.up-soft {{ background: var(--up-soft); color: var(--up); border-color: rgba(248,113,113,0.28); }}
.sc-st-pill.down-soft {{ background: var(--down-soft); color: var(--down); border-color: rgba(52,211,153,0.28); }}
.sc-chips-unit {{ font-size: 16px; margin-left: auto; white-space: nowrap; }}
.sc-chips-tier {{ border: 1px solid var(--border); border-radius: 7px; background: var(--surface); overflow: hidden; }}
.sc-chips-matrix {{ width: 100%; border-collapse: collapse; table-layout: fixed; font-variant-numeric: tabular-nums; }}
.sc-chips-matrix th, .sc-chips-matrix td {{ padding: 3.5px 3px; border-bottom: 1px solid var(--border); font-size: 16px; text-align: right; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.sc-chips-matrix thead th {{ font-size: 16px; font-weight: 700; color: var(--muted); background: var(--sub); }}
.sc-chips-matrix .sc-ch-row-lbl {{ width: 46px; padding-left: 7px; padding-right: 4px; text-align: left; font-size: 16px; color: var(--ink-2); }}
.sc-chips-matrix th.sc-ch-hi {{ color: var(--accent-hi); background: var(--accent-soft); }}
.sc-chips-matrix td.sc-ch-hi {{ background: rgba(59,130,246,0.038); }}
.sc-chips-matrix tr.sc-ch-tot-row td {{ border-bottom: none; background: var(--sub); font-weight: 700; }}
.sc-chips-matrix tr.sc-ch-tot-row td.sc-ch-hi {{ background: rgba(59,130,246,0.075); }}
.sc-chips-daily-det {{ margin-top: 1px; border: 1px solid var(--border); border-radius: 7px; padding: 4px 8px; background: var(--surface); }}
.sc-chips-daily-det summary {{ cursor: pointer; font-size: 16px; font-weight: 600; color: var(--accent-hi); user-select: none; }}
.sc-chips-daily-scroll {{ max-height: 210px; overflow-y: auto; margin-top: 5px; }}
.sc-chips-daily-tbl {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }}
.sc-chips-daily-tbl th, .sc-chips-daily-tbl td {{ padding: 3.5px 6px; font-size: 16px; border-bottom: 1px solid var(--border); }}
.sc-chips-daily-tbl thead th {{ position: sticky; top: 0; background: var(--sub); z-index: 2; font-size: 16px; }}
.tf-row {{ display: flex; gap: 12px; flex-wrap: wrap; align-items: center; justify-content: space-between; margin-bottom: 12px; }}
.tf-bar {{ display: flex; gap: 6px; flex-wrap: wrap; align-items: center; background: var(--sub); border: 1px solid var(--border); border-radius: 10px; padding: 7px 10px; }}
.tf-bar .tf-lbl {{ font-size: 16px; font-weight: 600; color: var(--muted); margin-right: 4px; }}
.tf-bar .btn {{ padding: 4px 10px; font-size: 16px; }}
main {{ max-width: 1740px; margin: 0 auto; padding: 22px 20px 64px; }}
.eyebrow {{ font-family: var(--font-mono); font-size: 16px; font-weight: 600; letter-spacing: 0.08em; color: var(--accent-hi); }}
h1 {{ margin: 4px 0 8px; font-size: 28px; }}
.meta-row {{ font-family: var(--font-mono); font-size: 16px; color: var(--muted); display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }}
.sec-pills {{ display: flex; flex-wrap: wrap; gap: 7px; margin-top: 12px; }}
.sec-pill {{ padding: 4px 12px; border-radius: 999px; font-size: 16px; color: var(--ink-2); background: var(--surface); border: 1px solid var(--border); }}
.sec-pill:hover {{ border-color: var(--accent-hi); color: var(--accent-hi); text-decoration: none; }}
.panel {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; margin-top: 18px; }}
.sec-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 14px; flex-wrap: wrap; }}
.sec-head h2 {{ margin: 0; font-size: 20px; }}
.subhead {{ margin: 0 0 8px; font-size: 17px; color: var(--ink); }}
.sub-panel {{ background: var(--sub); border: 1px solid var(--border); border-radius: 9px; padding: 14px 16px; }}
.kpi-strip {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 1px; background: var(--border); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; margin-top: 14px; }}
.kpi-cell {{ background: var(--surface); padding: 14px 16px; }}
.kpi-cell .lbl {{ font-size: 16px; color: var(--muted); }}
.kpi-cell .val {{ font-size: 21px; font-weight: 700; margin-top: 2px; font-family: var(--font-mono); }}
.price-strip {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px; margin-top: 8px; }}
.p-cell {{ background: var(--sub); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; }}
.p-cell .lbl {{ font-size: 16px; color: var(--muted); }}
.p-cell .val {{ font-size: 18.5px; font-weight: 700; margin-top: 2px; }}
@media (max-width: 860px) {{ .kpi-strip, .price-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.grid {{ display: grid; gap: 12px; }}
.two-col {{ grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); }}
.three-col {{ grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); }}
.kv-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; }}
.kv-grid .lbl {{ display: block; font-size: 16px; color: var(--muted); }}
.badge {{ display: inline-block; padding: 3px 9px; border-radius: 5px; font-size: 16px; font-weight: 600; background: var(--chip); color: var(--muted); border: 1px solid var(--border); }}
.badge.accent {{ color: var(--accent-hi); background: var(--accent-soft); border-color: rgba(59,130,246,0.3); }}
.badge.ok {{ color: var(--down); background: var(--down-soft); border-color: rgba(52,211,153,0.3); }}
.badge.bad {{ color: var(--up); background: var(--up-soft); border-color: rgba(248,113,113,0.35); }}
.badge.warn {{ color: var(--warn); background: var(--warn-soft); border-color: rgba(251,191,36,0.35); }}
.sig-tag-row {{ display: flex; gap: 3px; flex-wrap: wrap; justify-content: flex-end; margin-top: 2px; }}
.badge.sig-5add {{ color: #fb7185; background: rgba(244,63,94,0.16); border-color: rgba(244,63,94,0.45); font-weight: 700; }}
.badge.sig-wkup {{ color: #fb923c; background: rgba(249,115,22,0.16); border-color: rgba(249,115,22,0.45); font-weight: 700; }}
.badge.sig-3esc {{ color: #ffffff; background: #dc2626; border-color: #ef4444; font-weight: 700; }}
.badge.sig-long {{ color: #38bdf8; background: rgba(14,165,233,0.16); border-color: rgba(56,189,248,0.45); font-weight: 700; }}
.badge.sig-gold {{ color: #10b981; background: rgba(16,185,129,0.18); border-color: rgba(16,185,129,0.55); font-weight: 700; }}
.badge.sig-wait {{ color: #fbbf24; background: rgba(251,191,36,0.16); border-color: rgba(251,191,36,0.45); font-weight: 700; }}
.badge.sig-knife {{ color: #ffffff; background: #b91c1c; border-color: #ef4444; font-weight: 700; }}
.badge.sig-lowliq {{ color: #94a3b8; background: rgba(148,163,184,0.16); border-color: rgba(148,163,184,0.4); }}
.badge.sig-cyc {{ color: #d97706; background: rgba(217,119,6,0.15); border-color: rgba(217,119,6,0.4); }}
.badge.sig-chweak {{ color: #f59e0b; background: rgba(245,158,11,0.15); border-color: rgba(245,158,11,0.4); }}
.badge.sig-chdiv {{ color: #fb923c; background: rgba(234,88,12,0.16); border-color: rgba(249,115,22,0.48); font-weight: 700; }}
.badge.sig-techweak {{ color: #ffffff; background: #dc2626; border-color: #ef4444; font-weight: 700; }}
.badge.sig-revweak {{ color: #fda4af; background: rgba(225,29,72,0.18); border-color: rgba(244,63,94,0.5); font-weight: 700; }}
.badge.sig-trap-block {{ color: #ffffff; background: #991b1b; border-color: #ef4444; font-weight: 800; box-shadow: 0 0 0 1px rgba(239,68,68,0.45); }}
.badge.sig-trap-warn {{ color: #fde68a; background: rgba(217,119,6,0.24); border-color: rgba(245,158,11,0.65); font-weight: 700; }}
.anti-trap-box {{ padding: 10px 13px; border-radius: 9px; border: 1px solid var(--border); background: var(--sub); }}
.anti-trap-box.block {{ background: rgba(220,38,38,0.10); border-color: rgba(239,68,68,0.55); border-left: 4px solid #dc2626; }}
.anti-trap-box.warn {{ background: rgba(245,158,11,0.10); border-color: rgba(245,158,11,0.55); border-left: 4px solid #d97706; }}
.anti-trap-box.ok {{ background: var(--down-soft); border-color: rgba(52,211,153,0.3); }}
[data-theme="light"] .badge.sig-5add {{ color: #be123c; background: rgba(225,29,72,0.10); border-color: rgba(225,29,72,0.35); }}
[data-theme="light"] .badge.sig-wkup {{ color: #c2410c; background: rgba(234,88,12,0.10); border-color: rgba(234,88,12,0.35); }}
[data-theme="light"] .badge.sig-3esc {{ color: #ffffff; background: #dc2626; border-color: #b91c1c; }}
[data-theme="light"] .badge.sig-long {{ color: #0369a1; background: rgba(2,132,199,0.10); border-color: rgba(2,132,199,0.35); }}
[data-theme="light"] .badge.sig-gold {{ color: #047857; background: rgba(5,150,105,0.12); border-color: rgba(5,150,105,0.45); }}
[data-theme="light"] .badge.sig-wait {{ color: #a16207; background: rgba(202,138,4,0.12); border-color: rgba(202,138,4,0.4); }}
[data-theme="light"] .badge.sig-knife {{ color: #ffffff; background: #b91c1c; border-color: #991b1b; }}
[data-theme="light"] .badge.sig-lowliq {{ color: #475569; background: rgba(100,116,139,0.12); border-color: rgba(100,116,139,0.35); }}
[data-theme="light"] .badge.sig-cyc {{ color: #92400e; background: rgba(180,83,9,0.10); border-color: rgba(180,83,9,0.35); }}
[data-theme="light"] .badge.sig-chweak {{ color: #b45309; background: rgba(217,119,6,0.10); border-color: rgba(217,119,6,0.35); }}
[data-theme="light"] .badge.sig-chdiv {{ color: #c2410c; background: rgba(234,88,12,0.11); border-color: rgba(234,88,12,0.42); font-weight: 700; }}
[data-theme="light"] .badge.sig-techweak {{ color: #ffffff; background: #dc2626; border-color: #b91c1c; font-weight: 700; }}
[data-theme="light"] .badge.sig-revweak {{ color: #be123c; background: rgba(225,29,72,0.11); border-color: rgba(225,29,72,0.4); }}
[data-theme="light"] .badge.sig-trap-block {{ color: #ffffff; background: #b91c1c; border-color: #991b1b; }}
[data-theme="light"] .badge.sig-trap-warn {{ color: #92400e; background: rgba(245,158,11,0.16); border-color: rgba(217,119,6,0.55); }}
.wl-grp-pill {{ display: inline-flex; align-items: center; gap: 4px; padding: 1px 6px; font-size: 16px; margin: 1px 3px 1px 0; }}
.wl-grp-x {{ border: none; background: transparent; color: inherit; cursor: pointer; font-size: 16px; font-weight: 800; line-height: 1; padding: 0 2px; border-radius: 3px; opacity: 0.72; }}
.wl-grp-x:hover {{ opacity: 1; background: rgba(239,68,68,0.22); color: var(--up); }}
.wl-tab-chip {{ display: inline-flex; align-items: center; gap: 2px; }}
.wl-tab-rename-ic {{ border: none; background: transparent; color: inherit; cursor: pointer; font-size: 16px; padding: 0 3px; opacity: 0.65; border-radius: 4px; }}
.wl-tab-rename-ic:hover {{ opacity: 1; background: rgba(255,255,255,0.22); }}
#pf-tbody tr.pf-editing-row, #pf-rz-tbody tr.pf-editing-row {{ background: var(--accent-soft); outline: 1.5px solid var(--accent-hi); }}
#pf-tbody tr.pf-selling-row {{ background: var(--warn-soft); outline: 1.5px solid var(--warn); }}
.pf-modal-kpi-bar {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin: 8px 0 10px; }}
@media (max-width: 780px) {{ .pf-modal-kpi-bar {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.pf-kpi-mini {{ padding: 7px 10px; border-radius: 8px; background: var(--sub); border: 1px solid var(--border); }}
.pf-kpi-mini .lbl {{ font-size: 16px; color: var(--muted); }}
.pf-kpi-mini .val {{ font-size: 16px; font-weight: 700; margin-top: 2px; }}
.pf-sell-panel {{ margin: 8px 0 10px; padding: 11px 13px; border-radius: 10px; background: var(--warn-soft); border: 1.5px solid rgba(245,158,11,0.55); box-shadow: 0 6px 18px rgba(245,158,11,0.12); }}
.pf-sell-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-top: 8px; }}
@media (max-width: 820px) {{ .pf-sell-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.pf-sell-opt-box {{ margin: 6px 0 10px; padding: 9px 11px; border-radius: 9px; background: var(--sub); border: 1px dashed var(--border-strong); }}
.pf-sell-opt-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 7px; font-size: 16px; font-weight: 600; color: var(--ink-2); }}
.pf-sell-opt-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }}
@media (max-width: 820px) {{ .pf-sell-opt-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.pf-dual-inp {{ display: grid; grid-template-columns: 1fr 1fr; gap: 5px; }}
.pf-quick-pills {{ display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }}
.pf-quick-pill {{ padding: 1px 6px; border-radius: 4px; font-size: 16px; font-weight: 600; cursor: pointer; border: 1px solid var(--border-strong); background: var(--surface); color: var(--ink-2); line-height: 1.4; transition: all 0.12s; }}
.pf-quick-pill:hover {{ border-color: var(--accent-hi); color: var(--accent-hi); background: var(--accent-soft); }}
.pf-date-hint {{ font-size: 16px; color: var(--muted); font-family: var(--font-mono); margin-top: 3px; min-height: 14px; line-height: 1.3; }}
.pf-date-hint b {{ color: var(--accent-hi); }}
#pf-modal label.fld {{ font-size: 16px; gap: 3px; }}
#pf-modal input, #pf-modal select {{ font-size: 16px; padding: 6px 9px; }}
.btn.sell-btn {{ color: #d97706; border-color: rgba(217,119,6,0.45); background: rgba(245,158,11,0.10); font-weight: 700; }}
.btn.sell-btn:hover {{ background: rgba(245,158,11,0.22); border-color: #d97706; }}
[data-theme="dark"] .btn.sell-btn {{ color: #fbbf24; border-color: rgba(251,191,36,0.45); background: rgba(251,191,36,0.12); }}
.wl-rank-wrap {{ display: inline-flex; align-items: center; justify-content: center; gap: 4px; white-space: nowrap; }}
.wl-pin-dot {{ position: relative; width: 14px; height: 14px; padding: 0; border: none; background: transparent; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; border-radius: 50%; }}
.wl-pin-dot::before {{ content: ""; width: 8px; height: 8px; border-radius: 50%; border: 1.5px solid var(--muted); background: transparent; opacity: 0.45; transition: all 0.14s ease; }}
.wl-pin-dot:hover::before {{ opacity: 1; border-color: #f59e0b; background: rgba(245,158,11,0.25); transform: scale(1.18); }}
.wl-pin-dot.pinned::before {{ opacity: 1; border-color: #d97706; background: #f59e0b; box-shadow: 0 0 0 3px rgba(245,158,11,0.24); transform: scale(1.1); }}
#overview-tbody tr.wl-row-pinned {{ box-shadow: inset 3px 0 0 #f59e0b; background: rgba(245,158,11,0.055); }}
[data-theme="light"] #overview-tbody tr.wl-row-pinned {{ background: rgba(245,158,11,0.065); }}
.scr-chip-day-btn {{ padding: 3px 9px; font-size: 16px; min-width: 42px; }}
.wl-suggest-menu {{ display: flex; flex-wrap: wrap; gap: 6px; padding: 6px 8px; margin: 2px 0 8px; border-radius: 8px; background: var(--sub); border: 1px solid var(--border); }}
.wl-suggest-item {{ display: inline-flex; align-items: center; gap: 5px; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--border); background: var(--panel); color: var(--text); font-size: 16px; cursor: pointer; transition: all 0.12s; }}
.wl-suggest-item:hover {{ border-color: var(--accent-hi); background: var(--accent-soft); color: var(--accent-hi); }}
.scr-stock-link {{ color: var(--accent-hi); text-decoration: none; cursor: pointer; }}
.scr-stock-link:hover {{ text-decoration: underline; }}
.wl-meta-row {{ margin-top: 3px; display: flex; align-items: center; gap: 6px; flex-wrap: nowrap; }}
.wl-cat-tag {{ display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 16px; font-weight: 600; line-height: 1.35; background: var(--chip); color: var(--muted); border: 1px solid var(--border); white-space: nowrap; max-width: 74px; overflow: hidden; text-overflow: ellipsis; }}
.wl-vol-chip {{ display: inline-flex; align-items: center; gap: 4px; font-size: 16px; white-space: nowrap; }}
.wl-vol-track {{ display: inline-block; width: 38px; height: 6px; border-radius: 999px; background: var(--chip); overflow: hidden; border: 1px solid var(--border); vertical-align: middle; }}
.wl-vol-fill {{ display: block; height: 100%; border-radius: 999px; transition: width 0.2s ease; }}
.wl-vol-fill.up {{ background: var(--up); }}
.wl-vol-fill.down {{ background: var(--down); }}
.wl-vol-fill.flat {{ background: var(--muted); }}
.wl-vol-txt {{ font-size: 16px; font-weight: 600; }}
.wl-vol-txt.up {{ color: var(--up); }}
.wl-vol-txt.down {{ color: var(--down); }}
.wl-vol-txt.flat {{ color: var(--muted); }}
.budget-guard-bar {{ padding: 10px 14px; border-radius: 10px; background: var(--sub); border: 1px solid var(--border); margin-bottom: 12px; }}
.bgb-top {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; }}
.budget-track {{ height: 9px; border-radius: 999px; background: var(--chip); overflow: hidden; }}
.budget-fill {{ height: 100%; border-radius: 999px; transition: width 0.25s ease; background: var(--down); }}
.ok-box {{ padding: 11px 14px; border-radius: 8px; background: var(--down-soft); border: 1px solid rgba(52,211,153,0.28); color: var(--down); font-size: 16.5px; }}
.warn-box {{ padding: 10px 13px; border-radius: 8px; background: var(--warn-soft); border: 1px solid rgba(251,191,36,0.35); color: var(--warn); font-size: 18px; margin-bottom: 10px; }}
.alert-card {{ padding: 11px 13px; border-radius: 8px; background: var(--up-soft); border: 1px solid rgba(248,113,113,0.35); margin-bottom: 8px; }}
.thesis-box {{ background: var(--sub); border-left: 3px solid var(--accent-hi); border-radius: 8px; padding: 12px 15px; }}
.bar-row {{ display: grid; grid-template-columns: 116px 1fr 76px; align-items: center; gap: 8px; margin-bottom: 6px; font-size: 16px; }}
.bar-track {{ height: 8px; border-radius: 999px; background: var(--chip); overflow: hidden; }}
.bar-fill {{ height: 100%; background: var(--accent-hi); border-radius: 999px; }}
.bar-num {{ text-align: right; font-family: var(--font-mono); font-weight: 600; }}
.q-pill {{ display: inline-block; margin: 2px 4px 0 0; padding: 2px 8px; border-radius: 4px; background: var(--chip); border: 1px solid var(--border); font-family: var(--font-mono); font-size: 16px; color: var(--ink-2); }}
.scroll {{ overflow-x: auto; }}
table {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }}
th, td {{ padding: 10px 10px; text-align: right; border-bottom: 1px solid var(--border); font-size: 16px; white-space: nowrap; }}
th {{ color: var(--muted); font-size: 16px; background: var(--sub); }}
th.l, td.l {{ text-align: left; white-space: normal; }}
th.th-sort, span.th-sort {{ cursor: pointer; user-select: none; transition: color 0.12s, background 0.12s; }}
th.th-sort:hover, span.th-sort:hover {{ color: var(--accent-hi); background: var(--accent-soft); border-radius: 4px; }}
th.th-sort.sort-active, span.th-sort.sort-active {{ color: var(--accent-hi); }}
.sort-ind {{ display: inline-block; margin-left: 2px; font-size: 16px; opacity: 0.45; }}
th.th-sort.sort-active .sort-ind {{ opacity: 1; font-weight: 700; }}
.radar-unified-table {{ border-collapse: separate; border-spacing: 0; width: 100%; }}
.radar-unified-table thead th {{ white-space: nowrap; padding: 6.5px 3.5px; font-size: 16px; font-weight: 700; color: var(--muted); background: var(--sub); border-top: 1px solid var(--border); border-bottom: 1.5px solid var(--border-strong); letter-spacing: 0.015em; }}
.radar-unified-table thead th:first-child {{ border-top-left-radius: 8px; }}
.radar-unified-table thead th:last-child {{ border-top-right-radius: 8px; }}
.radar-unified-table tbody td {{ padding: 5.5px 3.5px; font-size: 16px; line-height: 1.24; vertical-align: middle; border-bottom: 1px solid var(--border); transition: background 0.12s ease; }}
.radar-unified-table tbody tr:hover td {{ background: rgba(59,130,246,0.045); }}
[data-theme="dark"] .radar-unified-table tbody tr:hover td {{ background: rgba(96,165,250,0.075); }}
.radar-unified-table .badge {{ padding: 1px 5px; font-size: 16px; line-height: 1.38; font-weight: 600; white-space: nowrap; border-radius: 4px; letter-spacing: 0.01em; }}
.radar-unified-table .blade-cell-wrap {{ display: inline-flex; flex-wrap: wrap; gap: 3px; align-items: center; }}
.radar-unified-table .blade-pill {{ white-space: nowrap; }}
.radar-unified-table .blade-sub {{ font-size: 16px; padding: 0.5px 4px; }}
.radar-unified-table .px-main {{ font-weight: 700; font-size: 16px; color: var(--ink); letter-spacing: -0.01em; }}
.radar-unified-table .code-sub {{ font-size: 16px; letter-spacing: 0.01em; }}
.radar-unified-table .rank-num {{ min-width: 19px; height: 19px; font-size: 16px; font-weight: 600; border-radius: 4px; }}
.radar-unified-table .spark-frame {{ display: inline-flex; align-items: center; justify-content: center; padding: 1.5px 3px; border-radius: 5px; background: var(--sub); border: 1px solid var(--border); transition: border-color 0.12s ease; cursor: pointer; }}
.radar-unified-table .spark-frame:hover {{ border-color: var(--accent-hi); }}
.radar-unified-table .kline {{ width: 58px; height: 22px; display: block; }}
.radar-unified-table td.tf-close {{ line-height: 1.18; }}
.radar-unified-table .today-chg {{ font-size: 16px; color: var(--muted); margin-top: 2px; white-space: nowrap; }}
.radar-unified-table .uni-sub {{ font-size: 16px; line-height: 1.2; margin-top: 2px; white-space: nowrap; }}
.radar-unified-table .wl-vol-track {{ width: 26px; height: 5px; }}
.radar-unified-table .wl-cat-tag {{ max-width: 58px; padding: 0.5px 4.5px; font-size: 16px; border-radius: 4px; }}
.radar-unified-table .wl-vol-txt {{ font-size: 16px; }}
.radar-unified-table .wl-meta-row {{ gap: 4px; margin-top: 2.5px; }}
.radar-unified-table th.col-rank, .radar-unified-table td.tf-rank {{ width: 35px; min-width: 34px; text-align: center; padding-left: 2px; padding-right: 2px; }}
.radar-unified-table th.col-target, .radar-unified-table td.col-target {{ min-width: 120px; max-width: 152px; white-space: normal; }}
.radar-unified-table th.col-px, .radar-unified-table td.tf-close, .radar-unified-table th.col-scr-px, .radar-unified-table td.col-scr-px {{ min-width: 58px; }}
.radar-unified-table th.col-spark, .radar-unified-table td.kline-cell, .radar-unified-table td.macd-cell {{ width: 66px; min-width: 64px; text-align: center; }}
.radar-unified-table th.col-bias-ov, .radar-unified-table td.col-bias-ov {{ min-width: 64px; }}
.radar-unified-table th.col-val, .radar-unified-table td.tf-pe {{ min-width: 50px; }}
.radar-unified-table th.col-scr-val, .radar-unified-table td.col-scr-val {{ min-width: 70px; }}
.radar-unified-table th.col-scr-yoy, .radar-unified-table td.col-scr-yoy {{ min-width: 58px; }}
.radar-unified-table th.col-rr, .radar-unified-table td.tf-rr {{ min-width: 50px; }}
.radar-unified-table th.col-score, .radar-unified-table td.tf-score, .radar-unified-table th.col-scr-score, .radar-unified-table td.col-scr-score {{ min-width: 44px; font-size: 16px; }}
.radar-unified-table th.col-blade, .radar-unified-table td.tf-blade, .radar-unified-table th.col-scr-blade, .radar-unified-table td.col-scr-blade {{ min-width: 96px; white-space: nowrap; }}
.radar-unified-table th.col-chips, .radar-unified-table td.col-chips, .radar-unified-table th.col-scr-chips, .radar-unified-table td.col-scr-chips {{ min-width: 92px; font-size: 16px; }}
.radar-unified-table th.col-act, .radar-unified-table td.col-act {{ min-width: 100px; text-align: right; }}
.radar-unified-table td.col-act .sig-tag-row {{ justify-content: flex-end; }}
.radar-unified-table th.col-ops, .radar-unified-table td.col-ops, .radar-unified-table th.col-scr-ops, .radar-unified-table td.col-scr-ops {{ min-width: 72px; text-align: center; white-space: nowrap; }}
.radar-unified-table th.col-scr-reasons, .radar-unified-table td.col-scr-reasons {{ min-width: 136px; max-width: 196px; white-space: normal; }}
.radar-unified-table .quick-add-btn, .radar-unified-table .wl-row-btn {{ padding: 2px 5.5px; font-size: 16px; border-radius: 5px; white-space: nowrap; }}
/* STK-11 (ChuShi Q1-Q15): 16px floor coordination - no h-scroll, compress + wrap */
.radar-unified-table {{ table-layout: auto; width: 100%; }}
.radar-unified-table thead th {{ white-space: normal; word-break: keep-all; overflow-wrap: anywhere; line-height: 1.25; }}
.radar-unified-table tbody td {{ white-space: normal; overflow-wrap: anywhere; }}
.radar-unified-table td.mono, .radar-unified-table .px-main, .radar-unified-table .today-chg, .radar-unified-table .uni-sub {{ white-space: nowrap; overflow-wrap: normal; }}
.radar-unified-table .badge {{ white-space: normal; word-break: keep-all; }}
.radar-unified-table th.col-target, .radar-unified-table td.col-target {{ min-width: 108px; }}
.radar-unified-table th.col-chips, .radar-unified-table td.col-chips {{ min-width: 82px; }}
.radar-unified-table th.col-blade, .radar-unified-table td.tf-blade {{ min-width: 86px; white-space: normal; }}
.radar-unified-table th.col-act, .radar-unified-table td.col-act {{ min-width: 88px; }}
.radar-unified-table th.col-ops, .radar-unified-table td.col-ops {{ min-width: 62px; }}
.radar-unified-table .kline {{ width: 102px; height: 42px; }}
.radar-unified-table th.col-spark, .radar-unified-table td.kline-cell, .radar-unified-table td.macd-cell {{ width: 110px; min-width: 106px; }}
.radar-unified-table .blade-pill {{ font-size: 12px; padding: 0.5px 4px; }}
/* STK-13 density (ChuShi grill): advice/risk badges 12px, ops stacked
   12px, trim column gaps only (row height kept), saved width shared. */
.radar-unified-table td.col-act .badge {{ font-size: 12px; padding: 0.5px 4px; }}
.radar-unified-table th.col-act, .radar-unified-table td.col-act {{ min-width: 76px; }}
.radar-unified-table td.col-ops .wl-row-btn {{ display: block; font-size: 12px; padding: 1px 4px; margin: 2px 0; }}
.radar-unified-table th.col-ops, .radar-unified-table td.col-ops {{ min-width: 48px; width: 52px; }}
.radar-unified-table th, .radar-unified-table td {{ padding-left: 3px; padding-right: 3px; }}
.radar-unified-table {{ width: 100%; }}
/* STK-14: all badges unified 12px; advice column 2-col x up-to-3-row grid. */
.radar-unified-table .badge {{ font-size: 12px; padding: 0.5px 4px; }}
.radar-unified-table td.col-act > div, .radar-unified-table td.col-act .sig-tag-row {{ display: grid; grid-template-columns: auto auto; gap: 3px; justify-content: end; }}
.radar-unified-table th.col-blade, .radar-unified-table td.tf-blade {{ min-width: 64px; }}
/* STK-15 one-screen fit (ChuShi grill): no h-scroll, badges never break
   per-character (truncate + ellipsis, title has full text), advice
   column wide enough for 2-col grid, columns compress proportionally. */
.radar-unified-table {{ table-layout: fixed; width: 100%; }}
.radar-unified-table .badge {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }}
.radar-unified-table th.col-act, .radar-unified-table td.col-act {{ width: 136px; min-width: 132px; }}
.radar-unified-table td.col-act > div, .radar-unified-table td.col-act .sig-tag-row {{ grid-template-columns: 1fr 1fr; }}
.radar-unified-table td.col-act .badge {{ max-width: 64px; }}
.radar-unified-table th, .radar-unified-table td {{ overflow: hidden; }}
/* STK-16 professional layout (ChuShi chose A): advice column as
   horizontal badge flow, 180px, badges whole on one line each row. */
.radar-unified-table th.col-act, .radar-unified-table td.col-act {{ width: 180px; min-width: 176px; }}
.radar-unified-table td.col-act > div, .radar-unified-table td.col-act .sig-tag-row {{ display: flex; flex-wrap: wrap; gap: 3px; justify-content: flex-start; }}
.radar-unified-table td.col-act .badge {{ max-width: none; white-space: nowrap; }}
/* STK-17 column polish (ChuShi grill Q1-Q4): basis badges one-line flow,
   category full line under name, headers never split words,
   score/blade centered in own columns. */
.radar-unified-table td .badge {{ vertical-align: middle; }}
.radar-unified-table .wl-cat-tag {{ display: block; max-width: none; width: fit-content; margin: 2px 0; }}
.radar-unified-table th {{ white-space: normal; word-break: keep-all; overflow-wrap: normal; }}
.radar-unified-table td.tf-score, .radar-unified-table td.tf-blade {{ text-align: center; }}
/* STK-17 Q1 completion: basis chips truly one-line flow + truncation. */
.radar-unified-table th.col-scr-reasons, .radar-unified-table td.col-scr-reasons {{ width: 190px; min-width: 170px; }}
.radar-unified-table .scr-reason-chips {{ flex-wrap: nowrap; overflow: hidden; }}
.radar-unified-table .scr-r-chip {{ max-width: 92px; overflow: hidden; text-overflow: ellipsis; }}
#scr-tbody tr.scr-row-pinned {{ box-shadow: inset 3px 0 0 #f59e0b; background: rgba(245,158,11,0.06); }}
[data-theme="light"] #scr-tbody tr.scr-row-pinned {{ background: rgba(245,158,11,0.075); }}
.scr-act-pin-wrap {{ display: inline-flex; align-items: flex-start; gap: 4px; text-align: left; }}
.scr-act-pin-wrap .scr-pin-dot {{ margin-top: 2px; }}
.scr-pin-bar {{ padding: 7px 10px; margin-bottom: 8px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; border-color: rgba(245,158,11,0.45); background: rgba(245,158,11,0.08); }}
.scr-pin-chip {{ display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 999px; font-size: 16px; font-weight: 600; background: var(--surface); border: 1px solid rgba(245,158,11,0.5); color: var(--ink); }}
.scr-pin-chip-x {{ border: none; background: transparent; color: var(--muted); cursor: pointer; font-weight: 700; padding: 0 2px; line-height: 1; }}
.scr-pin-chip-x:hover {{ color: var(--up); }}
.score-hover-cell {{ cursor: help; }}
.score-hover-cell b {{ border-bottom: 1px dotted var(--muted); padding-bottom: 1px; }}
.score-hover-cell:hover b {{ color: var(--accent-hi); border-bottom-color: var(--accent-hi); }}
.score-popover {{ position: fixed; z-index: 980; display: none; width: 328px; max-width: calc(100vw - 24px); padding: 11px 13px; border-radius: 10px; background: var(--surface); color: var(--ink); border: 1px solid var(--border-strong); box-shadow: 0 12px 32px rgba(0,0,0,0.28); pointer-events: none; font-size: 16px; line-height: 1.45; }}
.score-popover.show {{ display: block; }}
.sp-head {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; padding-bottom: 6px; margin-bottom: 7px; border-bottom: 1px solid var(--border); }}
.sp-title {{ font-weight: 700; font-size: 16px; }}
.sp-row {{ display: grid; grid-template-columns: 96px 1fr 40px; align-items: center; gap: 7px; margin: 4px 0; }}
.sp-bar-track {{ height: 6px; border-radius: 999px; background: var(--chip); overflow: hidden; border: 1px solid var(--border); }}
.sp-bar-fill {{ height: 100%; border-radius: 999px; background: var(--accent-hi); }}
.sp-bar-fill.hi {{ background: var(--up); }}
.sp-bar-fill.ok {{ background: var(--down); }}
.sp-bar-fill.warn {{ background: var(--warn); }}
.sp-meta {{ font-size: 16px; color: var(--muted); margin-top: 6px; padding-top: 6px; border-top: 1px solid var(--border); }}
.sp-flag {{ color: var(--up); font-size: 16px; margin-top: 3px; }}
.scr-cat-wrap {{ display: flex; flex-direction: column; align-items: flex-start; gap: 2px; }}
.scr-ind-sub {{ font-size: 16px; line-height: 1.2; }}
.scr-reason-chips {{ display: flex; flex-wrap: wrap; gap: 3px 4px; align-items: center; }}
.scr-r-chip {{ display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 16px; line-height: 1.35; background: var(--chip); color: var(--ink-2); border: 1px solid var(--border); white-space: nowrap; }}
.scr-r-chip.ok {{ color: var(--up); background: var(--up-soft); border-color: rgba(248,113,113,0.3); font-weight: 600; }}
.scr-r-chip.warn {{ color: var(--warn); background: var(--warn-soft); border-color: rgba(251,191,36,0.35); font-weight: 600; }}
@media (max-width: 1440px) {{
  .topbar-inner {{ padding: 10px 14px; }}
  main {{ padding: 16px 12px 56px; }}
  .panel {{ padding: 14px 12px; }}
  .radar-unified-table thead th {{ padding: 5px 2px; font-size: 16px; }}
  .radar-unified-table tbody td {{ padding: 4.5px 2px; font-size: 16px; }}
  .radar-unified-table .px-main {{ font-size: 16px; }}
  .radar-unified-table .kline {{ width: 82px; height: 34px; }}
  .radar-unified-table .spark-frame {{ padding: 1px 2px; }}
  .radar-unified-table th.col-spark, .radar-unified-table td.kline-cell, .radar-unified-table td.macd-cell {{ width: 90px; min-width: 86px; }}
  .radar-unified-table th.col-rank, .radar-unified-table td.tf-rank {{ width: 32px; min-width: 30px; }}
  .radar-unified-table th.col-target, .radar-unified-table td.col-target {{ min-width: 104px; max-width: 130px; }}
  .radar-unified-table .wl-vol-track {{ width: 18px; }}
  .radar-unified-table .wl-cat-tag {{ max-width: 48px; font-size: 16px; }}
  .radar-unified-table .wl-vol-txt, .radar-unified-table .code-sub, .radar-unified-table .today-chg, .radar-unified-table .uni-sub {{ font-size: 16px; }}
  .radar-unified-table th.col-px, .radar-unified-table td.tf-close, .radar-unified-table th.col-scr-px, .radar-unified-table td.col-scr-px {{ min-width: 50px; }}
  .radar-unified-table th.col-scr-yoy, .radar-unified-table td.col-scr-yoy {{ min-width: 50px; }}
  .radar-unified-table th.col-scr-val, .radar-unified-table td.col-scr-val {{ min-width: 60px; }}
  .radar-unified-table th.col-scr-reasons, .radar-unified-table td.col-scr-reasons {{ min-width: 104px; max-width: 142px; }}
  .radar-unified-table th.col-score, .radar-unified-table td.tf-score, .radar-unified-table th.col-scr-score, .radar-unified-table td.col-scr-score {{ min-width: 38px; font-size: 16px; }}
  .radar-unified-table th.col-blade, .radar-unified-table td.tf-blade, .radar-unified-table th.col-scr-blade, .radar-unified-table td.col-scr-blade {{ min-width: 78px; }}
  .radar-unified-table .blade-pill {{ font-size: 12px; padding: 0.5px 4px; }}
  .radar-unified-table th.col-chips, .radar-unified-table td.col-chips, .radar-unified-table th.col-scr-chips, .radar-unified-table td.col-scr-chips {{ min-width: 82px; font-size: 16px; }}
  .radar-unified-table th.col-act, .radar-unified-table td.col-act {{ min-width: 88px; }}
  .radar-unified-table th.col-ops, .radar-unified-table td.col-ops, .radar-unified-table th.col-scr-ops, .radar-unified-table td.col-scr-ops {{ min-width: 62px; }}
  .radar-unified-table .badge {{ font-size: 16px; padding: 0.5px 4px; }}
  .radar-unified-table .quick-add-btn, .radar-unified-table .wl-row-btn {{ padding: 1.5px 4px; font-size: 16px; }}
  .radar-unified-table .wl-sort-btn {{ padding: 1.5px 4px; font-size: 16px; min-width: 22px; }}
  .scr-r-chip {{ font-size: 16px; padding: 0.5px 4px; }}
  .uni-slim-bar, #master-tf-tabs {{ padding: 3px 7px; gap: 2.5px; }}
  .uni-slim-bar .btn, #master-tf-tabs .btn {{ padding: 2px 5px; font-size: 16px; }}
  .uni-slim-bar .tf-bar-lbl, #master-tf-tabs .tf-bar-lbl {{ font-size: 16px; }}
}}
.wl-row-btn {{ padding: 2px 5px; font-size: 16px; border-radius: 5px; }}
.pf-risk-cell {{ min-width: 108px; white-space: nowrap; }}
.pf-risk-cell .badge {{ padding: 1px 6px; font-size: 16px; }}
.wl-modal-wide {{ max-width: 980px; width: 96vw; }}
.wl-drag-handle {{ cursor: grab; display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 5px; color: var(--muted); font-size: 16px; user-select: none; }}
.wl-drag-handle:hover {{ background: var(--accent-soft); color: var(--accent-hi); }}
.wl-sort-btn {{ padding: 2px 6px; font-size: 16px; border-radius: 5px; min-width: 26px; }}
#wl-tbody tr.wl-dragging {{ opacity: 0.45; background: var(--accent-soft); }}
#wl-tbody tr.wl-drag-over {{ outline: 2px solid var(--accent-hi); background: var(--accent-soft); }}
.wl-batch-bar {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px 10px; margin-top: 8px; border-radius: 8px; background: var(--sub); border: 1px solid var(--border); }}
#back-to-top-btn {{ position: fixed; right: 18px; bottom: 52px; z-index: 260; box-shadow: 0 6px 18px rgba(0,0,0,0.28); padding: 6px 12px; font-size: 16px; border-radius: 999px; opacity: 0.86; transition: opacity 0.15s ease; }}
#back-to-top-btn:hover {{ opacity: 1; }}
.grp-modal-box {{ max-width: 540px; }}
.grp-quick-pills {{ display: flex; flex-wrap: wrap; gap: 7px; margin: 8px 0 14px; }}
.grp-check-grid {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0 12px; }}
.grp-check-item {{ display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 8px; border: 1px solid var(--border-strong); background: var(--sub); cursor: pointer; font-size: 16px; }}
.grp-check-item input {{ width: auto; margin: 0; accent-color: var(--accent); }}
.wb-modal-box {{ max-width: 780px; }}
.wb-textarea {{ width: 100%; min-height: 132px; background: var(--sub); color: var(--ink); border: 1px solid var(--border-strong); border-radius: 9px; padding: 10px 12px; font-family: var(--font-mono); font-size: 16px; line-height: 1.5; resize: vertical; }}
.wb-preview-box {{ margin-top: 10px; background: var(--sub); border: 1px solid var(--border); border-radius: 9px; padding: 10px 12px; max-height: 220px; overflow-y: auto; }}
.wb-preview-list {{ display: flex; flex-wrap: wrap; gap: 7px; margin-top: 8px; }}
.wb-item {{ display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 8px; border: 1px solid var(--border-strong); background: var(--surface); font-size: 16px; cursor: pointer; }}
.wb-item input {{ width: auto; margin: 0; accent-color: var(--accent); }}
.rank-num {{ display: inline-flex; justify-content: center; align-items: center; min-width: 24px; height: 24px; border-radius: 5px; font-family: var(--font-mono); font-size: 16px; background: var(--chip); color: var(--muted); }}
.rank-num.top {{ background: var(--accent-soft); color: var(--accent-hi); font-weight: 700; }}
.kline {{ width: 86px; height: 26px; display: inline-block; vertical-align: middle; }}
.bullet-list {{ margin: 4px 0 0 20px; padding: 0; font-size: 16.5px; color: var(--ink-2); }}
.bullet-list li {{ margin-bottom: 4px; }}
.prose {{ margin: 0; font-size: 17px; color: var(--ink-2); }}
.up {{ color: var(--up); }} .down {{ color: var(--down); }} .dim {{ color: var(--muted); }}
.small {{ font-size: 16px; }} .mono {{ font-family: var(--font-mono); }}
.stock-card, section[id] {{ scroll-margin-top: 72px; }}
.modal-backdrop {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.68); z-index: 100; align-items: center; justify-content: center; padding: 16px; }}
.modal-backdrop.open {{ display: flex; }}
.modal {{ width: 100%; max-width: 1040px; max-height: 92vh; overflow-y: auto; background: var(--surface); border: 1px solid var(--border-strong); border-radius: 14px; padding: 20px 22px; box-shadow: 0 24px 60px rgba(0,0,0,0.55); }}
.form-row {{ display: grid; grid-template-columns: 115px 1fr 100px 1.1fr auto; gap: 8px; margin: 10px 0 12px; }}
.pf-form-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 10px 0 10px; }}
@media (max-width: 720px) {{ .form-row, .pf-form-grid {{ grid-template-columns: 1fr 1fr; }} }}
label.fld {{ display: flex; flex-direction: column; gap: 4px; font-size: 16px; color: var(--muted); }}
input, select {{ background: var(--sub); color: var(--ink); border: 1px solid var(--border-strong); border-radius: 7px; padding: 7px 10px; font: inherit; font-size: 16.5px; width: 100%; }}
.wl-toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border); }}
.status-msg {{ font-size: 16px; padding: 8px 12px; border-radius: 7px; margin-top: 10px; display: none; }}
.status-msg.show {{ display: block; }}
.status-msg.ok {{ background: var(--down-soft); color: var(--down); border: 1px solid rgba(52,211,153,0.3); }}
.status-msg.warn {{ background: var(--warn-soft); color: var(--warn); border: 1px solid rgba(251,191,36,0.3); }}
.toast {{ position: fixed; bottom: 20px; right: 20px; z-index: 200; background: var(--surface); border: 1px solid var(--accent-hi); color: var(--ink); padding: 12px 16px; border-radius: 10px; font-size: 16.5px; box-shadow: 0 10px 30px rgba(0,0,0,0.45); display: none; }}
.toast.show {{ display: block; }}
footer {{ margin-top: 28px; padding-top: 14px; border-top: 1px solid var(--border); color: var(--muted); font-size: 16px; }}
@media print {{ .no-print, .topbar, .modal-backdrop, .toast, .bottom-ticker {{ display: none !important; }} :root {{ --bg: #fff; --surface: #fff; --sub: #f8fafc; --ink: #111; --ink-2: #222; --muted: #555; --border: #ddd; }} }}
{PRO_VIEWS_CSS}
{PRO_WORKBENCH_CSS}
{PORTFOLIO_M5_CSS}
/* === 高解析度 3 階自適應佈局：Full HD (1920px) / QHD (2560px) / 原生 4K (3840px) === */
@media (min-width: 1680px) {{
  .topbar-inner, main {{ max-width: 1840px; }}
  .topbar-inner {{ padding: 12px 24px; }}
  main {{ padding: 20px 24px 64px; }}
  .panel {{ padding: 18px 22px; }}
  .uni-slim-bar, #master-tf-tabs {{ padding: 4px 10px; gap: 4px; }}
  .uni-slim-bar .btn, #master-tf-tabs .btn {{ padding: 2.5px 7px; font-size: 16px; }}
  .uni-slim-bar .tf-bar-lbl, #master-tf-tabs .tf-bar-lbl {{ font-size: 16px; }}
  .radar-unified-table thead th {{ font-size: 16px; padding: 7.5px 5px; }}
  .radar-unified-table tbody td {{ font-size: 16px; padding: 6.5px 5px; }}
  .radar-unified-table .px-main {{ font-size: 16px; }}
  .radar-unified-table .kline {{ width: 76px; height: 25px; }}
  .radar-unified-table th.col-spark, .radar-unified-table td.kline-cell, .radar-unified-table td.macd-cell {{ width: 86px; min-width: 82px; }}
  .radar-unified-table .badge {{ font-size: 16px; padding: 1.5px 5.5px; }}
  .radar-unified-table th.col-target, .radar-unified-table td.col-target {{ min-width: 158px; max-width: 205px; }}
  .radar-unified-table th.col-chips, .radar-unified-table td.col-chips {{ min-width: 116px; font-size: 16px; }}
  .radar-unified-table th.col-act, .radar-unified-table td.col-act {{ min-width: 118px; }}
  .radar-unified-table th.col-scr-reasons, .radar-unified-table td.col-scr-reasons {{ min-width: 215px; max-width: 340px; }}
  .radar-unified-table .wl-vol-track {{ width: 42px; }}
  .scr-r-chip {{ font-size: 16px; padding: 1.5px 6px; }}
  .split-desk {{ grid-template-columns: 330px minmax(0, 1fr); gap: 16px; }}
  .scr-builder-layout {{ grid-template-columns: 330px minmax(0, 1fr); gap: 16px; }}
  .wall-grid {{ grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 14px; }}
  .mkt-card-grid {{ grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 12px; }}
  .modal {{ max-width: 1180px; }}
  .chart-modal-box {{ max-width: 1420px; }}
  .wl-modal-wide {{ max-width: 1120px; }}
  .score-popover {{ width: 356px; font-size: 16px; }}
}}
@media (min-width: 2240px) {{
  .topbar-inner, main {{ max-width: 2420px; }}
  .topbar-inner {{ padding: 14px 32px; }}
  main {{ padding: 24px 32px 72px; }}
  .panel {{ padding: 22px 26px; border-radius: 14px; }}
  .uni-slim-bar, #master-tf-tabs {{ padding: 5px 12px; gap: 5px; }}
  .uni-slim-bar .btn, #master-tf-tabs .btn {{ padding: 3px 9px; font-size: 16px; }}
  .uni-slim-bar .tf-bar-lbl, #master-tf-tabs .tf-bar-lbl {{ font-size: 16px; }}
  .sec-head h2 {{ font-size: 22px; }}
  .radar-unified-table thead th {{ font-size: 16px; padding: 9px 8px; }}
  .radar-unified-table tbody td {{ font-size: 16px; padding: 8px 8px; line-height: 1.32; }}
  .radar-unified-table .kline {{ width: 118px; height: 32px; }}
  .radar-unified-table .rank-num {{ min-width: 24px; height: 24px; font-size: 16px; }}
  .radar-unified-table .today-chg, .radar-unified-table .uni-sub {{ font-size: 16px; }}
  .radar-unified-table th.col-target, .radar-unified-table td.col-target {{ min-width: 204px; max-width: 270px; }}
  .radar-unified-table th.col-chips, .radar-unified-table td.col-chips {{ min-width: 144px; font-size: 16px; }}
  .radar-unified-table th.col-act, .radar-unified-table td.col-act {{ min-width: 144px; }}
  .wl-cat-tag, .wl-vol-txt {{ font-size: 16px; }}
  .wl-vol-track {{ width: 66px; height: 7px; }}
  .radar-unified-table .badge {{ font-size: 16px; padding: 2px 7.5px; }}
  .radar-unified-table th.col-scr-reasons, .radar-unified-table td.col-scr-reasons {{ min-width: 390px; max-width: 660px; }}
  .scr-r-chip {{ font-size: 16px; padding: 2.5px 8.5px; }}
  .scr-ind-sub {{ font-size: 16px; }}
  .split-desk {{ grid-template-columns: 380px minmax(0, 1fr); gap: 18px; }}
  .scr-builder-layout {{ grid-template-columns: 360px minmax(0, 1fr); gap: 18px; }}
  .wall-grid {{ grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 16px; }}
  .mkt-card-grid {{ grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 14px; }}
  .two-col {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }}
  .three-col {{ grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }}
  .modal {{ max-width: 1360px; padding: 24px 28px; }}
  .chart-modal-box {{ max-width: 1820px; width: 92vw; }}
  .wl-modal-wide {{ max-width: 1280px; }}
  .score-popover {{ width: 396px; font-size: 16px; padding: 14px 16px; }}
  .sp-title {{ font-size: 16px; }}
  .sp-row {{ grid-template-columns: 112px 1fr 44px; }}
}}
@media (min-width: 3200px) {{
  body {{ font-size: 20px; }}
  .topbar-inner, main {{ max-width: 3240px; }}
  .topbar-inner {{ padding: 16px 40px; }}
  main {{ padding: 28px 40px 84px; }}
  .brand {{ font-size: 23px; }}
  h1 {{ font-size: 34px; }}
  .sec-head h2 {{ font-size: 25px; }}
  .panel {{ padding: 26px 32px; border-radius: 16px; margin-top: 24px; }}
  .btn {{ font-size: 17.5px; padding: 7px 14px; }}
  .uni-slim-bar, #master-tf-tabs {{ padding: 6px 14px; gap: 6px; }}
  .uni-slim-bar .btn, #master-tf-tabs .btn {{ padding: 4px 11px; font-size: 16px; }}
  .uni-slim-bar .tf-bar-lbl, #master-tf-tabs .tf-bar-lbl {{ font-size: 16px; }}
  .kpi-cell .lbl, .p-cell .lbl {{ font-size: 16.5px; }}
  .kpi-cell .val {{ font-size: 26px; }}
  .p-cell .val {{ font-size: 22px; }}
  .mkt-val {{ font-size: 28px; }}
  .radar-unified-table thead th {{ font-size: 16px; padding: 11px 10px; }}
  .radar-unified-table tbody td {{ font-size: 16px; padding: 10px 10px; line-height: 1.38; }}
  .radar-unified-table .kline {{ width: 146px; height: 38px; }}
  .radar-unified-table .rank-num {{ min-width: 28px; height: 28px; font-size: 16px; }}
  .radar-unified-table th.col-target, .radar-unified-table td.col-target {{ min-width: 248px; max-width: 330px; }}
  .radar-unified-table th.col-chips, .radar-unified-table td.col-chips {{ min-width: 176px; font-size: 16px; }}
  .radar-unified-table th.col-act, .radar-unified-table td.col-act {{ min-width: 176px; }}
  .radar-unified-table .badge {{ font-size: 16px; padding: 2.5px 9px; }}
  .radar-unified-table th.col-scr-reasons, .radar-unified-table td.col-scr-reasons {{ min-width: 500px; max-width: 880px; }}
  .radar-unified-table .quick-add-btn, .radar-unified-table .wl-row-btn, .wl-sort-btn {{ font-size: 16px; padding: 4px 10px; }}
  .scr-r-chip {{ font-size: 16px; padding: 3px 10px; }}
  .wl-pin-dot {{ width: 18px; height: 18px; }}
  .wl-pin-dot::before {{ width: 10px; height: 10px; }}
  .split-desk {{ grid-template-columns: 460px minmax(0, 1fr); gap: 24px; }}
  .scr-builder-layout {{ grid-template-columns: 440px minmax(0, 1fr); gap: 24px; }}
  .wall-grid {{ grid-template-columns: repeat(auto-fill, minmax(430px, 1fr)); gap: 20px; }}
  .mkt-card-grid {{ grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 18px; }}
  .modal {{ max-width: 1720px; padding: 28px 34px; }}
  .chart-modal-box {{ max-width: 2360px; width: 90vw; }}
  .wl-modal-wide {{ max-width: 1580px; }}
  .score-popover {{ width: 450px; font-size: 16px; padding: 16px 18px; }}
  .sp-title {{ font-size: 17px; }}
  .sp-row {{ grid-template-columns: 128px 1fr 50px; }}
}}
</style>
</head>
<body>
<nav class="topbar no-print">
  <div class="topbar-inner">
    <div class="brand">📡 台股本地 AI 雷達 · 量化投研控制台</div>
    <div class="actions">
      <a class="btn dsa-nav-btn" id="dsa-nav-link" href="https://changhus.github.io/daily-stock-analysis-tw/" target="_blank" rel="noopener noreferrer" title="前往每日個股深度分析 DSA 雲端戰情室（新分頁開啟）">DSA 戰情室 ↗</a>
      <button type="button" class="btn primary" id="open-wl-btn">⚙️ 管理自選股</button>
      <button type="button" class="btn primary" id="open-pf-btn">💼 管理持股紀錄</button>
      <button type="button" class="btn" id="rescan-fast-btn" style="display:none;">⚡ 快速重掃(無AI)</button>
      <button type="button" class="btn" id="rescan-ai-btn" style="display:none;">🤖 Strata 重掃</button>
      <button type="button" class="btn" onclick="window.print()">列印 / PDF</button>
      <button type="button" class="btn" id="theme-btn">切換暗色</button>
    </div>
  </div>
</nav>

<main>
  <header>
    <div class="eyebrow">LOCAL VERIFIED QUANTITATIVE &amp; PORTFOLIO RESEARCH · POWERED BY STRATA</div>
    <h1>台股自選股、全市場績優篩選與持股損益日報 ({_esc(trade_date)})</h1>
    <div class="meta-row">
      <span>產出時間：{_esc(generated_at)}</span>
      <span>· 本機模型：{_esc(model_id)}</span>
      <span>· 總耗時：{elapsed_sec:.1f}s</span>
      <span id="server-mode-badge" class="badge">靜態檔案模式</span>
    </div>
    <nav class="sec-pills no-print">
      <a class="sec-pill" href="#mine-sweep">排雷與產業分散</a>
      <a class="sec-pill" href="#market-dashboard">00 大盤籌碼與熱股</a>
      <a class="sec-pill" href="#overview">01 自選股看盤室</a>
      <a class="sec-pill" href="#screener">02 選股器與處置排雷</a>
      <a class="sec-pill" href="#portfolio">03 持股成本與損益</a>
      <a class="sec-pill" href="#backtest">04 T+5 / T+10 回測</a>
      <a class="sec-pill" href="#details">05 個股深度卡片</a>
    </nav>
    {reconcile_banner}
    {cloud_status_bar}
  </header>

  <section class="kpi-strip">
    <div class="kpi-cell"><div class="lbl">掃描自選股</div><div class="val">{len(valid_records)} / {len(records)}</div></div>
    <div class="kpi-cell"><div class="lbl">平均風險調整分</div><div class="val">{avg_score:.1f}</div></div>
    <div class="kpi-cell"><div class="lbl">公告排雷紅旗</div><div class="val {"up" if red_flag_records else "down"}" title="共 {total_red_flags} 件紅旗，分布於 {red_flag_records} 檔">{red_flag_records} 檔</div></div>
    <div class="kpi-cell"><div class="lbl">5日法人合計 (外 / 投)</div><div class="val">{_fmt_lots(total_foreign_5d)} / {_fmt_lots(total_trust_5d)}</div></div>
    <div class="kpi-cell"><div class="lbl">Strata 驗證通過</div><div class="val">{strata_pass} / {len(records)}</div></div>
  </section>

  <section class="panel" id="mine-sweep">
    <div class="sec-head">
      <h2>⚠️ 公告排雷與產業桶集中度診斷</h2>
      <span class="badge {"bad" if total_red_flags else "ok"}">{"檢出高風險紅旗" if total_red_flags else "全部通過排雷"}</span>
    </div>
    <div class="grid two-col">
      <div>{mine_body}</div>
      <div class="sub-panel">
        <h4 class="subhead">自選股產業桶分佈（參考 AlphaSift 正交分散）</h4>
        {sector_bars}
        {sector_warn_html}
      </div>
    </div>
  </section>

  {market_dashboard_section}
  {global_markets_section}

  <section class="panel" id="overview">
    <div class="sec-head">
      <div>
        <h2 style="margin:0;">01 · 自選股看盤室與多週期迷你 K 線 / MACD</h2>
        <div class="small dim">切換下方「自選股 / 購買者標籤」與「看盤模式」，支援 49 週期量化表、左右分欄互動大 K 線／分價量圖／籌碼副圖與一鍵多圖走勢牆</div>
      </div>
    </div>
    <div class="tab-bar no-print" id="wl-owner-tabs"></div>
    {wl_view_switcher}
    <div id="wl-view-table">
    <div class="tab-bar uni-slim-bar no-print" id="master-tf-tabs">
      <span class="tf-bar-lbl" title="點擊切換 01 總覽全表 49 週期同步數據">⏱️週期</span>
      {master_tf_buttons}
      <span class="tf-bar-sep" aria-hidden="true"></span>
      <span class="tf-bar-actions">
        <button type="button" class="btn" id="tf-sort-toggle-btn" title="預設鎖定標的順序不跳動；開啟後會依所選週期綜合分重排">📌鎖定</button>
        <button type="button" class="btn" id="wl-pin-status-btn" style="display:none;color:#d97706;border-color:rgba(245,158,11,0.5);background:rgba(245,158,11,0.10);" title="點擊一鍵解除全部序列小點點固定鎖定">🔒固定0×</button>
        <button type="button" class="btn" id="ov-safety-filter-btn" title="一鍵只顯示同時通過三道硬性安全閥的標的：綜合分 ≥ 60 ＋ 風報比 ≥ 1.5x ＋ 日成交額 ≥ 5 億或量 ≥ 5,000 張（且非高風險/三逃）">🛡️安全閥</button>
        <button type="button" class="btn" id="ov-live-quote-btn" title="立即向市場同步全部自選股與大盤即時成交價及今日漲跌幅（盤中亦自動每 30 秒刷新）">⚡盤價</button>
        <button type="button" class="btn" id="wl-refresh-live-btn" style="display:none;" title="從官方 FinMind 即時重新抓取本機新增自選股之 1 年 K 線、MACD 與法人籌碼">↻重抓</button>
      </span>
    </div>
    <div class="small dim no-print" style="display:flex;gap:5px;flex-wrap:wrap;align-items:center;margin:-2px 0 7px;font-size:16px;">
      <span>💡 點擊表頭即遞減排序 · 現價下方固定顯示<b>今日即時漲跌</b> · 信號：</span>
      <span class="badge sig-gold" style="padding:1px 5px;font-size:16px;">黃金買</span><span>三道安全閥全過</span>
      <span class="badge sig-5add" style="padding:1px 5px;font-size:16px;">5加</span><span>5日短線加抱</span>
      <span class="badge sig-wkup" style="padding:1px 5px;font-size:16px;">周上</span><span>1周往上</span>
      <span class="badge sig-3esc" style="padding:1px 5px;font-size:16px;">三逃</span><span>三日快逃</span>
      <span class="badge sig-long" style="padding:1px 5px;font-size:16px;">長投</span><span>長期投資</span>
      <span class="badge sig-wait" style="padding:1px 5px;font-size:16px;">等拉回</span><span>高分但風報&lt;1.5x</span>
      <span class="badge sig-knife" style="padding:1px 5px;font-size:16px;">接刀警</span><span>跌深破底勿接刀</span>
    </div>
    <div class="scroll">
      <table class="radar-unified-table">
        <thead id="overview-thead">
          <tr>
            <th class="col-rank th-sort" data-ov-sort="rank" title="點擊排序（先遞減，再點切換遞增）">#<span class="sort-ind">⇅</span></th>
            <th class="l col-target th-sort" data-ov-sort="code" title="點擊依代號排序；下方顯示股票類別與依今日漲跌著色之成交張數短桿">標的 / 類股量能<span class="sort-ind">⇅</span></th>
            <th class="th-sort col-px" data-ov-sort="close" title="點擊依現價排序（下方固定顯示今日即時漲跌）">現價<span class="sort-ind">⇅</span></th>
            <th class="th-sort" data-ov-sort="pct" title="點擊依所選週期漲跌幅排序"><span id="th-pct-lbl">1個月漲跌</span><span class="sort-ind">⇅</span></th>
            <th class="th-sort col-spark" data-ov-sort="kline" title="點擊依所選週期 K 線強弱排序"><span id="th-kline-lbl">1個月K線</span><span class="sort-ind">⇅</span></th>
            <th class="th-sort col-spark" data-ov-sort="macd" title="點擊依最新 MACD 柱狀動能排序"><span id="th-macd-lbl">1個月MACD</span><span class="sort-ind">⇅</span></th>
            <th class="col-bias-ov"><span class="th-sort" data-ov-sort="bias" title="點擊依所選週期乖離排序"><span id="th-bias-lbl">1個月乖離</span><span class="sort-ind">⇅</span></span><span class="dim">/</span><span class="th-sort" data-ov-sort="ov" title="點擊依套牢比例排序"><span id="th-ov-lbl">套牢</span><span class="sort-ind">⇅</span></span></th>
            <th class="th-sort col-val" data-ov-sort="pe" title="點擊依本益比 PE 排序（下方顯示殖利率）">估值<span class="sort-ind">⇅</span></th>
            <th class="th-sort col-rr" data-ov-sort="rr" title="點擊依風報比排序">風報比<span class="sort-ind">⇅</span></th>
            <th class="th-sort col-score" data-ov-sort="score" title="綜合分 = 動能(30%)＋穩定度(20%)＋法人籌碼(25%)＋估值基本面(25%) − 風險扣分（≥70 強勢、60~69 偏多、45~59 觀望、<45 偏弱；嚴選安全閥門檻 ≥60；移至下方任一分數可看個股拆解）">綜合分<span class="sort-ind">⇅</span></th>
            <th class="l th-sort col-blade" data-ov-sort="blade" title="點擊依 60 分 K 三刀流強度排序（多方排列+收復小橘 ＞ 多方排列 ＞ 糾結 ＞ 空方排列 ＞ 資料不足沉底）">三刀流（60分K）<span class="sort-ind">⇅</span></th>
            <th class="col-chips th-sort" data-ov-sort="chips" title="點擊依所選週期外資+投信合計排序"><span id="th-chips-lbl">1個月外/投(張)</span><span class="sort-ind">⇅</span></th>
            <th class="col-act th-sort" data-ov-sort="action" title="點擊依建議強度與風險排序｜體質標籤：5加=5日短線加抱、周上=1周往上、三逃=三日快逃、長投=長期投資">建議 / 風險<span class="sort-ind">⇅</span></th>
            <th class="col-ops no-print">操作</th>
          </tr>
        </thead>
        <tbody id="overview-tbody">{"".join(overview_rows)}</tbody>
      </table>
    </div>
    </div>
    {wl_split_and_wall}
  </section>

  {screener_section}
  {portfolio_section}
  {backtest_section}

  <section id="details" style="margin-top:18px;">
    {"".join(detail_cards)}
  </section>

  <footer>
    台股本地 AI 雷達（官方簡稱字典離線內嵌 + 全市場績優初篩 + 持股即時市價稅費損益帳本 + T+5/T+10 公開驗真）· 本報告僅供個人研究參考，非投資建議。
  </footer>
</main>

<div class="toast" id="toast"></div>

<!-- 1. 自選股管理 Modal（專業券商級自選商品組合與自訂排序） -->
<div class="modal-backdrop no-print" id="wl-modal" role="dialog" aria-modal="true">
  <div class="modal wl-modal-wide">
    <div class="sec-head" style="margin-bottom:6px;">
      <h2 style="margin:0;">⚙️ 自選股清單與自訂排序管理（支援拖曳・置頂・置底・批次移組）</h2>
      <button type="button" class="btn" id="close-wl-btn">關閉</button>
    </div>
    <div class="small dim" id="wl-mode-hint"></div>

    <div class="tab-bar" id="wl-modal-group-tabs" style="margin:8px 0 8px;padding:6px 8px;"></div>

    <div class="form-row">
      <input type="text" id="wl-code" placeholder="代號或股名 如 2412 / 台積電" autocomplete="off">
      <input type="text" id="wl-name" placeholder="輸入股名可反推代號（如 台積電）" autocomplete="off">
      <select id="wl-market">
        <option value="TW">上市 TW</option>
        <option value="TWO">上櫃 TWO</option>
      </select>
      <select id="wl-group" title="選擇加入的自選分組（或選最下方新增自訂分組）">
        <option value="自選股1">自選股1</option>
        <option value="自選股2">自選股2</option>
        <option value="自選股3">自選股3</option>
        <option value="自選股4">自選股4</option>
        <option value="自選股5">自選股5</option>
        <option value="__CUSTOM__">＋ 新增自訂分組...</option>
      </select>
      <datalist id="wl-group-list">
        <option value="自選股1"></option>
        <option value="自選股2"></option>
        <option value="自選股3"></option>
        <option value="自選股4"></option>
        <option value="自選股5"></option>
      </datalist>
      <button type="button" class="btn primary" id="wl-add-btn">＋ 新增</button>
    </div>
    <div id="wl-suggest-menu" class="wl-suggest-menu" style="display:none;"></div>
    <input type="hidden" id="wl-kw" value="">

    <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin:4px 0 6px;">
      <div class="small dim">↕️ 拖曳 <b>☰</b> 或點右側 <b>⤒ 置頂 / ▲ 上移 / ▼ 下移 / ⤓ 置底</b>，即刻同步 01 自選股順序並永久記憶</div>
      <div style="display:flex;gap:5px;flex-wrap:wrap;" id="wl-quick-sort-bar">
        <span class="small dim" style="align-self:center;">快速重排：</span>
        <button type="button" class="btn wl-sort-btn" data-wl-qsort="code-asc" title="依股號由小到大排序">股號 ↑</button>
        <button type="button" class="btn wl-sort-btn" data-wl-qsort="code-desc" title="依股號由大到小排序">股號 ↓</button>
        <button type="button" class="btn wl-sort-btn" data-wl-qsort="industry" title="依官方產業別分組排序">產業別</button>
        <button type="button" class="btn wl-sort-btn" data-wl-qsort="name" title="依股票名稱筆畫排序">名稱</button>
      </div>
    </div>

    <div class="scroll" style="max-height:330px;">
      <table>
        <thead>
          <tr>
            <th style="width:32px;text-align:center;"><input type="checkbox" id="wl-check-all" title="全選 / 取消全選" style="width:auto;margin:0;"></th>
            <th style="width:42px;text-align:center;">順序</th>
            <th class="l">商品 / 股號</th>
            <th class="l">產業別</th>
            <th class="l">所屬分組</th>
            <th style="text-align:center;min-width:152px;">排序 / 置頂 / 置底</th>
            <th style="text-align:center;">操作</th>
          </tr>
        </thead>
        <tbody id="wl-tbody"></tbody>
      </table>
    </div>

    <div class="wl-batch-bar">
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
        <button type="button" class="btn wl-sort-btn" id="wl-select-all-btn">☑ 全選</button>
        <select id="wl-batch-target-grp" style="width:auto;padding:4px 8px;font-size:16px;"></select>
        <button type="button" class="btn wl-sort-btn" id="wl-batch-copy-btn">＋ 複製到群組</button>
        <button type="button" class="btn wl-sort-btn" id="wl-batch-move-btn">⇄ 移至群組</button>
        <button type="button" class="btn danger wl-sort-btn" id="wl-batch-del-btn">🗑 刪除所選</button>
      </div>
      <div style="display:flex;gap:6px;align-items:center;">
        <button type="button" class="btn primary" id="wl-apply-order-btn" style="padding:5px 12px;font-size:16px;">✓ 套用並記憶排序</button>
      </div>
    </div>

    <div class="wl-toolbar">
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <input type="file" id="wl-import-file" accept=".yaml,.yml,.json,.csv,.txt" style="display:none;">
        <button type="button" class="btn" id="wl-reconcile-btn">🔧 一鍵校正全部名稱與市場</button>
        <button type="button" class="btn" id="wl-import-btn">📥 匯入／還原檔案</button>
        <button type="button" class="btn" id="wl-export-json-btn" title="完整備份全部自選股、分組歸屬、自訂分組名稱與排序（可跨裝置或換瀏覽器一鍵還原）">💾 匯出備份 JSON</button>
        <button type="button" class="btn" id="wl-copy-yaml-btn">📋 複製完整 YAML</button>
        <button type="button" class="btn" id="wl-export-yaml-btn">📤 匯出 YAML</button>
        <button type="button" class="btn" id="wl-export-csv-btn">📤 匯出 CSV</button>
        <a class="btn" href="https://github.com/changhus/tw-stock-radar/edit/main/config/watchlist.yaml" target="_blank" rel="noopener">☁️ 去 GitHub 更新雲端清單 ↗</a>
      </div>
      <div>
        <button type="button" class="btn primary" id="wl-save-btn">💾 儲存至本機 config</button>
      </div>
    </div>
    <div class="status-msg" id="wl-status"></div>
  </div>
</div>

<!-- 常駐回到頂端按鈕（隨時一鍵跳回頁面頂端，不經平滑捲動） -->
<button type="button" class="btn no-print" id="back-to-top-btn" title="一鍵跳回頁面頂端">⬆ 回到頂端</button>

<!-- 1.5 自選股分組快速編輯 / 移動 Modal -->
<div class="modal-backdrop no-print" id="wl-group-modal" role="dialog" aria-modal="true">
  <div class="modal grp-modal-box">
    <div class="sec-head" style="margin-bottom:8px;">
      <h2 style="margin:0;font-size:19px;" id="wl-grp-modal-title">🏷️ 編輯自選股分組</h2>
      <button type="button" class="btn" id="close-wl-grp-btn">關閉</button>
    </div>
    <div class="small dim" style="margin-bottom:6px;">⚡ <b>一鍵直接移動至單一分組</b>（點一下立即移動並關閉）：</div>
    <div class="grp-quick-pills" id="wl-grp-quick-pills"></div>
    <div class="small dim" style="margin-top:6px;">☑️ <b>多分組勾選</b>（同檔股票可同時屬於多個分組，勾完按儲存）：</div>
    <div class="grp-check-grid" id="wl-grp-check-grid"></div>
    <div style="display:flex;gap:8px;align-items:center;margin-bottom:12px;">
      <input type="text" id="wl-grp-new-input" placeholder="新增自訂分組名稱（例：期望買進、朋友A）" style="flex:1;">
      <button type="button" class="btn" id="wl-grp-add-custom-btn">＋ 加入此分組</button>
    </div>
    <div class="wl-toolbar" style="margin-top:8px;padding-top:10px;">
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <button type="button" class="btn" id="wl-grp-jump-btn">⬆️ 定位至上方 01</button>
        <button type="button" class="btn danger" id="wl-grp-remove-btn">🗑️ 移出自選</button>
      </div>
      <button type="button" class="btn primary" id="wl-grp-save-btn">✓ 儲存多分組</button>
    </div>
  </div>
</div>

<!-- 1.6 智慧批次加入自選／分組 Modal（支援代號、股名、貼上表格、自動過濾價格與漲跌幅） -->
<div class="modal-backdrop no-print" id="wl-batch-modal" role="dialog" aria-modal="true">
  <div class="modal wb-modal-box">
    <div class="sec-head" style="margin-bottom:8px;">
      <h2 style="margin:0;font-size:19.5px;">⚡ 智慧批次加入自選股／指定分組</h2>
      <button type="button" class="btn" id="close-wb-btn">關閉</button>
    </div>
    <div class="small dim" style="margin-bottom:10px;">
      直接貼上<b>單檔代號、多檔代號、純中文股名</b>，或整張 <b>AI / LINE / Excel 表格</b>（例：<code>009816 凱基台灣TOP50 13.67 -0.29%</code> 或 <code>台積電、鴻海、廣運、華邦電</code>），系統會自動判別標的、過濾成交價與漲跌幅，並於加入後立刻透過官方 FinMind 補抓 1 年 K 線、MACD 與法人籌碼！
    </div>
    <div style="display:grid;grid-template-columns:1fr 1.2fr;gap:8px;margin-bottom:8px;">
      <label class="fld"><span>加入至目標分組</span>
        <select id="wb-group-select"></select>
      </label>
      <label class="fld"><span>或直接輸入全新分組名稱（選填，優先套用）</span>
        <input type="text" id="wb-new-group-input" placeholder="例：朋友ETF、半導體權值、自選股6">
      </label>
    </div>
    <div style="display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin-bottom:8px;" class="small">
      <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;"><input type="radio" name="wb-mode" value="add" checked style="width:auto;"> ➕ 加入此分組（保留原有其他分組）</label>
      <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;"><input type="radio" name="wb-mode" value="move" style="width:auto;"> 🔀 移至此分組（覆蓋原有分組）</label>
    </div>
    <textarea class="wb-textarea" id="wb-raw-input" placeholder="可直接貼上多行清單、代號或股名，例如：&#10;009816 凱基台灣 TOP50 13.67 -0.29%&#10;009815 大華美國 MAG7+ 10.78 +1.60%&#10;6125 廣運 / 2344 華邦電 / 台積電 鴻海"></textarea>
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:6px;">
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <button type="button" class="btn" id="wb-copy-ocr-prompt-btn" style="padding:3px 10px;font-size:16px;">📷 複製截圖 AI 辨識提示詞</button>
        <button type="button" class="btn" id="wb-clear-btn" style="padding:3px 10px;font-size:16px;">🧹 清空輸入</button>
      </div>
      <div class="small dim" id="wb-parse-hint">貼上後下方自動即時判別</div>
    </div>
    <div class="wb-preview-box" id="wb-preview-box">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span class="small" id="wb-preview-summary">尚未輸入股票代號或股名</span>
        <div style="display:flex;gap:6px;">
          <button type="button" class="btn" id="wb-check-all-btn" style="padding:2px 8px;font-size:16px;">全選</button>
          <button type="button" class="btn" id="wb-uncheck-all-btn" style="padding:2px 8px;font-size:16px;">全不選</button>
        </div>
      </div>
      <div class="wb-preview-list" id="wb-preview-list"></div>
    </div>
    <div class="wl-toolbar" style="margin-top:10px;padding-top:10px;">
      <div class="small dim">※ 新增後將立刻顯示於上方 01 自選列並保存於本機瀏覽器</div>
      <button type="button" class="btn primary" id="wb-confirm-btn">✓ 確認批次加入自選（0 檔）</button>
    </div>
  </div>
</div>

<!-- 2. 持股紀錄與即時市價損益 Modal -->
<div class="modal-backdrop no-print" id="pf-modal" role="dialog" aria-modal="true">
  <div class="modal">
    <div class="sec-head" style="margin-bottom:6px;">
      <h2 style="margin:0;">💼 持股成本、賣出結算與損益帳本管理</h2>
      <button type="button" class="btn" id="close-pf-btn">關閉</button>
    </div>
    <div class="small dim" id="pf-mode-hint">支援自訂實際／調整賣出價、歷史日期收盤價查詢、自訂雙邊手續費／證交稅、現金股利除息還原、持有天數與年化報酬率（CAGR）精算；不會強制以最新市價覆蓋您的成交價。</div>

    <div class="pf-modal-kpi-bar" id="pf-modal-kpi-bar"></div>

    <!-- 置頂賣出結算卡片（點選任一庫存「賣出」即展開並捲動至頂部） -->
    <div class="pf-sell-panel" id="pf-sell-panel" style="display:none;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <div id="pf-sell-header" style="font-weight:700;font-size:16px;"></div>
        <div style="display:flex;gap:5px;flex-wrap:wrap;">
          <button type="button" class="btn wl-sort-btn" id="pf-sell-all-btn">全數賣出</button>
          <button type="button" class="btn wl-sort-btn" id="pf-sell-half-btn">賣一半</button>
          <button type="button" class="btn wl-sort-btn" id="pf-cancel-sell-btn">取消</button>
        </div>
      </div>
      <div class="pf-sell-grid">
        <label class="fld">賣出日期<input type="date" id="pf-sell-date"><span class="pf-date-hint" id="pf-sell-date-hint"></span></label>
        <label class="fld">賣出價格（實際／調整價）<input type="number" step="0.01" id="pf-sell-price" placeholder="自由輸入成交或調整價"><span class="pf-quick-pills"><button type="button" class="pf-quick-pill" id="pf-sell-use-date-px" title="帶入上方賣出日期之歷史收盤價">該日收盤</button><button type="button" class="pf-quick-pill" id="pf-sell-use-cur-px" title="帶入目前最新市價">目前市價</button><button type="button" class="pf-quick-pill" id="pf-sell-use-be-px" title="帶入台股保本掛單價">保本價</button></span></label>
        <label class="fld">賣出股數 (1張=1000)<input type="number" step="1" id="pf-sell-shares"></label>
        <label class="fld">實付賣出費 (留空自動)<input type="number" step="1" id="pf-sell-fee" placeholder="自動試算"></label>
        <label class="fld">實付證交稅 (留空自動)<input type="number" step="1" id="pf-sell-tax" placeholder="自動試算（美股預設0）"></label>
        <label class="fld">已領股利 / 除息調整(元)<input type="number" step="1" id="pf-sell-div" placeholder="如 5000（選填）"></label>
        <label class="fld" style="grid-column: span 2;">賣出備註（選填）<input type="text" id="pf-sell-note" placeholder="如：停利 / 減碼 / 除息還原調整"></label>
      </div>
      <div class="sub-panel small mono" id="pf-sell-preview" style="margin:8px 0;"></div>
      <div style="display:flex;justify-content:flex-end;gap:8px;">
        <button type="button" class="btn primary" id="pf-confirm-sell-btn">✓ 確認以調整價賣出並結算已實現損益</button>
      </div>
    </div>

    <div class="tab-bar" id="pf-modal-tabs" style="margin-bottom:10px;padding:6px 10px;">
      <button type="button" class="btn primary" data-pf-modal-tab="holdings" id="pf-tab-holdings-btn">📦 庫存持股（買進 / 賣出）</button>
      <button type="button" class="btn" data-pf-modal-tab="realized" id="pf-tab-realized-btn">💰 已實現賣出損益</button>
    </div>

    <div id="pf-modal-pane-holdings">
      <div class="pf-form-grid">
        <label class="fld">購買者 / 帳戶<select id="pf-owner"><option value="自選股1">自選股1</option></select></label>
        <label class="fld">股票代號<input type="text" id="pf-code" placeholder="如 2308 或 2412"></label>
        <label class="fld">官方簡稱（自動帶出）<input type="text" id="pf-name" placeholder="自動帶出"></label>
        <label class="fld">市場別<select id="pf-market"><option value="TW">上市 TW</option><option value="TWO">上櫃 TWO</option><option value="US">美股 US</option></select></label>
        <label class="fld">稅別<select id="pf-type"><option value="stock">一般個股 (0.3% 稅)</option><option value="etf">股票型ETF (0.1% 稅)</option><option value="bond_etf">債券ETF (0% 免稅)</option></select></label>
        <label class="fld">購入日期<input type="date" id="pf-date"></label>
        <label class="fld">購入價格<input type="number" step="0.01" id="pf-price" placeholder="如 1090"></label>
        <label class="fld">持股股數 (1張=1000)<input type="number" step="1" id="pf-shares" value="1000"></label>
        <label class="fld">券商手續費折數<input type="number" step="0.01" id="pf-disc" value="{default_fee_discount}"></label>
        <label class="fld">購入手續費 (留空自動算)<input type="number" step="1" id="pf-buyfee" placeholder="自動試算"></label>
        <label class="fld">已領股利 / 除息調整(元)<input type="number" step="1" id="pf-form-div" placeholder="選填，如 5000"></label>
        <label class="fld">備註（選填）<input type="text" id="pf-note" placeholder="如：核心長期存股 / 分批第一筆"></label>
      </div>

      <div class="pf-sell-opt-box">
        <div class="pf-sell-opt-head">
          <span>🎯 賣出日期與調整賣價（選填：只填賣價＝目標賣價試算；同填賣出日期＋賣價＝直接結算為已實現損益）</span>
          <div style="display:flex;align-items:center;gap:6px;">
            <span class="badge" id="pf-form-mode-badge">📦 庫存買進（對照現價）</span>
            <button type="button" class="pf-quick-pill" id="pf-form-clear-sell-btn" style="display:none;">✕ 清除賣出欄</button>
          </div>
        </div>
        <div class="pf-sell-opt-grid">
          <label class="fld">賣出日期（填寫即結算已實現）<input type="date" id="pf-form-sell-date"><span class="pf-date-hint" id="pf-form-sell-date-hint"></span></label>
          <label class="fld">賣出 / 目標調整價（非強制市價）<input type="number" step="0.01" id="pf-form-sell-price" placeholder="輸入調整賣價或目標價"><span class="pf-quick-pills"><button type="button" class="pf-quick-pill" id="pf-form-use-date-px" title="帶入賣出日期之歷史收盤價">該日收盤</button><button type="button" class="pf-quick-pill" id="pf-form-use-cur-px" title="帶入目前最新市價">目前市價</button><button type="button" class="pf-quick-pill" id="pf-form-use-be-px" title="帶入台股保本掛單價">保本價</button></span></label>
          <label class="fld">實付賣費 / 證交稅（留空自動）<div class="pf-dual-inp"><input type="number" step="1" id="pf-form-sell-fee" placeholder="賣出費"><input type="number" step="1" id="pf-form-sell-tax" placeholder="證交稅"></div></label>
          <div style="display:flex;flex-direction:column;justify-content:flex-end;gap:6px;">
            <label class="fld" style="display:flex;flex-direction:row;align-items:center;gap:6px;cursor:pointer;"><input type="checkbox" id="pf-is-gift" style="width:auto;margin:0;"><span>🎁 贈與 / 0現金成本</span></label>
            <div style="display:flex;align-items:center;gap:6px;">
              <button type="button" class="btn primary" id="pf-add-btn" style="flex:1;">＋ 新增持股</button>
              <button type="button" class="btn" id="pf-cancel-edit-btn" style="display:none;" title="取消目前編輯狀態">取消</button>
            </div>
          </div>
        </div>
      </div>

      <div class="sub-panel small mono" id="pf-live-preview" style="margin-bottom:10px;">
        即時試算預覽：輸入代號、購入價格與股數後，可選擇填入「賣出 / 目標調整價」立即精算稅後損益、除息調整與年化報酬率，不再受限於即時市價。
      </div>

      <div class="scroll" style="max-height:280px;">
        <table>
          <thead>
            <tr>
              <th class="l">購入日</th><th class="l">標的</th><th>股數</th><th>買價 / 兩平</th>
              <th>購入費</th><th>現價</th><th>賣出費+稅</th><th>未實現淨損益</th><th>淨報酬%</th><th>操作</th>
            </tr>
          </thead>
          <tbody id="pf-tbody"></tbody>
        </table>
      </div>
    </div>

    <div id="pf-modal-pane-realized" style="display:none;">
      <div class="pf-form-grid">
        <label class="fld">購買者 / 帳戶<select id="pf-rz-owner"><option value="自選股1">自選股1</option></select></label>
        <label class="fld">股票代號<input type="text" id="pf-rz-code" placeholder="如 2308 或 2330"></label>
        <label class="fld">官方簡稱（可輸名反推）<input type="text" id="pf-rz-name" placeholder="自動帶出或輸入股名"></label>
        <label class="fld">市場別<select id="pf-rz-market"><option value="TW">上市 TW</option><option value="TWO">上櫃 TWO</option><option value="US">美股 US</option></select></label>
        <label class="fld">稅別<select id="pf-rz-type"><option value="stock">一般個股 (0.3% 稅)</option><option value="etf">股票型ETF (0.1% 稅)</option><option value="bond_etf">債券ETF (0% 免稅)</option></select></label>
        <label class="fld">購入日期<input type="date" id="pf-rz-buy-date"></label>
        <label class="fld">賣出日期<input type="date" id="pf-rz-sell-date"><span class="pf-date-hint" id="pf-rz-sell-date-hint"></span></label>
        <label class="fld">賣出股數 (1張=1000)<input type="number" step="1" id="pf-rz-shares" value="1000"></label>
        <label class="fld">購入價格<input type="number" step="0.01" id="pf-rz-buy-price" placeholder="如 700"></label>
        <label class="fld">賣出價格（實際／調整價）<input type="number" step="0.01" id="pf-rz-sell-price" placeholder="自由輸入成交或調整價"><span class="pf-quick-pills"><button type="button" class="pf-quick-pill" id="pf-rz-use-date-px" title="帶入賣出日期之歷史收盤價">該日收盤</button><button type="button" class="pf-quick-pill" id="pf-rz-use-cur-px" title="帶入目前最新市價">目前市價</button></span></label>
        <label class="fld">手續費折數<input type="number" step="0.01" id="pf-rz-disc" value="{default_fee_discount}"></label>
        <label class="fld">已領股利 / 除息調整(元)<input type="number" step="1" id="pf-rz-div" placeholder="如 5000（選填）"></label>
        <label class="fld">實付買費 (留空自動)<input type="number" step="1" id="pf-rz-buy-fee" placeholder="自動試算"></label>
        <label class="fld">實付賣費 / 證交稅 (留空自動)<div class="pf-dual-inp"><input type="number" step="1" id="pf-rz-sell-fee" placeholder="賣出費"><input type="number" step="1" id="pf-rz-sell-tax" placeholder="證交稅"></div></label>
        <label class="fld">備註（選填）<input type="text" id="pf-rz-note" placeholder="如：波段停利 / 停損換股"></label>
        <div style="display:flex;align-items:flex-end;gap:6px;">
          <button type="button" class="btn primary" id="pf-rz-add-btn" style="flex:1;">＋ 登錄已實現賣出</button>
          <button type="button" class="btn" id="pf-rz-cancel-edit-btn" style="display:none;" title="取消目前編輯狀態">取消</button>
        </div>
      </div>
      <div class="sub-panel small mono" id="pf-rz-preview" style="margin-bottom:10px;">
        輸入買進價、賣出調整價與股數後，即時精算雙邊手續費、證交稅、含息調整、持有天數與年化報酬率（CAGR）。
      </div>
      <div class="scroll" style="max-height:280px;">
        <table>
          <thead>
            <tr>
              <th class="l">買 → 賣日</th><th class="l">標的</th><th>股數</th><th>買價 → 賣價</th>
              <th>總成本</th><th>淨入帳</th><th>手續費+稅</th><th>已實現淨損益</th><th>淨報酬% / 年化</th><th>操作</th>
            </tr>
          </thead>
          <tbody id="pf-rz-tbody"></tbody>
        </table>
      </div>
    </div>

    <div class="wl-toolbar">
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <input type="file" id="pf-import-file" accept=".yaml,.yml,.json,.csv,.txt" style="display:none;">
        <button type="button" class="btn" id="pf-import-btn">📥 匯入帳本 (YAML/CSV/JSON)</button>
        <button type="button" class="btn" id="pf-export-yaml-btn">📤 匯出完整 holdings.yaml</button>
        <button type="button" class="btn" id="pf-export-csv-btn">📤 匯出 CSV</button>
      </div>
      <div>
        <button type="button" class="btn primary" id="pf-save-btn">💾 儲存帳本至本機 config</button>
      </div>
    </div>
    <div class="status-msg" id="pf-status"></div>
  </div>
</div>

{chart_detail_modal}

{market_detail_modal}

{bottom_ticker_bar}

<div id="score-hover-popover" class="score-popover no-print" role="tooltip"></div>

<script>
(function() {{
  var INITIAL_WATCHLIST = {_js_json(wl_payload)};
  var INITIAL_HOLDINGS = {_js_json(lots_payload)};
  var INITIAL_REALIZED = {_js_json(realized_payload)};
  var INITIAL_DIVIDENDS = {_js_json(dividends_payload)};
  // 第 5.1 節狀態分離：唯讀盤後靜態風控徽章字典（即時報價輪詢重繪不得覆寫；涵蓋自選股＋全市場篩選）
  var STATIC_RISK_BADGES_BY_CODE = (function() {{
    var m = {{}};
    try {{
      var ss = {_js_json({**({p.code.upper(): list(p.anti_trap.badges) for p in ((list(screener.add_picks) + list(screener.hold_picks) + list(screener.watch_picks)) if screener else []) if p.anti_trap and p.anti_trap.badges}), **({r.item.code.upper(): list(r.anti_trap.badges) for r in records if r.anti_trap and r.anti_trap.badges})})};
      Object.keys(ss).forEach(function(k) {{ m[k] = ss[k]; }});
    }} catch (e) {{}}
    return m;
  }})();
  var STOCK_SERIES = {_js_json(stock_series_payload)};
  var MARKET_INDEX_SERIES = {_js_json(market_index_series_payload)};
  var MARKET_FUTURES_CHIPS = {_js_json(market_futures_chips_payload)};
  var HOT_RANKINGS = {_js_json(hot_rankings_payload)};
  var ALL_MARKET_CANDIDATES = {_js_json(all_candidates_payload)};
  var US_SERIES_1Y = {_js_json(us_series_1y or {})};
  var USD_TWD_RATE = {market_dashboard.usd_twd_rate if market_dashboard else 32.5};
  var SCREENER_INDUSTRIES = {_js_json(screener_industry_payload)};
  var SCREENER_BRIDGE_META = {_js_json(screener_bridge_meta_payload)};
  var SECURITY_DIRECTORY = {_js_json(embedded_dir)};
  var KNOWN_PRICES = {_js_json(known_prices)};
  var TRADE_DATE = {_js_json(trade_date)};
  var DEFAULT_DISC = {default_fee_discount};
  var LS_HOLDINGS_KEY = "tw_stock_radar_holdings_draft_v1";
  var LS_REALIZED_KEY = "tw_stock_radar_realized_v1";
  var LS_DIVIDENDS_KEY = "tw_stock_radar_dividends_v1";
  var LS_OWNERS_KEY = "tw_stock_radar_owners_v1";
  var LS_WL_GROUPS_KEY = "tw_stock_radar_wl_groups_v1";
  var LS_WL_ADDED_KEY = "tw_stock_radar_wl_added_v1";
  var LS_WL_REMOVED_KEY = "tw_stock_radar_wl_removed_v1";
  var LS_LIVE_SERIES_KEY = "tw_stock_radar_live_series_v2";
  var LS_THEME_KEY = "tw_stock_radar_theme_v1";
  var LS_WL_ORDER_KEY = "tw_stock_radar_wl_order_v1";
  var LS_BUDGET_KEY = "tw_stock_radar_budget_v1";
  var LS_GROUP_RENAMES_KEY = "tw_stock_radar_grp_renames_v1";
  var LS_WL_BACKUP_KEY = "tw_stock_radar_wl_backup_v1";
  var LS_WL_PINNED_KEY = "tw_stock_radar_wl_pinned_v1";
  var LS_SCR_PINNED_KEY = "tw_stock_radar_scr_pinned_v1";
  var LS_SCR_CHIPS_CACHE_KEY = "tw_stock_radar_scr_chips_v1";

  var watchlist = JSON.parse(JSON.stringify(INITIAL_WATCHLIST));
  var holdings = JSON.parse(JSON.stringify(INITIAL_HOLDINGS));
  var realizedTrades = JSON.parse(JSON.stringify(INITIAL_REALIZED));
  var cashDividends = JSON.parse(JSON.stringify(INITIAL_DIVIDENDS));
  var DEFAULT_OWNERS = ["自選股1", "自選股2", "自選股3", "自選股4", "自選股5"];
  var customOwners = [];
  var groupRenameMap = {{}};
  var wlGroupOverrides = {{}};
  var localWlAdded = [];
  var localWlRemoved = [];
  var pinnedWlCodes = [];
  var pinnedScrCodes = [];
  var activeWlOwner = "all";
  var activePfOwner = "all";
  var IS_SERVER_MODE = (window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost");

  function normCodeJs(raw) {{
    return String(raw || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
  }}

  function safeReadLsJson(key, fallback) {{
    try {{
      var raw = localStorage.getItem(key);
      if (!raw) return fallback;
      var parsed = JSON.parse(raw);
      return (parsed !== null && parsed !== undefined) ? parsed : fallback;
    }} catch (e) {{
      return fallback;
    }}
  }}

  function mapGroupNameJs(g) {{
    var s = String(g || "").trim();
    if (!s) return DEFAULT_OWNERS[0] || "自選股1";
    var cur = s, guard = 0;
    while (groupRenameMap[cur] && guard < 8) {{ cur = groupRenameMap[cur]; guard++; }}
    return cur;
  }}

  function dedupeGroupListJs(arr) {{
    var list = [];
    if (Array.isArray(arr)) {{
      list = arr;
    }} else if (typeof arr === "string" && arr.trim()) {{
      list = arr.indexOf("|") >= 0 ? arr.split("|") : [arr];
    }} else if (arr && typeof arr === "object") {{
      list = Object.keys(arr).filter(function(k) {{ return !!arr[k]; }});
    }}
    var out = [];
    list.forEach(function(g) {{
      if (g === null || g === undefined) return;
      var rawG = String(g).trim();
      if (!rawG) return;
      var m = mapGroupNameJs(rawG);
      if (m && out.indexOf(m) < 0) out.push(m);
    }});
    return out;
  }}

  // 靜態檔案模式下，逐鍵隔離還原瀏覽器 localStorage（單鍵格式異常絕不牽連其他自選股、分組或持股還原！）
  (function bootRestoreLocalStorage() {{
    var backupSnap = safeReadLsJson(LS_WL_BACKUP_KEY, null);
    var hasBackup = !!(backupSnap && typeof backupSnap === "object" && !Array.isArray(backupSnap));

    // 1. 分組更名對照表
    try {{
      var savedRenames = safeReadLsJson(LS_GROUP_RENAMES_KEY, null);
      if ((!savedRenames || !Object.keys(savedRenames).length) && hasBackup && backupSnap.renames && typeof backupSnap.renames === "object") {{
        savedRenames = backupSnap.renames;
      }}
      if (savedRenames && typeof savedRenames === "object" && !Array.isArray(savedRenames)) {{
        groupRenameMap = savedRenames;
        DEFAULT_OWNERS = dedupeGroupListJs(DEFAULT_OWNERS);
      }}
    }} catch (e) {{ console.warn("restore groupRenameMap warn:", e); }}

    // 2. 自訂分組標籤
    try {{
      var savedOwners = safeReadLsJson(LS_OWNERS_KEY, null);
      if ((!Array.isArray(savedOwners) || !savedOwners.length) && hasBackup && Array.isArray(backupSnap.owners)) {{
        savedOwners = backupSnap.owners;
      }}
      if (Array.isArray(savedOwners)) {{
        customOwners = dedupeGroupListJs(savedOwners.filter(function(x) {{ return typeof x === "string" && x.trim(); }}));
      }}
    }} catch (e) {{ console.warn("restore customOwners warn:", e); }}

    // 3. 個股所屬分組覆寫（相容舊版字串與新版陣列格式，絕不因舊版字串當機！）
    try {{
      var savedGrp = safeReadLsJson(LS_WL_GROUPS_KEY, null);
      if ((!savedGrp || !Object.keys(savedGrp).length) && hasBackup && backupSnap.groups && typeof backupSnap.groups === "object") {{
        savedGrp = backupSnap.groups;
      }}
      if (savedGrp && typeof savedGrp === "object" && !Array.isArray(savedGrp)) {{
        var needNormalizeWrite = false;
        Object.keys(savedGrp).forEach(function(k) {{
          var nk = normCodeJs(k);
          if (!nk) return;
          if (nk !== k || !Array.isArray(savedGrp[k])) needNormalizeWrite = true;
          var mapped = dedupeGroupListJs(savedGrp[k]);
          if (mapped.length) wlGroupOverrides[nk] = mapped;
        }});
        if (needNormalizeWrite && Object.keys(wlGroupOverrides).length) {{
          try {{ localStorage.setItem(LS_WL_GROUPS_KEY, JSON.stringify(wlGroupOverrides)); }} catch (e2) {{}}
        }}
      }}
    }} catch (e) {{ console.warn("restore wlGroupOverrides warn:", e); }}

    // 4. 套用更名對照與覆寫到預設雲端自選清單
    try {{
      watchlist.forEach(function(it) {{
        var c = normCodeJs(it.code);
        var srcGrps = (wlGroupOverrides[c] && wlGroupOverrides[c].length)
          ? wlGroupOverrides[c]
          : (Array.isArray(it.groups) && it.groups.length ? it.groups : [it.group || "自選股1"]);
        var gs = dedupeGroupListJs(srcGrps);
        it.groups = gs.length ? gs : [DEFAULT_OWNERS[0]];
        it.group = it.groups[0];
      }});
    }} catch (e) {{ console.warn("apply watchlist groups warn:", e); }}

    // 5. 還原本機新增自選股（若原為本機新增且日後雲端也收錄，先保留其自訂分組再去重）
    if (!IS_SERVER_MODE) {{
      try {{
        var savedAdded = safeReadLsJson(LS_WL_ADDED_KEY, null);
        if ((!Array.isArray(savedAdded) || !savedAdded.length) && hasBackup && Array.isArray(backupSnap.added) && backupSnap.added.length) {{
          savedAdded = backupSnap.added;
        }}
        if (Array.isArray(savedAdded)) {{
          var initSet = {{}};
          INITIAL_WATCHLIST.forEach(function(it) {{ initSet[normCodeJs(it.code)] = true; }});
          var seenAdded = {{}};
          localWlAdded = [];
          savedAdded.forEach(function(it) {{
            if (!it || typeof it !== "object" || !it.code) return;
            var c = normCodeJs(it.code);
            if (!c || seenAdded[c]) return;
            seenAdded[c] = true;
            var rawGrps = (wlGroupOverrides[c] && wlGroupOverrides[c].length)
              ? wlGroupOverrides[c]
              : (Array.isArray(it.groups) && it.groups.length ? it.groups : [it.group || "自選股1"]);
            var grps = dedupeGroupListJs(rawGrps);
            if (!grps.length) grps = [DEFAULT_OWNERS[0]];
            if (initSet[c]) {{
              // 已進入雲端預設清單：保留使用者原本的自訂分組到 wlGroupOverrides
              if (!wlGroupOverrides[c] || !wlGroupOverrides[c].length) {{
                wlGroupOverrides[c] = grps.slice();
                try {{ localStorage.setItem(LS_WL_GROUPS_KEY, JSON.stringify(wlGroupOverrides)); }} catch (e3) {{}}
              }}
              return;
            }}
            var normItem = {{
              code: c,
              name: it.name || c,
              market: it.market || "TW",
              en_keywords: it.en_keywords || "",
              group: grps[0],
              groups: grps.slice()
            }};
            localWlAdded.push(normItem);
            if (!wlGroupOverrides[c] || !wlGroupOverrides[c].length) wlGroupOverrides[c] = grps.slice();
            if (!watchlist.some(function(x) {{ return normCodeJs(x.code) === c; }})) {{
              watchlist.push({{ code: c, name: normItem.name, market: normItem.market, en_keywords: normItem.en_keywords, group: grps[0], groups: grps.slice(), is_local_added: true }});
            }}
          }});
          if (localWlAdded.length !== savedAdded.length) {{
            try {{ localStorage.setItem(LS_WL_ADDED_KEY, JSON.stringify(localWlAdded)); }} catch (e4) {{}}
          }}
        }}
      }} catch (e) {{ console.warn("restore localWlAdded warn:", e); }}

      // 6. 還原本機移除清單
      try {{
        var savedRem = safeReadLsJson(LS_WL_REMOVED_KEY, null);
        if ((!Array.isArray(savedRem) || !savedRem.length) && hasBackup && Array.isArray(backupSnap.removed) && backupSnap.removed.length) {{
          savedRem = backupSnap.removed;
        }}
        if (Array.isArray(savedRem)) {{
          localWlRemoved = savedRem.filter(function(x) {{ return typeof x === "string" && x.trim(); }}).map(function(x) {{ return normCodeJs(x); }}).filter(Boolean);
          if (localWlRemoved.length) {{
            watchlist = watchlist.filter(function(x) {{ return localWlRemoved.indexOf(normCodeJs(x.code)) < 0; }});
          }}
        }}
      }} catch (e) {{ console.warn("restore localWlRemoved warn:", e); }}
      // 6b. 還原 01 區鎖定固定列（序列旁小點點）
      try {{
        var savedPins = safeReadLsJson(LS_WL_PINNED_KEY, null);
        if ((!Array.isArray(savedPins) || !savedPins.length) && hasBackup && Array.isArray(backupSnap.pinned) && backupSnap.pinned.length) {{
          savedPins = backupSnap.pinned;
        }}
        if (Array.isArray(savedPins)) {{
          var seenPin = {{}};
          pinnedWlCodes = [];
          savedPins.forEach(function(x) {{
            var pc = normCodeJs(x);
            if (pc && !seenPin[pc]) {{ seenPin[pc] = true; pinnedWlCodes.push(pc); }}
          }});
        }}
      }} catch (e) {{ console.warn("restore pinned warn:", e); }}
    }}

    // 6c. 還原 02 區雷達固定小點（本機與靜態皆獨立保存）
    try {{
      var savedScrPins = safeReadLsJson(LS_SCR_PINNED_KEY, null);
      if (Array.isArray(savedScrPins)) {{
        var seenScrPin = {{}};
        pinnedScrCodes = [];
        savedScrPins.forEach(function(x) {{
          var spc = normCodeJs(x);
          if (spc && !seenScrPin[spc]) {{ seenScrPin[spc] = true; pinnedScrCodes.push(spc); }}
        }});
      }}
    }} catch (e) {{ console.warn("restore scr pinned warn:", e); }}

    // 7. 還原持股、已實現與配息草稿（逐鍵隔離）
    try {{
      var rawHoldStr = null;
      try {{ rawHoldStr = localStorage.getItem(LS_HOLDINGS_KEY); }} catch (eH) {{}}
      if (!IS_SERVER_MODE && (rawHoldStr !== null || !holdings.length)) {{
        var cachedH = safeReadLsJson(LS_HOLDINGS_KEY, null);
        if (Array.isArray(cachedH)) {{
          holdings = cachedH.filter(function(x) {{ return x && typeof x === "object" && x.code; }});
        }}
      }}
      holdings.forEach(function(l) {{ if (l && l.owner) l.owner = mapGroupNameJs(l.owner); }});
    }} catch (e) {{ console.warn("restore holdings warn:", e); }}

    try {{
      var rawRzStr = null;
      try {{ rawRzStr = localStorage.getItem(LS_REALIZED_KEY); }} catch (eR) {{}}
      if (!IS_SERVER_MODE && rawRzStr !== null) {{
        var cachedRz = safeReadLsJson(LS_REALIZED_KEY, null);
        if (Array.isArray(cachedRz)) {{
          realizedTrades = cachedRz.filter(function(x) {{ return x && typeof x === "object" && x.code; }});
        }}
      }} else if (!realizedTrades.length) {{
        var cachedRz2 = safeReadLsJson(LS_REALIZED_KEY, []);
        if (Array.isArray(cachedRz2) && cachedRz2.length) {{
          realizedTrades = cachedRz2.filter(function(x) {{ return x && typeof x === "object" && x.code; }});
        }}
      }}
      realizedTrades.forEach(function(t) {{ if (t && t.owner) t.owner = mapGroupNameJs(t.owner); }});
    }} catch (e) {{ console.warn("restore realized warn:", e); }}

    try {{
      var rawDvStr = null;
      try {{ rawDvStr = localStorage.getItem(LS_DIVIDENDS_KEY); }} catch (eD) {{}}
      if (!IS_SERVER_MODE && rawDvStr !== null) {{
        var cachedDv = safeReadLsJson(LS_DIVIDENDS_KEY, null);
        if (Array.isArray(cachedDv)) {{
          cashDividends = cachedDv.filter(function(x) {{ return x && typeof x === "object" && x.code; }});
        }}
      }} else if (!cashDividends.length) {{
        var cachedDv2 = safeReadLsJson(LS_DIVIDENDS_KEY, []);
        if (Array.isArray(cachedDv2) && cachedDv2.length) {{
          cashDividends = cachedDv2.filter(function(x) {{ return x && typeof x === "object" && x.code; }});
        }}
      }}
      cashDividends.forEach(function(d) {{ if (d && d.owner) d.owner = mapGroupNameJs(d.owner); }});
    }} catch (e) {{ console.warn("restore dividends warn:", e); }}
  }})();

  var dateEl = document.getElementById("pf-date");
  if (dateEl && !dateEl.value) dateEl.value = new Date().toISOString().slice(0, 10);

  function escHtml(val) {{
    return String(val === null || val === undefined ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }}

  function showToast(msg) {{
    var t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(t._timer);
    t._timer = setTimeout(function() {{ t.classList.remove("show"); }}, 3200);
  }}

  var themeBtn = document.getElementById("theme-btn");
  var rootEl = document.documentElement;
  function syncThemeBtnText() {{
    if (!themeBtn) return;
    var isLight = rootEl.getAttribute("data-theme") === "light";
    themeBtn.textContent = isLight ? "切換暗色" : "切換亮色";
  }}
  syncThemeBtnText();
  if (themeBtn) {{
    themeBtn.addEventListener("click", function() {{
      var cur = rootEl.getAttribute("data-theme") === "light" ? "dark" : "light";
      rootEl.setAttribute("data-theme", cur);
      try {{ localStorage.setItem(LS_THEME_KEY, cur); }} catch (e) {{}}
      syncThemeBtnText();
    }});
  }}

  // 離線內嵌字典 + 名稱反推代號搜尋引擎 + 線上控制台雙層查詢
  function lookupLocalDir(rawCode) {{
    var c = String(rawCode || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
    var rec = SECURITY_DIRECTORY[c];
    if (rec && Array.isArray(rec)) {{
      return {{ code: c, name: rec[0], market: rec[1] || "TW", security_type: rec[2] || (c.startsWith("00") ? "etf" : "stock") }};
    }}
    return null;
  }}

  function normalizeTwSearchTextJs(raw) {{
    var s = String(raw || "").trim();
    if (!s) return "";
    // 全形英數轉半形
    s = s.replace(/[！-～]/g, function(ch) {{ return String.fromCharCode(ch.charCodeAt(0) - 0xFEE0); }});
    s = s.toUpperCase()
      .replace(/[\\s*\\-‐‑–—·・()（）]/g, "")
      .replace(/臺/g, "台")
      .replace(/恆/g, "恒")
      .replace(/證/g, "証")
      .replace(/滙/g, "匯")
      .replace(/正二/g, "正2")
      .replace(/正三/g, "正3")
      .replace(/反一/g, "反1")
      .replace(/反二/g, "反2")
      .replace(/五十/g, "50")
      .replace(/二十/g, "20");
    return s;
  }}

  var POPULAR_TW_SEARCH_BOOST = {{
    "正2": ["00631L", "00675L", "00663L", "00685L", "00670L", "00647L", "00680L", "00633L"],
    "台灣50正2": ["00631L"],
    "反1": ["00632R", "00676R", "00664R", "00686R"],
    "台灣50": ["0050", "006208", "00631L", "00632R"],
    "高股息": ["0056", "00878", "00919", "00929", "00713"],
    "美債": ["00679B", "00687B", "00937B", "00680L", "00688L"]
  }};

  var _SEC_SEARCH_CACHE = null;
  function getAllSecurityEntriesJs() {{
    if (_SEC_SEARCH_CACHE) return _SEC_SEARCH_CACHE;
    var map = {{}};
    function upsert(code, name, market, secType, ind) {{
      var c = normCodeJs(code);
      var nm = String(name || "").trim();
      if (!c || !nm) return;
      if (!map[c]) {{
        var isEtnOrWarrant = (/^0[2-9]/.test(c) || (c.length >= 6 && /N$/i.test(nm)));
        map[c] = {{
          code: c,
          name: nm,
          market: (String(market || "TW").toUpperCase() === "TWO" ? "TWO" : "TW"),
          security_type: secType || (c.indexOf("00") === 0 ? (/^00\\d+B$/i.test(c) ? "bond_etf" : "etf") : "stock"),
          industry: ind || "",
          isEtnOrWarrant: isEtnOrWarrant,
          normName: normalizeTwSearchTextJs(nm)
        }};
      }} else {{
        if (!map[c].industry && ind) map[c].industry = ind;
      }}
    }}
    Object.keys(SECURITY_DIRECTORY || {{}}).forEach(function(c) {{
      var rec = SECURITY_DIRECTORY[c];
      if (Array.isArray(rec) && rec[0]) upsert(c, rec[0], rec[1] || "TW", rec[2] || "", "");
    }});
    (ALL_MARKET_CANDIDATES || []).forEach(function(r) {{
      if (r && r.c && r.n) upsert(r.c, r.n, r.m || "TW", "", r.i || "");
    }});
    (INITIAL_WATCHLIST || []).forEach(function(it) {{
      if (it && it.code && it.name) upsert(it.code, it.name, it.market || "TW", "", "");
    }});
    _SEC_SEARCH_CACHE = Object.keys(map).map(function(k) {{ return map[k]; }});
    return _SEC_SEARCH_CACHE;
  }}

  function searchSecuritiesByQueryJs(rawQuery, limit) {{
    var q = String(rawQuery || "").trim();
    if (!q) return [];
    var qUp = q.toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
    var qNorm = normalizeTwSearchTextJs(qUp);
    var lim = limit || 10;
    var boostList = POPULAR_TW_SEARCH_BOOST[qNorm] || null;
    var list = getAllSecurityEntriesJs();
    var scored = [];
    for (var i = 0; i < list.length; i++) {{
      var it = list[i];
      var rank = 0;
      if (it.code === qUp) rank = 120;
      else if (it.name.toUpperCase() === qUp || (qNorm && it.normName === qNorm)) rank = 105;
      else if (it.name.toUpperCase().indexOf(qUp) === 0 || (qNorm && it.normName.indexOf(qNorm) === 0)) rank = 82;
      else if (it.code.indexOf(qUp) === 0) rank = 72;
      else if (it.name.toUpperCase().indexOf(qUp) >= 0 || (qNorm && it.normName.indexOf(qNorm) >= 0)) rank = 60;
      if (boostList) {{
        var bIdx = boostList.indexOf(it.code);
        if (bIdx >= 0) rank = Math.max(rank, 110 - bIdx);
      }}
      if (rank > 0) {{
        // 熱門個股與 00xxx ETF 優先於冷門 ETN / 權證
        if (it.isEtnOrWarrant) rank -= 18;
        else if (it.code.indexOf("00") === 0 && (qNorm.indexOf("正") >= 0 || qNorm.indexOf("反") >= 0 || qNorm.indexOf("債") >= 0 || qNorm.indexOf("股息") >= 0 || qNorm.indexOf("50") >= 0)) rank += 6;
        scored.push({{ item: it, rank: rank }});
      }}
    }}
    scored.sort(function(a, b) {{
      if (b.rank !== a.rank) return b.rank - a.rank;
      if (a.item.name.length !== b.item.name.length) return a.item.name.length - b.item.name.length;
      return a.item.code.localeCompare(b.item.code, "en", {{ numeric: true }});
    }});
    return scored.slice(0, lim).map(function(x) {{ return x.item; }});
  }}

  function lookupByNameOrCodeJs(rawQuery) {{
    var q = String(rawQuery || "").trim();
    if (!q) return null;
    var byCode = lookupLocalDir(q);
    if (byCode) return byCode;
    var hits = searchSecuritiesByQueryJs(q, 10);
    if (!hits.length) return null;
    var qUp = q.toUpperCase();
    var qNorm = normalizeTwSearchTextJs(qUp);
    var exact = hits.find(function(h) {{ return h.name.toUpperCase() === qUp || h.normName === qNorm || h.code === qUp; }});
    return exact || hits[0];
  }}

  function lookupOfficialCode(rawCode, onFound) {{
    var c = String(rawCode || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
    if (!c) return;
    var localHit = lookupLocalDir(c);
    if (localHit) onFound(localHit);
    if (IS_SERVER_MODE) {{
      fetch("/api/lookup?code=" + encodeURIComponent(c))
        .then(function(r) {{ return r.ok ? r.json() : null; }})
        .then(function(d) {{ if (d && d.ok && d.info) onFound(d.info); }})
        .catch(function() {{}});
    }}
  }}

  function fetchLiveQuoteIfNeeded(code, market, onDone) {{
    var c = String(code || "").trim().toUpperCase();
    if (!c) return;
    if (KNOWN_PRICES[c] && KNOWN_PRICES[c] > 0) {{
      if (onDone) onDone(KNOWN_PRICES[c]);
      return;
    }}
    if (IS_SERVER_MODE) {{
      fetch("/api/quote?code=" + encodeURIComponent(c) + "&market=" + encodeURIComponent(market || "TW"))
        .then(function(r) {{ return r.ok ? r.json() : null; }})
        .then(function(d) {{
          if (d && d.ok && d.price > 0) {{
            KNOWN_PRICES[c] = Number(d.price);
            if (d.name) SECURITY_DIRECTORY[c] = [d.name, d.market || market || "TW", d.security_type || "stock"];
            if (onDone) onDone(Number(d.price));
          }}
        }}).catch(function() {{}});
    }}
  }}

  // 校正單筆持股的簡稱與市場（美股保留原市場與名稱，不以台股字典覆寫）
  function normalizeLotNames(list) {{
    (list || []).forEach(function(l) {{
      if (!l || !l.code) return;
      if (String(l.market || "").toUpperCase() === "US") return;
      var hit = lookupLocalDir(l.code);
      if (hit) {{
        if (!l.name || String(l.name).trim().toUpperCase() === hit.code) l.name = hit.name;
        l.market = hit.market;
        if (!l.security_type) l.security_type = hit.security_type;
      }}
    }});
  }}
  normalizeLotNames(holdings);

  // 全市場精選 Top 100 × 官方產業別 Top 35 × 13 週期外資/投信同步精算 × 表頭點擊排序
  var scrFilterGroup = document.getElementById("scr-filter-group");
  var scrIndTabs = document.getElementById("scr-industry-tabs");
  var scrChipsBar = document.getElementById("scr-chips-days-bar");
  var scrChipsThLbl = document.getElementById("scr-chips-th-lbl");
  var scrChipsTh = document.getElementById("scr-chips-th");
  var scrChipsStatus = document.getElementById("scr-chips-status");
  var scrThead = document.getElementById("scr-thead");
  var scrTbody = document.getElementById("scr-tbody");
  var SCR_CHIPS_WINDOWS_LIST = [1, 2, 3, 4, 5, 7, 10, 14, 15, 20, 30, 40, 60];
  var activeScrCat = "all";
  var activeScrIndustry = "all";
  var activeScrChipsDays = 5;
  var scrLiqOnly = false;
  var scrSortKey = "score";
  var scrSortDir = -1; // -1=遞減, +1=遞增
  var scrLiveChipsCache = {{}};
  var scrLiveChipsInflight = {{}};
  var scrLiveChipsQueue = [];
  var scrLiveChipsBusy = false;
  var scrLiveChipsRateLimited = false;

  (function loadScrChipsLocalCache() {{
    var raw = safeReadLsJson(LS_SCR_CHIPS_CACHE_KEY, null);
    var todayIso = new Date().toISOString().slice(0, 10);
    if (raw && typeof raw === "object" && raw.date === todayIso && raw.data && typeof raw.data === "object") {{
      scrLiveChipsCache = raw.data;
    }}
  }})();

  function saveScrChipsLocalCache() {{
    try {{
      var todayIso = new Date().toISOString().slice(0, 10);
      localStorage.setItem(LS_SCR_CHIPS_CACHE_KEY, JSON.stringify({{ date: todayIso, data: scrLiveChipsCache }}));
    }} catch (e) {{}}
  }}

  function computeChipsWindowsFromDailyJs(dailyArr) {{
    if (!Array.isArray(dailyArr) || !dailyArr.length) return {{ windows: {{}}, days: 0 }};
    var byDate = {{}};
    dailyArr.forEach(function(row) {{
      if (!Array.isArray(row) || row.length < 3) return;
      var d = String(row[0] || "").slice(0, 10);
      if (!d) return;
      byDate[d] = [Number(row[1] || 0), Number(row[2] || 0)];
    }});
    var dates = Object.keys(byDate).sort();
    var avail = dates.length;
    var win = {{}};
    SCR_CHIPS_WINDOWS_LIST.forEach(function(w) {{
      if (avail >= w) {{
        var sf = 0, st = 0;
        for (var i = avail - w; i < avail; i++) {{
          var pair = byDate[dates[i]];
          sf += pair[0];
          st += pair[1];
        }}
        win[String(w)] = [Math.round(sf), Math.round(st), w];
      }}
    }});
    return {{ windows: win, days: avail }};
  }}

  function getScrChipsForDaysJs(p, days) {{
    var d = parseInt(days, 10) || 5;
    var dKey = String(d);
    if (!p) return {{ f: null, t: null, days: 0, exact: false, pending: false }};
    var codeU = normCodeJs(p.code);
    if (p.chips_windows && Array.isArray(p.chips_windows[dKey]) && p.chips_windows[dKey].length >= 2) {{
      var arr0 = p.chips_windows[dKey];
      return {{ f: Number(arr0[0] || 0), t: Number(arr0[1] || 0), days: Number(arr0[2] || d), exact: true, pending: false }};
    }}
    if (typeof STOCK_SERIES === "object" && STOCK_SERIES && STOCK_SERIES[codeU] && Array.isArray(STOCK_SERIES[codeU].chips_daily) && STOCK_SERIES[codeU].chips_daily.length >= d) {{
      var fromWl = computeChipsWindowsFromDailyJs(STOCK_SERIES[codeU].chips_daily);
      if (fromWl.windows[dKey]) {{
        var wArr = fromWl.windows[dKey];
        return {{ f: wArr[0], t: wArr[1], days: wArr[2], exact: true, pending: false }};
      }}
    }}
    var cached = scrLiveChipsCache[codeU];
    if (cached && cached.windows && Array.isArray(cached.windows[dKey])) {{
      var cArr = cached.windows[dKey];
      return {{ f: Number(cArr[0] || 0), t: Number(cArr[1] || 0), days: Number(cArr[2] || d), exact: true, pending: false }};
    }}
    if (d === 5 && (p.foreign_5d_lots !== undefined || p.trust_5d_lots !== undefined)) {{
      return {{ f: Number(p.foreign_5d_lots || 0), t: Number(p.trust_5d_lots || 0), days: 5, exact: true, pending: false }};
    }}
    if (cached && cached.fetched) {{
      return {{ f: null, t: null, days: Number(cached.days || p.chips_days || 0), exact: false, pending: false, shortHistory: true }};
    }}
    if (Number(p.chips_days || 0) >= 6) {{
      return {{ f: null, t: null, days: Number(p.chips_days), exact: false, pending: false, shortHistory: true }};
    }}
    if (scrLiveChipsRateLimited) {{
      return {{ f: null, t: null, days: Number(p.chips_days || 5), exact: false, pending: false, shortHistory: true }};
    }}
    return {{ f: null, t: null, days: Number(p.chips_days || 5), exact: false, pending: true }};
  }}

  function fetchScrChipsFromFinMind(code) {{
    var c = normCodeJs(code);
    var startDate = new Date(Date.now() - 125 * 86400000).toISOString().slice(0, 10);
    var url = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockInstitutionalInvestorsBuySell&data_id=" + encodeURIComponent(c) + "&start_date=" + encodeURIComponent(startDate);
    return fetch(url).then(function(r) {{
      if (r.status === 402 || r.status === 429) {{
        scrLiveChipsRateLimited = true;
        return null;
      }}
      return r.ok ? r.json() : null;
    }}).then(function(payload) {{
      if (!payload || !Array.isArray(payload.data)) return null;
      var byDate = {{}};
      payload.data.forEach(function(row) {{
        if (!row || !row.date) return;
        var dt = String(row.date).slice(0, 10);
        var nm = String(row.name || "").trim();
        var netShares = (Number(row.buy || 0) || 0) - (Number(row.sell || 0) || 0);
        if (!byDate[dt]) byDate[dt] = {{ f: 0, t: 0 }};
        if (nm === "Foreign_Investor" || nm === "Foreign_Dealer_Self") byDate[dt].f += netShares;
        else if (nm === "Investment_Trust") byDate[dt].t += netShares;
      }});
      var dailyArr = Object.keys(byDate).sort().map(function(dt) {{
        return [dt, Math.round(byDate[dt].f / 1000.0), Math.round(byDate[dt].t / 1000.0)];
      }});
      var res = computeChipsWindowsFromDailyJs(dailyArr);
      scrLiveChipsCache[c] = {{ windows: res.windows, days: res.days, fetched: true }};
      saveScrChipsLocalCache();
      return scrLiveChipsCache[c];
    }}).catch(function() {{
      scrLiveChipsCache[c] = {{ windows: {{}}, days: 0, fetched: true }};
      return null;
    }});
  }}

  function drainScrChipsQueue() {{
    if (scrLiveChipsBusy || scrLiveChipsRateLimited || !scrLiveChipsQueue.length) return;
    scrLiveChipsBusy = true;
    var batch = scrLiveChipsQueue.splice(0, 2);
    Promise.all(batch.map(function(c) {{
      return fetchScrChipsFromFinMind(c).finally(function() {{ delete scrLiveChipsInflight[c]; }});
    }})).finally(function() {{
      scrLiveChipsBusy = false;
      renderScreenerRows();
      if (scrLiveChipsQueue.length && !scrLiveChipsRateLimited) {{
        setTimeout(drainScrChipsQueue, 180);
      }}
    }});
  }}

  function queueHydrateScreenerChips(codes) {{
    if (scrLiveChipsRateLimited) return;
    (codes || []).forEach(function(rawC) {{
      var c = normCodeJs(rawC);
      if (!c || scrLiveChipsCache[c] || scrLiveChipsInflight[c]) return;
      scrLiveChipsInflight[c] = true;
      scrLiveChipsQueue.push(c);
    }});
    drainScrChipsQueue();
  }}

  function mergeConservativeRiskJs(r1, r2) {{
    var rank = {{ "low": 1, "medium": 2, "high": 3 }};
    var a = rank[r1] || 0, b = rank[r2] || 0;
    var best = Math.max(a, b);
    return best >= 3 ? "high" : (best === 2 ? "medium" : "low");
  }}

  function detectChipsDivergenceJs(fLots, tLots) {{
    var f = Math.round(Number(fLots || 0));
    var t = Math.round(Number(tLots || 0));
    if (f > 0 && t < 0) {{
      var opp1 = Math.abs(t), r1 = opp1 / Math.max(1, f);
      if (opp1 >= 300 && r1 >= 0.45) return {{ conflict: true, sev: "severe", pen: 6.0 }};
      if (opp1 >= 150 && r1 >= 0.25) return {{ conflict: true, sev: "moderate", pen: 3.5 }};
    }}
    if (t > 0 && f < 0) {{
      var opp2 = Math.abs(f), r2 = opp2 / Math.max(1, t);
      if (opp2 >= 300 && r2 >= 0.45) return {{ conflict: true, sev: "severe", pen: 6.0 }};
      if (opp2 >= 150 && r2 >= 0.25) return {{ conflict: true, sev: "moderate", pen: 3.5 }};
    }}
    return {{ conflict: false, sev: "none", pen: 0.0 }};
  }}

  function computeDynamicScrScoreJs(p, days, ch) {{
    var baseScore = Number((p && p.score) || 0);
    var d = parseInt(days, 10) || 5;
    if (d === 5 || !ch || !ch.exact || ch.f === null || ch.t === null) return baseScore;
    var f5 = Number(p.foreign_5d_lots || 0), t5 = Number(p.trust_5d_lots || 0), net5 = f5 + t5;
    var fN = Number(ch.f || 0), tN = Number(ch.t || 0), netN = fN + tN;
    var div5 = detectChipsDivergenceJs(f5, t5);
    var divN = detectChipsDivergenceJs(fN, tN);
    var isAdd = (p.recommendation === "建議加碼");
    var oldPts = 0, newPts = 0;
    if (isAdd) {{
      if (f5 > 0 && t5 > 0) oldPts = 14;
      else if (div5.conflict) oldPts = Math.max(0, (t5 > 0 ? 10 : 7) - div5.pen);
      else oldPts = (t5 > 0) ? 10 : ((f5 > 0) ? 7 : 0);
      if (fN > 0 && tN > 0) newPts = 14;
      else if (divN.conflict) newPts = netN > 0 ? Math.max(0, (tN > 0 ? 10 : 7) - divN.pen) : (-8 - divN.pen * 0.5);
      else if (netN > 0 && tN > 0) newPts = 10;
      else if (netN > 0 && fN > 0) newPts = 7;
      else if (netN < 0) newPts = -8;
    }} else {{
      if (f5 > 0 && t5 > 0) oldPts = 8;
      else if (div5.conflict) oldPts = (net5 > 0 ? Math.max(0, 8 - div5.pen) : -div5.pen);
      else oldPts = (net5 > 0) ? 8 : 0;
      if (fN > 0 && tN > 0) newPts = 11;
      else if (divN.conflict) newPts = (netN > 0 ? Math.max(0, 8 - divN.pen) : -6 - divN.pen * 0.5);
      else if (netN > 0) newPts = 8;
      else if (netN < 0) newPts = -6;
    }}
    var nextScore = Math.max(10.0, Math.min(100.0, baseScore - oldPts + newPts));
    if (p.tech_status === "breakdown") nextScore = Math.min(nextScore, 62.0);
    else if (p.tech_status === "weak") nextScore = Math.min(nextScore, 74.0);
    return Math.round(nextScore * 10) / 10;
  }}

  function fmtSignIntJs(v) {{
    var n = Math.round(Number(v || 0));
    return (n > 0 ? "+" : "") + n;
  }}

  function getDynamicScrReasonsJs(p, days, ch) {{
    var raw = Array.isArray(p && p.reasons) ? p.reasons.slice() : [];
    var d = parseInt(days, 10) || 5;
    if (d === 5 || !ch || !ch.exact || ch.f === null || ch.t === null) return raw.join("；");
    var fN = Math.round(Number(ch.f || 0)), tN = Math.round(Number(ch.t || 0)), netN = fN + tN;
    var divN = detectChipsDivergenceJs(fN, tN);
    var chipStr = "";
    if (fN > 0 && tN > 0) chipStr = "近" + d + "日土洋同買(外" + fmtSignIntJs(fN) + "/投" + fmtSignIntJs(tN) + "張)";
    else if (divN.conflict) chipStr = "近" + d + "日土洋對作(外" + fmtSignIntJs(fN) + "/投" + fmtSignIntJs(tN) + "張)";
    else if (netN > 0 && tN > 0) chipStr = "近" + d + "日投信主買(外" + fmtSignIntJs(fN) + "/投" + fmtSignIntJs(tN) + "張)";
    else if (netN > 0) chipStr = "近" + d + "日外資主買(外" + fmtSignIntJs(fN) + "/投" + fmtSignIntJs(tN) + "張)";
    else if (netN < 0) chipStr = "近" + d + "日法人淨賣(外" + fmtSignIntJs(fN) + "/投" + fmtSignIntJs(tN) + "張)";
    else chipStr = "近" + d + "日法人中性(0張)";
    var replaced = false;
    var out = raw.map(function(item) {{
      var s = String(item || "");
      if (/(土洋同買|土洋對作|外資5日買超|投信5日買超|法人5日淨買)/.test(s)) {{
        replaced = true;
        return chipStr;
      }}
      return s;
    }});
    if (!replaced && chipStr) out.push(chipStr);
    return out.join("；");
  }}

  function getScrPickRiskAndTagsJs(p, daysOpt, chOpt) {{
    if (!p) return {{ risk: "medium", tags: [] }};
    var codeU = String(p.code || "").toUpperCase();
    var pack = (typeof STOCK_SERIES === "object" && STOCK_SERIES && STOCK_SERIES[codeU]) ? STOCK_SERIES[codeU] : null;
    var mergedRisk, tags;
    if (pack) {{
      var m1 = (pack.tf && pack.tf["1m"]) ? pack.tf["1m"] : null;
      var sec1Risk = (m1 && m1.risk_level) || pack.risk_level || "medium";
      mergedRisk = mergeConservativeRiskJs(sec1Risk, p.risk_level || "low");
      tags = (Array.isArray(pack.sig_tags) ? pack.sig_tags : (Array.isArray(p.sig_tags) ? p.sig_tags : [])).slice();
      if (tags.some(function(t) {{ return t && (t.key === "knife" || t.key === "3esc"); }})) {{
        mergedRisk = mergeConservativeRiskJs(mergedRisk, "medium");
      }}
    }} else {{
      mergedRisk = p.risk_level || "medium";
      tags = (Array.isArray(p.sig_tags) ? p.sig_tags : []).slice();
    }}
    var d = parseInt(daysOpt || activeScrChipsDays, 10) || 5;
    var ch = chOpt || getScrChipsForDaysJs(p, d);
    if (d !== 5 && ch && ch.exact && ch.f !== null && ch.t !== null) {{
      var netN = Number(ch.f || 0) + Number(ch.t || 0);
      var divN = detectChipsDivergenceJs(ch.f, ch.t);
      if (netN < 0) {{
        tags = tags.filter(function(t) {{ return t && t.key !== "5add" && t.key !== "chweak"; }});
        tags.push({{
          key: "chweak",
          short: d + "日籌弱",
          label: "近" + d + "日法人賣超",
          reason: "近" + d + "日外資(" + fmtSignIntJs(ch.f) + "張)＋投信(" + fmtSignIntJs(ch.t) + "張)合計淨賣超 " + fmtSignIntJs(netN) + " 張"
        }});
        mergedRisk = mergeConservativeRiskJs(mergedRisk, "medium");
      }} else if (netN > 0 && !pack) {{
        tags = tags.filter(function(t) {{ return t && t.key !== "chweak"; }});
      }}
      tags = tags.filter(function(t) {{ return t && t.key !== "chdiv"; }});
      if (divN.conflict) {{
        if (divN.sev === "severe") {{
          tags = tags.filter(function(t) {{ return t && t.key !== "5add"; }});
          mergedRisk = mergeConservativeRiskJs(mergedRisk, "medium");
        }}
        tags.push({{
          key: "chdiv",
          short: d + "日對作",
          label: "近" + d + "日土洋對作",
          reason: "近" + d + "日外資(" + fmtSignIntJs(ch.f) + "張)與投信(" + fmtSignIntJs(ch.t) + "張)明顯分歧對作，非同步共識買盤"
        }});
      }}
    }}
    return {{
      risk: mergedRisk,
      tags: tags
    }};
  }}

  function calcBladeSortRankJs(formation, reclaimed, broke, boboTagged) {{
    if (!formation || formation === "資料不足") return null;
    var base = (formation === "多方排列") ? 300 : ((formation === "糾結") ? 200 : ((formation === "空方排列") ? 100 : 150));
    if (reclaimed) base += 25;
    if (broke) base -= 25;
    if (boboTagged) base += 8;
    return base;
  }}

  function getScrSeriesFallbackJs(p) {{
    var c = normCodeJs(p && p.code);
    var pack = (typeof STOCK_SERIES === "object" && STOCK_SERIES && c) ? STOCK_SERIES[c] : null;
    var kl = (Array.isArray(p && p.kline_20d) && p.kline_20d.length)
      ? p.kline_20d
      : ((pack && Array.isArray(pack.ohlc) && pack.ohlc.length) ? pack.ohlc.slice(-20) : []);
    var mc = (Array.isArray(p && p.macd_20d) && p.macd_20d.length)
      ? p.macd_20d
      : ((pack && Array.isArray(pack.macd) && pack.macd.length) ? pack.macd.slice(-20) : []);
    return {{ kl: kl, mc: mc }};
  }}

  function getScrSortVal(p, key) {{
    if (!p) return null;
    var chCur = getScrChipsForDaysJs(p, activeScrChipsDays);
    if (key === "rec") {{
      var recW = p.recommendation === "建議加碼" ? 3 : (p.recommendation === "建議續抱" ? 2 : 1);
      var riskMap = {{ "low": 3, "medium": 2, "high": 1 }};
      var sigW = {{ "gold": 8, "5add": 4, "wkup": 2, "long": 1, "wait": -2, "lowliq": -3, "chweak": -2, "chdiv": -3, "techweak": -6, "revweak": -5, "cyc": -1, "3esc": -8, "knife": -10 }};
      var rt = getScrPickRiskAndTagsJs(p, activeScrChipsDays, chCur);
      var boost = 0;
      (rt.tags || []).forEach(function(t) {{ boost += (sigW[t && t.key] || 0); }});
      return recW * 100 + (riskMap[rt.risk] || 2) * 10 + boost;
    }}
    if (key === "code") return String(p.code || "");
    if (key === "industry") return String(p.industry || "");
    if (key === "close") return (p.close !== null && p.close !== undefined) ? Number(p.close) : null;
    if (key === "pct") return (p.pct_change !== null && p.pct_change !== undefined) ? Number(p.pct_change) : null;
    if (key === "tm") return (p.turnover_m !== null && p.turnover_m !== undefined) ? Number(p.turnover_m) : null;
    if (key === "kline") {{
      var sKl = getScrSeriesFallbackJs(p).kl;
      if (sKl.length >= 2 && Number(sKl[0][0]) > 0) return ((Number(sKl[sKl.length - 1][3]) - Number(sKl[0][0])) / Number(sKl[0][0])) * 100;
      return null;
    }}
    if (key === "macd") {{
      var sMc = getScrSeriesFallbackJs(p).mc;
      if (sMc.length) {{
        var lm = sMc[sMc.length - 1];
        return Number(lm[2] || 0) * 1000 + Number(lm[0] || 0) * 0.01;
      }}
      return null;
    }}
    if (key === "blade") {{
      return calcBladeSortRankJs(p.blade_formation, !!p.blade_reclaimed_ma240, !!p.blade_broke_ma60, !!(p.bobo_cao && p.bobo_cao.tagged));
    }}
    if (key === "pe") return (p.pe_ratio !== null && p.pe_ratio !== undefined) ? Number(p.pe_ratio) : null;
    if (key === "dy") return (p.dividend_yield_pct !== null && p.dividend_yield_pct !== undefined) ? Number(p.dividend_yield_pct) : null;
    if (key === "yoy") return (p.rev_yoy_pct !== null && p.rev_yoy_pct !== undefined) ? Number(p.rev_yoy_pct) : null;
    if (key === "chips") {{
      return (chCur && chCur.exact && chCur.f !== null && chCur.t !== null) ? (Number(chCur.f) + Number(chCur.t)) : null;
    }}
    if (key === "score") return computeDynamicScrScoreJs(p, activeScrChipsDays, chCur);
    if (key === "reasons") return Array.isArray(p.reasons) ? p.reasons.length : 0;
    return null;
  }}

  function compareSortVals(va, vb, dir) {{
    var aNull = (va === null || va === undefined || (typeof va === "number" && isNaN(va)));
    var bNull = (vb === null || vb === undefined || (typeof vb === "number" && isNaN(vb)));
    if (aNull && bNull) return 0;
    if (aNull) return 1;  // 缺值永遠沉底
    if (bNull) return -1;
    if (typeof va === "string" || typeof vb === "string") {{
      return String(va).localeCompare(String(vb), "zh-Hant", {{ numeric: true }}) * dir;
    }}
    return (va - vb) * dir;
  }}

  function renderScrThemeIndustryHtmlJs(themeTags, industry, code) {{
    var shortInd = (typeof shortIndustryLabelJs === "function") ? shortIndustryLabelJs(industry, code) : String(industry || "").trim();
    var hasRealInd = !!(shortInd && shortInd !== "其他" && shortInd !== "個股");
    var clean = [];
    (Array.isArray(themeTags) ? themeTags : []).forEach(function(rawT) {{
      var t = String(rawT || "").trim();
      if (!t) return;
      if (t === "其他" && hasRealInd) return;
      var dup = clean.some(function(ex) {{
        return t === ex || (t.length >= 2 && (t.indexOf(ex) >= 0 || ex.indexOf(t) >= 0));
      }});
      if (!dup) clean.push(t);
    }});
    if (!clean.length) clean = [hasRealInd ? shortInd : "其他"];
    var shown = clean.slice(0, 2);
    var tipInd = String(industry || shortInd || "").trim();
    var badges = shown.map(function(t) {{
      return '<span class="badge accent" title="官方產業：' + escHtml(tipInd) + '">' + escHtml(t) + '</span>';
    }}).join(" ");
    var covered = (!hasRealInd) || shown.some(function(t) {{
      return shortInd === t || (shortInd.length >= 2 && (t.indexOf(shortInd) >= 0 || shortInd.indexOf(t) >= 0));
    }});
    var subHtml = covered ? "" : ('<div class="dim scr-ind-sub" title="' + escHtml(tipInd) + '">' + escHtml(shortInd) + '</div>');
    return '<div class="scr-cat-wrap">' + badges + subHtml + '</div>';
  }}

  function compactScrReasonLabelJs(reason) {{
    var s = String(reason || "").trim();
    if (!s) return "";
    s = s.replace(/月營收YoY\\s*/g, "營收").replace(/累計營收/g, "累計");
    var pIdx = s.indexOf("(");
    if (pIdx > 0 && s.indexOf("張)") > pIdx) {{
      s = s.slice(0, pIdx).trim();
    }}
    return s;
  }}

  function renderScrReasonsHtmlJs(reasonsStr) {{
    var fullTip = String(reasonsStr || "").trim();
    if (!fullTip) return '<span class="dim">–</span>';
    var parts = fullTip.split("；").map(function(x) {{ return x.trim(); }}).filter(Boolean);
    var chips = parts.map(function(item) {{
      var shortR = compactScrReasonLabelJs(item);
      if (!shortR) return "";
      var tone = (shortR.indexOf("淨賣") >= 0 || shortR.indexOf("賣超") >= 0 || shortR.indexOf("對作") >= 0 || shortR.indexOf("破線") >= 0 || shortR.indexOf("技弱") >= 0 || shortR.indexOf("連跌") >= 0) ? " warn" : ((shortR.indexOf("同買") >= 0 || shortR.indexOf("主買") >= 0) ? " ok" : "");
      return '<span class="scr-r-chip' + tone + '">' + escHtml(shortR) + '</span>';
    }}).filter(Boolean);
    if (!chips.length) return '<span class="dim">–</span>';
    return '<div class="scr-reason-chips" title="' + escHtml(fullTip) + '">' + chips.join("") + '</div>';
  }}

  function updateScrSortHeaders() {{
    if (scrChipsThLbl) scrChipsThLbl.textContent = activeScrChipsDays + "日外/投(張)";
    if (scrChipsTh) scrChipsTh.setAttribute("title", "點擊依近 " + activeScrChipsDays + " 個交易日外資+投信合計排序");
    if (!scrThead) return;
    scrThead.querySelectorAll("[data-scr-sort]").forEach(function(th) {{
      var k = th.getAttribute("data-scr-sort");
      var ind = th.querySelector(".sort-ind");
      var isAct = (k === scrSortKey);
      th.classList.toggle("sort-active", isAct);
      if (ind) ind.textContent = isAct ? (scrSortDir < 0 ? "▼" : "▲") : "⇅";
    }});
  }}

  function isScrCodePinnedJs(code) {{
    var c = normCodeJs(code);
    return !!(c && pinnedScrCodes.indexOf(c) >= 0);
  }}

  function savePinnedScrCodesJs() {{
    try {{ localStorage.setItem(LS_SCR_PINNED_KEY, JSON.stringify(pinnedScrCodes)); }} catch (e) {{}}
  }}

  function findScrPickByCodeJs(code) {{
    var c = normCodeJs(code);
    if (!c || !SCREENER_INDUSTRIES) return null;
    var curList = SCREENER_INDUSTRIES[activeScrIndustry] || [];
    var hit = curList.find(function(x) {{ return normCodeJs(x && x.code) === c; }});
    if (hit) return hit;
    var allList = SCREENER_INDUSTRIES["all"] || [];
    return allList.find(function(x) {{ return normCodeJs(x && x.code) === c; }}) || null;
  }}

  function renderScrPinBar() {{
    var bar = document.getElementById("scr-pin-bar");
    if (!bar) return;
    if (!pinnedScrCodes.length) {{
      bar.style.display = "none";
      bar.innerHTML = "";
      return;
    }}
    bar.style.display = "flex";
    var chipsHtml = pinnedScrCodes.map(function(c) {{
      var p = findScrPickByCodeJs(c);
      var nm = p ? p.name : ((typeof lookupLocalDir === "function" && lookupLocalDir(c)) ? lookupLocalDir(c).name : c);
      var mk = (p && p.market) ? p.market : "TW";
      return '<span class="scr-pin-chip"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="' + escHtml(c) + '" data-stock-name="' + escHtml(nm) + '" data-stock-market="' + escHtml(mk) + '" title="點擊在右欄即時顯示詳細資料">📌 ' + escHtml(nm) + ' <span class="mono dim" style="font-size:16px;">' + escHtml(c) + '</span></a>' +
        '<button type="button" class="scr-pin-chip-x" data-scr-unpin="' + escHtml(c) + '" title="解除固定 ' + escHtml(nm) + '">×</button></span>';
    }}).join("");
    var twinBtnLbl = pinnedScrCodes.length >= 2
      ? ("🧬 掃描同體質 & 並排比較 (" + Math.min(pinnedScrCodes.length, 4) + " 檔)")
      : ("🧬 以固定標的掃描同體質");
    bar.innerHTML =
      '<span class="small" style="font-weight:700;color:#d97706;">🔒 已固定 ' + pinnedScrCodes.length + ' 檔（永遠置頂方便比對）：</span>' +
      chipsHtml +
      '<span style="margin-left:auto;display:inline-flex;gap:6px;flex-wrap:wrap;">' +
      '<button type="button" class="btn primary" id="scr-pin-twin-btn" style="padding:3px 10px;font-size:16px;" title="以第 1 檔固定標的為標竿啟動同體質掃描，並將其餘固定標的自動加入並排比較表">' + twinBtnLbl + '</button>' +
      '<button type="button" class="btn" id="scr-pin-clear-btn" style="padding:3px 9px;font-size:16px;">🔓 全部解鎖</button>' +
      '</span>';
  }}

  function renderScrTargetMetaHtmlJs(p) {{
    var shortInd = (typeof shortIndustryLabelJs === "function") ? shortIndustryLabelJs(p.industry, p.code) : String(p.industry || "").trim();
    var hasRealInd = !!(shortInd && shortInd !== "其他" && shortInd !== "個股");
    var primaryLbl = shortInd;
    var tags = Array.isArray(p.theme_tags) ? p.theme_tags : [];
    for (var i = 0; i < tags.length; i++) {{
      var t = String(tags[i] || "").trim();
      if (t && !(t === "其他" && hasRealInd)) {{
        primaryLbl = t;
        break;
      }}
    }}
    if (!primaryLbl) primaryLbl = "其他";
    var tmVal = Math.max(0, Number(p.turnover_m || 0));
    var tmB = tmVal / 100.0;
    var vlVal = Math.max(0, Number(p.volume_lots || 0));
    var pct = Number(p.pct_change || 0);
    var tone = pct > 0 ? "up" : (pct < 0 ? "down" : "flat");
    var barPct = tmVal > 0 ? Math.min(100, Math.max(12, Math.round(Math.log10(tmVal + 1) * 25))) : 0;
    var tmTxt = tmVal > 0 ? (tmB.toFixed(2) + "億") : "–";
    var tmFlag = (tmVal < 100 && vlVal < 1000) ? ' <span class="badge sig-lowliq" style="padding:0 4px;font-size:16px;">低量</span>' : '';
    var liqNote = (p.is_inst_liquid || tmVal >= 500 || vlVal >= 5000) ? "機構主流流動性" : "一般流動性";
    var volTip = "日成交額 " + tmB.toFixed(2) + " 億（約 " + Math.round(vlVal).toLocaleString() + " 張）｜" + liqNote + "｜配色依今日漲跌（紅漲／綠跌／灰平）";
    var tipInd = String(p.industry || primaryLbl || "").trim();
    return '<div class="wl-meta-row">' +
      '<span class="wl-cat-tag" title="官方產業：' + escHtml(tipInd) + '">' + escHtml(primaryLbl) + '</span>' +
      '<span class="wl-vol-chip ' + tone + '" title="' + escHtml(volTip) + '">' +
      '<span class="wl-vol-track"><span class="wl-vol-fill ' + tone + '" style="width:' + barPct + '%"></span></span>' +
      '<span class="wl-vol-txt mono ' + tone + '">' + escHtml(tmTxt) + '</span>' + tmFlag +
      '</span></div>';
  }}

  function renderScreenerRows() {{
    if (!scrTbody) return;
    var list = (SCREENER_INDUSTRIES && SCREENER_INDUSTRIES[activeScrIndustry]) ? SCREENER_INDUSTRIES[activeScrIndustry] : [];
    var filtered = list.filter(function(p) {{
      var cat = (p.recommendation === "建議加碼") ? "add" : ((p.recommendation === "建議續抱") ? "hold" : "watch");
      if (activeScrCat !== "all" && cat !== activeScrCat) return false;
      if (scrLiqOnly) {{
        var tm = Number(p.turnover_m || 0), vl = Number(p.volume_lots || 0);
        if (!(p.is_inst_liquid || tm >= 500 || vl >= 5000)) return false;
      }}
      return true;
    }});
    var pinnedList = [];
    var unpinnedList = [];
    filtered.forEach(function(p) {{
      if (isScrCodePinnedJs(p && p.code)) pinnedList.push(p);
      else unpinnedList.push(p);
    }});
    pinnedList.sort(function(a, b) {{
      return pinnedScrCodes.indexOf(normCodeJs(a.code)) - pinnedScrCodes.indexOf(normCodeJs(b.code));
    }});
    if (scrSortKey) {{
      unpinnedList = unpinnedList.slice().sort(function(a, b) {{
        var d = compareSortVals(getScrSortVal(a, scrSortKey), getScrSortVal(b, scrSortKey), scrSortDir);
        if (d !== 0) return d;
        return computeDynamicScrScoreJs(b, activeScrChipsDays, getScrChipsForDaysJs(b, activeScrChipsDays))
             - computeDynamicScrScoreJs(a, activeScrChipsDays, getScrChipsForDaysJs(a, activeScrChipsDays));
      }});
    }}
    filtered = pinnedList.concat(unpinnedList);
    updateScrSortHeaders();
    renderScrPinBar();
    if (!filtered.length) {{
      scrTbody.innerHTML = '<tr><td colspan="13" class="l dim">此官方產業在目前篩選條件下尚無符合標的，請切換「全部」、關閉機構主流限制或改選其它產業。</td></tr>';
      if (scrChipsStatus) scrChipsStatus.textContent = "目前條件無符合標的";
      return;
    }}
    var exactCnt = 0;
    var missingToHydrate = [];
    scrTbody.innerHTML = filtered.map(function(p, rowIdx) {{
      var isAtBlk = (p.recommendation === "風控迴避") || (p.anti_trap && p.anti_trap.severity === "block");
      var catKey = isAtBlk ? "watch" : ((p.recommendation === "建議加碼") ? "add" : ((p.recommendation === "建議續抱") ? "hold" : "watch"));
      var dispRec = isAtBlk ? "⛔ 風控迴避" : ((catKey === "add") ? "初篩強勢" : ((catKey === "hold") ? "穩健續抱" : (p.recommendation || "觀察")));
      var actCls = isAtBlk ? "sig-trap-block" : ((catKey === "add") ? "ok" : ((catKey === "hold") ? "accent" : "neutral"));
      var peTxt = (p.pe_ratio !== null && p.pe_ratio !== undefined) ? Number(p.pe_ratio).toFixed(1) : "–";
      var pbTxt = (p.pb_ratio !== null && p.pb_ratio !== undefined) ? Number(p.pb_ratio).toFixed(2) : "–";
      var dyTxt = (p.dividend_yield_pct !== null && p.dividend_yield_pct !== undefined) ? (Number(p.dividend_yield_pct).toFixed(1) + "%") : "–";
      var yoyHtml = (p.rev_yoy_pct !== null && p.rev_yoy_pct !== undefined) ? fmtSignedHtml(p.rev_yoy_pct, true) : '<span class="dim">–</span>';
      var cumYoySub = (p.rev_cum_yoy_pct !== null && p.rev_cum_yoy_pct !== undefined) ? ('<div class="uni-sub dim">累 ' + fmtSignedHtml(p.rev_cum_yoy_pct, true) + '</div>') : '';
      var ch = getScrChipsForDaysJs(p, activeScrChipsDays);
      var chipsCellHtml = "";
      if (ch && ch.exact && ch.f !== null && ch.t !== null) {{
        exactCnt++;
        var hasDealer = (activeScrChipsDays === 5 && p.dealer_5d_lots !== undefined && p.dealer_5d_lots !== null);
        var dLots = hasDealer ? Number(p.dealer_5d_lots || 0) : 0;
        var netSum = Number(ch.f || 0) + Number(ch.t || 0) + (hasDealer ? dLots : 0);
        var subLine = hasDealer
          ? ('自 ' + fmtSignedHtml(dLots, false) + ' · 合 ' + fmtSignedHtml(netSum, false) + '張')
          : ('合 ' + fmtSignedHtml(netSum, false) + '張');
        chipsCellHtml = '<div>' + fmtSignedHtml(ch.f, false) + ' / ' + fmtSignedHtml(ch.t, false) + '</div>' +
          '<div class="uni-sub dim">' + subLine + '</div>';
      }} else if (ch && ch.pending) {{
        missingToHydrate.push(p.code);
        chipsCellHtml = '<span class="dim small">⏳ 計算' + activeScrChipsDays + '日…</span>';
      }} else {{
        var availD = (ch && ch.days) ? ch.days : 0;
        chipsCellHtml = '<span class="dim small" title="目前可用籌碼僅 ' + availD + ' 個交易日，未滿 ' + activeScrChipsDays + ' 日不予估算">不足' + activeScrChipsDays + '日(' + availD + '日)</span>';
      }}
      var metaHtml = renderScrTargetMetaHtmlJs(p);
      var dynScore = computeDynamicScrScoreJs(p, activeScrChipsDays, ch);
      var reasonsTxt = getDynamicScrReasonsJs(p, activeScrChipsDays, ch);
      var reasonsHtml = renderScrReasonsHtmlJs(reasonsTxt);
      var rt = getScrPickRiskAndTagsJs(p, activeScrChipsDays, ch);
      var rBadgeHtml = (typeof riskBadgeJs === "function") ? riskBadgeJs(rt.risk) : ('<span class="badge">' + escHtml(rt.risk) + '</span>');
      var sTagsHtml = (typeof sigBadgesHtmlJs === "function") ? sigBadgesHtmlJs(rt.tags) : "";
      var isPinned = isScrCodePinnedJs(p.code);
      var pinTip = isPinned
        ? "已固定置頂，不隨排序或日數切換變動（再點解鎖）"
        : "固定此標的在 02 最上方，方便對照其他標的或一鍵同體質掃描";
      var scoreTip = "02 初篩評分 " + Number(dynScore).toFixed(1) + "（基準 5 日 " + Number(p.score || 0).toFixed(1) + "）｜" + reasonsTxt;
      var serFb = getScrSeriesFallbackJs(p);
      var klHtml = (serFb.kl.length && typeof buildMiniKlineSvgJs === "function")
        ? ('<div class="spark-frame">' + buildMiniKlineSvgJs(serFb.kl) + '</div>')
        : '<span class="dim">–</span>';
      var mcHtml = (serFb.mc.length && typeof buildMiniMacdSvgJs === "function")
        ? ('<div class="spark-frame">' + buildMiniMacdSvgJs(serFb.mc) + '</div>')
        : '<span class="dim">–</span>';
      var bladeCellHtml = (function() {{
        var h = '';
        if (!p.blade_formation || p.blade_formation === "資料不足") {{
          h = '<span class="dim">資料不足</span>';
        }} else {{
          var bc = (p.blade_formation === "多方排列") ? "ok" : ((p.blade_formation === "空方排列") ? "bad" : ((p.blade_formation === "糾結") ? "accent" : ""));
          h = '<span class="badge blade-pill ' + bc + '" title="三刀流 · ' + escHtml(p.blade_formation) + '">' + escHtml(p.blade_formation.replace("排列", "")) + '</span>';
          if (p.blade_reclaimed_ma240) h += ' <span class="badge blade-sub ok">收復小橘</span>';
          if (p.blade_broke_ma60) h += ' <span class="badge blade-sub bad">跌破小綠</span>';
        }}
        if (p.bobo_cao && p.bobo_cao.tagged) {{
          var boboTip = Array.isArray(p.bobo_cao.reasons) ? p.bobo_cao.reasons.join("；") : "波波操：市場／季節／個股三層閘門皆通過";
          h += ' <span class="badge ok" title="' + escHtml(boboTip) + '">🌊 波波操</span>';
        }}
        return h;
      }})();
      var rankNo = rowIdx + 1;
      return '<tr data-scr-code="' + escHtml(p.code) + '" data-scr-cat="' + catKey + '"' + (isPinned ? ' class="scr-row-pinned"' : '') + '>' +
        '<td class="tf-rank"><div class="wl-rank-wrap"><button type="button" class="wl-pin-dot scr-pin-dot' + (isPinned ? ' pinned' : '') + '" data-scr-pin-code="' + escHtml(p.code) + '" title="' + pinTip + '" aria-label="固定 ' + escHtml(p.code) + '" aria-pressed="' + (isPinned ? 'true' : 'false') + '"></button><span class="rank-num' + (rankNo <= 2 ? ' top' : '') + '">' + rankNo + '</span></div></td>' +
        '<td class="l col-target col-scr-name"><a href="javascript:void(0)" class="wl-stock-link scr-stock-link" data-stock-code="' + escHtml(p.code) + '" data-stock-name="' + escHtml(p.name) + '" data-stock-market="' + escHtml(p.market) + '" title="點擊在右欄即時顯示詳細資料"><b>' + escHtml(p.name) + '</b></a> <span class="mono dim code-sub">' + escHtml(p.code) + '.' + escHtml(p.market) + '</span>' + metaHtml + '</td>' +
        '<td class="mono tf-close col-scr-px"><div class="px-main">' + Number(p.close || 0).toFixed(2) + '</div><div class="today-chg">' + fmtSignedHtml(p.pct_change, true) + '</div></td>' +
        '<td class="kline-cell scr-spark-cell" data-stock-code="' + escHtml(p.code) + '" data-stock-name="' + escHtml(p.name) + '" data-stock-market="' + escHtml(p.market) + '" title="近 20 日真實 K 線走勢（點擊開右欄大圖）">' + klHtml + '</td>' +
        '<td class="macd-cell scr-spark-cell" data-stock-code="' + escHtml(p.code) + '" data-stock-name="' + escHtml(p.name) + '" data-stock-market="' + escHtml(p.market) + '" title="近 20 日 MACD (12,26,9) 動能（點擊開右欄大圖）">' + mcHtml + '</td>' +
        '<td class="mono col-scr-yoy"><div>' + yoyHtml + '</div>' + cumYoySub + '</td>' +
        '<td class="mono col-scr-val"><div>' + peTxt + ' <span class="dim">/</span> ' + pbTxt + '</div><div class="uni-sub dim">殖 ' + dyTxt + '</div></td>' +
        '<td class="l col-scr-reasons">' + reasonsHtml + '</td>' +
        '<td class="mono tf-score col-scr-score score-hover-cell" data-scr-score-code="' + escHtml(p.code) + '" aria-label="' + escHtml(scoreTip) + '"><b>' + Number(dynScore).toFixed(1) + '</b></td>' +
        '<td class="l tf-blade col-scr-blade">' + bladeCellHtml + '</td>' +
        '<td class="mono tf-chips col-chips col-scr-chips">' + chipsCellHtml + '</td>' +
        '<td class="tf-act col-act"><div><span class="badge ' + actCls + '" title="量化初篩（' + escHtml(p.recommendation) + '）：買進前請至 01 確認風報比 ≥ 1.5x 與支撐位">' + escHtml(dispRec) + '</span> ' + rBadgeHtml + '</div>' + sTagsHtml + '</td>' +
        '<td class="no-print col-ops col-scr-ops"><button type="button" class="btn quick-add-btn" data-code="' + escHtml(p.code) + '" data-name="' + escHtml(p.name) + '" data-market="' + escHtml(p.market) + '">+ 自選</button> <button type="button" class="btn wl-sort-btn" data-twin-jump="' + escHtml(p.code) + '" title="以 ' + escHtml(p.name) + ' 為標竿，全市場掃描同體質相似股並比較">🧬</button></td>' +
        '</tr>';
    }}).join("");
    if (scrChipsStatus) {{
      if (missingToHydrate.length) {{
        scrChipsStatus.textContent = "⏳ 補算 " + missingToHydrate.length + " 檔近 " + activeScrChipsDays + " 日籌碼（" + exactCnt + "/" + filtered.length + "）";
      }} else {{
        var sortHint = (scrSortKey === "chips") ? (" · 依 " + activeScrChipsDays + " 日籌碼" + (scrSortDir < 0 ? "▼" : "▲")) : "";
        scrChipsStatus.textContent = "✓ " + exactCnt + "/" + filtered.length + " 檔近 " + activeScrChipsDays + " 日籌碼已連動" + sortHint;
      }}
    }}
    if (missingToHydrate.length) queueHydrateScreenerChips(missingToHydrate);
    if (typeof syncAllQuickAddButtons === "function") syncAllQuickAddButtons();
  }}

  var scrIndExpandBtn = document.getElementById("scr-ind-expand-btn");
  var scrIndRibbon = document.getElementById("scr-ind-ribbon");
  if (scrIndExpandBtn && scrIndRibbon) {{
    scrIndExpandBtn.addEventListener("click", function() {{
      var expanded = scrIndRibbon.classList.toggle("expanded");
      scrIndExpandBtn.textContent = expanded ? "收合 ▴" : "展開全部 ▾";
    }});
  }}

  if (scrChipsBar) {{
    scrChipsBar.addEventListener("click", function(e) {{
      var b = e.target.closest("button[data-scr-chips-days]");
      if (!b) return;
      var d = parseInt(b.getAttribute("data-scr-chips-days"), 10);
      if (!d || SCR_CHIPS_WINDOWS_LIST.indexOf(d) < 0) return;
      activeScrChipsDays = d;
      // 點選任一日數立即整表遞減連動排序（依該日數外資+投信合計由大到小）並同步重算評分、篩選依據與籌碼標籤
      scrSortKey = "chips";
      scrSortDir = -1;
      scrChipsBar.querySelectorAll("button[data-scr-chips-days]").forEach(function(btn) {{
        btn.classList.toggle("primary", btn === b);
      }});
      renderScreenerRows();
    }});
  }}

  var scrLiqBtn = document.getElementById("scr-liq-only-btn");
  if (scrLiqBtn) {{
    scrLiqBtn.addEventListener("click", function() {{
      scrLiqOnly = !scrLiqOnly;
      scrLiqBtn.classList.toggle("primary", scrLiqOnly);
      renderScreenerRows();
    }});
  }}

  if (scrThead) {{
    scrThead.addEventListener("click", function(e) {{
      var th = e.target.closest("[data-scr-sort]");
      if (!th) return;
      var k = th.getAttribute("data-scr-sort");
      if (scrSortKey === k) scrSortDir = -scrSortDir;
      else {{ scrSortKey = k; scrSortDir = -1; }}
      renderScreenerRows();
    }});
  }}

  if (scrTbody) {{
    scrTbody.addEventListener("click", function(e) {{
      var sparkTd = e.target.closest("td.scr-spark-cell[data-stock-code]");
      if (sparkTd) {{
        var scCode = sparkTd.getAttribute("data-stock-code");
        var scName = sparkTd.getAttribute("data-stock-name") || scCode;
        var scMkt = sparkTd.getAttribute("data-stock-market") || "TW";
        if (typeof window.openStockInRightPane === "function") {{
          window.openStockInRightPane(scCode, scName, scMkt);
        }} else {{
          var link = sparkTd.parentNode && sparkTd.parentNode.querySelector("a.scr-stock-link");
          if (link) link.click();
        }}
        return;
      }}
      var pinBtn = e.target.closest("button.scr-pin-dot[data-scr-pin-code]");
      if (!pinBtn) return;
      e.preventDefault();
      e.stopPropagation();
      var c = normCodeJs(pinBtn.getAttribute("data-scr-pin-code"));
      if (!c) return;
      var idx = pinnedScrCodes.indexOf(c);
      if (idx >= 0) {{
        pinnedScrCodes.splice(idx, 1);
        showToast("🔓 02 雷達已解除固定：" + c);
      }} else {{
        pinnedScrCodes.push(c);
        showToast("🔒 02 雷達已固定置頂：" + c + "（可多選比對或一鍵同體質掃描）");
      }}
      savePinnedScrCodesJs();
      renderScreenerRows();
    }});
  }}

  var scrPinBarEl = document.getElementById("scr-pin-bar");
  if (scrPinBarEl) {{
    scrPinBarEl.addEventListener("click", function(e) {{
      var unpinBtn = e.target.closest("button[data-scr-unpin]");
      if (unpinBtn) {{
        var uc = normCodeJs(unpinBtn.getAttribute("data-scr-unpin"));
        var uIdx = pinnedScrCodes.indexOf(uc);
        if (uIdx >= 0) pinnedScrCodes.splice(uIdx, 1);
        savePinnedScrCodesJs();
        renderScreenerRows();
        return;
      }}
      if (e.target.closest("#scr-pin-clear-btn")) {{
        pinnedScrCodes = [];
        savePinnedScrCodesJs();
        renderScreenerRows();
        showToast("🔓 已解除全部 02 雷達固定標的");
        return;
      }}
      if (e.target.closest("#scr-pin-twin-btn")) {{
        if (!pinnedScrCodes.length) return;
        var anchorC = pinnedScrCodes[0];
        var peerCs = pinnedScrCodes.slice(1, 4);
        if (typeof switchScreenerMode === "function") switchScreenerMode("twin");
        if (typeof runTwinScanner === "function") runTwinScanner(anchorC, false, peerCs);
        var scrSec = document.getElementById("screener");
        if (scrSec) scrSec.scrollIntoView({{ behavior: "smooth" }});
        showToast("🧬 已以 " + anchorC + " 為標竿啟動同體質掃描" + (peerCs.length ? ("並帶入 " + peerCs.length + " 檔固定標的並排比較") : ""));
      }}
    }});
  }}
  if (pinnedScrCodes.length) {{
    renderScreenerRows();
  }}

  if (scrFilterGroup) {{
    scrFilterGroup.addEventListener("click", function(e) {{
      var b = e.target.closest("button[data-scr-filter]");
      if (!b) return;
      activeScrCat = b.getAttribute("data-scr-filter");
      scrFilterGroup.querySelectorAll("button").forEach(function(btn) {{ btn.classList.toggle("primary", btn === b); }});
      renderScreenerRows();
    }});
  }}
  if (scrIndTabs) {{
    scrIndTabs.addEventListener("click", function(e) {{
      var b = e.target.closest("button[data-scr-industry]");
      if (!b) return;
      activeScrIndustry = b.getAttribute("data-scr-industry");
      scrIndTabs.querySelectorAll("button").forEach(function(btn) {{ btn.classList.toggle("primary", btn === b); }});
      renderScreenerRows();
    }});
  }}

  function getActiveFilteredScreenerRowsJs() {{
    var list = (SCREENER_INDUSTRIES && SCREENER_INDUSTRIES[activeScrIndustry]) ? SCREENER_INDUSTRIES[activeScrIndustry] : [];
    var filtered = list.filter(function(p) {{
      var cat = (p.recommendation === "建議加碼") ? "add" : ((p.recommendation === "建議續抱") ? "hold" : "watch");
      if (activeScrCat !== "all" && cat !== activeScrCat) return false;
      if (scrLiqOnly) {{
        var tm = Number(p.turnover_m || 0), vl = Number(p.volume_lots || 0);
        if (!(p.is_inst_liquid || tm >= 500 || vl >= 5000)) return false;
      }}
      return true;
    }});
    if (scrSortKey) {{
      filtered = filtered.slice().sort(function(a, b) {{
        var d = compareSortVals(getScrSortVal(a, scrSortKey), getScrSortVal(b, scrSortKey), scrSortDir);
        if (d !== 0) return d;
        return Number(b.score || 0) - Number(a.score || 0);
      }});
    }}
    return filtered;
  }}

  function mapScrPickToBridgeJs(p, idx, dispMap, noticeMap) {{
    var c = String(p.code || "").trim().toUpperCase();
    var mkt = (String(p.market || "").toUpperCase() === "TWO") ? "TWO" : "TW";
    var fullCode = (c.indexOf(".") >= 0) ? c : (c + "." + mkt);
    return {{
      rank: idx + 1,
      stock_code: fullCode,
      code: c.split(".")[0],
      name: p.name || c,
      market: mkt,
      industry: p.industry || "",
      recommendation: p.recommendation || "趨勢觀察",
      score: Number(p.score || 0),
      close: (p.close != null) ? Number(p.close) : null,
      pct_change: (p.pct_change != null) ? Number(p.pct_change) : null,
      turnover_m: (p.turnover_m != null) ? Number(p.turnover_m) : null,
      volume_lots: Number(p.volume_lots || 0),
      pe_ratio: (p.pe_ratio != null) ? Number(p.pe_ratio) : null,
      pb_ratio: (p.pb_ratio != null) ? Number(p.pb_ratio) : null,
      dividend_yield_pct: (p.dividend_yield_pct != null) ? Number(p.dividend_yield_pct) : null,
      rev_yoy_pct: (p.rev_yoy_pct != null) ? Number(p.rev_yoy_pct) : null,
      rev_cum_yoy_pct: (p.rev_cum_yoy_pct != null) ? Number(p.rev_cum_yoy_pct) : null,
      foreign_5d_lots: Number(p.foreign_5d_lots || 0),
      trust_5d_lots: Number(p.trust_5d_lots || 0),
      total_5d_lots: Number(p.total_5d_lots || 0),
      is_cyclical: !!p.is_cyclical,
      is_inst_liquid: !!p.is_inst_liquid,
      risk_level: p.risk_level || "medium",
      sig_tags: Array.isArray(p.sig_tags) ? p.sig_tags : [],
      theme_tags: Array.isArray(p.theme_tags) ? p.theme_tags : [],
      reasons: Array.isArray(p.reasons) ? p.reasons : [],
      is_disposal: !!(dispMap[fullCode] || dispMap[c]),
      is_notice: !!(noticeMap[fullCode] || noticeMap[c]),
      fundamental_score: (p.fundamental_score != null) ? Number(p.fundamental_score) : Number(p.score || 0),
      tech_adjustment: Number(p.tech_adjustment || 0),
      tech_status: p.tech_status || "unverified",
      pct_5d: (p.pct_5d != null) ? Number(p.pct_5d) : null,
      pct_20d: (p.pct_20d != null) ? Number(p.pct_20d) : null,
      close_vs_ma20_pct: (p.close_vs_ma20_pct != null) ? Number(p.close_vs_ma20_pct) : null,
      close_vs_ma60_pct: (p.close_vs_ma60_pct != null) ? Number(p.close_vs_ma60_pct) : null,
      down_streak_days: Number(p.down_streak_days || 0),
      chips_conflict: !!p.chips_conflict,
      chips_consensus: p.chips_consensus || "neutral",
      foreign_streak_days: Number(p.foreign_streak_days || 0),
      trust_streak_days: Number(p.trust_streak_days || 0)
    }};
  }}

  var scrExportStatus = document.getElementById("scr-export-status");
  var scrExportJsonBtn = document.getElementById("scr-export-dsa-json-btn");
  if (scrExportJsonBtn) {{
    scrExportJsonBtn.addEventListener("click", function() {{
      var rows = getActiveFilteredScreenerRowsJs();
      var meta = (typeof SCREENER_BRIDGE_META === "object" && SCREENER_BRIDGE_META) ? SCREENER_BRIDGE_META : {{}};
      var dispList = Array.isArray(meta.disposal_codes) ? meta.disposal_codes : [];
      var noticeList = Array.isArray(meta.notice_codes) ? meta.notice_codes : [];
      var dispMap = {{}}, noticeMap = {{}};
      dispList.forEach(function(k) {{ dispMap[k] = true; dispMap[String(k).split(".")[0]] = true; }});
      noticeList.forEach(function(k) {{ noticeMap[k] = true; noticeMap[String(k).split(".")[0]] = true; }});
      var indExport = {{}};
      Object.keys(SCREENER_INDUSTRIES || {{}}).forEach(function(k) {{
        if (k === "all") return;
        var arr = SCREENER_INDUSTRIES[k];
        if (Array.isArray(arr) && arr.length) {{
          indExport[k] = arr.map(function(p, i) {{ return mapScrPickToBridgeJs(p, i, dispMap, noticeMap); }});
        }}
      }});
      var payload = {{
        schema_version: "radar_dsa_bridge.v1",
        source: "tw_stock_radar",
        generated_at: meta.generated_at || new Date().toISOString(),
        trade_date: meta.trade_date || TRADE_DATE || new Date().toISOString().slice(0, 10),
        scope: activeScrIndustry || "all",
        universe_scanned: Number(meta.universe_scanned || 0),
        passed_liquidity: Number(meta.passed_liquidity || 0),
        red_flag_excluded: Number(meta.red_flag_excluded || 0),
        picks: rows.map(function(p, i) {{ return mapScrPickToBridgeJs(p, i, dispMap, noticeMap); }}),
        industry_top_picks: indExport,
        disposal_codes: dispList,
        notice_codes: noticeList,
        notes: Array.isArray(meta.notes) ? meta.notes : []
      }};
      var scopeSlug = (activeScrIndustry && activeScrIndustry !== "all") ? ("_" + activeScrIndustry) : "_top100";
      var dStr = String(payload.trade_date || new Date().toISOString().slice(0, 10)).replace(/[^0-9-]/g, "");
      var fname = "radar_dsa_bridge_" + dStr + scopeSlug + ".json";
      downloadFile(fname, JSON.stringify(payload, null, 2), "application/json;charset=utf-8");
      if (scrExportStatus) scrExportStatus.textContent = "✓ 已匯出 " + rows.length + " 檔至 " + fname;
    }});
  }}

  var scrExportCsvBtn = document.getElementById("scr-export-csv-btn");
  if (scrExportCsvBtn) {{
    scrExportCsvBtn.addEventListener("click", function() {{
      var rows = getActiveFilteredScreenerRowsJs();
      var hdr = ["排名","股票代號","名稱","官方產業","初篩分級","雷達分數","收盤","漲跌幅(%)","日成交額(億)","PE","PB","殖利率(%)","月營收YoY(%)","5日外資(張)","5日投信(張)","初篩理由"];
      var escCsv = function(v) {{
        var s = (v === null || v === undefined) ? "" : String(v);
        return '"' + s.replace(/"/g, '""') + '"';
      }};
      var lines = [hdr.map(escCsv).join(",")];
      rows.forEach(function(p, idx) {{
        var c = String(p.code || "").trim().toUpperCase();
        var mkt = (String(p.market || "").toUpperCase() === "TWO") ? "TWO" : "TW";
        var fullCode = (c.indexOf(".") >= 0) ? c : (c + "." + mkt);
        lines.push([
          idx + 1, fullCode, p.name || c, p.industry || "", p.recommendation || "", p.score != null ? p.score : "",
          p.close != null ? p.close : "", p.pct_change != null ? p.pct_change : "", p.turnover_m != null ? p.turnover_m : "",
          p.pe_ratio != null ? p.pe_ratio : "", p.pb_ratio != null ? p.pb_ratio : "", p.dividend_yield_pct != null ? p.dividend_yield_pct : "",
          p.rev_yoy_pct != null ? p.rev_yoy_pct : "", p.foreign_5d_lots != null ? p.foreign_5d_lots : "",
          p.trust_5d_lots != null ? p.trust_5d_lots : "", Array.isArray(p.reasons) ? p.reasons.join("；") : ""
        ].map(escCsv).join(","));
      }});
      var dStr = String(TRADE_DATE || new Date().toISOString().slice(0, 10)).replace(/[^0-9-]/g, "");
      var fname = "radar_screener_" + dStr + ".csv";
      downloadFile(fname, "\\uFEFF" + lines.join("\\r\\n"), "text/csv;charset=utf-8");
      if (scrExportStatus) scrExportStatus.textContent = "✓ 已匯出 CSV (" + rows.length + " 檔)";
    }});
  }}

  var modeBadge = document.getElementById("server-mode-badge");
  var wlHint = document.getElementById("wl-mode-hint");
  var wlSaveBtn = document.getElementById("wl-save-btn");
  var pfSaveBtn = document.getElementById("pf-save-btn");
  var rescanFastBtn = document.getElementById("rescan-fast-btn");
  var rescanAiBtn = document.getElementById("rescan-ai-btn");

  if (IS_SERVER_MODE) {{
    modeBadge.textContent = "本機控制台模式（直接存檔、即時查價與重掃）";
    modeBadge.className = "badge ok";
    wlHint.textContent = "本機控制台模式：輸入代號即時帶出官方簡稱與上市櫃別，儲存後直接寫入 config/watchlist.yaml。";
    rescanFastBtn.style.display = "inline-block";
    rescanAiBtn.style.display = "inline-block";
    fetch("/api/watchlist").then(function(r) {{ return r.ok ? r.json() : null; }}).then(function(d) {{
      if (d && Array.isArray(d.watchlist)) {{ watchlist = d.watchlist; }}
    }}).catch(function() {{}});
    fetch("/api/holdings").then(function(r) {{ return r.ok ? r.json() : null; }}).then(function(d) {{
      if (d && Array.isArray(d.holdings)) {{
        holdings = d.holdings;
        normalizeLotNames(holdings);
        renderMainPortfolioSection();
      }}
    }}).catch(function() {{}});
  }} else {{
    modeBadge.textContent = "靜態檔案模式（已內建離線字典與全市場現價；雙擊 run_radar_web.bat 可直接存檔）";
    wlHint.textContent = "靜態模式已內建全台股官方簡稱字典：可離線自動帶出名稱，編輯完成後點匯出覆蓋 config/watchlist.yaml。";
    wlSaveBtn.textContent = "💾 匯出覆寫 watchlist.yaml";
    pfSaveBtn.textContent = "💾 匯出覆寫 holdings.yaml";
  }}

  function esc(s) {{
    return String(s == null ? "" : s).replace(/[&<>"']/g, function(c) {{
      return ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }}[c]);
    }});
  }}

  function downloadFile(filename, content, mime) {{
    var blob = new Blob([content], {{ type: mime }});
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(function() {{ URL.revokeObjectURL(url); }}, 1000);
  }}

  // ======================== 精準台股稅費計算核心（與 Python portfolio.py 完全一致） ========================
  function calcFeeJs(amount, disc, shares) {{
    if (!amount || amount <= 0) return 0;
    var raw = Math.floor(amount * 0.001425 * Math.max(disc || 0, 0));
    var minFee = (shares >= 1000) ? 20 : 1;
    return Math.max(minFee, raw);
  }}

  function calcTaxRateJs(secType) {{
    if (secType === "etf") return 0.001;
    if (secType === "bond_etf") return 0.0;
    return 0.003;
  }}

  function twTickSizeJs(price, secType) {{
    var p = Math.max(Number(price) || 0, 0);
    if (secType === "etf" || secType === "bond_etf") return p < 50 ? 0.01 : 0.05;
    if (p < 10) return 0.01;
    if (p < 50) return 0.05;
    if (p < 100) return 0.1;
    if (p < 500) return 0.5;
    if (p < 1000) return 1.0;
    return 5.0;
  }}

  function ceilTwTickJs(price, secType) {{
    var p = Math.max(Number(price) || 0, 0);
    if (p <= 0) return 0;
    var step = twTickSizeJs(p, secType);
    var cand = Number((Math.ceil((p / step) - 1e-9) * step).toFixed(2));
    var step2 = twTickSizeJs(cand, secType);
    if (step2 > step) cand = Number((Math.ceil((cand / step2) - 1e-9) * step2).toFixed(2));
    return cand;
  }}

  function computeTwBreakevenTickJs(totalCost, shares, disc, secType) {{
    if (!shares || shares <= 0 || !totalCost || totalCost <= 0) return {{ price: 0, pnl: 0 }};
    var taxRate = calcTaxRateJs(secType);
    var drag = 0.001425 * Math.max(disc || 0, 0) + taxRate;
    var rawBe = totalCost / Math.max(shares * (1 - drag), 1e-6);
    var p = ceilTwTickJs(rawBe, secType);
    for (var i = 0; i < 20; i++) {{
      var gross = Math.round(p * shares);
      var sFee = calcFeeJs(gross, disc, shares);
      var sTax = Math.floor(gross * taxRate);
      var netPnl = gross - sFee - sTax - totalCost;
      if (netPnl >= 0) return {{ price: p, pnl: netPnl }};
      p = Number((p + twTickSizeJs(p, secType)).toFixed(2));
    }}
    var g2 = Math.round(p * shares);
    return {{ price: p, pnl: g2 - calcFeeJs(g2, disc, shares) - Math.floor(g2 * taxRate) - totalCost }};
  }}

  function calcHoldingDaysJs(buyDate, sellDate) {{
    var bd = String(buyDate || "").slice(0, 10);
    var sd = String(sellDate || "").slice(0, 10);
    if (!bd || !sd) return null;
    var d1 = new Date(bd + "T00:00:00");
    var d2 = new Date(sd + "T00:00:00");
    if (isNaN(d1.getTime()) || isNaN(d2.getTime())) return null;
    return Math.max(0, Math.round((d2 - d1) / 86400000));
  }}

  function calcAnnualizedRoiJs(roiPct, holdDays) {{
    if (holdDays === null || holdDays === undefined || holdDays < 7 || !isFinite(roiPct)) return null;
    var factor = 1 + (roiPct / 100);
    if (factor <= 0) return -100.0;
    var cagr = (Math.pow(factor, 365 / holdDays) - 1) * 100;
    if (!isFinite(cagr)) return null;
    return Math.max(-100, Math.min(999.9, cagr));
  }}

  function lookupCloseByDateJs(rawCode, market, dateStr) {{
    var code = String(rawCode || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
    var target = String(dateStr || "").slice(0, 10);
    if (!code || !target) return null;
    var dates = null, closes = null;
    if (typeof STOCK_SERIES !== "undefined" && STOCK_SERIES && STOCK_SERIES[code] && Array.isArray(STOCK_SERIES[code].dates) && Array.isArray(STOCK_SERIES[code].ohlc)) {{
      dates = STOCK_SERIES[code].dates;
      closes = STOCK_SERIES[code].ohlc.map(function(b) {{ return Array.isArray(b) ? Number(b[3]) : Number(b); }});
    }} else if (typeof US_SERIES_1Y !== "undefined" && US_SERIES_1Y && US_SERIES_1Y[code] && Array.isArray(US_SERIES_1Y[code].dates) && Array.isArray(US_SERIES_1Y[code].closes)) {{
      dates = US_SERIES_1Y[code].dates;
      closes = US_SERIES_1Y[code].closes.map(Number);
    }}
    if (!dates || !closes || !dates.length) return null;
    var n = Math.min(dates.length, closes.length);
    var bestIdx = -1;
    for (var i = 0; i < n; i++) {{
      var d = String(dates[i] || "").slice(0, 10);
      if (!d) continue;
      if (d === target) {{
        bestIdx = i;
        break;
      }}
      if (d < target) bestIdx = i;
      else break;
    }}
    if (bestIdx < 0) return null;
    var px = Number(closes[bestIdx]);
    if (!isFinite(px) || px <= 0) return null;
    var matched = String(dates[bestIdx]).slice(0, 10);
    return {{ price: Number(px.toFixed(2)), matchedDate: matched, exact: (matched === target) }};
  }}

  function evalLotJs(lot) {{
    var code = String(lot.code || "").trim().toUpperCase();
    var market = String(lot.market || "TW").toUpperCase();
    var isUs = (market === "US");
    var shares = parseInt(lot.shares, 10) || 0;
    var buyPrice = Number(lot.buy_price) || 0;
    var disc = (lot.fee_discount !== undefined && lot.fee_discount !== null && lot.fee_discount !== "") ? Number(lot.fee_discount) : DEFAULT_DISC;
    var secType = lot.security_type || (code.startsWith("00") ? (/^00\\d+B$/i.test(code) ? "bond_etf" : "etf") : "stock");
    var buyGross = Math.round(buyPrice * shares);
    var isAutoFee = (lot.buy_fee === null || lot.buy_fee === undefined || lot.buy_fee === "");
    var buyFee = isAutoFee ? calcFeeJs(buyGross, disc, shares) : Math.max(0, parseInt(lot.buy_fee, 10) || 0);
    var totalCost = buyGross + buyFee;
    var cashDiv = Math.max(0, parseInt(lot.cash_dividend, 10) || 0);
    var effCostForBe = Math.max(0, totalCost - cashDiv);
    var isGift = !!(lot.is_gift || (lot.note && (String(lot.note).indexOf("贈與") >= 0 || String(lot.note).indexOf("朋友送") >= 0)));
    var cashCost = isGift ? 0 : totalCost;
    var taxRate = isUs ? 0 : calcTaxRateJs(secType);
    var drag = 0.001425 * Math.max(disc, 0) + taxRate;
    var breakeven = shares > 0 ? (effCostForBe / (shares * (1 - drag))) : 0;
    var beTickObj = isUs
      ? {{ price: Number(breakeven.toFixed(2)), pnl: 0 }}
      : computeTwBreakevenTickJs(effCostForBe, shares, disc, secType);

    var curPrice = KNOWN_PRICES[code] || null;
    var mv = null, sellFee = null, sellTax = null, netProceeds = null, pnl = null, roi = null;
    if (curPrice && curPrice > 0 && shares > 0) {{
      mv = Math.round(curPrice * shares);
      sellFee = calcFeeJs(mv, disc, shares);
      sellTax = isUs ? 0 : Math.floor(mv * taxRate);
      netProceeds = mv - sellFee - sellTax;
      pnl = netProceeds - totalCost + cashDiv;
      roi = totalCost > 0 ? (pnl / totalCost) * 100 : 0;
    }}
    var holdDays = null;
    if (lot.buy_date) {{
      var d1 = new Date(lot.buy_date + "T00:00:00");
      var d2 = new Date();
      if (!isNaN(d1.getTime())) holdDays = Math.max(0, Math.floor((d2 - d1) / 86400000));
    }}
    var cagrPct = (roi !== null && holdDays !== null) ? calcAnnualizedRoiJs(roi, holdDays) : null;
    return {{
      code: code, name: lot.name || code, market: market, secType: secType,
      shares: shares, buyPrice: buyPrice, disc: disc, buyGross: buyGross,
      buyFee: buyFee, isAutoFee: isAutoFee, totalCost: totalCost, cashCost: cashCost,
      cashDividend: cashDiv, isGift: isGift,
      breakeven: breakeven, breakevenTick: beTickObj.price, breakevenTickPnl: beTickObj.pnl,
      curPrice: curPrice, mv: mv, sellFee: sellFee, sellTax: sellTax,
      netProceeds: netProceeds, pnl: pnl, roi: roi, holdDays: holdDays, cagrPct: cagrPct
    }};
  }}

  function fmtSignedHtml(val, isPct) {{
    if (val === null || val === undefined || isNaN(val)) return '<span class="dim">–</span>';
    var cls = val > 0 ? "up" : (val < 0 ? "down" : "");
    var sign = val > 0 ? "+" : "";
    var txt = isPct ? (sign + Number(val).toFixed(2) + "%") : (sign + Math.round(val).toLocaleString());
    return '<span class="' + cls + '">' + txt + '</span>';
  }}

  // 動態重繪主頁 Section 03（新增/刪除/匯入持股後立刻同步刷新主頁市價損益）
  function renderMainPortfolioSection() {{
    if (typeof renderPortfolioBook === "function") {{
      renderPortfolioBook();
      return;
    }}
    var sec = document.getElementById("portfolio");
    if (!sec) return;
    if (!holdings.length) {{
      sec.innerHTML =
        '<div class="sec-head"><h2>03 · 持股成本與即時淨損益帳本（含賣出手續費與證交稅）</h2>' +
        '<button type="button" class="btn primary no-print" data-open-pf="1">💼 新增第一筆持股紀錄</button></div>' +
        '<div class="small dim">尚未記錄持股。點擊「管理持股紀錄」即可填入購入日期、價格、股數與購入手續費，系統將即時比對市價與稅費。</div>';
      return;
    }}
    var totCost = 0, totMv = 0, totSellFee = 0, totSellTax = 0, totPnl = 0, pricedCnt = 0, pricedCost = 0;
    var typeLabelMap = {{ stock: "個股(0.3%稅)", etf: "ETF(0.1%稅)", bond_etf: "債券ETF(0%稅)" }};
    var rowsHtml = holdings.map(function(lot) {{
      var ev = evalLotJs(lot);
      totCost += ev.totalCost;
      if (ev.mv !== null && ev.pnl !== null) {{
        pricedCnt += 1;
        pricedCost += ev.totalCost;
        totMv += ev.mv;
        totSellFee += ev.sellFee;
        totSellTax += ev.sellTax;
        totPnl += ev.pnl;
      }}
      var feeTag = ev.isAutoFee ? "自動" : "實付";
      return '<tr>' +
        '<td class="l mono">' + esc(lot.buy_date) + '<div class="small dim">' + (ev.holdDays !== null ? (ev.holdDays + '天') : '–') + '</div></td>' +
        '<td class="l"><b>' + esc(ev.name) + '</b> <span class="mono dim small">' + esc(ev.code) + '.' + esc(ev.market) + '</span>' +
        '<div class="small dim">' + (typeLabelMap[ev.secType] || ev.secType) + (lot.note ? (' · ' + esc(lot.note)) : '') + '</div></td>' +
        '<td class="mono">' + ev.shares.toLocaleString() + '<div class="small dim">' + (ev.shares / 1000).toFixed(2) + '張</div></td>' +
        '<td class="mono">' + ev.buyPrice.toFixed(2) + '<div class="small dim">兩平 ' + ev.breakeven.toFixed(2) + '</div></td>' +
        '<td class="mono">' + ev.buyFee.toLocaleString() + '<div class="small dim">' + feeTag + '(' + ev.disc + '折)</div></td>' +
        '<td class="mono">' + ev.totalCost.toLocaleString() + '</td>' +
        '<td class="mono"><b>' + (ev.curPrice ? ev.curPrice.toFixed(2) : '–') + '</b><div class="small dim">市值 ' + (ev.mv !== null ? ev.mv.toLocaleString() : '–') + '</div></td>' +
        '<td class="mono dim">' + (ev.sellFee !== null ? ev.sellFee.toLocaleString() : '–') + ' / ' + (ev.sellTax !== null ? ev.sellTax.toLocaleString() : '–') + '</td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.pnl, false) + '</b></td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.roi, true) + '</b></td>' +
        '</tr>';
    }}).join("");

    var totExit = totSellFee + totSellTax;
    var totRoi = pricedCost > 0 ? (totPnl / pricedCost) * 100 : null;
    sec.innerHTML =
      '<div class="sec-head"><div><h2 style="margin:0;">03 · 持股成本與即時淨損益帳本（含賣出手續費與證交稅）</h2>' +
      '<div class="small dim mono">基準日 ' + esc(TRADE_DATE) + ' · 共 ' + holdings.length + ' 筆持股（已比對現價 ' + pricedCnt + ' 筆）</div></div>' +
      '<button type="button" class="btn primary no-print" data-open-pf="1">💼 管理 / 新增持股紀錄</button></div>' +
      '<div class="price-strip" style="margin-bottom:12px;">' +
      '<div class="p-cell"><div class="lbl">總投入成本 (含買進費)</div><div class="val mono">NT$ ' + totCost.toLocaleString() + '</div></div>' +
      '<div class="p-cell"><div class="lbl">目前持股總市值</div><div class="val mono">NT$ ' + totMv.toLocaleString() + '</div></div>' +
      '<div class="p-cell"><div class="lbl">預估賣出費用 + 證交稅</div><div class="val mono dim">NT$ ' + totExit.toLocaleString() + ' <span class="small">(' + totSellFee.toLocaleString() + '+' + totSellTax.toLocaleString() + ')</span></div></div>' +
      '<div class="p-cell"><div class="lbl">未實現淨損益 (已扣稅費)</div><div class="val mono">NT$ ' + fmtSignedHtml(totPnl, false) + '</div></div>' +
      '<div class="p-cell"><div class="lbl">總淨報酬率</div><div class="val mono">' + fmtSignedHtml(totRoi, true) + '</div></div>' +
      '</div>' +
      '<div class="scroll"><table><thead><tr>' +
      '<th class="l">購入日</th><th class="l">標的 / 稅別</th><th>股數</th><th>買價 / 兩平價</th>' +
      '<th>購入手續費</th><th>投入總成本</th><th>現價 / 市值</th><th>賣出費 / 證交稅</th>' +
      '<th>未實現淨損益</th><th>淨報酬%</th></tr></thead><tbody>' + rowsHtml + '</tbody></table></div>';
  }}

  // ======================== 自選股管理 ========================
  function showWlStatus(msg, tone) {{
    var el = document.getElementById("wl-status");
    el.textContent = msg;
    el.className = "status-msg show " + (tone || "ok");
  }}

  function wlToYaml(items) {{
    var lines = ["watchlist:"];
    items.forEach(function(it) {{
      lines.push('  - code: "' + String(it.code || "").replace(/"/g, '\\"') + '"');
      lines.push('    name: "' + String(it.name || "").replace(/"/g, '\\"') + '"');
      lines.push('    market: "' + String(it.market || "TW") + '"');
      if (it.en_keywords) lines.push('    en_keywords: "' + String(it.en_keywords).replace(/"/g, '\\"') + '"');
      var grps = Array.isArray(it.groups) && it.groups.length ? it.groups : [it.group || "自選股1"];
      if (grps.length > 1 || grps[0] !== "自選股1") {{
        lines.push("    groups: [" + grps.map(function(g) {{ return '"' + String(g).replace(/"/g, '\\"') + '"'; }}).join(", ") + "]");
      }}
    }});
    return lines.join("\\n") + "\\n";
  }}

  function wlToCsv(items) {{
    var lines = ["code,name,market,en_keywords,groups"];
    items.forEach(function(it) {{
      var grps = Array.isArray(it.groups) && it.groups.length ? it.groups : [it.group || "自選股1"];
      lines.push([it.code || "", it.name || "", it.market || "TW", it.en_keywords || "", grps.join("|")].map(function(v) {{
        var s = String(v);
        return s.indexOf(",") >= 0 ? '"' + s.replace(/"/g, '""') + '"' : s;
      }}).join(","));
    }});
    return lines.join("\\n") + "\\n";
  }}

  var activeWlModalGrp = "all";
  var wlModalChecked = {{}};
  var wlDragSrcIdx = -1;

  function getItemIndustryLabel(it) {{
    var c = String((it && it.code) || "").trim().toUpperCase();
    var mktTxt = (it && it.market === "TWO") ? "上櫃" : "上市";
    if (c.indexOf("00") === 0) return mktTxt + "-ETF";
    var cand = (typeof findMarketRowByCode === "function") ? findMarketRowByCode(c) : null;
    if (cand && cand.i) return mktTxt + "-" + cand.i;
    var dir = (typeof lookupLocalDir === "function") ? lookupLocalDir(c) : null;
    if (dir && dir.security_type === "etf") return mktTxt + "-ETF";
    return mktTxt + "-個股";
  }}

  function getEffectiveGroupsForWlItem(it) {{
    var c = normCodeJs(it && it.code);
    if (c && typeof wlGroupOverrides === "object" && wlGroupOverrides[c]) {{
      var ov = dedupeGroupListJs(wlGroupOverrides[c]);
      if (ov.length) return ov;
    }}
    var fallback = (Array.isArray(it && it.groups) && it.groups.length) ? it.groups : [(it && it.group) || DEFAULT_OWNERS[0] || "自選股1"];
    var ded = dedupeGroupListJs(fallback);
    return ded.length ? ded : [DEFAULT_OWNERS[0] || "自選股1"];
  }}

  function saveCustomWatchlistOrder() {{
    var codes = watchlist.map(function(it) {{ return normCodeJs(it && it.code); }}).filter(Boolean);
    try {{ localStorage.setItem(LS_WL_ORDER_KEY, JSON.stringify(codes)); }} catch (e) {{}}
    if (typeof persistAllWatchlistState === "function") persistAllWatchlistState();
    syncOverviewOrderFromWatchlist();
  }}

  function syncOverviewOrderFromWatchlist() {{
    var tbody = document.getElementById("overview-tbody");
    if (!tbody) return;
    var rankMap = {{}};
    watchlist.forEach(function(it, i) {{
      var c = String((it && it.code) || "").trim().toUpperCase();
      if (c && rankMap[c] === undefined) rankMap[c] = i;
    }});
    var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-wl-code]"));
    rows.sort(function(a, b) {{
      var ca = String(a.getAttribute("data-wl-code") || "").toUpperCase();
      var cb = String(b.getAttribute("data-wl-code") || "").toUpperCase();
      var ra = (rankMap[ca] !== undefined) ? rankMap[ca] : 99999;
      var rb = (rankMap[cb] !== undefined) ? rankMap[cb] : 99999;
      if (ra !== rb) return ra - rb;
      return (Number(a.getAttribute("data-orig-idx")) || 0) - (Number(b.getAttribute("data-orig-idx")) || 0);
    }});
    rows.forEach(function(tr, idx) {{
      tr.setAttribute("data-orig-idx", String(idx));
      tbody.appendChild(tr);
    }});
    if (typeof ovSortKey !== "undefined") ovSortKey = null;
    if (typeof tfAutoSort !== "undefined") tfAutoSort = false;
    var tfBtn = document.getElementById("tf-sort-toggle-btn");
    if (tfBtn) {{ tfBtn.classList.remove("primary"); tfBtn.textContent = "📌鎖定"; }}
    if (typeof applyOverviewRowOrder === "function") applyOverviewRowOrder();
    else if (typeof applyWatchlistGroupOverrides === "function") applyWatchlistGroupOverrides();
  }}

  function applySavedWatchlistOrder() {{
    try {{
      var savedOrder = safeReadLsJson(LS_WL_ORDER_KEY, []);
      if (!Array.isArray(savedOrder) || !savedOrder.length) {{
        var bk = safeReadLsJson(LS_WL_BACKUP_KEY, null);
        if (bk && Array.isArray(bk.order) && bk.order.length) savedOrder = bk.order;
      }}
      if (!Array.isArray(savedOrder) || !savedOrder.length) return;
      var posMap = {{}};
      savedOrder.forEach(function(c, idx) {{ posMap[normCodeJs(c)] = idx; }});
      watchlist.sort(function(a, b) {{
        var ca = normCodeJs(a && a.code);
        var cb = normCodeJs(b && b.code);
        var pa = (posMap[ca] !== undefined) ? posMap[ca] : 99999;
        var pb = (posMap[cb] !== undefined) ? posMap[cb] : 99999;
        return pa - pb;
      }});
      syncOverviewOrderFromWatchlist();
    }} catch (e) {{}}
  }}

  function getFilteredWlIndices() {{
    var indices = [];
    watchlist.forEach(function(it, idx) {{
      if (activeWlModalGrp === "all") {{ indices.push(idx); return; }}
      var grps = getEffectiveGroupsForWlItem(it);
      if (grps.indexOf(activeWlModalGrp) >= 0) indices.push(idx);
    }});
    return indices;
  }}

  function setOwnerSelectValueJs(selId, desiredVal) {{
    var sel = document.getElementById(selId);
    if (!sel) return;
    var owners = (typeof getAllOwners === "function") ? getAllOwners() : DEFAULT_OWNERS;
    var cur = (desiredVal !== undefined && desiredVal !== null && String(desiredVal).trim() !== "" && desiredVal !== "__CUSTOM__")
      ? String(desiredVal).trim()
      : ((sel.value && sel.value !== "__CUSTOM__") ? sel.value : (owners[0] || "自選股1"));
    if (sel.tagName === "SELECT") {{
      var list = owners.slice();
      if (cur && list.indexOf(cur) < 0) list.unshift(cur);
      var customLbl = (selId === "wl-group") ? "＋ 新增自訂分組..." : "＋ 新增自訂購買者 / 帳戶...";
      sel.innerHTML = list.map(function(o) {{
        return '<option value="' + escHtml(o) + '">' + escHtml(o) + '</option>';
      }}).join("") + '<option value="__CUSTOM__">' + customLbl + '</option>';
      sel.value = cur;
      sel.setAttribute("data-last-owner", cur);
    }} else {{
      sel.value = cur;
    }}
  }}

  function syncOwnerSelectsJs(overrides) {{
    var ov = overrides || {{}};
    setOwnerSelectValueJs("wl-group", ov["wl-group"]);
    setOwnerSelectValueJs("pf-owner", ov["pf-owner"]);
    setOwnerSelectValueJs("pf-rz-owner", ov["pf-rz-owner"]);
  }}

  function syncGroupDatalist() {{
    var dl = document.getElementById("wl-group-list");
    var owners = (typeof getAllOwners === "function") ? getAllOwners() : DEFAULT_OWNERS;
    if (dl) {{
      dl.innerHTML = owners.map(function(o) {{ return '<option value="' + escHtml(o) + '"></option>'; }}).join("");
    }}
    syncOwnerSelectsJs();
  }}

  ["wl-group", "pf-owner", "pf-rz-owner"].forEach(function(selId) {{
    var sel = document.getElementById(selId);
    if (!sel || sel.tagName !== "SELECT") return;
    sel.addEventListener("change", function() {{
      if (sel.value === "__CUSTOM__") {{
        var prev = sel.getAttribute("data-last-owner") || (DEFAULT_OWNERS[0] || "自選股1");
        var promptTitle = (selId === "wl-group")
          ? "請輸入新的自選分組名稱（例如：AI概念、存股核心）："
          : "請輸入新的購買者 / 帳戶名稱（例如：資安概念、長投帳戶、家人）：";
        var nm = String(window.prompt(promptTitle, "") || "").trim();
        if (nm && nm !== "all" && nm !== "全部") {{
          if (DEFAULT_OWNERS.indexOf(nm) < 0 && customOwners.indexOf(nm) < 0) {{
            customOwners.push(nm);
            try {{ localStorage.setItem(LS_OWNERS_KEY, JSON.stringify(customOwners)); }} catch (e) {{}}
          }}
          var ov = {{}}; ov[selId] = nm;
          syncGroupDatalist();
          syncOwnerSelectsJs(ov);
          if (typeof renderWlOwnerTabs === "function") renderWlOwnerTabs();
          if (typeof renderWlModalGroupTabs === "function") renderWlModalGroupTabs();
          if (typeof renderPortfolioBook === "function") renderPortfolioBook();
          if (selId === "wl-group") {{
            if (typeof showWlStatus === "function") showWlStatus("✓ 已新增分組「" + nm + "」並套用。", "ok");
          }} else if (typeof showPfStatus === "function") {{
            showPfStatus("✓ 已新增購買者 / 帳戶「" + nm + "」並套用。", "ok");
          }}
        }} else {{
          sel.value = prev;
        }}
      }} else {{
        sel.setAttribute("data-last-owner", sel.value);
      }}
    }});
  }});

  function renameWatchlistGroup(oldName, newName) {{
    var oldG = String(oldName || "").trim();
    var newG = String(newName || "").trim();
    if (!oldG || !newG || oldG === newG) return false;
    if (newG === "all" || newG === "全部") {{ showToast("分組名稱不可為「全部」"); return false; }}
    var owners = (typeof getAllOwners === "function") ? getAllOwners() : DEFAULT_OWNERS;
    if (owners.indexOf(newG) >= 0) {{
      showToast("分組「" + newG + "」已存在，請改用其他名稱");
      return false;
    }}
    // 更新更名對照表（支援多次更名，重新整理後也能將雲端預設名稱自動對應成新名稱）
    Object.keys(groupRenameMap).forEach(function(k) {{
      if (groupRenameMap[k] === oldG) groupRenameMap[k] = newG;
    }});
    groupRenameMap[oldG] = newG;
    DEFAULT_OWNERS = DEFAULT_OWNERS.map(function(o) {{ return o === oldG ? newG : o; }});
    customOwners = customOwners.map(function(o) {{ return o === oldG ? newG : o; }});
    watchlist.forEach(function(it) {{
      var gs = getEffectiveGroupsForWlItem(it).map(function(g) {{ return g === oldG ? newG : g; }});
      var ded = []; gs.forEach(function(g) {{ if (g && ded.indexOf(g) < 0) ded.push(g); }});
      it.groups = ded.length ? ded : [newG];
      it.group = it.groups[0];
    }});
    Object.keys(wlGroupOverrides).forEach(function(c) {{
      var arr = Array.isArray(wlGroupOverrides[c]) ? wlGroupOverrides[c] : [wlGroupOverrides[c]];
      var ded = [];
      arr.forEach(function(g) {{
        var ng = (g === oldG) ? newG : g;
        if (ng && ded.indexOf(ng) < 0) ded.push(ng);
      }});
      if (ded.length) wlGroupOverrides[c] = ded;
    }});
    localWlAdded.forEach(function(it) {{
      var gs = (Array.isArray(it.groups) && it.groups.length ? it.groups : [it.group || oldG]).map(function(g) {{ return g === oldG ? newG : g; }});
      it.groups = gs; it.group = gs[0];
    }});
    holdings.forEach(function(l) {{ if (l && l.owner === oldG) l.owner = newG; }});
    realizedTrades.forEach(function(t) {{ if (t && t.owner === oldG) t.owner = newG; }});
    cashDividends.forEach(function(d) {{ if (d && d.owner === oldG) d.owner = newG; }});
    if (activeWlOwner === oldG) activeWlOwner = newG;
    if (activeWlModalGrp === oldG) activeWlModalGrp = newG;
    if (activePfOwner === oldG) activePfOwner = newG;
    var gInp = document.getElementById("wl-group");
    if (gInp && gInp.value === oldG) gInp.value = newG;
    var pfOwn = document.getElementById("pf-owner");
    if (pfOwn && pfOwn.value === oldG) pfOwn.value = newG;

    try {{
      localStorage.setItem(LS_GROUP_RENAMES_KEY, JSON.stringify(groupRenameMap));
      localStorage.setItem(LS_OWNERS_KEY, JSON.stringify(customOwners));
      localStorage.setItem(LS_WL_GROUPS_KEY, JSON.stringify(wlGroupOverrides));
      saveLocalWlDraft();
      saveLocalDraft();
      saveBookDrafts();
    }} catch (e) {{}}
    syncGroupDatalist();
    renderWlTable();
    renderWlOwnerTabs();
    syncAllQuickAddButtons();
    if (typeof renderPortfolioBook === "function") renderPortfolioBook();
    showWlStatus("✓ 已將分組「" + oldG + "」更名為「" + newG + "」並永久記憶！", "ok");
    showToast("✓ 分組已更名：「" + oldG + "」→「" + newG + "」");
    return true;
  }}

  function promptRenameWatchlistGroup(oldName) {{
    var target = String(oldName || "").trim();
    if (!target || target === "all") {{
      showToast("請先點選要更名的分組標籤（非「全部」）");
      return;
    }}
    var next = prompt("請輸入分組「" + target + "」的新名稱（將同步更新自選股標籤與帳本分組）：", target);
    if (next !== null && next.trim() && next.trim() !== target) {{
      renameWatchlistGroup(target, next.trim());
    }}
  }}

  function removeStockFromSingleGroup(code, grp) {{
    var c = String(code || "").trim().toUpperCase();
    var targetG = String(grp || "").trim();
    if (!c || !targetG) return;
    var item = watchlist.find(function(x) {{ return String(x.code || "").toUpperCase() === c; }});
    if (!item) return;
    var curGrps = getEffectiveGroupsForWlItem(item);
    var nextGrps = curGrps.filter(function(g) {{ return g !== targetG; }});
    if (!nextGrps.length) {{
      if (!confirm(c + " " + (item.name || "") + " 目前僅屬於「" + targetG + "」這一個分組，確定將它從整個自選清單移除嗎？")) return;
      removeStockFromWatchlist(c);
      saveCustomWatchlistOrder();
      renderWlTable();
      showWlStatus("已將 " + c + " " + (item.name || "") + " 移出自選清單。", "warn");
      return;
    }}
    item.groups = nextGrps.slice();
    item.group = nextGrps[0];
    wlGroupOverrides[c] = nextGrps.slice();
    localWlAdded.forEach(function(it) {{
      if (String(it.code || "").toUpperCase() === c) {{ it.groups = nextGrps.slice(); it.group = nextGrps[0]; }}
    }});
    try {{
      localStorage.setItem(LS_WL_GROUPS_KEY, JSON.stringify(wlGroupOverrides));
      saveLocalWlDraft();
    }} catch (e) {{}}
    renderWlTable();
    renderWlOwnerTabs();
    syncAllQuickAddButtons();
    showWlStatus("✓ 已將 " + c + " 從「" + targetG + "」移除（仍保留於：" + nextGrps.join("、") + "）", "ok");
    showToast("✓ 已將 " + c + " 從「" + targetG + "」移除");
  }}

  function renderWlModalGroupTabs() {{
    var host = document.getElementById("wl-modal-group-tabs");
    var sel = document.getElementById("wl-batch-target-grp");
    var owners = (typeof getAllOwners === "function") ? getAllOwners() : DEFAULT_OWNERS;
    syncGroupDatalist();
    if (host) {{
      var html = '<button type="button" class="btn ' + (activeWlModalGrp === "all" ? "primary" : "") + '" data-wlm-grp="all">📋 全部 (' + watchlist.length + ')</button>';
      owners.forEach(function(o) {{
        var cnt = 0;
        watchlist.forEach(function(it) {{ if (getEffectiveGroupsForWlItem(it).indexOf(o) >= 0) cnt++; }});
        var isAct = (activeWlModalGrp === o);
        html += '<span class="wl-tab-chip"><button type="button" class="btn ' + (isAct ? "primary" : "") + '" data-wlm-grp="' + escHtml(o) + '" title="點擊篩選；雙擊或點右側 ✏️ 可自由更名">🏷️ ' + escHtml(o) + ' (' + cnt + ')' +
          '<span class="wl-tab-rename-ic" data-wlm-rename="' + escHtml(o) + '" title="更名「' + escHtml(o) + '」">✏️</span></button></span>';
      }});
      html += '<button type="button" class="btn" id="wlm-add-grp-btn" title="新增自訂分組標籤">＋ 新分組</button>';
      host.innerHTML = html;
    }}
    if (sel) {{
      var prev = sel.value;
      sel.innerHTML = owners.map(function(o) {{ return '<option value="' + escHtml(o) + '">' + escHtml(o) + '</option>'; }}).join("");
      if (prev && owners.indexOf(prev) >= 0) sel.value = prev;
    }}
  }}

  function renderWlTable() {{
    renderWlModalGroupTabs();
    var tbody = document.getElementById("wl-tbody");
    if (!tbody) return;
    var visIndices = getFilteredWlIndices();
    var allChecked = visIndices.length > 0 && visIndices.every(function(i) {{ return !!wlModalChecked[watchlist[i].code]; }});
    var chkAll = document.getElementById("wl-check-all");
    if (chkAll) chkAll.checked = allChecked;
    if (!visIndices.length) {{
      tbody.innerHTML = '<tr><td colspan="7" class="l dim">此群組目前無自選標的，可從上方輸入代號新增或切換「全部」。</td></tr>';
      return;
    }}
    tbody.innerHTML = visIndices.map(function(realIdx, visPos) {{
      var it = watchlist[realIdx];
      var code = String(it.code || "").toUpperCase();
      var grps = getEffectiveGroupsForWlItem(it);
      var grpHtml = grps.map(function(g) {{
        return '<span class="badge accent wl-grp-pill">' + escHtml(g) +
          '<button type="button" class="wl-grp-x" data-wl-rm-code="' + escHtml(code) + '" data-wl-rm-grp="' + escHtml(g) + '" title="從「' + escHtml(g) + '」快速移除 ' + escHtml(code) + '">×</button></span>';
      }}).join("");
      var indLbl = getItemIndustryLabel(it);
      var isChk = !!wlModalChecked[code];
      return '<tr draggable="true" data-wl-idx="' + realIdx + '" data-wl-vis="' + visPos + '" data-wl-code="' + escHtml(code) + '">' +
        '<td style="text-align:center;"><input type="checkbox" class="wl-row-chk" data-chk-code="' + escHtml(code) + '"' + (isChk ? " checked" : "") + ' style="width:auto;margin:0;"></td>' +
        '<td class="mono" style="text-align:center;"><b>' + (visPos + 1) + '</b></td>' +
        '<td class="l"><b>' + esc(it.name) + '</b> <span class="mono dim small">' + esc(code) + '.' + esc(it.market) + '</span></td>' +
        '<td class="l small dim">' + escHtml(indLbl) + '</td>' +
        '<td class="l">' + grpHtml + '</td>' +
        '<td style="text-align:center;white-space:nowrap;">' +
          '<span class="wl-drag-handle" title="按住拖曳調整順序">☰</span> ' +
          '<button type="button" class="btn wl-sort-btn" data-wl-move="top" data-vis="' + visPos + '" title="置頂"' + (visPos === 0 ? " disabled" : "") + '>⤒</button> ' +
          '<button type="button" class="btn wl-sort-btn" data-wl-move="up" data-vis="' + visPos + '" title="上移一格"' + (visPos === 0 ? " disabled" : "") + '>▲</button> ' +
          '<button type="button" class="btn wl-sort-btn" data-wl-move="down" data-vis="' + visPos + '" title="下移一格"' + (visPos === visIndices.length - 1 ? " disabled" : "") + '>▼</button> ' +
          '<button type="button" class="btn wl-sort-btn" data-wl-move="bottom" data-vis="' + visPos + '" title="置底"' + (visPos === visIndices.length - 1 ? " disabled" : "") + '>⤓</button>' +
        '</td>' +
        '<td style="text-align:center;"><button type="button" class="btn danger wl-sort-btn" data-remove-idx="' + realIdx + '">移除</button></td>' +
        '</tr>';
    }}).join("");
  }}

  function reorderVisibleWatchlist(fromVis, toVis) {{
    var vis = getFilteredWlIndices();
    if (fromVis < 0 || fromVis >= vis.length || toVis < 0 || toVis >= vis.length || fromVis === toVis) return;
    var items = vis.map(function(i) {{ return watchlist[i]; }});
    var moved = items.splice(fromVis, 1)[0];
    items.splice(toVis, 0, moved);
    vis.forEach(function(realIdx, k) {{ watchlist[realIdx] = items[k]; }});
    saveCustomWatchlistOrder();
    renderWlTable();
  }}

  var wlModal = document.getElementById("wl-modal");
  function syncWlGroupInputWithModalTab() {{
    var gInp = document.getElementById("wl-group");
    var addBtn = document.getElementById("wl-add-btn");
    if (!gInp) return;
    var targetVal = (activeWlModalGrp && activeWlModalGrp !== "all")
      ? activeWlModalGrp
      : ((gInp.value && gInp.value !== "__CUSTOM__") ? gInp.value.trim() : (DEFAULT_OWNERS[0] || "自選股1"));
    setOwnerSelectValueJs("wl-group", targetVal);
    if (addBtn) {{
      var targetLbl = gInp.value.trim() || DEFAULT_OWNERS[0] || "自選股1";
      addBtn.setAttribute("title", "將標的加入至「" + targetLbl + "」");
    }}
  }}
  var wlGroupInputEl = document.getElementById("wl-group");
  if (wlGroupInputEl) {{
    ["input", "change"].forEach(function(evtName) {{
      wlGroupInputEl.addEventListener(evtName, function() {{
        if (this.value === "__CUSTOM__") return;
        var addBtn = document.getElementById("wl-add-btn");
        if (addBtn) addBtn.setAttribute("title", "將標的加入至「" + (this.value.trim() || DEFAULT_OWNERS[0] || "自選股1") + "」");
      }});
    }});
  }}
  document.getElementById("open-wl-btn").addEventListener("click", function() {{
    activeWlModalGrp = (activeWlOwner && activeWlOwner !== "all") ? activeWlOwner : "all";
    wlModalChecked = {{}};
    syncWlGroupInputWithModalTab();
    renderWlTable();
    wlModal.classList.add("open");
  }});
  document.getElementById("close-wl-btn").addEventListener("click", function() {{ wlModal.classList.remove("open"); }});
  wlModal.addEventListener("click", function(e) {{ if (e.target === wlModal) wlModal.classList.remove("open"); }});

  var wlModalGrpTabs = document.getElementById("wl-modal-group-tabs");
  if (wlModalGrpTabs) {{
    wlModalGrpTabs.addEventListener("click", function(e) {{
      var renIc = e.target.closest("[data-wlm-rename]");
      if (renIc) {{
        e.stopPropagation();
        promptRenameWatchlistGroup(renIc.getAttribute("data-wlm-rename"));
        return;
      }}
      if (e.target.closest("#wlm-add-grp-btn")) {{
        var nm = prompt("請輸入新分組名稱（例：核心權值、波段觀察、高息存股）：");
        if (nm && nm.trim()) {{
          var clean = nm.trim();
          if (DEFAULT_OWNERS.indexOf(clean) < 0 && customOwners.indexOf(clean) < 0) customOwners.push(clean);
          persistAllWatchlistState();
          activeWlModalGrp = clean;
          syncWlGroupInputWithModalTab();
          renderWlTable();
          renderWlOwnerTabs();
          showWlStatus("✓ 已新增分組「" + clean + "」", "ok");
        }}
        return;
      }}
      var b = e.target.closest("button[data-wlm-grp]");
      if (!b) return;
      activeWlModalGrp = b.getAttribute("data-wlm-grp") || "all";
      wlModalChecked = {{}};
      syncWlGroupInputWithModalTab();
      renderWlTable();
    }});
    wlModalGrpTabs.addEventListener("dblclick", function(e) {{
      var b = e.target.closest("button[data-wlm-grp]");
      if (!b) return;
      var g = b.getAttribute("data-wlm-grp");
      if (g && g !== "all") promptRenameWatchlistGroup(g);
    }});
  }}

  var wlQuickSortBar = document.getElementById("wl-quick-sort-bar");
  if (wlQuickSortBar) {{
    wlQuickSortBar.addEventListener("click", function(e) {{
      var b = e.target.closest("button[data-wl-qsort]");
      if (!b) return;
      var mode = b.getAttribute("data-wl-qsort");
      var vis = getFilteredWlIndices();
      var items = vis.map(function(i) {{ return watchlist[i]; }});
      items.sort(function(a, b2) {{
        if (mode === "code-asc") return String(a.code || "").localeCompare(String(b2.code || ""), "en", {{ numeric: true }});
        if (mode === "code-desc") return String(b2.code || "").localeCompare(String(a.code || ""), "en", {{ numeric: true }});
        if (mode === "industry") {{
          var d = getItemIndustryLabel(a).localeCompare(getItemIndustryLabel(b2), "zh-Hant");
          return d !== 0 ? d : String(a.code || "").localeCompare(String(b2.code || ""), "en", {{ numeric: true }});
        }}
        if (mode === "name") return String(a.name || "").localeCompare(String(b2.name || ""), "zh-Hant");
        return 0;
      }});
      vis.forEach(function(realIdx, k) {{ watchlist[realIdx] = items[k]; }});
      saveCustomWatchlistOrder();
      renderWlTable();
      showWlStatus("✓ 已依「" + b.textContent.trim() + "」重新排序並同步至 01 自選股清單！", "ok");
    }});
  }}

  var wlCheckAll = document.getElementById("wl-check-all");
  if (wlCheckAll) {{
    wlCheckAll.addEventListener("change", function() {{
      var checked = wlCheckAll.checked;
      getFilteredWlIndices().forEach(function(i) {{ wlModalChecked[watchlist[i].code] = checked; }});
      renderWlTable();
    }});
  }}
  var wlSelAllBtn = document.getElementById("wl-select-all-btn");
  if (wlSelAllBtn) {{
    wlSelAllBtn.addEventListener("click", function() {{
      var vis = getFilteredWlIndices();
      var allOn = vis.length > 0 && vis.every(function(i) {{ return !!wlModalChecked[watchlist[i].code]; }});
      vis.forEach(function(i) {{ wlModalChecked[watchlist[i].code] = !allOn; }});
      renderWlTable();
    }});
  }}
  function getSelectedWlCodes() {{
    return getFilteredWlIndices().map(function(i) {{ return String(watchlist[i].code || "").toUpperCase(); }}).filter(function(c) {{ return !!wlModalChecked[c]; }});
  }}
  function batchAssignGroups(mode) {{
    var codes = getSelectedWlCodes();
    var targetGrp = (document.getElementById("wl-batch-target-grp") || {{}}).value || DEFAULT_OWNERS[0] || "自選股1";
    if (!codes.length) {{ showWlStatus("請先勾選至少 1 檔股票。", "warn"); return; }}
    if (DEFAULT_OWNERS.indexOf(targetGrp) < 0 && customOwners.indexOf(targetGrp) < 0) customOwners.push(targetGrp);
    codes.forEach(function(rawCode) {{
      var code = normCodeJs(rawCode);
      var item = watchlist.find(function(x) {{ return normCodeJs(x.code) === code; }});
      if (!item) return;
      var grps = (mode === "move") ? [targetGrp] : getEffectiveGroupsForWlItem(item);
      if (grps.indexOf(targetGrp) < 0) grps.push(targetGrp);
      grps = dedupeGroupListJs(grps);
      item.groups = grps.slice();
      item.group = grps[0];
      wlGroupOverrides[code] = grps.slice();
      localWlAdded.forEach(function(it) {{
        if (normCodeJs(it.code) === code) {{ it.groups = grps.slice(); it.group = grps[0]; }}
      }});
    }});
    persistAllWatchlistState();
    wlModalChecked = {{}};
    renderWlTable();
    renderWlOwnerTabs();
    syncAllQuickAddButtons();
    showWlStatus("✓ 已將所選 " + codes.length + " 檔" + (mode === "move" ? "移動" : "複製") + "至「" + targetGrp + "」！", "ok");
  }}
  var wlBatchCopyBtn = document.getElementById("wl-batch-copy-btn");
  if (wlBatchCopyBtn) wlBatchCopyBtn.addEventListener("click", function() {{ batchAssignGroups("copy"); }});
  var wlBatchMoveBtn = document.getElementById("wl-batch-move-btn");
  if (wlBatchMoveBtn) wlBatchMoveBtn.addEventListener("click", function() {{ batchAssignGroups("move"); }});
  var wlBatchDelBtn = document.getElementById("wl-batch-del-btn");
  if (wlBatchDelBtn) {{
    wlBatchDelBtn.addEventListener("click", function() {{
      var codes = getSelectedWlCodes();
      if (!codes.length) {{ showWlStatus("請先勾選要移除的股票。", "warn"); return; }}
      codes.forEach(function(c) {{ removeStockFromWatchlist(c); }});
      wlModalChecked = {{}};
      saveCustomWatchlistOrder();
      renderWlTable();
      showWlStatus("已批次移除 " + codes.length + " 檔標的。", "warn");
    }});
  }}
  var wlApplyOrderBtn = document.getElementById("wl-apply-order-btn");
  if (wlApplyOrderBtn) {{
    wlApplyOrderBtn.addEventListener("click", function() {{
      saveCustomWatchlistOrder();
      showWlStatus("✓ 已套用並永久記憶目前自選股順序（重新整理 F5 也會保留）！", "ok");
      showToast("✓ 已儲存自選股自訂順序並同步至 01 看盤室");
    }});
  }}

  var wlTbodyEl = document.getElementById("wl-tbody");
  if (wlTbodyEl) {{
    wlTbodyEl.addEventListener("dragstart", function(e) {{
      var tr = e.target.closest("tr[data-wl-vis]");
      if (!tr) return;
      wlDragSrcIdx = parseInt(tr.getAttribute("data-wl-vis"), 10);
      tr.classList.add("wl-dragging");
      if (e.dataTransfer) {{ e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", String(wlDragSrcIdx)); }}
    }});
    wlTbodyEl.addEventListener("dragover", function(e) {{
      var tr = e.target.closest("tr[data-wl-vis]");
      if (!tr) return;
      e.preventDefault();
      wlTbodyEl.querySelectorAll("tr.wl-drag-over").forEach(function(r) {{ r.classList.remove("wl-drag-over"); }});
      tr.classList.add("wl-drag-over");
    }});
    wlTbodyEl.addEventListener("dragleave", function(e) {{
      var tr = e.target.closest("tr[data-wl-vis]");
      if (tr) tr.classList.remove("wl-drag-over");
    }});
    wlTbodyEl.addEventListener("drop", function(e) {{
      var tr = e.target.closest("tr[data-wl-vis]");
      if (!tr) return;
      e.preventDefault();
      var toVis = parseInt(tr.getAttribute("data-wl-vis"), 10);
      if (!isNaN(wlDragSrcIdx) && !isNaN(toVis) && wlDragSrcIdx >= 0 && wlDragSrcIdx !== toVis) {{
        reorderVisibleWatchlist(wlDragSrcIdx, toVis);
        showWlStatus("✓ 已拖曳調整順序並同步至 01 看盤室", "ok");
      }}
      wlDragSrcIdx = -1;
    }});
    wlTbodyEl.addEventListener("dragend", function() {{
      wlDragSrcIdx = -1;
      wlTbodyEl.querySelectorAll("tr.wl-dragging, tr.wl-drag-over").forEach(function(r) {{
        r.classList.remove("wl-dragging");
        r.classList.remove("wl-drag-over");
      }});
    }});
  }}

  var wlCodeEl = document.getElementById("wl-code");
  var wlNameEl = document.getElementById("wl-name");
  var wlMarketEl = document.getElementById("wl-market");
  var wlSuggestEl = document.getElementById("wl-suggest-menu");

  function fillWlSecurityInputs(info, statusPrefix) {{
    if (!info) return;
    if (wlCodeEl) wlCodeEl.value = info.code;
    if (wlNameEl) wlNameEl.value = info.name;
    if (wlMarketEl && info.market) wlMarketEl.value = info.market;
    if (wlSuggestEl) {{ wlSuggestEl.style.display = "none"; wlSuggestEl.innerHTML = ""; }}
    showWlStatus((statusPrefix || "✓ 已帶出官方標的：") + info.code + " " + info.name + "（" + (info.market || "TW") + "）", "ok");
  }}

  function renderWlSuggestions(query) {{
    if (!wlSuggestEl) return;
    var q = String(query || "").trim();
    if (!q) {{ wlSuggestEl.style.display = "none"; wlSuggestEl.innerHTML = ""; return; }}
    var matches = searchSecuritiesByQueryJs(q, 10);
    if (!matches.length) {{ wlSuggestEl.style.display = "none"; wlSuggestEl.innerHTML = ""; return; }}
    wlSuggestEl.innerHTML = '<span class="small dim" style="align-self:center;">🔎 點選帶入：</span>' + matches.map(function(m) {{
      return '<button type="button" class="wl-suggest-item" data-sug-code="' + escHtml(m.code) + '" data-sug-name="' + escHtml(m.name) + '" data-sug-mkt="' + escHtml(m.market) + '">' +
        '<b class="mono">' + escHtml(m.code) + '</b> ' + escHtml(m.name) + ' <span class="small dim">(' + escHtml(m.market) + ')</span></button>';
    }}).join("");
    wlSuggestEl.style.display = "flex";
  }}

  if (wlSuggestEl) {{
    wlSuggestEl.addEventListener("mousedown", function(e) {{
      var b = e.target.closest("button.wl-suggest-item[data-sug-code]");
      if (!b) return;
      e.preventDefault();
      fillWlSecurityInputs({{
        code: b.getAttribute("data-sug-code"),
        name: b.getAttribute("data-sug-name"),
        market: b.getAttribute("data-sug-mkt") || "TW"
      }}, "✓ 已選定標的：");
    }});
  }}

  if (wlCodeEl) {{
    wlCodeEl.addEventListener("input", function() {{
      var v = this.value.trim();
      if (!v) {{ renderWlSuggestions(""); return; }}
      var exact = lookupLocalDir(v);
      if (exact) {{
        if (wlNameEl) wlNameEl.value = exact.name;
        if (wlMarketEl) wlMarketEl.value = exact.market;
        renderWlSuggestions("");
        return;
      }}
      if (/[^0-9A-Za-z.]/.test(v) || v.length >= 2) renderWlSuggestions(v);
    }});
    wlCodeEl.addEventListener("blur", function() {{
      var raw = this.value.trim();
      if (!raw) return;
      if (/[^0-9A-Za-z.]/.test(raw)) {{
        var rev = lookupByNameOrCodeJs(raw);
        if (rev) {{ fillWlSecurityInputs(rev, "✓ 已由股名反推代號："); return; }}
      }}
      var code = normCodeJs(raw);
      if (!code) return;
      lookupOfficialCode(code, function(info) {{
        fillWlSecurityInputs(info, "已帶出官方簡稱：");
      }});
    }});
  }}

  if (wlNameEl) {{
    wlNameEl.addEventListener("input", function() {{
      var q = this.value.trim();
      if (!q) {{ renderWlSuggestions(""); return; }}
      var matches = searchSecuritiesByQueryJs(q, 10);
      var qNorm = normalizeTwSearchTextJs(q);
      var exact = matches.find(function(m) {{ return m.normName === qNorm; }});
      var topHit = exact || ((matches.length === 1 || POPULAR_TW_SEARCH_BOOST[qNorm]) ? matches[0] : null);
      if (topHit) {{
        if (wlCodeEl) wlCodeEl.value = topHit.code;
        if (wlMarketEl) wlMarketEl.value = topHit.market;
        showWlStatus("✓ 已由名稱反推代號：" + topHit.code + " " + topHit.name + "（" + topHit.market + "）" + (matches.length > 1 ? "｜可點上方切換其他候選" : ""), "ok");
      }}
      renderWlSuggestions(q);
    }});
    wlNameEl.addEventListener("blur", function() {{
      var q = this.value.trim();
      if (!q) return;
      var curCode = normCodeJs(wlCodeEl ? wlCodeEl.value : "");
      if (!curCode || !lookupLocalDir(curCode)) {{
        var rev = lookupByNameOrCodeJs(q);
        if (rev) fillWlSecurityInputs(rev, "✓ 已由名稱反推代號：");
      }}
    }});
    wlNameEl.addEventListener("keydown", function(e) {{
      if (e.key === "Enter") {{
        e.preventDefault();
        var rev = lookupByNameOrCodeJs(this.value.trim());
        if (rev) fillWlSecurityInputs(rev, "✓ 已由名稱反推代號：");
      }}
    }});
  }}

  document.getElementById("wl-add-btn").addEventListener("click", function() {{
    var rawCodeVal = document.getElementById("wl-code").value.trim();
    var code = normCodeJs(rawCodeVal);
    var name = document.getElementById("wl-name").value.trim();
    var market = document.getElementById("wl-market").value;
    var rawWlGrp = document.getElementById("wl-group") ? document.getElementById("wl-group").value.trim() : "";
    var grp = (rawWlGrp && rawWlGrp !== "__CUSTOM__") ? rawWlGrp : (DEFAULT_OWNERS[0] || "自選股1");
    var kw = document.getElementById("wl-kw").value.trim();
    if (!/^[0-9A-Z]{{4,8}}$/.test(code)) {{
      var revAdd = lookupByNameOrCodeJs(name || rawCodeVal);
      if (revAdd) {{
        code = revAdd.code;
        name = revAdd.name;
        market = revAdd.market || market;
        if (wlCodeEl) wlCodeEl.value = code;
        if (wlNameEl) wlNameEl.value = name;
        if (wlMarketEl) wlMarketEl.value = market;
      }}
    }}
    if (wlSuggestEl) {{ wlSuggestEl.style.display = "none"; wlSuggestEl.innerHTML = ""; }}
    if (!/^[0-9A-Z]{{4,8}}$/.test(code)) {{ showWlStatus("查無此股票，請輸入有效代號（如 2330）或正確台股名稱（如 台積電）", "warn"); return; }}
    if (DEFAULT_OWNERS.indexOf(grp) < 0 && customOwners.indexOf(grp) < 0) customOwners.push(grp);
    var existing = watchlist.find(function(x) {{ return normCodeJs(x.code) === code; }});
    if (existing) {{
      var curGrps = getEffectiveGroupsForWlItem(existing);
      if (curGrps.indexOf(grp) >= 0) {{ showWlStatus("代號 " + code + " 已在「" + grp + "」中。", "warn"); return; }}
      curGrps.push(grp);
      curGrps = dedupeGroupListJs(curGrps);
      existing.groups = curGrps.slice();
      existing.group = curGrps[0];
      wlGroupOverrides[code] = curGrps.slice();
      localWlAdded.forEach(function(it) {{
        if (normCodeJs(it.code) === code) {{ it.groups = curGrps.slice(); it.group = curGrps[0]; }}
      }});
      persistAllWatchlistState();
      document.getElementById("wl-code").value = "";
      document.getElementById("wl-name").value = "";
      document.getElementById("wl-kw").value = "";
      renderWlTable();
      renderWlOwnerTabs();
      syncAllQuickAddButtons();
      showWlStatus("✓ 已將 " + code + " " + (existing.name || "") + " 同時加入「" + grp + "」（目前屬於：" + curGrps.join("、") + "）", "ok");
      return;
    }}
    var hit = lookupLocalDir(code);
    if (hit) {{
      name = hit.name;
      market = hit.market;
    }}
    var addedItem = {{ code: code, name: name || code, market: market, en_keywords: kw, group: grp, groups: [grp], is_local_added: !IS_SERVER_MODE }};
    watchlist.push(addedItem);
    wlGroupOverrides[code] = [grp];
    if (!IS_SERVER_MODE) {{
      localWlRemoved = localWlRemoved.filter(function(c) {{ return c !== code; }});
      if (!INITIAL_WATCHLIST.some(function(x) {{ return normCodeJs(x.code) === code; }})) {{
        localWlAdded = localWlAdded.filter(function(x) {{ return normCodeJs(x.code) !== code; }});
        localWlAdded.push({{ code: code, name: addedItem.name, market: market, en_keywords: kw, group: grp, groups: [grp] }});
      }}
    }}
    persistAllWatchlistState();
    ensureOverviewRowForWatchlistItem(addedItem);
    document.getElementById("wl-code").value = "";
    document.getElementById("wl-name").value = "";
    document.getElementById("wl-kw").value = "";
    renderWlTable();
    renderWlOwnerTabs();
    syncAllQuickAddButtons();
    updateRefreshLiveBtnVisibility();
    if (!STOCK_SERIES[code]) queueFetchLocalStocks([code], false);
    showWlStatus("✓ 已加入 " + code + " " + addedItem.name + " 至「" + grp + "」，正在即時抓取 1 年 K 線 / MACD 與法人籌碼！", "ok");
  }});

  document.getElementById("wl-tbody").addEventListener("click", function(e) {{
    var rmGrpBtn = e.target.closest("button.wl-grp-x[data-wl-rm-code]");
    if (rmGrpBtn) {{
      e.stopPropagation();
      removeStockFromSingleGroup(rmGrpBtn.getAttribute("data-wl-rm-code"), rmGrpBtn.getAttribute("data-wl-rm-grp"));
      return;
    }}
    var chk = e.target.closest("input.wl-row-chk[data-chk-code]");
    if (chk) {{
      wlModalChecked[chk.getAttribute("data-chk-code")] = chk.checked;
      var vis0 = getFilteredWlIndices();
      var chkAll0 = document.getElementById("wl-check-all");
      if (chkAll0) chkAll0.checked = vis0.length > 0 && vis0.every(function(i) {{ return !!wlModalChecked[watchlist[i].code]; }});
      return;
    }}
    var mvBtn = e.target.closest("button[data-wl-move]");
    if (mvBtn) {{
      var act = mvBtn.getAttribute("data-wl-move");
      var vPos = parseInt(mvBtn.getAttribute("data-vis"), 10);
      var visLen = getFilteredWlIndices().length;
      if (isNaN(vPos) || visLen < 2) return;
      var targetPos = vPos;
      if (act === "top") targetPos = 0;
      else if (act === "up") targetPos = Math.max(0, vPos - 1);
      else if (act === "down") targetPos = Math.min(visLen - 1, vPos + 1);
      else if (act === "bottom") targetPos = visLen - 1;
      if (targetPos !== vPos) {{
        reorderVisibleWatchlist(vPos, targetPos);
        showWlStatus("✓ 已更新排序並即時同步至 01 自選股看盤室", "ok");
      }}
      return;
    }}
    var btn = e.target.closest("button[data-remove-idx]");
    if (!btn) return;
    var idx = parseInt(btn.getAttribute("data-remove-idx"), 10);
    if (!isNaN(idx) && watchlist[idx]) {{
      var rem = watchlist[idx];
      removeStockFromWatchlist(rem.code);
      saveCustomWatchlistOrder();
      renderWlTable();
      showWlStatus("已移除 " + rem.code + " " + rem.name + "。", "warn");
    }}
  }});

  function persistAllWatchlistState() {{
    try {{
      var orderCodes = watchlist.map(function(it) {{ return normCodeJs(it && it.code); }}).filter(Boolean);
      localStorage.setItem(LS_GROUP_RENAMES_KEY, JSON.stringify(groupRenameMap));
      localStorage.setItem(LS_OWNERS_KEY, JSON.stringify(customOwners));
      localStorage.setItem(LS_WL_GROUPS_KEY, JSON.stringify(wlGroupOverrides));
      localStorage.setItem(LS_WL_ADDED_KEY, JSON.stringify(localWlAdded));
      localStorage.setItem(LS_WL_REMOVED_KEY, JSON.stringify(localWlRemoved));
      localStorage.setItem(LS_WL_ORDER_KEY, JSON.stringify(orderCodes));
      localStorage.setItem(LS_WL_PINNED_KEY, JSON.stringify(pinnedWlCodes));
      localStorage.setItem(LS_WL_BACKUP_KEY, JSON.stringify({{
        version: 2,
        updated_at: new Date().toISOString(),
        renames: groupRenameMap,
        owners: customOwners,
        groups: wlGroupOverrides,
        added: localWlAdded,
        removed: localWlRemoved,
        order: orderCodes,
        pinned: pinnedWlCodes
      }}));
    }} catch (e) {{}}
  }}

  function saveLocalWlDraft() {{
    persistAllWatchlistState();
  }}

  function findMarketRowByCode(code) {{
    var c = String(code || "").trim().toUpperCase();
    if (Array.isArray(ALL_MARKET_CANDIDATES)) {{
      for (var i = 0; i < ALL_MARKET_CANDIDATES.length; i++) {{
        if (String(ALL_MARKET_CANDIDATES[i].c || "").toUpperCase() === c) return ALL_MARKET_CANDIDATES[i];
      }}
    }}
    return null;
  }}

  function isWlCodePinnedJs(code) {{
    var c = normCodeJs(code);
    return !!(c && pinnedWlCodes.indexOf(c) >= 0);
  }}

  function renderWlRankCellHtml(code, rankNum) {{
    var c = normCodeJs(code);
    var pinned = isWlCodePinnedJs(c);
    var tip = pinned
      ? "已鎖定置頂固定，不隨表頭排序變動（再點一次小點解鎖）"
      : "點此小點鎖定固定在上方，其餘未鎖定標的仍可自由連動排序";
    return '<div class="wl-rank-wrap">' +
      '<button type="button" class="wl-pin-dot' + (pinned ? ' pinned' : '') + '" data-pin-code="' + escHtml(c) + '" title="' + tip + '" aria-label="鎖定 ' + escHtml(c) + '" aria-pressed="' + (pinned ? 'true' : 'false') + '"></button>' +
      '<span class="rank-num ' + (rankNum <= 2 ? "top" : "") + '">' + rankNum + '</span>' +
      '</div>';
  }}

  function updateWlPinStatusBtn() {{
    var btn = document.getElementById("wl-pin-status-btn");
    if (!btn) return;
    if (pinnedWlCodes.length > 0) {{
      btn.style.display = "";
      btn.textContent = "🔒固定" + pinnedWlCodes.length + "×";
    }} else {{
      btn.style.display = "none";
    }}
  }}

  function renumberOverviewRows() {{
    var tbody = document.getElementById("overview-tbody");
    if (!tbody) return;
    var idx = 0;
    tbody.querySelectorAll("tr[data-wl-code]").forEach(function(tr) {{
      if (tr.getAttribute("data-wl-removed") === "1") {{
        tr.style.display = "none";
        return;
      }}
      tr.setAttribute("data-orig-idx", String(idx));
      idx++;
      var code = tr.getAttribute("data-wl-code");
      tr.classList.toggle("wl-row-pinned", isWlCodePinnedJs(code));
      var rTd = tr.querySelector("td.tf-rank");
      if (rTd) rTd.innerHTML = renderWlRankCellHtml(code, idx);
    }});
    updateWlPinStatusBtn();
  }}

  function shortIndustryLabelJs(rawInd, code) {{
    var c = normCodeJs(code);
    if (c.indexOf("00") === 0) return /^00\\d+B$/i.test(c) ? "債券ETF" : "ETF";
    var s = String(rawInd || "").trim();
    var mp = {{
      "電腦及週邊設備業": "電腦週邊",
      "電腦及週邊設備": "電腦週邊",
      "電子零組件業": "電子零組件",
      "半導體業": "半導體",
      "金融保險業": "金融保險",
      "通信網路業": "通信網路",
      "生技醫療業": "生技醫療",
      "其他電子業": "其他電子",
      "電子通路業": "電子通路",
      "資訊服務業": "資訊服務",
      "光電業": "光電",
      "航運業": "航運",
      "鋼鐵工業": "鋼鐵",
      "塑膠工業": "塑膠",
      "化學工業": "化學",
      "汽車工業": "汽車",
      "水泥工業": "水泥",
      "食品工業": "食品",
      "橡膠工業": "橡膠",
      "造紙工業": "造紙",
      "紡織纖維": "紡織",
      "油電燃氣業": "油電燃氣",
      "文化創意業": "文創",
      "其他業": "其他"
    }};
    if (mp[s]) return mp[s];
    if (s.length > 3 && s.slice(-2) === "工業") s = s.slice(0, -2);
    else if (s.length > 2 && s.slice(-1) === "業") s = s.slice(0, -1);
    return s || "個股";
  }}

  function renderWlTargetMetaHtmlJs(code, packOpt, candOpt) {{
    var c = normCodeJs(code);
    var pack = packOpt || ((typeof STOCK_SERIES === "object" && STOCK_SERIES && STOCK_SERIES[c]) ? STOCK_SERIES[c] : null);
    var cand = candOpt || ((typeof findMarketRowByCode === "function") ? findMarketRowByCode(c) : null);
    var rawInd = (pack && pack.industry) || (cand && (cand.i || cand.ind)) || "";
    var catLbl = shortIndustryLabelJs(rawInd, c);
    var vl = (pack && Number(pack.vol_lots) > 0) ? Math.round(Number(pack.vol_lots)) : ((cand && Number(cand.vl) > 0) ? Math.round(Number(cand.vl)) : 0);
    var vma5 = (pack && Number(pack.vol_ma5_lots) > 0) ? Math.round(Number(pack.vol_ma5_lots)) : 0;
    if (!vma5 && pack && Array.isArray(pack.vols) && pack.vols.length) {{
      var vs = pack.vols.slice(-5);
      var vSum = 0; vs.forEach(function(x) {{ vSum += Number(x) || 0; }});
      vma5 = Math.round(vSum / vs.length);
    }}
    var pct = (pack && pack.pct !== null && pack.pct !== undefined && isFinite(Number(pack.pct)))
      ? Number(pack.pct)
      : ((cand && cand.pct !== null && cand.pct !== undefined && isFinite(Number(cand.pct))) ? Number(cand.pct) : 0);
    var tone = pct > 0 ? "up" : (pct < 0 ? "down" : "flat");
    var volTxt = vl >= 10000 ? ((vl / 10000).toFixed(1) + "萬張") : (vl > 0 ? (vl.toLocaleString() + "張") : "–");
    var barPct = 0, volTip = "尚無今日成交量資料";
    if (vl > 0 && vma5 > 0) {{
      var vr = vl / vma5;
      barPct = Math.min(100, Math.max(12, Math.round(vr * 45)));
      volTip = "今日成交 " + vl.toLocaleString() + " 張｜5日均量 " + vma5.toLocaleString() + " 張（量比 " + vr.toFixed(2) + "x）｜配色依今日漲跌（紅漲／綠跌／灰平）";
    }} else if (vl > 0) {{
      barPct = Math.min(100, Math.max(14, Math.round((Math.log(vl + 1) / Math.LN10) * 22)));
      volTip = "今日成交 " + vl.toLocaleString() + " 張｜配色依今日漲跌（紅漲／綠跌／灰平）";
    }}
    return '<div class="wl-meta-row">' +
      '<span class="wl-cat-tag" title="股票類別：' + escHtml(rawInd || catLbl) + '">' + escHtml(catLbl) + '</span>' +
      '<span class="wl-vol-chip ' + tone + '" title="' + escHtml(volTip) + '">' +
      '<span class="wl-vol-track"><span class="wl-vol-fill ' + tone + '" style="width:' + barPct + '%"></span></span>' +
      '<span class="wl-vol-txt mono ' + tone + '">' + escHtml(volTxt) + '</span>' +
      '</span></div>';
  }}

  function ensureOverviewRowForWatchlistItem(it) {{
    var tbody = document.getElementById("overview-tbody");
    if (!tbody || !it || !it.code) return;
    var code = String(it.code).trim().toUpperCase();
    var existing = tbody.querySelector('tr[data-wl-code="' + code + '"]');
    var grps = getItemGroups(code, "");
    if ((!wlGroupOverrides[code] || !wlGroupOverrides[code].length) && Array.isArray(it.groups) && it.groups.length) {{
      grps = it.groups.slice();
    }}
    if (existing) {{
      existing.removeAttribute("data-wl-removed");
      existing.setAttribute("data-wl-groups", "|" + grps.join("|") + "|");
      renumberOverviewRows();
      return;
    }}
    var cand = findMarketRowByCode(code);
    var dir = lookupLocalDir(code);
    var name = it.name || (cand ? cand.n : (dir ? dir.name : code));
    var market = it.market || (cand ? cand.m : (dir ? dir.market : "TW"));
    var closeVal = cand ? Number(cand.p) : (KNOWN_PRICES[code] ? Number(KNOWN_PRICES[code]) : null);
    var closeTxt = (closeVal !== null && isFinite(closeVal)) ? closeVal.toFixed(2) : "–";
    var pctHtml = (cand && cand.pct !== null && cand.pct !== undefined) ? fmtSignedHtml(cand.pct, true) : '<span class="dim">–</span>';
    var peTxt = (cand && cand.pe !== null && cand.pe !== undefined) ? Number(cand.pe).toFixed(1) : "–";
    var dyTxt = (cand && cand.dy !== null && cand.dy !== undefined) ? (Number(cand.dy).toFixed(1) + "%") : "–";
    var chipsHtml = (cand && (cand.f5 !== undefined || cand.t5 !== undefined))
      ? ('<div>' + fmtSignedHtml(cand.f5, false) + ' / ' + fmtSignedHtml(cand.t5, false) + '</div><div class="uni-sub dim">合 ' + fmtSignedHtml(Number(cand.f5 || 0) + Number(cand.t5 || 0), false) + '張·5日</div>')
      : '<span class="dim">抓取中…</span>';
    var regBadges = "";
    if (cand && cand.disp) regBadges += ' <span class="badge bad">🚫處置</span>';
    else if (cand && cand.not) regBadges += ' <span class="badge warn">⚠️注意</span>';
    var metaRowHtml = renderWlTargetMetaHtmlJs(code, null, cand);
    var tr = document.createElement("tr");
    tr.setAttribute("data-wl-code", code);
    tr.setAttribute("data-wl-groups", "|" + grps.join("|") + "|");
    tr.setAttribute("data-local-wl", "1");
    tr.innerHTML =
      '<td class="tf-rank">' + renderWlRankCellHtml(code, "–") + '</td>' +
      '<td class="l col-target"><a href="javascript:void(0)" class="wl-stock-link" data-stock-code="' + escHtml(code) + '" title="點擊在右欄即時顯示詳細資料"><b>' + escHtml(name) + '</b></a> <span class="mono dim small">' + escHtml(code) + '.' + escHtml(market) + '</span>' + regBadges + ' <span class="badge warn" title="本機新增並由官方 FinMind 即時補抓 K 線與法人籌碼">⚡即時</span>' +
      metaRowHtml + '</td>' +
      '<td class="mono tf-close"><div><b>' + closeTxt + '</b></div><div class="today-chg">' + ((cand && cand.pct !== null && cand.pct !== undefined) ? ('今 ' + fmtSignedHtml(cand.pct, true)) : '') + '</div></td>' +
      '<td class="mono tf-pct">' + pctHtml + '</td>' +
      '<td class="kline-cell" data-code="' + escHtml(code) + '" title="點擊開啟詳細 K 線與 MACD 互動視窗"><span class="small dim">⏳載入K線</span></td>' +
      '<td class="macd-cell" data-code="' + escHtml(code) + '" title="點擊開啟詳細 K 線與 MACD 互動視窗"><span class="small dim">⏳MACD</span></td>' +
      '<td class="mono col-bias-ov"><div class="tf-bias dim">–</div><div class="uni-sub dim">套 <span class="tf-ov">–</span></div></td>' +
      '<td class="mono tf-pe"><div>' + peTxt + '</div><div class="uni-sub dim">殖 ' + dyTxt + '</div></td>' +
      '<td class="mono tf-rr dim">–</td>' +
      '<td class="mono tf-score dim score-hover-cell" data-ov-score-code="' + escHtml(code) + '">–</td>' +
      '<td class="l tf-blade"><span class="dim">資料不足</span></td>' +
      '<td class="mono tf-chips col-chips">' + chipsHtml + '</td>' +
      '<td class="tf-act col-act"><div><span class="badge accent">即時分析</span></div></td>' +
      '<td class="col-ops no-print"><button type="button" class="btn wl-row-btn wl-edit-grp-btn" data-code="' + escHtml(code) + '" title="編輯或移動所屬自選分組">✏️編輯</button> <button type="button" class="btn danger wl-row-btn wl-row-remove-btn" data-code="' + escHtml(code) + '" title="從自選股移除">移除</button></td>';
    tbody.appendChild(tr);
    renumberOverviewRows();
  }}

  function removeOverviewRowForCode(code) {{
    var tbody = document.getElementById("overview-tbody");
    if (!tbody) return;
    var c = String(code || "").toUpperCase();
    var tr = tbody.querySelector('tr[data-wl-code="' + c + '"]');
    if (!tr) return;
    if (tr.getAttribute("data-local-wl") === "1") {{
      tr.parentNode.removeChild(tr);
    }} else {{
      tr.setAttribute("data-wl-removed", "1");
      tr.style.display = "none";
    }}
    renumberOverviewRows();
  }}

  function removeStockFromWatchlist(rawCode) {{
    var c = normCodeJs(rawCode);
    if (!c) return;
    var item = watchlist.find(function(x) {{ return normCodeJs(x.code) === c; }});
    var nm = item ? (item.name || c) : c;
    watchlist = watchlist.filter(function(x) {{ return normCodeJs(x.code) !== c; }});
    delete wlGroupOverrides[c];
    if (!IS_SERVER_MODE) {{
      localWlAdded = localWlAdded.filter(function(x) {{ return normCodeJs(x.code) !== c; }});
      if (INITIAL_WATCHLIST.some(function(x) {{ return normCodeJs(x.code) === c; }})) {{
        if (localWlRemoved.indexOf(c) < 0) localWlRemoved.push(c);
      }}
      persistAllWatchlistState();
    }} else {{
      fetch("/api/watchlist", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ watchlist: watchlist }})
      }}).catch(function() {{}});
    }}
    removeOverviewRowForCode(c);
    renderWlOwnerTabs();
    syncAllQuickAddButtons();
    updateRefreshLiveBtnVisibility();
    showToast("已將 " + c + " " + nm + " 移出自選股。");
  }}

  function formatWlGroupBtnLabel(grps) {{
    if (!grps || !grps.length) return "✓ 自選股1";
    if (grps.length === 1) return "✓ " + grps[0];
    if (grps.length === 2) return "✓ " + grps[0] + "・" + grps[1];
    return "✓ " + grps[0] + " +" + (grps.length - 1);
  }}

  function syncAllQuickAddButtons() {{
    var set = {{}};
    watchlist.forEach(function(x) {{ if (x && x.code) set[String(x.code).toUpperCase()] = x; }});
    document.querySelectorAll("button.quick-add-btn[data-code]").forEach(function(btn) {{
      var c = String(btn.getAttribute("data-code") || "").toUpperCase();
      if (set[c]) {{
        var grps = getItemGroups(c, "");
        btn.classList.add("in-wl");
        btn.textContent = formatWlGroupBtnLabel(grps);
        btn.title = "目前位於：" + grps.join("、") + "（點擊可移動分組、定位至上方 01 或移除）";
      }} else {{
        btn.classList.remove("in-wl");
        btn.textContent = "＋ 加自選";
        btn.title = "立即加入 01 自選股清單並即時抓取 K 線 / MACD";
      }}
    }});
  }}

  // ======================== 瀏覽器端官方 FinMind 即時補抓（1 年 K 線 / MACD / 法人籌碼 / 49 週期指標） ========================
  var LIVE_TF_WINDOWS = [
    ["1d", "1日", 1], ["2d", "近2日", 2], ["3d", "近3日", 3], ["4d", "近4日", 4],
    ["5d", "近5日", 5], ["6d", "近6日", 6], ["7d", "近7日", 7], ["8d", "近8日", 8],
    ["9d", "近9日", 9], ["10d", "近10日", 10], ["11d", "近11日", 11], ["12d", "近12日", 12],
    ["13d", "近13日", 13], ["2w", "近2週", 10], ["15d", "近15日", 15], ["16d", "近16日", 16],
    ["17d", "近17日", 17], ["18d", "近18日", 18], ["19d", "近19日", 19], ["20d", "近20日", 20],
    ["3w", "近3週", 15], ["22d", "近22日", 22], ["23d", "近23日", 23], ["24d", "近24日", 24],
    ["25d", "近25日", 25], ["26d", "近26日", 26], ["27d", "近27日", 27], ["4w", "近4週", 20],
    ["29d", "近29日", 29], ["1m", "近1個月", 22], ["1.5m", "近1.5個月", 33], ["2m", "近2個月", 44],
    ["2.5m", "近2.5個月", 55], ["3m", "近3個月", 63], ["3.5m", "近3.5個月", 74], ["4m", "近4個月", 84],
    ["4.5m", "近4.5個月", 95], ["5m", "近5個月", 105], ["5.5m", "近5.5個月", 116], ["6m", "近6個月", 126],
    ["6.5m", "近6.5個月", 137], ["7m", "近7個月", 147], ["8m", "近8個月", 168], ["9m", "近9個月", 189],
    ["10m", "近10個月", 210], ["11m", "近11個月", 231], ["1y", "近1年", 250], ["13m", "近13個月", 272],
    ["14m", "近14個月", 294]
  ];

  function calcEmaJs(vals, span) {{
    var k = 2 / (span + 1);
    var out = [];
    for (var i = 0; i < vals.length; i++) {{
      out.push(i === 0 ? vals[0] : (vals[i] * k + out[i - 1] * (1 - k)));
    }}
    return out;
  }}

  function computeMacdSeriesJs(closes) {{
    if (!closes || !closes.length) return [];
    var e12 = calcEmaJs(closes, 12);
    var e26 = calcEmaJs(closes, 26);
    var dif = [];
    for (var i = 0; i < closes.length; i++) dif.push(e12[i] - e26[i]);
    var dea = calcEmaJs(dif, 9);
    var out = [];
    for (var j = 0; j < closes.length; j++) {{
      var d = dif[j], s = dea[j], h = d - s;
      out.push([Number(d.toFixed(2)), Number(s.toFixed(2)), Number(h.toFixed(2))]);
    }}
    return out;
  }}

  function computeTfMetricsJs(ohlc, dates, vols, macd, chipsDaily, cand) {{
    var out = {{}};
    if (!ohlc || ohlc.length < 2) return out;
    var closes = ohlc.map(function(b) {{ return b[3]; }});
    var highs = ohlc.map(function(b) {{ return b[1]; }});
    var lows = ohlc.map(function(b) {{ return b[2]; }});
    var cNow = closes[closes.length - 1];
    var lastM = macd.length ? macd[macd.length - 1] : [0, 0, 0];
    var chipsMap = {{}};
    (chipsDaily || []).forEach(function(r) {{ chipsMap[r[0]] = r; }});

    var sub20H = highs.slice(-20), sub20L = lows.slice(-20);
    var res20 = Math.max.apply(null, sub20H), sup20 = Math.min.apply(null, sub20L);
    var riskD = Math.max(cNow - sup20 * 0.985, cNow * 0.03);
    var rewD = Math.max(res20 * 1.02 - cNow, cNow * 0.04);
    var baseRr = Number((rewD / Math.max(riskD, 1e-4)).toFixed(2));
    var hasDisp = !!(cand && cand.disp);

    LIVE_TF_WINDOWS.forEach(function(spec) {{
      var key = spec[0], label = spec[1], nBars = spec[2];
      var sIdx = (typeof sliceStartByTf === "function") ? sliceStartByTf(dates, closes.length, key, nBars) : Math.max(0, closes.length - Math.max(1, nBars));
      var winN = Math.max(1, closes.length - sIdx);
      var refIdx = Math.max(0, sIdx - 1);
      var cRef = closes[refIdx];
      var pct = cRef > 0 ? Number((((cNow - cRef) / cRef) * 100).toFixed(2)) : 0;

      var subC = closes.slice(sIdx);
      var subV = vols.slice(sIdx);
      var subD = dates.slice(sIdx);
      var bias = null;
      if (winN > 1) {{
        var avgC = subC.reduce(function(a, b) {{ return a + b; }}, 0) / subC.length;
        bias = avgC > 0 ? Number((((cNow - avgC) / avgC) * 100).toFixed(1)) : 0;
      }}

      var totV = 0, aboveV = 0;
      for (var i = 0; i < subC.length; i++) {{
        var v = Math.max(subV[i] || 1, 1);
        totV += v;
        if (subC[i] > cNow * 1.015) aboveV += v;
      }}
      var ovPct = totV > 0 ? Math.round((aboveV / totV) * 100) : 0;

      var fSum = 0, tSum = 0, chDays = 0;
      subD.forEach(function(dt) {{
        var cr = chipsMap[dt];
        if (cr) {{ fSum += cr[1]; tSum += cr[2]; chDays++; }}
      }});
      var chExact = chDays >= Math.max(1, Math.floor(winN * 0.7));

      // 純量化多因子基準分（趨勢 + 動能 + 籌碼 + 套牢壓力 + 估值）
      var sc = 50.0;
      if (pct > 0) sc += Math.min(14, pct * 0.9);
      else sc -= Math.min(14, Math.abs(pct) * 0.8);
      if (lastM[2] > 0) sc += 6; else sc -= 4;
      if (lastM[0] > 0 && lastM[0] >= lastM[1]) sc += 5;
      if (chDays > 0) {{
        if (fSum > 0 && tSum > 0) sc += 12;
        else if (fSum + tSum > 0) sc += 5;
        else if (fSum < 0 && tSum < 0) sc -= 10;
      }}
      if (ovPct >= 65) sc -= 8; else if (ovPct <= 25) sc += 6;
      if (cand && cand.pe !== null && cand.pe > 0 && cand.pe <= 15) sc += 6;
      if (cand && cand.yoy !== null && cand.yoy >= 15) sc += 5;
      if (hasDisp) sc = Math.min(sc - 12, 35);
      sc = Math.max(5, Math.min(95, Number(sc.toFixed(1))));

      var riskLvl = hasDisp || (pct <= -12 && ovPct >= 70) ? "high" : ((ovPct >= 50 || (bias !== null && Math.abs(bias) > 10)) ? "medium" : "low");
      var act = "觀望";
      if (hasDisp || sc < 30) act = "避開";
      else if (sc < 42) act = "減碼";
      else if (sc >= 68 && baseRr >= 1.5 && (bias === null || bias <= 6)) act = "分批低接";
      else if (sc >= 56) act = "續抱";

      out[key] = {{
        label: label,
        bars: winN,
        pct_change: pct,
        bias_pct: bias,
        overhead_pct: ovPct,
        foreign_lots: chDays > 0 ? fSum : null,
        trust_lots: chDays > 0 ? tSum : null,
        chips_days: chDays,
        chips_exact: chExact,
        score: sc,
        action: act,
        risk_level: riskLvl,
        rr: baseRr
      }};
    }});
    return out;
  }}

  function loadLiveSeriesCache() {{
    try {{
      var obj = JSON.parse(localStorage.getItem(LS_LIVE_SERIES_KEY) || "{{}}");
      if (obj && obj.trade_date === TRADE_DATE && obj.items && typeof obj.items === "object") return obj;
    }} catch (e) {{}}
    return {{ trade_date: TRADE_DATE, items: {{}} }};
  }}

  function saveLiveSeriesCacheItem(code, pack) {{
    try {{
      var cache = loadLiveSeriesCache();
      cache.items[code] = pack;
      var keys = Object.keys(cache.items);
      if (keys.length > 35) delete cache.items[keys[0]];
      localStorage.setItem(LS_LIVE_SERIES_KEY, JSON.stringify(cache));
    }} catch (e) {{}}
  }}

  var CYCLICAL_KEYWORDS_JS = ["建材", "營造", "營建", "建設", "航運", "海運", "航空", "鋼鐵", "水泥", "造紙", "玻璃", "面板", "塑化", "塑膠", "橡膠", "紡織"];
  function isCyclicalIndustryJs(industry, name) {{
    var s = String(industry || "") + " " + String(name || "");
    for (var i = 0; i < CYCLICAL_KEYWORDS_JS.length; i++) {{
      if (s.indexOf(CYCLICAL_KEYWORDS_JS[i]) >= 0) return true;
    }}
    return false;
  }}

  function formatRrCellHtmlJs(rr, score, riskLvl, sigTags) {{
    if (rr === null || rr === undefined || !isFinite(Number(rr))) return "–";
    var rv = Number(rr);
    var sc = (score !== null && score !== undefined && isFinite(Number(score))) ? Number(score) : 50;
    var tags = Array.isArray(sigTags) ? sigTags : [];
    var hasEsc = tags.some(function(t) {{ return t && t.key === "3esc"; }});
    var hasGold = tags.some(function(t) {{ return t && t.key === "gold"; }}) && rv >= 1.5 && sc >= 60 && riskLvl !== "high" && !hasEsc;
    var hasKnife = (rv >= 1.5 && (sc < 50 || riskLvl === "high" || hasEsc));
    var hasWait = (sc >= 60 && rv < 1.5 && riskLvl !== "high" && !hasEsc);
    var hint = "";
    if (hasGold) hint = '<div><span class="badge sig-gold" style="padding:0 4px;font-size:16px;">🎯黃金</span></div>';
    else if (hasKnife) hint = '<div><span class="badge sig-knife" style="padding:0 4px;font-size:16px;">🔪接刀</span></div>';
    else if (hasWait) hint = '<div><span class="badge sig-wait" style="padding:0 4px;font-size:16px;">⏳等拉回</span></div>';
    return rv.toFixed(2) + "x" + hint;
  }}

  function applySeriesToOverviewRow(code) {{
    var tr = document.querySelector('#overview-tbody tr[data-wl-code="' + code + '"]');
    var pack = STOCK_SERIES[code];
    if (!tr || !pack) return;
    var activeBtn = document.querySelector("#master-tf-tabs button.primary[data-tf-key]");
    var tfKey = activeBtn ? activeBtn.getAttribute("data-tf-key") : "1m";
    var nBars = activeBtn ? (parseInt(activeBtn.getAttribute("data-tf-bars"), 10) || 22) : 22;
    var lbl = activeBtn ? activeBtn.textContent.trim().replace(/^近/, "") : "1個月";

    var closeTd = tr.querySelector("td.tf-close");
    if (closeTd && pack.close > 0) {{
      var pctSub = (pack.pct !== null && pack.pct !== undefined && isFinite(Number(pack.pct))) ? ('今 ' + fmtSignedHtml(Number(pack.pct), true)) : '';
      closeTd.innerHTML = '<div>' + Number(pack.close).toFixed(2) + '</div><div class="today-chg">' + pctSub + '</div>';
    }}
    var metaRowEl = tr.querySelector(".wl-meta-row");
    if (metaRowEl && typeof renderWlTargetMetaHtmlJs === "function") {{
      metaRowEl.outerHTML = renderWlTargetMetaHtmlJs(code, pack, null);
    }}
    var klTd = tr.querySelector("td.kline-cell");
    var mcTd = tr.querySelector("td.macd-cell");
    var ohlc = Array.isArray(pack.ohlc) ? pack.ohlc.slice(-Math.max(nBars, 1)) : [];
    var macd = Array.isArray(pack.macd) ? pack.macd.slice(-Math.max(nBars, 1)) : [];
    if (klTd) klTd.innerHTML = buildMiniKlineSvgJs(ohlc);
    if (mcTd) mcTd.innerHTML = buildMiniMacdSvgJs(macd);

    var m = (pack.tf && pack.tf[tfKey]) ? pack.tf[tfKey] : null;
    if (!m) return;
    tr.setAttribute("data-sort-score", String(m.score));
    var pctTd = tr.querySelector("td.tf-pct");
    var scTd = tr.querySelector("td.tf-score");
    var bsTd = tr.querySelector(".tf-bias");
    var chTd = tr.querySelector("td.tf-chips");
    var ovTd = tr.querySelector(".tf-ov");
    var actTd = tr.querySelector("td.tf-act");
    var rrTd = tr.querySelector("td.tf-rr");
    if (pctTd) pctTd.innerHTML = fmtSignedHtml(m.pct_change, true);
    if (scTd) {{ scTd.classList.remove("dim"); scTd.innerHTML = "<b>" + Number(m.score).toFixed(1) + "</b>"; }}
    if (bsTd) {{ bsTd.classList.remove("dim"); bsTd.innerHTML = fmtSignedHtml(m.bias_pct, true); }}
    if (chTd) {{
      if (m.foreign_lots === null || m.foreign_lots === undefined) {{
        chTd.innerHTML = '<span class="dim">無' + escHtml(lbl) + '籌碼</span>';
      }} else {{
        var chSum2 = Number(m.foreign_lots || 0) + Number(m.trust_lots || 0);
        var subLbl2 = (!m.chips_exact && m.chips_days)
          ? ('合 ' + fmtSignedHtml(chSum2, false) + '張·' + m.chips_days + '日')
          : ('合 ' + fmtSignedHtml(chSum2, false) + '張');
        chTd.innerHTML = '<div>' + fmtSignedHtml(m.foreign_lots, false) + ' / ' + fmtSignedHtml(m.trust_lots, false) + '</div><div class="uni-sub dim">' + subLbl2 + '</div>';
      }}
    }}
    if (ovTd) ovTd.textContent = Math.round(Number(m.overhead_pct || 0)) + "%";
    if (actTd) actTd.innerHTML = "<div>" + badgeHtmlJs(m.action) + " " + riskBadgeJs(m.risk_level) + "</div><span class='risk-badge-container' data-code='" + escHtml(code) + "'>" + sigBadgesHtmlJs(pack.sig_tags) + "</span>";
    if (rrTd) {{ rrTd.classList.remove("dim"); rrTd.innerHTML = formatRrCellHtmlJs(m.rr, m.score, m.risk_level, pack.sig_tags); }}
  }}

  function computeClientConstitutionTagsJs(code, ohlc, macd, tf, cand, packOpt) {{
    var tags = [];
    // 第 5.1 節狀態分離：所有 return 路徑皆必須保留盤後唯讀靜態風控徽章（包含三逃／無 K 線分支）
    function attachStaticRiskBadgesJs(arr) {{
      var staticAtMap = (typeof STATIC_RISK_BADGES_BY_CODE !== "undefined" && STATIC_RISK_BADGES_BY_CODE) ? STATIC_RISK_BADGES_BY_CODE : {{}};
      var cKeyAt = String(code || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
      var atBadgesSrc = (Array.isArray(staticAtMap[cKeyAt]) && staticAtMap[cKeyAt].length)
        ? staticAtMap[cKeyAt]
        : ((packOpt && packOpt.anti_trap && Array.isArray(packOpt.anti_trap.badges)) ? packOpt.anti_trap.badges : []);
      if (atBadgesSrc.length) {{
        var seenK = {{}};
        arr.forEach(function(x) {{ if (x && x.key) seenK[x.key] = true; }});
        atBadgesSrc.forEach(function(bt) {{
          if (!bt) return;
          var bk = bt.key || "trap_warn";
          if (seenK[bk]) return;
          seenK[bk] = true;
          arr.push({{
            key: bk,
            short: bt.label || bt.short || "⚠️風控",
            label: bt.label || bt.short || "⚠️風控",
            cls: (bt.tone === "block") ? "sig-trap-block" : "sig-trap-warn",
            reason: bt.tip || bt.reason || "",
            tip: bt.tip || bt.reason || ""
          }});
        }});
      }}
      return arr;
    }}
    if (!Array.isArray(ohlc) || ohlc.length < 2) return attachStaticRiskBadgesJs(tags);
    var closes = ohlc.map(function(b) {{ return Number(b[3]) || 0; }});
    var cNow = closes[closes.length - 1];
    function maLast(n) {{
      var sl = closes.slice(-Math.min(n, closes.length));
      if (!sl.length) return cNow;
      var s = 0; sl.forEach(function(v) {{ s += v; }});
      return s / sl.length;
    }}
    var ma5 = maLast(5), ma10 = maLast(10), ma20 = maLast(20), ma60 = maLast(60);
    var m1d = tf && tf["1d"], m3d = tf && tf["3d"], m5d = tf && tf["5d"], m1m = tf && tf["1m"];
    var pct1d = (m1d && m1d.pct_change !== undefined) ? Number(m1d.pct_change) : 0;
    var pct3d = (m3d && m3d.pct_change !== undefined) ? Number(m3d.pct_change) : pct1d;
    var pct5d = (m5d && m5d.pct_change !== undefined) ? Number(m5d.pct_change) : pct3d;
    var bias5 = ma5 > 0 ? ((cNow - ma5) / ma5) * 100 : 0;
    var hist = (Array.isArray(macd) && macd.length) ? Number(macd[macd.length - 1][2] || 0) : 0;
    var inst5d = (m5d && m5d.foreign_lots !== null && m5d.foreign_lots !== undefined) ? (Number(m5d.foreign_lots) + Number(m5d.trust_lots || 0)) : ((cand && (cand.f5 !== undefined || cand.t5 !== undefined)) ? (Number(cand.f5 || 0) + Number(cand.t5 || 0)) : null);
    var inst1m = (m1m && m1m.foreign_lots !== null && m1m.foreign_lots !== undefined) ? (Number(m1m.foreign_lots) + Number(m1m.trust_lots || 0)) : null;
    var t5 = (m5d && m5d.trust_lots !== null && m5d.trust_lots !== undefined) ? Number(m5d.trust_lots) : ((cand && cand.t5 !== undefined) ? Number(cand.t5) : null);
    var ov = (m1m && m1m.overhead_pct !== undefined) ? Number(m1m.overhead_pct) : 50;
    var sc = (m1m && m1m.score !== undefined) ? Number(m1m.score) : 50;
    var rr = (m1m && m1m.rr !== null && m1m.rr !== undefined && isFinite(Number(m1m.rr))) ? Number(m1m.rr) : null;
    var riskLvl = (m1m && m1m.risk_level) ? m1m.risk_level : "medium";
    var hasDisp = !!(cand && cand.disp);
    var isEtf = String(code || "").toUpperCase().indexOf("00") === 0;
    var ind = (packOpt && packOpt.industry) || (cand && (cand.i || cand.ind)) || "";
    var nm = (packOpt && packOpt.name) || (cand && cand.n) || "";
    var isCyc = isCyclicalIndustryJs(ind, nm);

    var volNow = (packOpt && Number(packOpt.vol_lots)) || 0;
    var volMa5 = (packOpt && Number(packOpt.vol_ma5_lots)) || 0;
    if (!volMa5 && packOpt && Array.isArray(packOpt.vols) && packOpt.vols.length) {{
      var vs = packOpt.vols.slice(-5);
      var vSum = 0; vs.forEach(function(v) {{ vSum += Number(v) || 0; }});
      volMa5 = vSum / vs.length;
    }}
    var effVol = Math.max(volNow, volMa5);
    var estTm = (cand && Number(cand.tm) > 0) ? Number(cand.tm) : (effVol > 0 && cNow > 0 ? (effVol * cNow) / 1000.0 : 0);
    var isInstLiq = (estTm >= 500 || effVol >= 5000);
    var isLowLiq = (effVol > 0 || estTm > 0) && (estTm < 100 && effVol < 1000);
    var chWeak = (inst1m !== null && inst1m > 0 && inst5d !== null && inst5d < 0);
    var revYoyJs = (cand && cand.yoy !== null && cand.yoy !== undefined) ? Number(cand.yoy) : ((packOpt && packOpt.rev_yoy !== null && packOpt.rev_yoy !== undefined) ? Number(packOpt.rev_yoy) : null);
    var revCumJs = (cand && cand.cyoy !== null && cand.cyoy !== undefined) ? Number(cand.cyoy) : null;
    var revWeakJs = (!isEtf) && (
      (revYoyJs !== null && revYoyJs <= -20) ||
      (revCumJs !== null && revCumJs <= -15) ||
      (revYoyJs !== null && revYoyJs <= -10 && !(revCumJs !== null && revCumJs >= 10))
    );

    var escReasons = [];
    var rallyShield = (pct1d >= 2.0 && pct3d >= 0.0 && !hasDisp);
    if (!rallyShield) {{
      if (pct3d <= -5.0 && (cNow < ma5 || cNow < ma20) && (hist < 0 || pct1d <= -2.5)) escReasons.push("近3日急跌 " + pct3d.toFixed(1) + "% 且破短期均線");
      if (pct3d <= -3.5 && cNow < ma20 && inst5d !== null && inst5d < 0) escReasons.push("近3日 " + pct3d.toFixed(1) + "% 破月線且法人偏空");
      if ((hasDisp || riskLvl === "high") && (pct3d <= -2.0 || pct1d <= -3.0)) escReasons.push("高風險/處置警訊且走勢轉弱");
      if (pct3d <= -4.0 && ov >= 65) escReasons.push("近3日 " + pct3d.toFixed(1) + "% 且上方套牢重(" + Math.round(ov) + "%)");
    }}
    if (escReasons.length) {{
      tags.push({{ key: "3esc", short: "三逃", label: "三日快逃", reason: "三日快逃：" + escReasons.slice(0, 2).join("；") }});
      if (rr !== null && rr >= 1.5) {{
        tags.push({{ key: "knife", short: "接刀警", label: "跌深接刀警戒", reason: "接刀警戒：風報比 " + rr.toFixed(2) + "x 雖看似偏高，但趨勢已破線轉弱，嚴禁盲目接刀" }});
      }}
      return attachStaticRiskBadgesJs(tags);
    }}

    if (!hasDisp && riskLvl !== "high" && sc >= 60 && rr !== null && rr >= 1.5 && isInstLiq && !chWeak && !revWeakJs) {{
      tags.push({{ key: "gold", short: "黃金買", label: "黃金安全買點", reason: "三道安全閥全過：綜合分 " + sc.toFixed(1) + " ≥ 60、風報比 " + rr.toFixed(2) + "x ≥ 1.5x、機構級流動性（估" + Math.round(estTm) + "百萬 / " + Math.round(effVol) + "張）" }});
    }}

    if (!hasDisp && riskLvl !== "high" && sc >= 60 && rr !== null && rr < 1.5) {{
      tags.push({{ key: "wait", short: "等拉回", label: "高分低風報等拉回", reason: "等拉回：綜合分 " + sc.toFixed(1) + " 體質偏強，但風報比僅 " + rr.toFixed(2) + "x（< 1.5x）代表已接近壓力或追高區，切勿市價追買" }});
    }}

    var isKnifeCond = (rr !== null && rr >= 1.5 && (sc < 50 || riskLvl === "high" || hasDisp));
    if (isKnifeCond) {{
      tags.push({{ key: "knife", short: "接刀警", label: "跌深接刀警戒", reason: "接刀警戒：風報比 " + rr.toFixed(2) + "x 係因急跌拉開空間，但綜合分僅 " + sc.toFixed(1) + "（< 50）或高風險，嚴禁盲目接刀" }});
    }}

    if (!hasDisp && riskLvl !== "high" && !isLowLiq && !isKnifeCond && sc >= 50 && (rr === null || rr >= 1.2) && pct5d >= 2.0 && cNow >= ma5 && bias5 <= 7.5) {{
      var cCnt = 0, cDesc = [];
      if (inst5d !== null && (inst5d > 0 || (t5 !== null && t5 > 0))) {{ cCnt++; cDesc.push("5日法人偏多(" + (inst5d >= 0 ? "+" : "") + inst5d + "張)"); }}
      if (hist > 0 || (cNow >= ma5 && ma5 >= ma10 && ma10 >= ma20)) {{ cCnt++; cDesc.push("MACD/均線多頭"); }}
      if (sc >= 55 && ov < 55) {{ cCnt++; cDesc.push("綜合分" + Math.round(sc) + "/輕套牢"); }}
      if (cCnt >= 2) {{
        tags.push({{ key: "5add", short: "5加", label: "5日短線加抱", reason: "5日短線加抱：近5日 +" + pct5d.toFixed(1) + "% 站穩5日線，" + cDesc.slice(0, 2).join("、") }});
      }}
    }}

    if (!hasDisp && ((pct5d >= 1.0 && cNow >= ma5 && (cNow >= ma10 || hist > 0)) || (pct5d > 0 && pct3d > 0 && hist > 0 && cNow >= ma20))) {{
      var wkD = "近5日 +" + pct5d.toFixed(1) + "%";
      if (hist > 0) wkD += "、MACD紅柱";
      if (cNow >= ma10) wkD += "、站上10日線";
      tags.push({{ key: "wkup", short: "周上", label: "1周往上", reason: "1周往上：" + wkD }});
    }}

    if (!hasDisp && riskLvl !== "high" && (isEtf || !revWeakJs)) {{
      if (isEtf) {{
        if (riskLvl === "low" && (sc >= 52 || cNow >= ma60)) {{
          tags.push({{ key: "long", short: "長投", label: "長期投資", reason: "長期投資：ETF 分散穩健且低風險（綜合分 " + sc.toFixed(1) + "）" }});
        }}
      }} else if (isCyc) {{
        var dyVal = (cand && cand.dy !== null && cand.dy !== undefined) ? Number(cand.dy) : 0;
        if (riskLvl === "low" && sc >= 60 && dyVal >= 5.0 && cNow >= ma60) {{
          tags.push({{ key: "long", short: "長投", label: "景氣股高息長投", reason: "長期投資（景氣循環嚴審）：低風險＋高殖利率 " + dyVal.toFixed(1) + "%＋站穩季線" }});
        }}
      }} else if (sc >= 56) {{
        var pils = [];
        if (cand && cand.pe !== null && cand.pe !== undefined && cand.pe > 0 && cand.pe <= 25) pils.push("合理PE(" + Number(cand.pe).toFixed(1) + ")");
        else if (cand && cand.pb !== null && cand.pb !== undefined && cand.pb > 0 && cand.pb <= 2.5) pils.push("合理PB(" + Number(cand.pb).toFixed(2) + ")");
        if (cand && cand.dy !== null && cand.dy !== undefined && cand.dy >= 3.5) pils.push("殖利率" + Number(cand.dy).toFixed(1) + "%");
        if (cand && cand.yoy !== null && cand.yoy !== undefined && cand.yoy >= 8) pils.push("營收成長(+" + Number(cand.yoy).toFixed(1) + "%)");
        if (cNow >= ma60 && ov < 45) pils.push("站穩季線");
        if (riskLvl === "low") pils.push("低風險");
        if (pils.length >= 2) {{
          tags.push({{ key: "long", short: "長投", label: "長期投資", reason: "長期投資：" + pils.slice(0, 3).join("、") }});
        }}
      }}
    }}

    if (isLowLiq) {{
      tags.push({{ key: "lowliq", short: "低量", label: "低流動性警戒", reason: "低流動性警戒：日均成交額僅約 " + Math.round(estTm) + " 百萬 / " + Math.round(effVol) + " 張（< 1億且 < 1,000張），大單進出易滑價" }});
    }}
    if (isCyc) {{
      tags.push({{ key: "cyc", short: "循環", label: "景氣循環產業", reason: "景氣循環／營建航運類股（" + (ind || "循環業") + "）：低PE/暴衝營收可能屬入帳高峰反指標，須搭配配息與風險控管" }});
    }}
    if (chWeak) {{
      tags.push({{ key: "chweak", short: "籌弱", label: "籌碼短線轉弱", reason: "籌碼背離警訊：近1月法人仍淨買超(" + inst1m + "張)，但近5日已轉為淨賣超(" + inst5d + "張)，提防拉高出貨" }});
    }}
    if (revWeakJs) {{
      tags.push({{ key: "revweak", short: "營收弱", label: "月營收衰退警示", reason: "基本面月營收顯著衰退(" + (revYoyJs !== null ? (revYoyJs.toFixed(1) + "%") : "") + ")：低本益比與高殖利率恐屬歷史假象，禁發長投與黃金買" }});
    }}
    return attachStaticRiskBadgesJs(tags);
  }}

  var liveFetchInFlight = {{}};
  var liveFetchQueue = [];
  var liveFetchActive = 0;

  function fetchSingleLocalStock(code, forceRefresh) {{
    var c = String(code || "").trim().toUpperCase();
    if (!c) return Promise.resolve();
    if (!forceRefresh && STOCK_SERIES[c] && Array.isArray(STOCK_SERIES[c].ohlc) && STOCK_SERIES[c].ohlc.length) {{
      applySeriesToOverviewRow(c);
      return Promise.resolve();
    }}
    if (!forceRefresh) {{
      var cache = loadLiveSeriesCache();
      if (cache.items[c] && Array.isArray(cache.items[c].ohlc) && cache.items[c].ohlc.length) {{
        STOCK_SERIES[c] = cache.items[c];
        STOCK_SERIES[c].sig_tags = computeClientConstitutionTagsJs(c, STOCK_SERIES[c].ohlc, STOCK_SERIES[c].macd, STOCK_SERIES[c].tf, findMarketRowByCode(c), STOCK_SERIES[c]);
        if (STOCK_SERIES[c].close > 0) KNOWN_PRICES[c] = STOCK_SERIES[c].close;
        applySeriesToOverviewRow(c);
        return Promise.resolve();
      }}
    }}
    if (liveFetchInFlight[c]) return Promise.resolve();
    liveFetchInFlight[c] = true;

    var dPrice = new Date(); dPrice.setMonth(dPrice.getMonth() - 14);
    var dChips = new Date(); dChips.setMonth(dChips.getMonth() - 15);
    var startP = dPrice.toISOString().slice(0, 10);
    var startC = dChips.toISOString().slice(0, 10);
    var pUrl = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice&data_id=" + encodeURIComponent(c) + "&start_date=" + startP;
    var cUrl = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockInstitutionalInvestorsBuySell&data_id=" + encodeURIComponent(c) + "&start_date=" + startC;

    return Promise.all([
      fetch(pUrl).then(function(r) {{ return r.ok ? r.json() : null; }}).catch(function() {{ return null; }}),
      fetch(cUrl).then(function(r) {{ return r.ok ? r.json() : null; }}).catch(function() {{ return null; }})
    ]).then(function(resArr) {{
      delete liveFetchInFlight[c];
      var pJson = resArr[0], cJson = resArr[1];
      var rawP = (pJson && Array.isArray(pJson.data)) ? pJson.data.filter(function(r) {{ return r && Number(r.close) > 0; }}) : [];
      if (rawP.length < 2) {{
        var klTd = document.querySelector('#overview-tbody tr[data-wl-code="' + c + '"] td.kline-cell');
        if (klTd) klTd.innerHTML = '<button type="button" class="btn wl-row-btn" data-retry-live="' + escHtml(c) + '">↻重試</button>';
        return;
      }}
      rawP.sort(function(a, b) {{ return String(a.date).localeCompare(String(b.date)); }});
      var tailP = rawP.slice(-300);
      var ohlc = [], dates = [], vols = [], closes = [];
      tailP.forEach(function(r) {{
        var o = Number(r.open || r.close), h = Number(r.max || r.close), l = Number(r.min || r.close), cl = Number(r.close);
        ohlc.push([o, h, l, cl]);
        dates.push(String(r.date));
        vols.push(Math.round(Number(r.Trading_Volume || 0) / 1000));
        closes.push(cl);
      }});
      var macd = computeMacdSeriesJs(closes);

      // 彙整官方三大法人每日買賣超（張）
      var byDate = {{}};
      var rawC = (cJson && Array.isArray(cJson.data)) ? cJson.data : [];
      rawC.forEach(function(r) {{
        if (!r || !r.date) return;
        var dt = String(r.date);
        if (!byDate[dt]) byDate[dt] = [0, 0, 0];
        var net = Number(r.buy || 0) - Number(r.sell || 0);
        if (r.name === "Foreign_Investor" || r.name === "Foreign_Dealer_Self") byDate[dt][0] += net;
        else if (r.name === "Investment_Trust") byDate[dt][1] += net;
        else if (r.name === "Dealer_self" || r.name === "Dealer_Hedging") byDate[dt][2] += net;
      }});
      var chipsDaily = Object.keys(byDate).sort().map(function(dt) {{
        var f = Math.round(byDate[dt][0] / 1000);
        var t = Math.round(byDate[dt][1] / 1000);
        var d = Math.round(byDate[dt][2] / 1000);
        return [dt, f, t, d, f + t + d];
      }});

      var cand = findMarketRowByCode(c);
      var dir = lookupLocalDir(c);
      var item = watchlist.find(function(x) {{ return String(x.code || "").toUpperCase() === c; }});
      var tf = computeTfMetricsJs(ohlc, dates, vols, macd, chipsDaily, cand);
      var lastB = ohlc[ohlc.length - 1], prevB = ohlc[ohlc.length - 2];
      var pct1d = prevB[3] > 0 ? Number((((lastB[3] - prevB[3]) / prevB[3]) * 100).toFixed(2)) : 0;
      var m1 = tf["1m"] || tf["1d"] || {{ score: 50, action: "觀望", risk_level: "medium" }};

      var pack = {{
        name: (item && item.name) || (cand && cand.n) || (dir && dir.name) || c,
        market: (item && item.market) || (cand && cand.m) || (dir && dir.market) || "TW",
        industry: (cand && (cand.i || cand.ind)) || (dir && dir.industry) || "",
        close: lastB[3],
        pct: pct1d,
        prev_close: prevB[3],
        day_open: lastB[0],
        day_high: lastB[1],
        day_low: lastB[2],
        vol_lots: vols[vols.length - 1] || 0,
        prev_vol_lots: vols.length >= 2 ? vols[vols.length - 2] : 0,
        vol_ma5_lots: vols.length ? Number((vols.slice(-5).reduce(function(a, b) {{ return a + b; }}, 0) / Math.min(5, vols.length)).toFixed(1)) : 0,
        pe: (cand && cand.pe !== undefined) ? cand.pe : null,
        action: m1.action || "觀望",
        risk_level: m1.risk_level || "medium",
        score: m1.score || 50,
        ohlc: ohlc,
        dates: dates,
        vols: vols,
        macd: macd,
        intraday: [],
        chips_daily: chipsDaily,
        margin: null,
        tdcc: null,
        alerts: [],
        sig_tags: [],
        tf: tf
      }};
      pack.sig_tags = computeClientConstitutionTagsJs(c, ohlc, macd, tf, cand, pack);
      STOCK_SERIES[c] = pack;
      KNOWN_PRICES[c] = pack.close;
      saveLiveSeriesCacheItem(c, pack);
      applySeriesToOverviewRow(c);
      if (typeof renderPortfolioBook === "function") try {{ renderPortfolioBook(); }} catch (e) {{}}
      if (typeof wlViewMode !== "undefined" && wlViewMode === "split" && typeof renderSplitLeftList === "function") renderSplitLeftList();
      if (typeof wlViewMode !== "undefined" && wlViewMode === "wall" && typeof renderWallGrid === "function") renderWallGrid();
    }});
  }}

  function drainLiveFetchQueue() {{
    while (liveFetchActive < 3 && liveFetchQueue.length > 0) {{
      var job = liveFetchQueue.shift();
      liveFetchActive++;
      fetchSingleLocalStock(job.code, job.force).finally(function() {{
        liveFetchActive--;
        drainLiveFetchQueue();
      }});
    }}
  }}

  function queueFetchLocalStocks(codes, forceRefresh) {{
    (codes || []).forEach(function(code) {{
      var c = String(code || "").trim().toUpperCase();
      if (!c) return;
      if (!forceRefresh && STOCK_SERIES[c] && Array.isArray(STOCK_SERIES[c].ohlc) && STOCK_SERIES[c].ohlc.length) {{
        applySeriesToOverviewRow(c);
        return;
      }}
      liveFetchQueue.push({{ code: c, force: !!forceRefresh }});
    }});
    drainLiveFetchQueue();
  }}

  function updateRefreshLiveBtnVisibility() {{
    var btn = document.getElementById("wl-refresh-live-btn");
    if (btn) btn.style.display = localWlAdded.length ? "" : "none";
  }}

  var refreshLiveBtn = document.getElementById("wl-refresh-live-btn");
  if (refreshLiveBtn) {{
    refreshLiveBtn.addEventListener("click", function() {{
      if (!localWlAdded.length) return;
      var codes = localWlAdded.map(function(it) {{ return it.code; }});
      showToast("⏳ 正在向官方 FinMind 重新抓取 " + codes.length + " 檔新增自選股 K 線與籌碼...");
      queueFetchLocalStocks(codes, true);
    }});
  }}

  function hydrateLocalWatchlistRows() {{
    if (IS_SERVER_MODE) return;
    localWlRemoved.forEach(function(c) {{ removeOverviewRowForCode(c); }});
    var toFetch = [];
    localWlAdded.forEach(function(it) {{
      ensureOverviewRowForWatchlistItem(it);
      if (it && it.code) toFetch.push(String(it.code).toUpperCase());
    }});
    updateRefreshLiveBtnVisibility();
    if (toFetch.length) queueFetchLocalStocks(toFetch, false);
  }}

  // ======================== 自選股分組編輯 / 一鍵移動 Modal（#wl-group-modal） ========================
  var wlGrpModal = document.getElementById("wl-group-modal");
  var wlGrpEditCode = null;

  function applyGroupsForCode(code, newGrps, toastMsg) {{
    var c = String(code || "").trim().toUpperCase();
    var clean = (newGrps || []).map(function(g) {{ return String(g || "").trim(); }}).filter(Boolean);
    if (!clean.length) clean = ["自選股1"];
    clean.forEach(function(g) {{
      if (DEFAULT_OWNERS.indexOf(g) < 0 && customOwners.indexOf(g) < 0) customOwners.push(g);
    }});
    wlGroupOverrides[c] = clean.slice();
    watchlist.forEach(function(it) {{
      if (String(it.code || "").toUpperCase() === c) {{ it.groups = clean.slice(); it.group = clean[0]; }}
    }});
    localWlAdded.forEach(function(it) {{
      if (String(it.code || "").toUpperCase() === c) {{ it.groups = clean.slice(); it.group = clean[0]; }}
    }});
    try {{
      localStorage.setItem(LS_WL_GROUPS_KEY, JSON.stringify(wlGroupOverrides));
      localStorage.setItem(LS_OWNERS_KEY, JSON.stringify(customOwners));
      saveLocalWlDraft();
    }} catch (err) {{}}
    var tr = document.querySelector('#overview-tbody tr[data-wl-code="' + c + '"]');
    if (tr) tr.setAttribute("data-wl-groups", "|" + clean.join("|") + "|");
    renderWlOwnerTabs();
    syncAllQuickAddButtons();
    if (IS_SERVER_MODE) {{
      fetch("/api/watchlist", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ watchlist: watchlist }})
      }}).catch(function() {{}});
    }}
    if (toastMsg) showToast(toastMsg);
  }}

  function openGroupEditModal(rawCode) {{
    if (!wlGrpModal) return;
    var c = String(rawCode || "").trim().toUpperCase();
    wlGrpEditCode = c;
    var item = watchlist.find(function(x) {{ return String(x.code || "").toUpperCase() === c; }});
    var nm = item ? (item.name || c) : c;
    var mkt = item ? (item.market || "TW") : "TW";
    var curGrps = getItemGroups(c, "");
    var owners = getAllOwners();

    var titleEl = document.getElementById("wl-grp-modal-title");
    if (titleEl) titleEl.textContent = "🏷️ 編輯自選股分組 — " + nm + " " + c + "." + mkt;

    var pillsEl = document.getElementById("wl-grp-quick-pills");
    if (pillsEl) {{
      pillsEl.innerHTML = owners.map(function(o) {{
        var isOnly = (curGrps.length === 1 && curGrps[0] === o);
        return '<button type="button" class="btn ' + (isOnly ? "primary" : "") + '" data-quick-move-grp="' + escHtml(o) + '">🏷️ 移至 ' + escHtml(o) + '</button>';
      }}).join("");
    }}
    var chkEl = document.getElementById("wl-grp-check-grid");
    if (chkEl) {{
      chkEl.innerHTML = owners.map(function(o) {{
        var ck = curGrps.indexOf(o) >= 0 ? " checked" : "";
        return '<label class="grp-check-item"><input type="checkbox" value="' + escHtml(o) + '"' + ck + '><span>' + escHtml(o) + '</span></label>';
      }}).join("");
    }}
    var inp = document.getElementById("wl-grp-new-input");
    if (inp) inp.value = "";
    wlGrpModal.classList.add("open");
  }}

  var closeWlGrpBtn = document.getElementById("close-wl-grp-btn");
  if (closeWlGrpBtn && wlGrpModal) closeWlGrpBtn.addEventListener("click", function() {{ wlGrpModal.classList.remove("open"); }});
  if (wlGrpModal) {{
    wlGrpModal.addEventListener("click", function(e) {{
      if (e.target === wlGrpModal) {{ wlGrpModal.classList.remove("open"); return; }}
      var qBtn = e.target.closest("button[data-quick-move-grp]");
      if (qBtn && wlGrpEditCode) {{
        var tgt = qBtn.getAttribute("data-quick-move-grp");
        applyGroupsForCode(wlGrpEditCode, [tgt], "✓ 已將 " + wlGrpEditCode + " 移動至「" + tgt + "」");
        wlGrpModal.classList.remove("open");
        return;
      }}
    }});
  }}
  var addCustomGrpBtn = document.getElementById("wl-grp-add-custom-btn");
  if (addCustomGrpBtn) {{
    addCustomGrpBtn.addEventListener("click", function() {{
      var inp = document.getElementById("wl-grp-new-input");
      var g = inp ? inp.value.trim() : "";
      if (!g || !wlGrpEditCode) return;
      if (DEFAULT_OWNERS.indexOf(g) < 0 && customOwners.indexOf(g) < 0) customOwners.push(g);
      var cur = getItemGroups(wlGrpEditCode, "").slice();
      if (cur.indexOf(g) < 0) cur.push(g);
      applyGroupsForCode(wlGrpEditCode, cur, "✓ 已新增並加入分組「" + g + "」");
      openGroupEditModal(wlGrpEditCode);
    }});
  }}
  var saveMultiGrpBtn = document.getElementById("wl-grp-save-btn");
  if (saveMultiGrpBtn) {{
    saveMultiGrpBtn.addEventListener("click", function() {{
      if (!wlGrpEditCode) return;
      var chkEl = document.getElementById("wl-grp-check-grid");
      var picked = [];
      if (chkEl) chkEl.querySelectorAll('input[type="checkbox"]:checked').forEach(function(cb) {{ picked.push(cb.value); }});
      if (!picked.length) {{ showToast("請至少勾選一個分組（若要移出自選請按左下角「移出自選」）。"); return; }}
      applyGroupsForCode(wlGrpEditCode, picked, "✓ 已更新 " + wlGrpEditCode + " 所屬分組：" + picked.join("、"));
      if (wlGrpModal) wlGrpModal.classList.remove("open");
    }});
  }}
  var grpJumpBtn = document.getElementById("wl-grp-jump-btn");
  if (grpJumpBtn) {{
    grpJumpBtn.addEventListener("click", function() {{
      if (!wlGrpEditCode) return;
      var code = wlGrpEditCode;
      if (wlGrpModal) wlGrpModal.classList.remove("open");
      var ovRow = document.querySelector('#overview-tbody tr[data-wl-code="' + code + '"]');
      if (ovRow) {{
        activeWlOwner = "all";
        renderWlOwnerTabs();
        ovRow.scrollIntoView({{ behavior: "smooth", block: "center" }});
        ovRow.classList.add("wl-row-flash");
        setTimeout(function() {{ ovRow.classList.remove("wl-row-flash"); }}, 1800);
      }}
    }});
  }}
  var grpRemBtn = document.getElementById("wl-grp-remove-btn");
  if (grpRemBtn) {{
    grpRemBtn.addEventListener("click", function() {{
      if (!wlGrpEditCode) return;
      var code = wlGrpEditCode;
      if (wlGrpModal) wlGrpModal.classList.remove("open");
      removeStockFromWatchlist(code);
    }});
  }}
  document.addEventListener("keydown", function(e) {{
    if (e.key === "Escape" && wlGrpModal && wlGrpModal.classList.contains("open")) wlGrpModal.classList.remove("open");
  }});

  document.getElementById("wl-reconcile-btn").addEventListener("click", function() {{
    var notes = [];
    watchlist = watchlist.map(function(it) {{
      var hit = lookupLocalDir(it.code);
      if (hit && (it.name !== hit.name || it.market !== hit.market)) {{
        notes.push(it.code + "→" + hit.name + "(" + hit.market + ")");
        return Object.assign({{}}, it, {{ name: hit.name, market: hit.market }});
      }}
      return it;
    }});
    renderWlTable();
    if (IS_SERVER_MODE) {{
      fetch("/api/watchlist/reconcile", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ watchlist: watchlist }})
      }}).then(function(r) {{ return r.json(); }}).then(function(res) {{
        if (res.ok) {{
          watchlist = res.watchlist;
          renderWlTable();
          var allN = (res.notes && res.notes.length) ? res.notes : notes;
          showWlStatus(allN.length ? ("✓ 已自動校正：" + allN.join("；")) : "✓ 全部代號、簡稱與市場別皆正確！", "ok");
        }}
      }});
    }} else {{
      showWlStatus(notes.length ? ("✓ 已離線校正：" + notes.join("；") + "（記得按匯出覆寫 watchlist.yaml）") : "✓ 全部代號、簡稱與市場別皆正確！", "ok");
    }}
  }});

  document.addEventListener("click", function(e) {{
    var openPf = e.target.closest("[data-open-pf]");
    if (openPf) {{ openPfModal(); return; }}
    var retryBtn = e.target.closest("button[data-retry-live]");
    if (retryBtn) {{
      var rc = retryBtn.getAttribute("data-retry-live");
      retryBtn.textContent = "⏳抓取中";
      queueFetchLocalStocks([rc], true);
      return;
    }}
    var editGrpBtn = e.target.closest("button.wl-edit-grp-btn[data-code]");
    if (editGrpBtn) {{
      openGroupEditModal(editGrpBtn.getAttribute("data-code"));
      return;
    }}
    var remRowBtn = e.target.closest("button.wl-row-remove-btn[data-code], button.local-wl-del-btn[data-del-wl-code]");
    if (remRowBtn) {{
      var dc = remRowBtn.getAttribute("data-code") || remRowBtn.getAttribute("data-del-wl-code");
      removeStockFromWatchlist(dc);
      return;
    }}
    var b = e.target.closest("button.quick-add-btn");
    if (!b) return;
    var code = String(b.getAttribute("data-code") || "").trim().toUpperCase();
    var name = b.getAttribute("data-name") || code;
    var market = b.getAttribute("data-market") || "TW";
    var existing = watchlist.find(function(x) {{ return String(x.code || "").toUpperCase() === code; }});
    if (existing) {{
      openGroupEditModal(code);
      return;
    }}
    var targetGrp = (activeWlOwner && activeWlOwner !== "all") ? activeWlOwner : (DEFAULT_OWNERS[0] || "自選股1");
    if (DEFAULT_OWNERS.indexOf(targetGrp) < 0 && customOwners.indexOf(targetGrp) < 0) customOwners.push(targetGrp);
    var newItem = {{ code: code, name: name, market: market, en_keywords: "", group: targetGrp, groups: [targetGrp], is_local_added: !IS_SERVER_MODE }};
    watchlist.push(newItem);
    wlGroupOverrides[code] = [targetGrp];
    if (!IS_SERVER_MODE) {{
      localWlRemoved = localWlRemoved.filter(function(c) {{ return c !== code; }});
      if (!INITIAL_WATCHLIST.some(function(x) {{ return normCodeJs(x.code) === code; }})) {{
        localWlAdded = localWlAdded.filter(function(x) {{ return normCodeJs(x.code) !== code; }});
        localWlAdded.push({{ code: code, name: name, market: market, en_keywords: "", group: targetGrp, groups: [targetGrp] }});
      }}
      persistAllWatchlistState();
    }}
    ensureOverviewRowForWatchlistItem(newItem);
    renderWlOwnerTabs();
    syncAllQuickAddButtons();
    updateRefreshLiveBtnVisibility();
    if (!STOCK_SERIES[code]) queueFetchLocalStocks([code], false);
    if (IS_SERVER_MODE) {{
      fetch("/api/watchlist", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ watchlist: watchlist }})
      }}).then(function(r) {{ return r.json(); }}).then(function(res) {{
        if (res.ok) {{ showToast("✓ 已加入「" + targetGrp + "」並寫入設定檔：" + code + " " + name); }}
      }});
    }} else {{
      showToast("✓ 已加入「" + targetGrp + "」：" + code + " " + name + "，正在即時抓取 K 線 / MACD 與法人籌碼！");
    }}
  }});

  var wlCopyBtn = document.getElementById("wl-copy-yaml-btn");
  if (wlCopyBtn) {{
    wlCopyBtn.addEventListener("click", function() {{
      var yml = wlToYaml(watchlist);
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(yml).then(function() {{
          showWlStatus("✓ 已複製完整 watchlist.yaml（共 " + watchlist.length + " 檔）！請點右側「☁️ 去 GitHub 更新雲端清單 ↗」貼上並提交。", "ok");
          showToast("已複製完整 watchlist.yaml（" + watchlist.length + " 檔）");
        }}).catch(function() {{
          downloadFile("watchlist.yaml", yml, "text/yaml;charset=utf-8");
          showWlStatus("瀏覽器不允許直接複製，已改為下載 watchlist.yaml。", "ok");
        }});
      }} else {{
        downloadFile("watchlist.yaml", yml, "text/yaml;charset=utf-8");
        showWlStatus("已匯出 watchlist.yaml。", "ok");
      }}
    }});
  }}

  var wlExportJsonBtn = document.getElementById("wl-export-json-btn");
  if (wlExportJsonBtn) {{
    wlExportJsonBtn.addEventListener("click", function() {{
      var snap = {{
        format: "tw_stock_radar_watchlist_backup_v2",
        exported_at: new Date().toISOString(),
        renames: groupRenameMap,
        owners: customOwners,
        groups: wlGroupOverrides,
        added: localWlAdded,
        removed: localWlRemoved,
        order: watchlist.map(function(it) {{ return normCodeJs(it && it.code); }}).filter(Boolean),
        watchlist: watchlist.map(function(it) {{
          var gs = getEffectiveGroupsForWlItem(it);
          return {{ code: normCodeJs(it.code), name: it.name || it.code, market: it.market || "TW", en_keywords: it.en_keywords || "", group: gs[0], groups: gs }};
        }})
      }};
      var dStr = new Date().toISOString().slice(0, 10);
      downloadFile("watchlist_backup_" + dStr + ".json", JSON.stringify(snap, null, 2), "application/json;charset=utf-8");
      showWlStatus("✓ 已匯出完整備份檔 watchlist_backup_" + dStr + ".json（含全部分組、自訂更名與排序）！", "ok");
    }});
  }}
  document.getElementById("wl-export-yaml-btn").addEventListener("click", function() {{
    downloadFile("watchlist.yaml", wlToYaml(watchlist), "text/yaml;charset=utf-8");
    showWlStatus("已匯出 watchlist.yaml。", "ok");
  }});
  document.getElementById("wl-export-csv-btn").addEventListener("click", function() {{
    downloadFile("watchlist.csv", "\\uFEFF" + wlToCsv(watchlist), "text/csv;charset=utf-8");
    showWlStatus("已匯出 watchlist.csv。", "ok");
  }});

  var wlFileInput = document.getElementById("wl-import-file");
  document.getElementById("wl-import-btn").addEventListener("click", function() {{ wlFileInput.click(); }});
  wlFileInput.addEventListener("change", function() {{
    var f = wlFileInput.files && wlFileInput.files[0];
    if (!f) return;
    var reader = new FileReader();
    reader.onload = function() {{
      try {{
        var txt = String(reader.result || "").replace(/^\\uFEFF/, "").trim();
        var out = [];
        var importedRenames = null, importedOwners = null, importedGroups = null;
        if (f.name.toLowerCase().endsWith(".json") || txt.startsWith("[") || txt.startsWith("{{")) {{
          var obj = JSON.parse(txt);
          if (obj && typeof obj === "object" && !Array.isArray(obj)) {{
            if (obj.renames && typeof obj.renames === "object") importedRenames = obj.renames;
            if (Array.isArray(obj.owners)) importedOwners = obj.owners;
            if (obj.groups && typeof obj.groups === "object") importedGroups = obj.groups;
          }}
          var arr = Array.isArray(obj) ? obj : (obj.watchlist || []);
          arr.forEach(function(r) {{
            if (!r || !r.code) return;
            var c = normCodeJs(r.code);
            var gs = dedupeGroupListJs(Array.isArray(r.groups) && r.groups.length ? r.groups : [r.group || DEFAULT_OWNERS[0] || "自選股1"]);
            if (!gs.length) gs = [DEFAULT_OWNERS[0] || "自選股1"];
            out.push({{ code: c, name: String(r.name || "").trim(), market: (String(r.market || "TW").toUpperCase() === "TWO" ? "TWO" : "TW"), en_keywords: r.en_keywords || "", group: gs[0], groups: gs }});
          }});
        }} else if (f.name.toLowerCase().endsWith(".yaml") || f.name.toLowerCase().endsWith(".yml") || txt.indexOf("watchlist:") >= 0) {{
          var cur = null;
          txt.split(/\\r?\\n/).forEach(function(raw) {{
            var ln = raw.trim();
            if (!ln || ln.startsWith("#") || ln === "watchlist:") return;
            if (ln.startsWith("- ")) {{ if (cur && cur.code) out.push(cur); cur = {{ code: "", name: "", market: "TW", en_keywords: "", group: DEFAULT_OWNERS[0] || "自選股1", groups: [] }}; ln = ln.slice(2).trim(); }}
            if (cur && ln.indexOf(":") > 0) {{
              var i = ln.indexOf(":"); var k = ln.slice(0, i).trim(); var v = ln.slice(i + 1).trim();
              var vClean = v.replace(/^["']|["']$/g, "");
              if (k === "code") cur.code = normCodeJs(vClean);
              else if (k === "name") cur.name = vClean;
              else if (k === "market") cur.market = vClean.toUpperCase() === "TWO" ? "TWO" : "TW";
              else if (k === "en_keywords") cur.en_keywords = vClean;
              else if (k === "group") {{ cur.group = vClean; if (!cur.groups.length) cur.groups = [vClean]; }}
              else if (k === "groups") {{
                var inner = v.replace(/^\\[|\\]$/g, "");
                var gsY = inner.split(",").map(function(s) {{ return s.trim().replace(/^["']|["']$/g, ""); }}).filter(Boolean);
                if (gsY.length) {{ cur.groups = gsY; cur.group = gsY[0]; }}
              }}
            }}
          }});
          if (cur && cur.code) out.push(cur);
        }} else {{
          txt.split(/\\r?\\n/).forEach(function(raw, idx) {{
            var ln = raw.trim(); if (!ln || ln.startsWith("#")) return;
            if (idx === 0 && (ln.toLowerCase().indexOf("code") >= 0 || ln.indexOf("代號") >= 0)) return;
            var p = ln.split(/[,;\\t]+/).map(function(s) {{ return s.trim().replace(/^"|"$/g, ""); }});
            if (p[0]) {{
              var gsC = p[4] ? p[4].split(/[|、/]/).map(function(s) {{ return s.trim(); }}).filter(Boolean) : [DEFAULT_OWNERS[0] || "自選股1"];
              out.push({{ code: normCodeJs(p[0]), name: p[1] || "", market: (p[2] && (p[2].toUpperCase() === "TWO" || p[2] === "上櫃")) ? "TWO" : "TW", en_keywords: p[3] || "", group: gsC[0], groups: gsC }});
            }}
          }});
        }}
        if (!out.length) throw new Error("未解析出有效股票代號");
        if (importedRenames) {{
          groupRenameMap = Object.assign({{}}, groupRenameMap, importedRenames);
          DEFAULT_OWNERS = dedupeGroupListJs(["自選股1", "自選股2", "自選股3", "自選股4", "自選股5"]);
        }}
        if (importedOwners) {{
          importedOwners.forEach(function(o) {{
            var m = mapGroupNameJs(o);
            if (m && DEFAULT_OWNERS.indexOf(m) < 0 && customOwners.indexOf(m) < 0) customOwners.push(m);
          }});
        }}
        // 自動補齊官方簡稱與上市櫃別，並完整寫入 localStorage 確保刷新 F5 不遺失
        var initMap = {{}};
        INITIAL_WATCHLIST.forEach(function(it) {{ initMap[normCodeJs(it.code)] = true; }});
        var importedCodes = {{}};
        wlGroupOverrides = {{}};
        localWlAdded = [];
        watchlist = out.map(function(it) {{
          var c = normCodeJs(it.code);
          importedCodes[c] = true;
          var hit = lookupLocalDir(c);
          var rawGs = (importedGroups && importedGroups[c]) ? importedGroups[c] : (Array.isArray(it.groups) && it.groups.length ? it.groups : [it.group || DEFAULT_OWNERS[0] || "自選股1"]);
          var gs = dedupeGroupListJs(rawGs);
          if (!gs.length) gs = [DEFAULT_OWNERS[0] || "自選股1"];
          gs.forEach(function(g) {{ if (DEFAULT_OWNERS.indexOf(g) < 0 && customOwners.indexOf(g) < 0) customOwners.push(g); }});
          wlGroupOverrides[c] = gs.slice();
          var merged = Object.assign({{}}, it, {{ code: c, name: hit ? hit.name : (it.name || c), market: hit ? hit.market : (it.market || "TW"), group: gs[0], groups: gs.slice(), is_local_added: (!IS_SERVER_MODE && !initMap[c]) }});
          if (!IS_SERVER_MODE && !initMap[c]) {{
            localWlAdded.push({{ code: c, name: merged.name, market: merged.market, en_keywords: merged.en_keywords || "", group: gs[0], groups: gs.slice() }});
          }}
          return merged;
        }});
        if (!IS_SERVER_MODE) {{
          localWlRemoved = Object.keys(initMap).filter(function(c) {{ return !importedCodes[c]; }});
          localWlRemoved.forEach(function(c) {{ removeOverviewRowForCode(c); }});
          watchlist.forEach(function(it) {{ ensureOverviewRowForWatchlistItem(it); }});
          persistAllWatchlistState();
          syncOverviewOrderFromWatchlist();
          var toFetchImp = localWlAdded.map(function(it) {{ return it.code; }}).filter(function(c) {{ return !STOCK_SERIES[c]; }});
          if (toFetchImp.length) queueFetchLocalStocks(toFetchImp, false);
        }}
        renderWlTable();
        renderWlOwnerTabs();
        syncAllQuickAddButtons();
        updateRefreshLiveBtnVisibility();
        showWlStatus("✓ 已匯入並永久保存共 " + watchlist.length + " 檔（含全部分組與排序，重整 F5 不遺失）！", "ok");
      }} catch (err) {{ showWlStatus("匯入失敗：" + err.message, "warn"); }}
      wlFileInput.value = "";
    }};
    reader.readAsText(f, "utf-8");
  }});

  wlSaveBtn.addEventListener("click", function() {{
    if (IS_SERVER_MODE) {{
      fetch("/api/watchlist", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ watchlist: watchlist }})
      }}).then(function(r) {{ return r.json(); }}).then(function(res) {{
        if (res.ok) {{ watchlist = res.watchlist; renderWlTable(); showWlStatus("✓ 已校正並儲存至 config/watchlist.yaml（共 " + res.count + " 檔）！", "ok"); }}
        else showWlStatus("儲存失敗：" + (res.error || ""), "warn");
      }});
    }} else {{
      downloadFile("watchlist.yaml", wlToYaml(watchlist), "text/yaml;charset=utf-8");
      showWlStatus("已匯出 watchlist.yaml，請覆蓋至 config/watchlist.yaml。", "ok");
    }}
  }});

  // ======================== 持股紀錄與即時損益管理 ========================
  function showPfStatus(msg, tone) {{
    var el = document.getElementById("pf-status");
    el.textContent = msg;
    el.className = "status-msg show " + (tone || "ok");
  }}

  function saveLocalDraft() {{
    try {{ localStorage.setItem(LS_HOLDINGS_KEY, JSON.stringify(holdings)); }} catch (e) {{}}
  }}

  function updateDateCloseHintJs(code, market, dateStr, hintElId) {{
    var hintEl = document.getElementById(hintElId);
    if (!hintEl) return null;
    if (!code || !dateStr) {{
      hintEl.innerHTML = "";
      return null;
    }}
    var hit = lookupCloseByDateJs(code, market, dateStr);
    if (hit) {{
      hintEl.innerHTML = (hit.exact ? "該日收盤 " : ("近一日(" + esc(hit.matchedDate) + ")收盤 ")) + "<b>" + hit.price.toFixed(2) + "</b>";
    }} else {{
      hintEl.innerHTML = '<span class="dim">無該日歷史收盤（請手動輸入成交／調整價）</span>';
    }}
    return hit;
  }}

  function fmtCagrTagJs(cagrPct, holdDays) {{
    if (cagrPct !== null && cagrPct !== undefined && isFinite(cagrPct)) {{
      var capTxt = (cagrPct >= 999.9) ? ">999%" : ((cagrPct > 0 ? "+" : "") + cagrPct.toFixed(1) + "%");
      var cls = cagrPct > 0 ? "up" : (cagrPct < 0 ? "down" : "dim");
      return '<span class="' + cls + '">年化 ' + capTxt + '</span>';
    }}
    if (holdDays !== null && holdDays !== undefined && holdDays >= 0) {{
      return '<span class="dim">持有 ' + holdDays + ' 天</span>';
    }}
    return "";
  }}

  function updatePfPreview() {{
    var code = document.getElementById("pf-code").value.trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
    var market = document.getElementById("pf-market").value || "TW";
    var price = parseFloat(document.getElementById("pf-price").value);
    var shares = parseInt(document.getElementById("pf-shares").value, 10);
    var disc = parseFloat(document.getElementById("pf-disc").value);
    var buyFeeRaw = document.getElementById("pf-buyfee").value.trim();
    var secType = document.getElementById("pf-type").value;
    var divRaw = (document.getElementById("pf-form-div") ? document.getElementById("pf-form-div").value.trim() : "");
    var cashDiv = Math.max(0, parseInt(divRaw, 10) || 0);
    var sellDate = (document.getElementById("pf-form-sell-date") ? document.getElementById("pf-form-sell-date").value : "");
    var sellPriceRaw = (document.getElementById("pf-form-sell-price") ? document.getElementById("pf-form-sell-price").value.trim() : "");
    var sellPrice = parseFloat(sellPriceRaw);
    var sellFeeRaw = (document.getElementById("pf-form-sell-fee") ? document.getElementById("pf-form-sell-fee").value.trim() : "");
    var sellTaxRaw = (document.getElementById("pf-form-sell-tax") ? document.getElementById("pf-form-sell-tax").value.trim() : "");
    var box = document.getElementById("pf-live-preview");
    var badgeEl = document.getElementById("pf-form-mode-badge");
    var clearBtn = document.getElementById("pf-form-clear-sell-btn");
    var addBtn = document.getElementById("pf-add-btn");

    updateDateCloseHintJs(code, market, sellDate, "pf-form-sell-date-hint");

    var hasSellDate = !!(sellDate && sellDate.length >= 8);
    var hasSellPrice = !!(isFinite(sellPrice) && sellPrice > 0);
    var isDirectSettle = hasSellDate && hasSellPrice;
    if (clearBtn) clearBtn.style.display = (hasSellDate || hasSellPrice || sellFeeRaw !== "" || sellTaxRaw !== "") ? "" : "none";

    if (badgeEl) {{
      if (isDirectSettle) {{
        badgeEl.className = "badge warn";
        badgeEl.textContent = "📤 已實現賣出結算（以調整賣價計算）";
      }} else if (hasSellPrice) {{
        badgeEl.className = "badge accent";
        badgeEl.textContent = "🎯 目標賣價試算（儲存仍為庫存）";
      }} else {{
        badgeEl.className = "badge";
        badgeEl.textContent = "📦 庫存買進（對照最新市價）";
      }}
    }}
    if (addBtn) {{
      if (isDirectSettle) {{
        addBtn.textContent = (pfEditingIdx >= 0) ? "✓ 結算此筆並移至已實現損益" : "✓ 登錄為已實現賣出損益";
      }} else {{
        addBtn.textContent = (pfEditingIdx >= 0) ? "💾 儲存修改" : "＋ 新增持股";
      }}
    }}

    if (!price || price <= 0 || !shares || shares <= 0) {{
      var curOnly = KNOWN_PRICES[code];
      var hitOnly = lookupLocalDir(code);
      if (hitOnly || curOnly) {{
        box.textContent = "已鎖定標的：" + (hitOnly ? (hitOnly.name + " (" + hitOnly.code + "." + hitOnly.market + ")") : code) +
          (curOnly ? (" ｜ 最新市價：" + curOnly.toFixed(2)) : " ｜ 請輸入購入價格與股數進行損益試算");
      }} else {{
        box.textContent = "即時試算預覽：輸入代號、購入價格與股數後，可填入「賣出 / 目標調整價」與「賣出日期」立即精算稅後損益、除息調整與年化報酬率。";
      }}
      return;
    }}
    var isGiftChk = document.getElementById("pf-is-gift");
    var buyDate = document.getElementById("pf-date").value;
    var ev = evalLotJs({{
      code: code,
      name: document.getElementById("pf-name").value.trim() || code,
      market: market,
      security_type: secType,
      buy_date: buyDate,
      buy_price: price,
      shares: shares,
      buy_fee: buyFeeRaw === "" ? null : buyFeeRaw,
      fee_discount: isNaN(disc) ? DEFAULT_DISC : disc,
      cash_dividend: cashDiv,
      is_gift: !!(isGiftChk && isGiftChk.checked)
    }});
    var divTxt = cashDiv > 0 ? (" ＋ 已領股利 " + cashDiv.toLocaleString()) : "";
    var baseTxt = "買進金額 " + ev.buyGross.toLocaleString() + " + 買費 " + ev.buyFee.toLocaleString() +
      " = 總成本 " + ev.totalCost.toLocaleString() + (ev.isGift ? "（🎁 贈與/0現金成本）" : "") + divTxt +
      " ｜ " + (cashDiv > 0 ? "含息" : "") + "保本掛單 " + ev.breakevenTick.toFixed(2) + "（理論 " + ev.breakeven.toFixed(2) + "）";

    if (hasSellPrice) {{
      var rzSim = evalRealizedJs({{
        code: code,
        market: market,
        security_type: secType,
        buy_date: buyDate,
        sell_date: sellDate || new Date().toISOString().slice(0, 10),
        buy_price: price,
        sell_price: sellPrice,
        shares: shares,
        buy_fee: ev.buyFee,
        sell_fee: sellFeeRaw === "" ? null : Math.max(0, parseInt(sellFeeRaw, 10) || 0),
        sell_tax: sellTaxRaw === "" ? null : Math.max(0, parseInt(sellTaxRaw, 10) || 0),
        fee_discount: ev.disc,
        cash_dividend: cashDiv
      }});
      var modeTitle = isDirectSettle ? "📤 調整賣出結算價" : "🎯 目標／調整賣價";
      var holdInfo = (hasSellDate && rzSim.holdDays !== null) ? (" ｜ 持有 " + rzSim.holdDays + " 天" + (rzSim.cagrPct !== null ? (" · " + fmtCagrTagJs(rzSim.cagrPct, rzSim.holdDays)) : "")) : "";
      var refCur = (ev.curPrice && Math.abs(ev.curPrice - sellPrice) > 0.005) ? (' <span class="dim">（市價參考 ' + ev.curPrice.toFixed(2) + '）</span>') : "";
      box.innerHTML = esc(baseTxt) +
        '<br>' + modeTitle + ' <b>' + sellPrice.toFixed(2) + '</b>' + refCur +
        '（賣出總價 ' + Math.round(sellPrice * shares).toLocaleString() + ' － 賣費 ' + rzSim.sellFee.toLocaleString() + ' － 證交稅 ' + rzSim.sellTax.toLocaleString() +
        ' ＝ 淨入帳 <b>' + rzSim.netProceeds.toLocaleString() + '</b>）' + holdInfo +
        ' → 稅後淨損益 <b>' + fmtSignedHtml(rzSim.pnl, false) + ' 元 (' + fmtSignedHtml(rzSim.roi, true) + ')</b>';
    }} else if (ev.curPrice && ev.pnl !== null) {{
      box.innerHTML = esc(baseTxt) +
        " ｜ 對照市價 <b>" + ev.curPrice.toFixed(2) + "</b>（賣出費 " + ev.sellFee.toLocaleString() + " + 證交稅 " + ev.sellTax.toLocaleString() +
        "）→ 未實現淨損益 <b>" + fmtSignedHtml(ev.pnl, false) + " (" + fmtSignedHtml(ev.roi, true) + ")</b>";
    }} else {{
      box.textContent = baseTxt + " ｜ （未填調整賣價且尚未載入市價；可於上方填入調整賣價直接試算）";
    }}
  }}

  ["pf-code", "pf-market", "pf-date", "pf-price", "pf-shares", "pf-disc", "pf-buyfee", "pf-type", "pf-is-gift", "pf-form-div", "pf-form-sell-date", "pf-form-sell-price", "pf-form-sell-fee", "pf-form-sell-tax"].forEach(function(id) {{
    var el = document.getElementById(id);
    if (el) {{ el.addEventListener("input", updatePfPreview); el.addEventListener("change", updatePfPreview); }}
  }});
  (function bindPfFormQuickBtns() {{
    var bDate = document.getElementById("pf-form-use-date-px");
    var bCur = document.getElementById("pf-form-use-cur-px");
    var bBe = document.getElementById("pf-form-use-be-px");
    var bClr = document.getElementById("pf-form-clear-sell-btn");
    if (bDate) bDate.addEventListener("click", function() {{
      var c = normCodeJs(document.getElementById("pf-code").value);
      var m = document.getElementById("pf-market").value || "TW";
      var dt = document.getElementById("pf-form-sell-date").value || new Date().toISOString().slice(0, 10);
      var hit = lookupCloseByDateJs(c, m, dt);
      if (hit) {{
        document.getElementById("pf-form-sell-price").value = hit.price.toFixed(2);
        updatePfPreview();
      }} else {{
        showPfStatus("查無 " + (c || "該標的") + " 於 " + dt + " 之歷史收盤價，請直接手動輸入成交／調整價。", "warn");
      }}
    }});
    if (bCur) bCur.addEventListener("click", function() {{
      var c = normCodeJs(document.getElementById("pf-code").value);
      var px = KNOWN_PRICES[c];
      if (px && px > 0) {{
        document.getElementById("pf-form-sell-price").value = px.toFixed(2);
        updatePfPreview();
      }} else {{
        showPfStatus("尚無 " + (c || "該標的") + " 之即時市價，請手動輸入。", "warn");
      }}
    }});
    if (bBe) bBe.addEventListener("click", function() {{
      var bp = parseFloat(document.getElementById("pf-price").value);
      var sh = parseInt(document.getElementById("pf-shares").value, 10);
      if (!bp || bp <= 0 || !sh || sh <= 0) {{ showPfStatus("請先輸入購入價格與股數以計算保本價。", "warn"); return; }}
      var ev = evalLotJs({{
        code: document.getElementById("pf-code").value,
        market: document.getElementById("pf-market").value,
        security_type: document.getElementById("pf-type").value,
        buy_price: bp, shares: sh,
        buy_fee: document.getElementById("pf-buyfee").value.trim() || null,
        fee_discount: parseFloat(document.getElementById("pf-disc").value) || DEFAULT_DISC,
        cash_dividend: parseInt((document.getElementById("pf-form-div") && document.getElementById("pf-form-div").value) || "0", 10) || 0
      }});
      document.getElementById("pf-form-sell-price").value = ev.breakevenTick.toFixed(2);
      updatePfPreview();
    }});
    if (bClr) bClr.addEventListener("click", function() {{
      ["pf-form-sell-date", "pf-form-sell-price", "pf-form-sell-fee", "pf-form-sell-tax"].forEach(function(id) {{
        var el = document.getElementById(id); if (el) el.value = "";
      }});
      updatePfPreview();
    }});
  }})();

  function syncPfCodeLookup() {{
    var rawCode = document.getElementById("pf-code").value.trim();
    if (!rawCode) return;
    if (/[^0-9A-Za-z.-]/.test(rawCode)) {{
      var revPf = lookupByNameOrCodeJs(rawCode);
      if (revPf) {{
        document.getElementById("pf-code").value = revPf.code;
        document.getElementById("pf-name").value = revPf.name;
        document.getElementById("pf-market").value = revPf.market;
        if (revPf.security_type) document.getElementById("pf-type").value = revPf.security_type;
        rawCode = revPf.code;
      }}
    }}
    var code = rawCode.toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
    if (!code) return;
    if (/^00\\d+B$/i.test(code)) document.getElementById("pf-type").value = "bond_etf";
    else if (code.startsWith("00")) document.getElementById("pf-type").value = "etf";
    else document.getElementById("pf-type").value = "stock";

    lookupOfficialCode(code, function(info) {{
      document.getElementById("pf-name").value = info.name;
      document.getElementById("pf-market").value = info.market;
      if (info.security_type) document.getElementById("pf-type").value = info.security_type;
      updatePfPreview();
    }});
    fetchLiveQuoteIfNeeded(code, document.getElementById("pf-market").value, function() {{
      updatePfPreview();
      renderPfTable();
      renderMainPortfolioSection();
    }});
    updatePfPreview();
  }}
  function syncPfNameReverseLookup() {{
    var nm = document.getElementById("pf-name").value.trim();
    var curCode = document.getElementById("pf-code").value.trim();
    if (!nm) return;
    if (!curCode || !lookupLocalDir(curCode)) {{
      var rev = lookupByNameOrCodeJs(nm);
      if (rev) {{
        document.getElementById("pf-code").value = rev.code;
        document.getElementById("pf-name").value = rev.name;
        document.getElementById("pf-market").value = rev.market;
        if (rev.security_type) document.getElementById("pf-type").value = rev.security_type;
        syncPfCodeLookup();
      }}
    }}
  }}
  document.getElementById("pf-code").addEventListener("blur", syncPfCodeLookup);
  document.getElementById("pf-code").addEventListener("change", syncPfCodeLookup);
  document.getElementById("pf-name").addEventListener("blur", syncPfNameReverseLookup);
  document.getElementById("pf-name").addEventListener("change", syncPfNameReverseLookup);

  function pfToYaml(lots) {{
    if (!lots.length) return "holdings: []\\n";
    var lines = ["holdings:"];
    lots.forEach(function(l) {{
      lines.push('  - lot_id: "' + String(l.lot_id || ("L_" + Date.now())) + '"');
      if (l.owner) lines.push('    owner: "' + String(l.owner).replace(/"/g, '\\"') + '"');
      lines.push('    code: "' + String(l.code) + '"');
      lines.push('    name: "' + String(l.name || l.code).replace(/"/g, '\\"') + '"');
      lines.push('    market: "' + String(l.market || "TW") + '"');
      lines.push('    security_type: "' + String(l.security_type || "stock") + '"');
      lines.push('    buy_date: "' + String(l.buy_date) + '"');
      lines.push('    buy_price: ' + Number(l.buy_price));
      lines.push('    shares: ' + parseInt(l.shares, 10));
      if (l.buy_fee !== null && l.buy_fee !== undefined && l.buy_fee !== "") lines.push('    buy_fee: ' + parseInt(l.buy_fee, 10));
      lines.push('    fee_discount: ' + Number(l.fee_discount || DEFAULT_DISC));
      if (l.is_gift) lines.push('    is_gift: true');
      if (parseInt(l.cash_dividend, 10) > 0) lines.push('    cash_dividend: ' + parseInt(l.cash_dividend, 10));
      if (l.note) lines.push('    note: "' + String(l.note).replace(/"/g, '\\"') + '"');
    }});
    return lines.join("\\n") + "\\n";
  }}

  function pfToCsv(lots) {{
    var lines = ["lot_id,code,name,market,security_type,buy_date,buy_price,shares,buy_fee,fee_discount,is_gift,cash_dividend,note"];
    lots.forEach(function(l) {{
      lines.push([l.lot_id || "", l.code, l.name || "", l.market || "TW", l.security_type || "stock", l.buy_date, l.buy_price, l.shares, (l.buy_fee == null ? "" : l.buy_fee), l.fee_discount || DEFAULT_DISC, l.is_gift ? "true" : "false", parseInt(l.cash_dividend, 10) || 0, l.note || ""].join(","));
    }});
    return lines.join("\\n") + "\\n";
  }}

  // 同時支援匯入 holdings.yaml / .yml / .json / .csv
  function parseHoldingsFileText(text, filename) {{
    var txt = String(text || "").replace(/^\\uFEFF/, "").trim();
    if (!txt) throw new Error("檔案內容為空");
    var lower = String(filename || "").toLowerCase();
    var rawRows = [];

    if (lower.endsWith(".json") || txt.startsWith("[") || txt.startsWith("{{")) {{
      var obj = JSON.parse(txt);
      rawRows = Array.isArray(obj) ? obj : (obj.holdings || []);
    }} else if (lower.endsWith(".yaml") || lower.endsWith(".yml") || txt.indexOf("holdings:") >= 0 || txt.indexOf("- lot_id:") >= 0 || txt.indexOf("- code:") >= 0) {{
      var cur = null;
      txt.split(/\\r?\\n/).forEach(function(raw) {{
        var ln = raw.trim();
        if (!ln || ln.startsWith("#") || ln.startsWith("holdings:")) return;
        if (ln.startsWith("- ")) {{
          if (cur && cur.code) rawRows.push(cur);
          cur = {{}};
          ln = ln.slice(2).trim();
        }}
        if (cur && ln.indexOf(":") > 0) {{
          var i = ln.indexOf(":");
          var k = ln.slice(0, i).trim();
          var v = ln.slice(i + 1).trim().replace(/^["']|["']$/g, "");
          cur[k] = (v === "null" || v === "None" || v === "") ? null : v;
        }}
      }});
      if (cur && cur.code) rawRows.push(cur);
    }} else {{
      var lines = txt.split(/\\r?\\n/).filter(function(l) {{ return l.trim() && !l.trim().startsWith("#"); }});
      if (!lines.length) throw new Error("CSV 無資料");
      var headers = lines[0].split(/[,;\\t]+/).map(function(h) {{ return h.trim().replace(/^"|"$/g, ""); }});
      for (var rIdx = 1; rIdx < lines.length; rIdx++) {{
        var cols = lines[rIdx].split(/[,;\\t]+/).map(function(c) {{ return c.trim().replace(/^"|"$/g, ""); }});
        var row = {{}};
        headers.forEach(function(h, ci) {{ row[h] = cols[ci]; }});
        rawRows.push(row);
      }}
    }}

    var imported = [];
    rawRows.forEach(function(row, idx) {{
      if (!row) return;
      var code = String(row.code || row["代號"] || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
      var bp = parseFloat(String(row.buy_price || row["購入價格"] || "").replace(/,/g, ""));
      var sh = parseInt(String(row.shares || row["股數"] || "").replace(/,/g, ""), 10);
      if (!code || !bp || bp <= 0 || !sh || sh <= 0) return;
      var hit = lookupLocalDir(code);
      var rawFee = (row.buy_fee !== undefined) ? row.buy_fee : row["購入手續費"];
      var rawMkt = String(row.market || row["市場"] || "TW").toUpperCase();
      var parsedMkt = hit ? hit.market : (rawMkt === "US" ? "US" : (rawMkt === "TWO" ? "TWO" : "TW"));
      imported.push({{
        lot_id: String(row.lot_id || ("L_" + Date.now().toString(36) + idx)),
        owner: String(row.owner || row["購買者"] || "自選股1"),
        code: code,
        name: (hit ? hit.name : (row.name || row["名稱"] || code)),
        market: parsedMkt,
        security_type: row.security_type || (hit ? hit.security_type : (code.startsWith("00") ? "etf" : "stock")),
        buy_date: String(row.buy_date || row["購入日期"] || new Date().toISOString().slice(0, 10)).slice(0, 10),
        buy_price: bp,
        shares: sh,
        buy_fee: (rawFee === null || rawFee === undefined || String(rawFee).trim() === "") ? null : Math.max(0, parseInt(String(rawFee).replace(/,/g, ""), 10) || 0),
        fee_discount: (row.fee_discount !== null && row.fee_discount !== undefined && String(row.fee_discount).trim() !== "") ? parseFloat(row.fee_discount) : DEFAULT_DISC,
        is_gift: (row.is_gift === true || String(row.is_gift || row["贈與"] || "").trim().toLowerCase() === "true" || String(row.is_gift || "").trim() === "1"),
        cash_dividend: Math.max(0, parseInt(String(row.cash_dividend || row["已領股利"] || "0").replace(/,/g, ""), 10) || 0),
        note: String(row.note || row["備註"] || "")
      }});
    }});
    if (!imported.length) throw new Error("未找到有效持股列（請確認檔案內含 code / buy_price / shares）");
    return imported;
  }}

  var pfEditingIdx = -1;
  var pfSellingIdx = -1;
  var pfRzEditingIdx = -1;
  var activePfModalTab = "holdings";

  function pfBookToYaml() {{
    var out = pfToYaml(holdings);
    out += "\\nrealized_trades:\\n";
    if (!realizedTrades.length) {{
      out = out.replace(/\\nrealized_trades:\\n$/, "\\nrealized_trades: []\\n");
    }} else {{
      realizedTrades.forEach(function(t) {{
        out += '  - trade_id: "' + String(t.trade_id || ("R_" + Date.now())).replace(/"/g, '\\"') + '"\\n';
        out += '    owner: "' + String(t.owner || "自選股1").replace(/"/g, '\\"') + '"\\n';
        out += '    code: "' + String(t.code || "") + '"\\n';
        out += '    name: "' + String(t.name || t.code || "").replace(/"/g, '\\"') + '"\\n';
        out += '    market: "' + String(t.market || "TW") + '"\\n';
        out += '    security_type: "' + String(t.security_type || "stock") + '"\\n';
        out += '    buy_date: "' + String(t.buy_date || "") + '"\\n';
        out += '    sell_date: "' + String(t.sell_date || "") + '"\\n';
        out += '    buy_price: ' + Number(t.buy_price || 0) + '\\n';
        out += '    sell_price: ' + Number(t.sell_price || 0) + '\\n';
        out += '    shares: ' + parseInt(t.shares || 0, 10) + '\\n';
        if (t.buy_fee !== null && t.buy_fee !== undefined && t.buy_fee !== "") out += '    buy_fee: ' + parseInt(t.buy_fee, 10) + '\\n';
        if (t.sell_fee !== null && t.sell_fee !== undefined && t.sell_fee !== "") out += '    sell_fee: ' + parseInt(t.sell_fee, 10) + '\\n';
        if (t.sell_tax !== null && t.sell_tax !== undefined && t.sell_tax !== "") out += '    sell_tax: ' + parseInt(t.sell_tax, 10) + '\\n';
        out += '    fee_discount: ' + Number(t.fee_discount !== undefined && t.fee_discount !== null ? t.fee_discount : DEFAULT_DISC) + '\\n';
        if (parseInt(t.cash_dividend, 10) > 0) out += '    cash_dividend: ' + parseInt(t.cash_dividend, 10) + '\\n';
        if (t.note) out += '    note: "' + String(t.note).replace(/"/g, '\\"') + '"\\n';
      }});
    }}
    if (cashDividends.length) {{
      out += "\\ndividends:\\n";
      cashDividends.forEach(function(d) {{
        out += '  - div_id: "' + String(d.div_id || "").replace(/"/g, '\\"') + '"\\n';
        out += '    owner: "' + String(d.owner || "自選股1").replace(/"/g, '\\"') + '"\\n';
        out += '    code: "' + String(d.code || "") + '"\\n';
        out += '    name: "' + String(d.name || d.code || "").replace(/"/g, '\\"') + '"\\n';
        out += '    ex_date: "' + String(d.ex_date || "") + '"\\n';
        out += '    cash_per_share: ' + Number(d.cash_per_share || 0) + '\\n';
        out += '    shares: ' + parseInt(d.shares || 0, 10) + '\\n';
        out += '    total_cash: ' + parseInt(d.total_cash || 0, 10) + '\\n';
        if (d.note) out += '    note: "' + String(d.note).replace(/"/g, '\\"') + '"\\n';
      }});
    }}
    return out;
  }}

  function pfRealizedToCsv(trades) {{
    var lines = ["trade_id,owner,code,name,market,security_type,buy_date,sell_date,buy_price,sell_price,shares,total_cost,net_proceeds,fee_and_tax,cash_dividend,realized_net_pnl,realized_roi_pct,note"];
    (trades || []).forEach(function(t) {{
      var ev = evalRealizedJs(t);
      lines.push([
        t.trade_id || "", ev.owner, ev.code, ev.name, ev.market || "TW", ev.secType || "stock",
        ev.buyDate, ev.sellDate, ev.buyPrice, ev.sellPrice, ev.shares,
        ev.totalCost, ev.netProceeds, ev.feeAndTax, ev.cashDividend || 0, ev.pnl, ev.roi.toFixed(2), ev.note || ""
      ].join(","));
    }});
    return lines.join("\\n") + "\\n";
  }}

  function parsePortfolioBookFileText(text, filename) {{
    var txt = String(text || "").replace(/^\\uFEFF/, "").trim();
    if (!txt) throw new Error("檔案內容為空");
    var lower = String(filename || "").toLowerCase();
    var outLots = [];
    var outRz = [];
    var hasRzSection = false;
    if (lower.endsWith(".json") || txt.startsWith("[") || txt.startsWith("{{")) {{
      var obj = JSON.parse(txt);
      outLots = parseHoldingsFileText(txt, filename);
      if (obj && !Array.isArray(obj) && Array.isArray(obj.realized_trades)) {{
        hasRzSection = true;
        outRz = obj.realized_trades.filter(function(x) {{ return x && x.code && Number(x.sell_price) > 0; }});
      }}
      return {{ holdings: outLots, realized: outRz, hasRealized: hasRzSection }};
    }}
    if (lower.endsWith(".yaml") || lower.endsWith(".yml") || txt.indexOf("holdings:") >= 0 || txt.indexOf("realized_trades:") >= 0) {{
      var sec = "holdings";
      var rawH = [];
      var rawR = [];
      var cur = null;
      function flushCur() {{
        if (!cur || !cur.code) {{ cur = null; return; }}
        if (sec === "realized_trades") rawR.push(cur);
        else if (sec === "holdings") rawH.push(cur);
        cur = null;
      }}
      txt.split(/\\r?\\n/).forEach(function(raw) {{
        var ln = raw.trim();
        if (!ln || ln.startsWith("#")) return;
        if (/^(holdings|realized_trades|dividends):/.test(ln)) {{
          flushCur();
          sec = ln.split(":")[0].trim();
          if (sec === "realized_trades") hasRzSection = true;
          return;
        }}
        if (ln.startsWith("- ")) {{
          flushCur();
          cur = {{}};
          ln = ln.slice(2).trim();
        }}
        if (cur && ln.indexOf(":") > 0) {{
          var i = ln.indexOf(":");
          var k = ln.slice(0, i).trim();
          var v = ln.slice(i + 1).trim().replace(/^["']|["']$/g, "");
          cur[k] = (v === "null" || v === "None" || v === "") ? null : v;
        }}
      }});
      flushCur();
      if (rawH.length) {{
        outLots = parseHoldingsFileText(JSON.stringify(rawH), "tmp.json");
      }}
      rawR.forEach(function(r, idx) {{
        var c = normCodeJs(r.code || "");
        var bp = parseFloat(String(r.buy_price || "").replace(/,/g, ""));
        var sp = parseFloat(String(r.sell_price || "").replace(/,/g, ""));
        var sh = parseInt(String(r.shares || "").replace(/,/g, ""), 10);
        if (!c || !bp || bp <= 0 || !sp || sp <= 0 || !sh || sh <= 0) return;
        var hit = lookupLocalDir(c);
        var rMktRaw = String(r.market || "TW").toUpperCase();
        var rMkt = hit ? hit.market : (rMktRaw === "US" ? "US" : (rMktRaw === "TWO" ? "TWO" : "TW"));
        outRz.push({{
          trade_id: String(r.trade_id || ("R_" + Date.now().toString(36) + idx)),
          owner: String(r.owner || "自選股1"),
          code: c,
          name: hit ? hit.name : String(r.name || c),
          market: rMkt,
          security_type: r.security_type || (hit ? hit.security_type : (c.indexOf("00") === 0 ? "etf" : "stock")),
          buy_date: String(r.buy_date || "").slice(0, 10) || new Date().toISOString().slice(0, 10),
          sell_date: String(r.sell_date || "").slice(0, 10) || new Date().toISOString().slice(0, 10),
          buy_price: bp,
          sell_price: sp,
          shares: sh,
          buy_fee: (r.buy_fee === null || r.buy_fee === undefined || String(r.buy_fee).trim() === "") ? null : parseInt(r.buy_fee, 10),
          sell_fee: (r.sell_fee === null || r.sell_fee === undefined || String(r.sell_fee).trim() === "") ? null : parseInt(r.sell_fee, 10),
          sell_tax: (r.sell_tax === null || r.sell_tax === undefined || String(r.sell_tax).trim() === "") ? null : parseInt(r.sell_tax, 10),
          fee_discount: (r.fee_discount !== null && r.fee_discount !== undefined && String(r.fee_discount).trim() !== "") ? parseFloat(r.fee_discount) : DEFAULT_DISC,
          cash_dividend: Math.max(0, parseInt(String(r.cash_dividend || "0").replace(/,/g, ""), 10) || 0),
          note: String(r.note || "")
        }});
      }});
      if (!outLots.length && !outRz.length) throw new Error("未找到有效持股或已實現賣出紀錄");
      return {{ holdings: outLots, realized: outRz, hasRealized: hasRzSection }};
    }}
    return {{ holdings: parseHoldingsFileText(txt, filename), realized: [], hasRealized: false }};
  }}

  function setPfModalTab(tab) {{
    activePfModalTab = (tab === "realized") ? "realized" : "holdings";
    var tabsEl = document.getElementById("pf-modal-tabs");
    if (tabsEl) {{
      tabsEl.querySelectorAll("button[data-pf-modal-tab]").forEach(function(btn) {{
        btn.classList.toggle("primary", btn.getAttribute("data-pf-modal-tab") === activePfModalTab);
      }});
    }}
    var pH = document.getElementById("pf-modal-pane-holdings");
    var pR = document.getElementById("pf-modal-pane-realized");
    if (pH) pH.style.display = (activePfModalTab === "holdings") ? "" : "none";
    if (pR) pR.style.display = (activePfModalTab === "realized") ? "" : "none";
    if (activePfModalTab === "realized") {{
      renderPfRealizedTable();
      updatePfRzPreview();
    }}
  }}

  function renderPfModalKpiBar() {{
    var bar = document.getElementById("pf-modal-kpi-bar");
    var tH = document.getElementById("pf-tab-holdings-btn");
    var tR = document.getElementById("pf-tab-realized-btn");
    var hCost = 0, hMv = 0, hUnr = 0, pricedCost = 0;
    holdings.forEach(function(l) {{
      var ev = evalLotJs(l);
      hCost += ev.totalCost;
      if (ev.mv !== null && ev.pnl !== null) {{
        hMv += ev.mv;
        hUnr += ev.pnl;
        pricedCost += ev.totalCost;
      }}
    }});
    var rzPnl = 0, rzCost = 0, rzWin = 0;
    realizedTrades.forEach(function(t) {{
      var ev = evalRealizedJs(t);
      rzPnl += ev.pnl;
      rzCost += ev.totalCost;
      if (ev.pnl > 0) rzWin++;
    }});
    var winRateTxt = realizedTrades.length ? ("勝率 " + Math.round((rzWin / realizedTrades.length) * 100) + "% (" + rzWin + "/" + realizedTrades.length + ")") : "尚無賣出";
    var totPnl = hUnr + rzPnl;
    var totCap = pricedCost + rzCost;
    var totRet = totCap > 0 ? (totPnl / totCap) * 100 : null;
    if (tH) tH.textContent = "📦 庫存持股（" + holdings.length + " 筆 · 買進 / 賣出）";
    if (tR) tR.innerHTML = '💰 已實現賣出損益（' + realizedTrades.length + ' 筆' + (realizedTrades.length ? (' · ' + fmtSignedHtml(rzPnl, false)) : '') + '）';
    if (!bar) return;
    bar.innerHTML =
      '<div class="pf-kpi-mini"><div class="lbl">庫存成本 / 市值</div><div class="val mono">' + hCost.toLocaleString() + ' / ' + hMv.toLocaleString() + '</div></div>' +
      '<div class="pf-kpi-mini"><div class="lbl">未實現淨損益</div><div class="val mono">' + fmtSignedHtml(hUnr, false) + '</div></div>' +
      '<div class="pf-kpi-mini"><div class="lbl">已實現淨損益 · ' + winRateTxt + '</div><div class="val mono">' + fmtSignedHtml(rzPnl, false) + '</div></div>' +
      '<div class="pf-kpi-mini"><div class="lbl">帳本合計損益 / 報酬率</div><div class="val mono">' + fmtSignedHtml(totPnl, false) + (totRet !== null ? (' <span class="small">(' + fmtSignedHtml(totRet, true) + ')</span>') : '') + '</div></div>';
  }}

  function cancelSellHoldingLot() {{
    pfSellingIdx = -1;
    var panel = document.getElementById("pf-sell-panel");
    if (panel) panel.style.display = "none";
  }}

  function updatePfSellPreview() {{
    var box = document.getElementById("pf-sell-preview");
    if (!box || pfSellingIdx < 0 || !holdings[pfSellingIdx]) return;
    var lot = holdings[pfSellingIdx];
    var evLot = evalLotJs(lot);
    var sellPrice = parseFloat(document.getElementById("pf-sell-price").value);
    var sellShares = parseInt(document.getElementById("pf-sell-shares").value, 10);
    var sellFeeRaw = document.getElementById("pf-sell-fee").value.trim();
    var sellTaxRaw = document.getElementById("pf-sell-tax") ? document.getElementById("pf-sell-tax").value.trim() : "";
    var sellDivRaw = document.getElementById("pf-sell-div") ? document.getElementById("pf-sell-div").value.trim() : "";
    var sellDiv = Math.max(0, parseInt(sellDivRaw, 10) || 0);
    var sellDate = document.getElementById("pf-sell-date").value || new Date().toISOString().slice(0, 10);

    updateDateCloseHintJs(evLot.code, evLot.market, sellDate, "pf-sell-date-hint");

    if (!sellPrice || sellPrice <= 0 || !sellShares || sellShares <= 0) {{
      box.textContent = "請輸入有效賣出價格（實際或調整價）與股數（可賣上限 " + evLot.shares.toLocaleString() + " 股）。";
      return;
    }}
    if (sellShares > evLot.shares) {{
      box.innerHTML = '<span class="up">⚠️ 賣出股數 (' + sellShares.toLocaleString() + ') 超過目前庫存 (' + evLot.shares.toLocaleString() + ' 股)！</span>';
      return;
    }}
    var ratio = sellShares / Math.max(evLot.shares, 1);
    var allocBuyGross = Math.round(evLot.buyPrice * sellShares);
    var allocBuyFee = (sellShares === evLot.shares) ? evLot.buyFee : Math.round(evLot.buyFee * ratio);
    var totalCost = allocBuyGross + allocBuyFee;
    var sellGross = Math.round(sellPrice * sellShares);
    var isUs = String(evLot.market || "TW").toUpperCase() === "US";
    var sellFee = (sellFeeRaw === "") ? calcFeeJs(sellGross, evLot.disc, sellShares) : Math.max(0, parseInt(sellFeeRaw, 10) || 0);
    var sellTax = (sellTaxRaw === "") ? (isUs ? 0 : Math.floor(sellGross * calcTaxRateJs(evLot.secType))) : Math.max(0, parseInt(sellTaxRaw, 10) || 0);
    var netProceeds = sellGross - sellFee - sellTax;
    var pnl = netProceeds - totalCost + sellDiv;
    var roi = totalCost > 0 ? (pnl / totalCost) * 100 : 0;
    var remain = evLot.shares - sellShares;
    var holdDays = calcHoldingDaysJs(lot.buy_date, sellDate);
    var cagrPct = (holdDays !== null) ? calcAnnualizedRoiJs(roi, holdDays) : null;
    var holdDaysTxt = (holdDays !== null) ? (" ｜ 持有 " + holdDays + " 天" + (cagrPct !== null ? (" · " + fmtCagrTagJs(cagrPct, holdDays)) : "")) : "";
    var divNote = sellDiv > 0 ? (' ＋ 已領股利調整 <b>+' + sellDiv.toLocaleString() + '</b>') : "";
    var refCur = (evLot.curPrice && Math.abs(evLot.curPrice - sellPrice) > 0.005)
      ? (' <span class="dim">（市價參考 ' + evLot.curPrice.toFixed(2) + '，非強制套用）</span>')
      : "";
    box.innerHTML =
      '分攤買進成本 <b>' + totalCost.toLocaleString() + '</b> (含買費 ' + allocBuyFee.toLocaleString() + ')' +
      ' ｜ 賣出總價 <b>' + sellGross.toLocaleString() + '</b> (@ ' + sellPrice.toFixed(2) + ')' + refCur +
      ' ｜ 賣費 ' + sellFee.toLocaleString() + ' ＋ 證交稅 ' + sellTax.toLocaleString() +
      ' ｜ 淨入帳 <b>' + netProceeds.toLocaleString() + '</b>' + divNote + holdDaysTxt +
      '<br>👉 預估稅後已實現淨損益：<b>' + fmtSignedHtml(pnl, false) + ' 元</b>（<b>' + fmtSignedHtml(roi, true) + '</b>）' +
      (remain > 0 ? (' ｜ 賣出後剩餘庫存 <b>' + remain.toLocaleString() + ' 股</b>') : ' ｜ <span style="color:var(--accent-hi);">全數出清並結轉至已實現損益</span>');
  }}

  function startSellHoldingLot(idx) {{
    if (isNaN(idx) || !holdings[idx]) return;
    resetPfEditForm();
    pfSellingIdx = idx;
    setPfModalTab("holdings");
    var lot = holdings[idx];
    var ev = evalLotJs(lot);
    var panel = document.getElementById("pf-sell-panel");
    var hdr = document.getElementById("pf-sell-header");
    if (hdr) {{
      hdr.innerHTML = '📤 賣出結算：<b>' + esc(ev.name) + ' ' + esc(ev.code) + '.' + esc(ev.market) + '</b>' +
        ' <span class="small dim">（帳戶：' + esc(lot.owner || "自選股1") + '｜買價 ' + ev.buyPrice.toFixed(2) + '｜保本 ' + ev.breakevenTick.toFixed(2) + '｜可賣 ' + ev.shares.toLocaleString() + ' 股）</span>';
    }}
    var todayStr = new Date().toISOString().slice(0, 10);
    document.getElementById("pf-sell-date").value = todayStr;
    var dtHit = lookupCloseByDateJs(ev.code, ev.market, todayStr);
    var initPx = dtHit ? dtHit.price : ((ev.curPrice && ev.curPrice > 0) ? ev.curPrice : ev.buyPrice);
    document.getElementById("pf-sell-price").value = initPx.toFixed(2);
    document.getElementById("pf-sell-shares").value = String(ev.shares);
    document.getElementById("pf-sell-fee").value = "";
    var taxEl = document.getElementById("pf-sell-tax");
    if (taxEl) taxEl.value = "";
    var divEl = document.getElementById("pf-sell-div");
    if (divEl) divEl.value = (ev.cashDividend > 0) ? String(ev.cashDividend) : "";
    document.getElementById("pf-sell-note").value = "";
    if (panel) {{
      panel.style.display = "";
      if (panel.scrollIntoView) panel.scrollIntoView({{ behavior: "smooth", block: "nearest" }});
    }}
    renderPfTable();
    updatePfSellPreview();
    var spEl = document.getElementById("pf-sell-price");
    if (spEl && spEl.focus) {{ spEl.focus(); spEl.select(); }}
  }}

  function confirmSellHoldingLot() {{
    if (pfSellingIdx < 0 || !holdings[pfSellingIdx]) return;
    var lot = holdings[pfSellingIdx];
    var evLot = evalLotJs(lot);
    var sellDate = document.getElementById("pf-sell-date").value || new Date().toISOString().slice(0, 10);
    var sellPrice = parseFloat(document.getElementById("pf-sell-price").value);
    var sellShares = parseInt(document.getElementById("pf-sell-shares").value, 10);
    var sellFeeRaw = document.getElementById("pf-sell-fee").value.trim();
    var sellTaxRaw = document.getElementById("pf-sell-tax") ? document.getElementById("pf-sell-tax").value.trim() : "";
    var sellDivRaw = document.getElementById("pf-sell-div") ? document.getElementById("pf-sell-div").value.trim() : "";
    var sellDiv = Math.max(0, parseInt(sellDivRaw, 10) || 0);
    var sellNote = (document.getElementById("pf-sell-note").value || "").trim();
    if (!sellPrice || sellPrice <= 0) {{ showPfStatus("請輸入有效賣出價格（實際／調整價）。", "warn"); return; }}
    if (!sellShares || sellShares <= 0 || sellShares > evLot.shares) {{
      showPfStatus("賣出股數須介於 1 ～ " + evLot.shares.toLocaleString() + " 股之間。", "warn");
      return;
    }}
    var ratio = sellShares / Math.max(evLot.shares, 1);
    var allocBuyFee = (sellShares === evLot.shares) ? evLot.buyFee : Math.round(evLot.buyFee * ratio);
    var sellGross = Math.round(sellPrice * sellShares);
    var isUs = String(evLot.market || "TW").toUpperCase() === "US";
    var sellFee = (sellFeeRaw === "") ? calcFeeJs(sellGross, evLot.disc, sellShares) : Math.max(0, parseInt(sellFeeRaw, 10) || 0);
    var sellTax = (sellTaxRaw === "") ? (isUs ? 0 : Math.floor(sellGross * calcTaxRateJs(evLot.secType))) : Math.max(0, parseInt(sellTaxRaw, 10) || 0);
    var combinedNote = [lot.note || "", sellNote].filter(Boolean).join("｜");
    var rzObj = {{
      trade_id: "R_" + Date.now().toString(36),
      owner: lot.owner || DEFAULT_OWNERS[0] || "自選股1",
      code: evLot.code,
      name: evLot.name,
      market: evLot.market,
      security_type: evLot.secType,
      buy_date: String(lot.buy_date || sellDate).slice(0, 10),
      sell_date: sellDate,
      buy_price: evLot.buyPrice,
      sell_price: sellPrice,
      shares: sellShares,
      buy_fee: allocBuyFee,
      sell_fee: sellFee,
      sell_tax: sellTax,
      fee_discount: evLot.disc,
      cash_dividend: sellDiv,
      note: combinedNote || (sellShares < evLot.shares ? "部分賣出" : "全數出清")
    }};
    var rzEv = evalRealizedJs(rzObj);
    realizedTrades.unshift(rzObj);
    if (sellShares >= evLot.shares) {{
      holdings.splice(pfSellingIdx, 1);
    }} else {{
      lot.shares = evLot.shares - sellShares;
      if (lot.buy_fee !== null && lot.buy_fee !== undefined && lot.buy_fee !== "") {{
        lot.buy_fee = Math.max(0, Number(lot.buy_fee) - allocBuyFee);
      }}
      if (parseInt(lot.cash_dividend, 10) > 0 && sellDiv > 0) {{
        lot.cash_dividend = Math.max(0, parseInt(lot.cash_dividend, 10) - sellDiv);
      }}
    }}
    cancelSellHoldingLot();
    saveLocalDraft();
    saveBookDrafts();
    renderPfTable();
    renderPfRealizedTable();
    renderMainPortfolioSection();
    showPfStatus(
      "✓ 已於 " + sellDate + " 賣出 " + evLot.name + " (" + evLot.code + ") " + sellShares.toLocaleString() + " 股 @ " + sellPrice.toFixed(2) +
      "，稅後已實現淨損益 " + (rzEv.pnl >= 0 ? "+" : "") + rzEv.pnl.toLocaleString() + " 元 (" + (rzEv.roi >= 0 ? "+" : "") + rzEv.roi.toFixed(2) + "%)！",
      "ok"
    );
  }}

  function resetPfRzEditForm() {{
    pfRzEditingIdx = -1;
    var todayStr = new Date().toISOString().slice(0, 10);
    setOwnerSelectValueJs("pf-rz-owner", (activePfOwner && activePfOwner !== "all") ? activePfOwner : (DEFAULT_OWNERS[0] || "自選股1"));
    ["pf-rz-code", "pf-rz-name", "pf-rz-buy-price", "pf-rz-sell-price", "pf-rz-buy-fee", "pf-rz-sell-fee", "pf-rz-sell-tax", "pf-rz-div", "pf-rz-note"].forEach(function(id) {{
      var el = document.getElementById(id); if (el) el.value = "";
    }});
    var mEl = document.getElementById("pf-rz-market"); if (mEl) mEl.value = "TW";
    var tEl = document.getElementById("pf-rz-type"); if (tEl) tEl.value = "stock";
    var bdEl = document.getElementById("pf-rz-buy-date"); if (bdEl) bdEl.value = todayStr;
    var sdEl = document.getElementById("pf-rz-sell-date"); if (sdEl) sdEl.value = todayStr;
    var shEl = document.getElementById("pf-rz-shares"); if (shEl) shEl.value = "1000";
    var dEl = document.getElementById("pf-rz-disc"); if (dEl) dEl.value = String(DEFAULT_DISC);
    var btn = document.getElementById("pf-rz-add-btn"); if (btn) btn.textContent = "＋ 登錄已實現賣出";
    var cBtn = document.getElementById("pf-rz-cancel-edit-btn"); if (cBtn) cBtn.style.display = "none";
    updatePfRzPreview();
  }}

  function startEditRealizedTrade(idx) {{
    if (isNaN(idx) || !realizedTrades[idx]) return;
    var t = realizedTrades[idx];
    pfRzEditingIdx = idx;
    setPfModalTab("realized");
    setOwnerSelectValueJs("pf-rz-owner", t.owner || DEFAULT_OWNERS[0] || "自選股1");
    document.getElementById("pf-rz-code").value = t.code || "";
    document.getElementById("pf-rz-name").value = t.name || "";
    var mEl = document.getElementById("pf-rz-market"); if (mEl) mEl.value = t.market || "TW";
    var tEl = document.getElementById("pf-rz-type"); if (tEl) tEl.value = t.security_type || "stock";
    document.getElementById("pf-rz-buy-date").value = String(t.buy_date || "").slice(0, 10);
    document.getElementById("pf-rz-sell-date").value = String(t.sell_date || "").slice(0, 10);
    document.getElementById("pf-rz-buy-price").value = t.buy_price !== undefined ? String(t.buy_price) : "";
    document.getElementById("pf-rz-sell-price").value = t.sell_price !== undefined ? String(t.sell_price) : "";
    document.getElementById("pf-rz-shares").value = t.shares !== undefined ? String(t.shares) : "1000";
    document.getElementById("pf-rz-disc").value = (t.fee_discount !== undefined && t.fee_discount !== null) ? String(t.fee_discount) : String(DEFAULT_DISC);
    var bfEl = document.getElementById("pf-rz-buy-fee"); if (bfEl) bfEl.value = (t.buy_fee !== null && t.buy_fee !== undefined && t.buy_fee !== "") ? String(t.buy_fee) : "";
    var sfEl = document.getElementById("pf-rz-sell-fee"); if (sfEl) sfEl.value = (t.sell_fee !== null && t.sell_fee !== undefined && t.sell_fee !== "") ? String(t.sell_fee) : "";
    var stEl = document.getElementById("pf-rz-sell-tax"); if (stEl) stEl.value = (t.sell_tax !== null && t.sell_tax !== undefined && t.sell_tax !== "") ? String(t.sell_tax) : "";
    var dvEl = document.getElementById("pf-rz-div"); if (dvEl) dvEl.value = (parseInt(t.cash_dividend, 10) > 0) ? String(parseInt(t.cash_dividend, 10)) : "";
    document.getElementById("pf-rz-note").value = t.note || "";
    var btn = document.getElementById("pf-rz-add-btn"); if (btn) btn.textContent = "💾 儲存已實現修改";
    var cBtn = document.getElementById("pf-rz-cancel-edit-btn"); if (cBtn) cBtn.style.display = "";
    renderPfRealizedTable();
    updatePfRzPreview();
    showPfStatus("✏️ 正在編輯第 " + (idx + 1) + " 筆已實現賣出（" + (t.code || "") + " " + (t.name || "") + "），修改完成後請點「💾 儲存已實現修改」。", "ok");
    var spEl = document.getElementById("pf-rz-sell-price");
    if (spEl && spEl.focus) {{ spEl.focus(); spEl.select(); }}
  }}

  function renderPfRealizedTable() {{
    var tbody = document.getElementById("pf-rz-tbody");
    renderPfModalKpiBar();
    if (!tbody) return;
    if (!realizedTrades.length) {{
      tbody.innerHTML = '<tr><td colspan="10" class="dim" style="text-align:center;">尚無已實現賣出紀錄；可在「庫存持股」點選「賣出」或填入賣出日期／賣價直接結算，或於上方登錄。</td></tr>';
      return;
    }}
    tbody.innerHTML = realizedTrades.map(function(t, idx) {{
      var ev = evalRealizedJs(t);
      var holdDaysTxt = (ev.holdDays !== null) ? (" (" + ev.holdDays + "天)") : "";
      var divBadge = (ev.cashDividend > 0) ? ' <span class="badge ok" style="padding:0 4px;font-size:16px;">含息+' + ev.cashDividend.toLocaleString() + '</span>' : '';
      var cagrSub = (ev.cagrPct !== null) ? ('<div class="small">' + fmtCagrTagJs(ev.cagrPct, ev.holdDays) + '</div>') : '';
      var rowCls = (idx === pfRzEditingIdx) ? ' class="pf-editing-row"' : '';
      return '<tr' + rowCls + '>' +
        '<td class="l mono small">' + esc(ev.buyDate) + ' → ' + esc(ev.sellDate) + holdDaysTxt + '<div class="dim">' + esc(ev.owner) + '</div></td>' +
        '<td class="l"><b>' + esc(ev.name) + '</b> <span class="mono dim">' + esc(ev.code) + '.' + esc(ev.market) + '</span>' + divBadge + (ev.note ? '<div class="small dim">' + esc(ev.note) + '</div>' : '') + '</td>' +
        '<td class="mono">' + ev.shares.toLocaleString() + '</td>' +
        '<td class="mono">' + ev.buyPrice.toFixed(2) + ' → <b>' + ev.sellPrice.toFixed(2) + '</b></td>' +
        '<td class="mono">' + ev.totalCost.toLocaleString() + '</td>' +
        '<td class="mono">' + ev.netProceeds.toLocaleString() + '</td>' +
        '<td class="mono dim" title="買費 ' + ev.buyFee + ' + 賣費 ' + ev.sellFee + ' + 稅 ' + ev.sellTax + '">' + ev.feeAndTax.toLocaleString() + '</td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.pnl, false) + '</b></td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.roi, true) + '</b>' + cagrSub + '</td>' +
        '<td style="white-space:nowrap;"><button type="button" class="btn wl-sort-btn" data-pf-rz-edit="' + idx + '" title="編輯此筆已實現賣出日期、調整價與稅費">編輯</button> <button type="button" class="btn danger wl-sort-btn" data-pf-rz-del="' + idx + '">移除</button></td>' +
        '</tr>';
    }}).join("");
  }}

  function updatePfRzPreview() {{
    var box = document.getElementById("pf-rz-preview");
    if (!box) return;
    var code = normCodeJs(document.getElementById("pf-rz-code").value || "");
    var mkt = document.getElementById("pf-rz-market") ? document.getElementById("pf-rz-market").value : "TW";
    var bd = document.getElementById("pf-rz-buy-date").value || "";
    var sd = document.getElementById("pf-rz-sell-date").value || "";
    var bp = parseFloat(document.getElementById("pf-rz-buy-price").value);
    var sp = parseFloat(document.getElementById("pf-rz-sell-price").value);
    var sh = parseInt(document.getElementById("pf-rz-shares").value, 10);
    var disc = parseFloat(document.getElementById("pf-rz-disc").value);
    var secType = document.getElementById("pf-rz-type").value;
    var bfRaw = document.getElementById("pf-rz-buy-fee") ? document.getElementById("pf-rz-buy-fee").value.trim() : "";
    var sfRaw = document.getElementById("pf-rz-sell-fee") ? document.getElementById("pf-rz-sell-fee").value.trim() : "";
    var stRaw = document.getElementById("pf-rz-sell-tax") ? document.getElementById("pf-rz-sell-tax").value.trim() : "";
    var dvRaw = document.getElementById("pf-rz-div") ? document.getElementById("pf-rz-div").value.trim() : "";

    updateDateCloseHintJs(code, mkt, sd, "pf-rz-sell-date-hint");

    if (!bp || bp <= 0 || !sp || sp <= 0 || !sh || sh <= 0) {{
      box.textContent = "輸入買進價、賣出調整價與股數後，即時精算雙邊手續費、證交稅、含息調整、持有天數與年化報酬率（CAGR）。";
      return;
    }}
    var ev = evalRealizedJs({{
      code: code,
      market: mkt,
      security_type: secType,
      buy_date: bd,
      sell_date: sd,
      buy_price: bp,
      sell_price: sp,
      shares: sh,
      buy_fee: bfRaw === "" ? null : Math.max(0, parseInt(bfRaw, 10) || 0),
      sell_fee: sfRaw === "" ? null : Math.max(0, parseInt(sfRaw, 10) || 0),
      sell_tax: stRaw === "" ? null : Math.max(0, parseInt(stRaw, 10) || 0),
      fee_discount: isNaN(disc) ? DEFAULT_DISC : disc,
      cash_dividend: Math.max(0, parseInt(dvRaw, 10) || 0)
    }});
    var divTxt = ev.cashDividend > 0 ? (' ＋ 股利 <b>+' + ev.cashDividend.toLocaleString() + '</b>') : '';
    var holdTxt = (ev.holdDays !== null) ? (' ｜ 持有 ' + ev.holdDays + ' 天' + (ev.cagrPct !== null ? (' · ' + fmtCagrTagJs(ev.cagrPct, ev.holdDays)) : '')) : '';
    box.innerHTML =
      '買進總成本 <b>' + ev.totalCost.toLocaleString() + '</b> (買費 ' + ev.buyFee.toLocaleString() + ') ｜ 賣出淨入帳 <b>' + ev.netProceeds.toLocaleString() + '</b>' +
      ' (賣費 ' + ev.sellFee.toLocaleString() + ' + 稅 ' + ev.sellTax.toLocaleString() + ')' + divTxt + holdTxt +
      '<br>👉 稅後已實現淨損益：<b>' + fmtSignedHtml(ev.pnl, false) + ' 元</b>（<b>' + fmtSignedHtml(ev.roi, true) + '</b>）';
  }}

  function resetPfEditForm() {{
    pfEditingIdx = -1;
    setOwnerSelectValueJs("pf-owner", (activePfOwner && activePfOwner !== "all") ? activePfOwner : (DEFAULT_OWNERS[0] || "自選股1"));
    document.getElementById("pf-code").value = "";
    document.getElementById("pf-name").value = "";
    document.getElementById("pf-market").value = "TW";
    document.getElementById("pf-type").value = "stock";
    document.getElementById("pf-date").value = new Date().toISOString().slice(0, 10);
    document.getElementById("pf-price").value = "";
    document.getElementById("pf-shares").value = "1000";
    document.getElementById("pf-disc").value = String(DEFAULT_DISC);
    document.getElementById("pf-buyfee").value = "";
    document.getElementById("pf-note").value = "";
    ["pf-form-div", "pf-form-sell-date", "pf-form-sell-price", "pf-form-sell-fee", "pf-form-sell-tax"].forEach(function(id) {{
      var el = document.getElementById(id); if (el) el.value = "";
    }});
    var isGiftEl = document.getElementById("pf-is-gift");
    if (isGiftEl) isGiftEl.checked = false;
    var addBtn = document.getElementById("pf-add-btn");
    if (addBtn) addBtn.textContent = "＋ 新增持股";
    var cancelBtn = document.getElementById("pf-cancel-edit-btn");
    if (cancelBtn) cancelBtn.style.display = "none";
    updatePfPreview();
  }}

  function startEditHoldingLot(idx) {{
    if (isNaN(idx) || !holdings[idx]) return;
    var l = holdings[idx];
    pfEditingIdx = idx;
    setOwnerSelectValueJs("pf-owner", l.owner || DEFAULT_OWNERS[0] || "自選股1");
    document.getElementById("pf-code").value = l.code || "";
    document.getElementById("pf-name").value = l.name || "";
    document.getElementById("pf-market").value = l.market || "TW";
    document.getElementById("pf-type").value = l.security_type || "stock";
    document.getElementById("pf-date").value = (l.buy_date || "").slice(0, 10);
    document.getElementById("pf-price").value = l.buy_price !== undefined ? String(l.buy_price) : "";
    document.getElementById("pf-shares").value = l.shares !== undefined ? String(l.shares) : "1000";
    document.getElementById("pf-disc").value = (l.fee_discount !== undefined && l.fee_discount !== null) ? String(l.fee_discount) : String(DEFAULT_DISC);
    document.getElementById("pf-buyfee").value = (l.buy_fee !== null && l.buy_fee !== undefined && l.buy_fee !== "") ? String(l.buy_fee) : "";
    var fDiv = document.getElementById("pf-form-div");
    if (fDiv) fDiv.value = (parseInt(l.cash_dividend, 10) > 0) ? String(parseInt(l.cash_dividend, 10)) : "";
    ["pf-form-sell-date", "pf-form-sell-price", "pf-form-sell-fee", "pf-form-sell-tax"].forEach(function(id) {{
      var el = document.getElementById(id); if (el) el.value = "";
    }});
    document.getElementById("pf-note").value = l.note || "";
    var isGiftEl = document.getElementById("pf-is-gift");
    if (isGiftEl) isGiftEl.checked = !!l.is_gift;
    var addBtn = document.getElementById("pf-add-btn");
    if (addBtn) addBtn.textContent = "💾 儲存修改";
    var cancelBtn = document.getElementById("pf-cancel-edit-btn");
    if (cancelBtn) cancelBtn.style.display = "";
    renderPfTable();
    updatePfPreview();
    showPfStatus("✏️ 正在編輯第 " + (idx + 1) + " 筆持股（" + (l.code || "") + " " + (l.name || "") + "），修改完成後請點「💾 儲存修改」（或填入賣出日期＋調整價直接結算）。", "ok");
    var codeEl = document.getElementById("pf-price");
    if (codeEl && codeEl.focus) codeEl.focus();
  }}

  function renderPfTable() {{
    var tbody = document.getElementById("pf-tbody");
    renderPfModalKpiBar();
    if (!holdings.length) {{
      tbody.innerHTML = '<tr><td colspan="10" class="dim" style="text-align:center;">尚無庫存持股紀錄（已結清的交易請見上方「💰 已實現賣出損益」分頁）</td></tr>';
      return;
    }}
    tbody.innerHTML = holdings.map(function(l, idx) {{
      var ev = evalLotJs(l);
      var exitTxt = (ev.sellFee !== null && ev.sellTax !== null)
        ? ((ev.sellFee + ev.sellTax).toLocaleString() + '<div class="small dim">' + ev.sellFee + '+' + ev.sellTax + '</div>')
        : '<span class="dim">–</span>';
      var giftTag = ev.isGift ? ' <span class="badge sig-gold" style="padding:0 4px;font-size:16px;">🎁贈與</span>' : '';
      var divTag = (ev.cashDividend > 0) ? ' <span class="badge ok" style="padding:0 4px;font-size:16px;">含息+' + ev.cashDividend.toLocaleString() + '</span>' : '';
      var rowCls = (idx === pfSellingIdx) ? ' class="pf-selling-row"' : ((idx === pfEditingIdx) ? ' class="pf-editing-row"' : '');
      return '<tr' + rowCls + '>' +
        '<td class="l mono">' + esc(l.buy_date) + (l.owner ? '<div class="small dim">' + esc(l.owner) + '</div>' : '') + '</td>' +
        '<td class="l"><b>' + esc(ev.name) + '</b> <span class="mono dim">' + esc(ev.code) + '.' + esc(ev.market) + '</span>' + giftTag + divTag + '</td>' +
        '<td class="mono">' + ev.shares.toLocaleString() + '</td>' +
        '<td class="mono">' + ev.buyPrice.toFixed(2) + '<div class="small dim" title="理論兩平 ' + ev.breakeven.toFixed(2) + '">保本 ' + ev.breakevenTick.toFixed(2) + '</div></td>' +
        '<td class="mono">' + ev.buyFee.toLocaleString() + '<div class="small dim">' + (ev.isAutoFee ? '自動' : '實付') + '</div></td>' +
        '<td class="mono"><b>' + (ev.curPrice ? ev.curPrice.toFixed(2) : '<span class="dim">待查</span>') + '</b></td>' +
        '<td class="mono dim">' + exitTxt + '</td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.pnl, false) + '</b></td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.roi, true) + '</b></td>' +
        '<td style="white-space:nowrap;"><button type="button" class="btn sell-btn wl-sort-btn" data-pf-sell="' + idx + '" title="賣出此筆持股並結算已實現損益（支援調整賣價、部分或全數賣出）">賣出</button> <button type="button" class="btn wl-sort-btn" data-pf-edit="' + idx + '" title="編輯此筆持股紀錄">編輯</button> <button type="button" class="btn danger wl-sort-btn" data-pf-del="' + idx + '">移除</button></td>' +
        '</tr>';
    }}).join("");
  }}

  var pfModal = document.getElementById("pf-modal");
  function openPfModal(sellLotIdxOpt, editRzIdxOpt) {{
    normalizeLotNames(holdings);
    syncGroupDatalist();
    resetPfEditForm();
    resetPfRzEditForm();
    cancelSellHoldingLot();
    setPfModalTab("holdings");
    renderPfTable();
    renderPfRealizedTable();
    updatePfPreview();
    pfModal.classList.add("open");
    if (typeof sellLotIdxOpt === "number" && sellLotIdxOpt >= 0 && holdings[sellLotIdxOpt]) {{
      startSellHoldingLot(sellLotIdxOpt);
    }} else if (typeof editRzIdxOpt === "number" && editRzIdxOpt >= 0 && realizedTrades[editRzIdxOpt]) {{
      startEditRealizedTrade(editRzIdxOpt);
    }}
    holdings.forEach(function(l) {{
      if (!KNOWN_PRICES[l.code]) {{
        fetchLiveQuoteIfNeeded(l.code, l.market, function() {{ renderPfTable(); renderMainPortfolioSection(); }});
      }}
    }});
  }}
  document.getElementById("open-pf-btn").addEventListener("click", function() {{ openPfModal(); }});
  document.getElementById("close-pf-btn").addEventListener("click", function() {{ resetPfEditForm(); resetPfRzEditForm(); cancelSellHoldingLot(); pfModal.classList.remove("open"); }});
  pfModal.addEventListener("click", function(e) {{ if (e.target === pfModal) {{ resetPfEditForm(); resetPfRzEditForm(); cancelSellHoldingLot(); pfModal.classList.remove("open"); }} }});
  var pfCancelEditBtn = document.getElementById("pf-cancel-edit-btn");
  if (pfCancelEditBtn) {{
    pfCancelEditBtn.addEventListener("click", function() {{
      resetPfEditForm();
      renderPfTable();
      showPfStatus("已取消編輯。", "warn");
    }});
  }}

  document.getElementById("pf-add-btn").addEventListener("click", function() {{
    var ownEl = document.getElementById("pf-owner");
    var rawOwn = (ownEl && ownEl.value.trim() && ownEl.value !== "__CUSTOM__") ? ownEl.value.trim() : "";
    var owner = rawOwn || (DEFAULT_OWNERS[0] || "自選股1");
    var rawPfCode = document.getElementById("pf-code").value.trim();
    var code = rawPfCode.toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
    var name = document.getElementById("pf-name").value.trim();
    var market = document.getElementById("pf-market").value;
    var secType = document.getElementById("pf-type").value;
    if (!/^[0-9A-Z.-]{{1,10}}$/.test(code)) {{
      var revLot = lookupByNameOrCodeJs(name || rawPfCode);
      if (revLot) {{
        code = revLot.code;
        name = revLot.name;
        market = revLot.market || market;
        if (revLot.security_type) secType = revLot.security_type;
        document.getElementById("pf-code").value = code;
        document.getElementById("pf-name").value = name;
        document.getElementById("pf-market").value = market;
      }}
    }}
    var buyDate = document.getElementById("pf-date").value;
    var buyPrice = parseFloat(document.getElementById("pf-price").value);
    var shares = parseInt(document.getElementById("pf-shares").value, 10);
    var disc = parseFloat(document.getElementById("pf-disc").value);
    var buyFeeRaw = document.getElementById("pf-buyfee").value.trim();
    var divRaw = document.getElementById("pf-form-div") ? document.getElementById("pf-form-div").value.trim() : "";
    var cashDiv = Math.max(0, parseInt(divRaw, 10) || 0);
    var formSellDate = document.getElementById("pf-form-sell-date") ? document.getElementById("pf-form-sell-date").value : "";
    var formSellPrice = parseFloat(document.getElementById("pf-form-sell-price") ? document.getElementById("pf-form-sell-price").value : "");
    var formSellFeeRaw = document.getElementById("pf-form-sell-fee") ? document.getElementById("pf-form-sell-fee").value.trim() : "";
    var formSellTaxRaw = document.getElementById("pf-form-sell-tax") ? document.getElementById("pf-form-sell-tax").value.trim() : "";
    var note = document.getElementById("pf-note").value.trim();
    var isGiftEl = document.getElementById("pf-is-gift");
    var isGift = !!(isGiftEl && isGiftEl.checked);

    if (!/^[0-9A-Z.-]{{1,10}}$/.test(code)) {{ showPfStatus("請輸入有效股票代號（台股如 2330 或美股如 TSM、NVDA）", "warn"); return; }}
    if (!buyDate) {{ showPfStatus("請選擇購入日期", "warn"); return; }}
    if (!buyPrice || buyPrice <= 0) {{ showPfStatus("請輸入有效購入價格", "warn"); return; }}
    if (!shares || shares <= 0) {{ showPfStatus("請輸入有效股數（1張=1000股）", "warn"); return; }}

    var hit = lookupLocalDir(code);
    if (hit) {{
      name = hit.name;
      market = hit.market;
    }}

    var isEdit = (pfEditingIdx >= 0 && pfEditingIdx < holdings.length);

    // 若同時填寫了「賣出日期」與「賣出調整價」，直接結算並登錄為已實現賣出損益！
    if (formSellDate && isFinite(formSellPrice) && formSellPrice > 0) {{
      var rzObj = {{
        trade_id: "R_" + Date.now().toString(36),
        owner: owner,
        code: code,
        name: name || code,
        market: market,
        security_type: secType,
        buy_date: buyDate,
        sell_date: formSellDate,
        buy_price: buyPrice,
        sell_price: formSellPrice,
        shares: shares,
        buy_fee: buyFeeRaw === "" ? null : Math.max(0, parseInt(buyFeeRaw, 10) || 0),
        sell_fee: formSellFeeRaw === "" ? null : Math.max(0, parseInt(formSellFeeRaw, 10) || 0),
        sell_tax: formSellTaxRaw === "" ? null : Math.max(0, parseInt(formSellTaxRaw, 10) || 0),
        fee_discount: isNaN(disc) ? DEFAULT_DISC : disc,
        cash_dividend: cashDiv,
        note: note || "直接結算"
      }};
      var rzEv = evalRealizedJs(rzObj);
      realizedTrades.unshift(rzObj);
      if (isEdit) holdings.splice(pfEditingIdx, 1);
      saveLocalDraft();
      saveBookDrafts();
      resetPfEditForm();
      renderPfTable();
      renderPfRealizedTable();
      renderMainPortfolioSection();
      showPfStatus(
        "✓ 已於 " + formSellDate + " 以調整價 " + formSellPrice.toFixed(2) + " 結算 " + (name || code) + " (" + code + ")，稅後已實現淨損益 " +
        (rzEv.pnl >= 0 ? "+" : "") + rzEv.pnl.toLocaleString() + " 元 (" + (rzEv.roi >= 0 ? "+" : "") + rzEv.roi.toFixed(2) + "%)！",
        "ok"
      );
      return;
    }}

    var lotObj = {{
      lot_id: isEdit ? (holdings[pfEditingIdx].lot_id || ("L_" + Date.now().toString(36))) : ("L_" + Date.now().toString(36)),
      owner: owner,
      code: code,
      name: name || code,
      market: market,
      security_type: secType,
      buy_date: buyDate,
      buy_price: buyPrice,
      shares: shares,
      buy_fee: buyFeeRaw === "" ? null : Math.max(0, parseInt(buyFeeRaw, 10) || 0),
      fee_discount: isNaN(disc) ? DEFAULT_DISC : disc,
      is_gift: isGift,
      cash_dividend: cashDiv,
      note: note
    }};
    if (isEdit) {{
      holdings[pfEditingIdx] = lotObj;
    }} else {{
      holdings.push(lotObj);
    }}
    saveLocalDraft();
    resetPfEditForm();
    renderPfTable();
    renderMainPortfolioSection();
    updatePfPreview();
    fetchLiveQuoteIfNeeded(code, market, function() {{ renderPfTable(); renderMainPortfolioSection(); }});
    showPfStatus(
      isEdit
        ? ("✓ 已更新持股紀錄：" + (name || code) + " (" + code + ") 並即時重算損益與保本掛單！")
        : ("✓ 已新增 " + (name || code) + " (" + code + ") 並立即更新損益！請按「儲存」寫入 config/holdings.yaml。"),
      "ok"
    );
  }});

  document.getElementById("pf-tbody").addEventListener("click", function(e) {{
    var sellBtn = e.target.closest("button[data-pf-sell]");
    if (sellBtn) {{
      var sIdx = parseInt(sellBtn.getAttribute("data-pf-sell"), 10);
      if (!isNaN(sIdx)) startSellHoldingLot(sIdx);
      return;
    }}
    var editBtn = e.target.closest("button[data-pf-edit]");
    if (editBtn) {{
      cancelSellHoldingLot();
      var eIdx = parseInt(editBtn.getAttribute("data-pf-edit"), 10);
      if (!isNaN(eIdx)) startEditHoldingLot(eIdx);
      return;
    }}
    var b = e.target.closest("button[data-pf-del]");
    if (!b) return;
    var idx = parseInt(b.getAttribute("data-pf-del"), 10);
    if (!isNaN(idx)) {{
      holdings.splice(idx, 1);
      if (pfEditingIdx === idx) resetPfEditForm();
      else if (pfEditingIdx > idx) pfEditingIdx--;
      if (pfSellingIdx === idx) cancelSellHoldingLot();
      else if (pfSellingIdx > idx) pfSellingIdx--;
      saveLocalDraft();
      renderPfTable();
      renderMainPortfolioSection();
      showPfStatus("已移除該筆持股並同步更新損益表（按「儲存」寫入檔案）。", "warn");
    }}
  }});

  var pfModalTabsEl = document.getElementById("pf-modal-tabs");
  if (pfModalTabsEl) {{
    pfModalTabsEl.addEventListener("click", function(e) {{
      var b = e.target.closest("button[data-pf-modal-tab]");
      if (!b) return;
      setPfModalTab(b.getAttribute("data-pf-modal-tab"));
    }});
  }}
  ["pf-sell-date", "pf-sell-price", "pf-sell-shares", "pf-sell-fee", "pf-sell-tax", "pf-sell-div"].forEach(function(id) {{
    var el = document.getElementById(id);
    if (el) {{ el.addEventListener("input", updatePfSellPreview); el.addEventListener("change", updatePfSellPreview); }}
  }});
  (function bindPfSellQuickBtns() {{
    var bDate = document.getElementById("pf-sell-use-date-px");
    var bCur = document.getElementById("pf-sell-use-cur-px");
    var bBe = document.getElementById("pf-sell-use-be-px");
    if (bDate) bDate.addEventListener("click", function() {{
      if (pfSellingIdx < 0 || !holdings[pfSellingIdx]) return;
      var ev = evalLotJs(holdings[pfSellingIdx]);
      var dt = document.getElementById("pf-sell-date").value || new Date().toISOString().slice(0, 10);
      var hit = lookupCloseByDateJs(ev.code, ev.market, dt);
      if (hit) {{
        document.getElementById("pf-sell-price").value = hit.price.toFixed(2);
        updatePfSellPreview();
      }} else {{
        showPfStatus("查無 " + ev.code + " 於 " + dt + " 之歷史收盤價，請手動輸入賣出價。", "warn");
      }}
    }});
    if (bCur) bCur.addEventListener("click", function() {{
      if (pfSellingIdx < 0 || !holdings[pfSellingIdx]) return;
      var ev = evalLotJs(holdings[pfSellingIdx]);
      if (ev.curPrice && ev.curPrice > 0) {{
        document.getElementById("pf-sell-price").value = ev.curPrice.toFixed(2);
        updatePfSellPreview();
      }} else {{
        showPfStatus("此標的尚未載入即時市價，請手動輸入。", "warn");
      }}
    }});
    if (bBe) bBe.addEventListener("click", function() {{
      if (pfSellingIdx < 0 || !holdings[pfSellingIdx]) return;
      var ev = evalLotJs(holdings[pfSellingIdx]);
      document.getElementById("pf-sell-price").value = ev.breakevenTick.toFixed(2);
      updatePfSellPreview();
    }});
  }})();
  var pfSellAllBtn = document.getElementById("pf-sell-all-btn");
  if (pfSellAllBtn) {{
    pfSellAllBtn.addEventListener("click", function() {{
      if (pfSellingIdx < 0 || !holdings[pfSellingIdx]) return;
      document.getElementById("pf-sell-shares").value = String(holdings[pfSellingIdx].shares || 0);
      updatePfSellPreview();
    }});
  }}
  var pfSellHalfBtn = document.getElementById("pf-sell-half-btn");
  if (pfSellHalfBtn) {{
    pfSellHalfBtn.addEventListener("click", function() {{
      if (pfSellingIdx < 0 || !holdings[pfSellingIdx]) return;
      var sh = parseInt(holdings[pfSellingIdx].shares || 0, 10);
      var half = sh >= 2000 ? (Math.floor(sh / 2000) * 1000) : Math.max(1, Math.floor(sh / 2));
      document.getElementById("pf-sell-shares").value = String(half);
      updatePfSellPreview();
    }});
  }}
  var pfCancelSellBtn = document.getElementById("pf-cancel-sell-btn");
  if (pfCancelSellBtn) {{
    pfCancelSellBtn.addEventListener("click", function() {{
      cancelSellHoldingLot();
      renderPfTable();
      showPfStatus("已取消賣出結算。", "warn");
    }});
  }}
  var pfConfirmSellBtn = document.getElementById("pf-confirm-sell-btn");
  if (pfConfirmSellBtn) pfConfirmSellBtn.addEventListener("click", confirmSellHoldingLot);

  ["pf-rz-code", "pf-rz-market", "pf-rz-buy-date", "pf-rz-sell-date", "pf-rz-buy-price", "pf-rz-sell-price", "pf-rz-shares", "pf-rz-disc", "pf-rz-type", "pf-rz-buy-fee", "pf-rz-sell-fee", "pf-rz-sell-tax", "pf-rz-div"].forEach(function(id) {{
    var el = document.getElementById(id);
    if (el) {{
      el.addEventListener("input", updatePfRzPreview);
      el.addEventListener("change", updatePfRzPreview);
    }}
  }});
  (function bindPfRzQuickBtns() {{
    var bDate = document.getElementById("pf-rz-use-date-px");
    var bCur = document.getElementById("pf-rz-use-cur-px");
    var bCan = document.getElementById("pf-rz-cancel-edit-btn");
    if (bDate) bDate.addEventListener("click", function() {{
      var c = normCodeJs(document.getElementById("pf-rz-code").value || "");
      var m = document.getElementById("pf-rz-market") ? document.getElementById("pf-rz-market").value : "TW";
      var dt = document.getElementById("pf-rz-sell-date").value || new Date().toISOString().slice(0, 10);
      var hit = lookupCloseByDateJs(c, m, dt);
      if (hit) {{
        document.getElementById("pf-rz-sell-price").value = hit.price.toFixed(2);
        updatePfRzPreview();
      }} else {{
        showPfStatus("查無 " + (c || "該標的") + " 於 " + dt + " 之歷史收盤價，請手動輸入成交／調整價。", "warn");
      }}
    }});
    if (bCur) bCur.addEventListener("click", function() {{
      var c = normCodeJs(document.getElementById("pf-rz-code").value || "");
      var px = KNOWN_PRICES[c];
      if (px && px > 0) {{
        document.getElementById("pf-rz-sell-price").value = px.toFixed(2);
        updatePfRzPreview();
      }} else {{
        showPfStatus("尚無 " + (c || "該標的") + " 之最新市價，請手動輸入。", "warn");
      }}
    }});
    if (bCan) bCan.addEventListener("click", function() {{
      resetPfRzEditForm();
      renderPfRealizedTable();
      showPfStatus("已取消編輯已實現紀錄。", "warn");
    }});
  }})();
  var pfRzCodeEl = document.getElementById("pf-rz-code");
  var pfRzNameEl = document.getElementById("pf-rz-name");
  if (pfRzCodeEl) {{
    pfRzCodeEl.addEventListener("blur", function() {{
      var c = normCodeJs(pfRzCodeEl.value);
      var hit = lookupLocalDir(c) || lookupByNameOrCodeJs(pfRzCodeEl.value);
      if (hit) {{
        pfRzCodeEl.value = hit.code;
        if (pfRzNameEl) pfRzNameEl.value = hit.name;
        var mEl = document.getElementById("pf-rz-market");
        if (mEl && hit.market) mEl.value = hit.market;
        var tEl = document.getElementById("pf-rz-type");
        if (tEl && hit.security_type) tEl.value = hit.security_type;
      }}
      updatePfRzPreview();
    }});
  }}
  if (pfRzNameEl) {{
    pfRzNameEl.addEventListener("blur", function() {{
      if (pfRzCodeEl && lookupLocalDir(pfRzCodeEl.value)) return;
      var hit = lookupByNameOrCodeJs(pfRzNameEl.value);
      if (hit) {{
        if (pfRzCodeEl) pfRzCodeEl.value = hit.code;
        pfRzNameEl.value = hit.name;
        var mEl = document.getElementById("pf-rz-market");
        if (mEl && hit.market) mEl.value = hit.market;
        var tEl = document.getElementById("pf-rz-type");
        if (tEl && hit.security_type) tEl.value = hit.security_type;
        updatePfRzPreview();
      }}
    }});
  }}
  var pfRzAddBtn = document.getElementById("pf-rz-add-btn");
  if (pfRzAddBtn) {{
    pfRzAddBtn.addEventListener("click", function() {{
      var rzOwnRaw = document.getElementById("pf-rz-owner").value || "";
      var owner = ((rzOwnRaw && rzOwnRaw !== "__CUSTOM__") ? rzOwnRaw : (DEFAULT_OWNERS[0] || "自選股1")).trim();
      var rawC = (document.getElementById("pf-rz-code").value || "").trim();
      var rawN = (document.getElementById("pf-rz-name").value || "").trim();
      var code = normCodeJs(rawC);
      var hit = lookupLocalDir(code);
      if (!hit && !/^[0-9A-Z.-]{{1,10}}$/.test(code)) {{
        hit = lookupByNameOrCodeJs(rawN || rawC);
        if (hit) code = hit.code;
      }}
      var name = hit ? hit.name : (rawN || code);
      var market = (document.getElementById("pf-rz-market") ? document.getElementById("pf-rz-market").value : "") || (hit ? hit.market : "TW");
      var secType = document.getElementById("pf-rz-type").value || (hit ? hit.security_type : "stock");
      var bd = document.getElementById("pf-rz-buy-date").value || new Date().toISOString().slice(0, 10);
      var sd = document.getElementById("pf-rz-sell-date").value || new Date().toISOString().slice(0, 10);
      var bp = parseFloat(document.getElementById("pf-rz-buy-price").value);
      var sp = parseFloat(document.getElementById("pf-rz-sell-price").value);
      var sh = parseInt(document.getElementById("pf-rz-shares").value, 10);
      var disc = parseFloat(document.getElementById("pf-rz-disc").value);
      var bfRaw = document.getElementById("pf-rz-buy-fee") ? document.getElementById("pf-rz-buy-fee").value.trim() : "";
      var sfRaw = document.getElementById("pf-rz-sell-fee") ? document.getElementById("pf-rz-sell-fee").value.trim() : "";
      var stRaw = document.getElementById("pf-rz-sell-tax") ? document.getElementById("pf-rz-sell-tax").value.trim() : "";
      var dvRaw = document.getElementById("pf-rz-div") ? document.getElementById("pf-rz-div").value.trim() : "";
      var note = (document.getElementById("pf-rz-note").value || "").trim();
      if (!code || !bp || bp <= 0 || !sp || sp <= 0 || !sh || sh <= 0) {{
        showPfStatus("請填寫完整代號、買進價、賣出調整價與股數。", "warn");
        return;
      }}
      var isRzEdit = (pfRzEditingIdx >= 0 && pfRzEditingIdx < realizedTrades.length);
      var rzObj = {{
        trade_id: isRzEdit ? (realizedTrades[pfRzEditingIdx].trade_id || ("R_" + Date.now().toString(36))) : ("R_" + Date.now().toString(36)),
        owner: owner, code: code, name: name, market: market, security_type: secType,
        buy_date: bd, sell_date: sd, buy_price: bp, sell_price: sp, shares: sh,
        buy_fee: bfRaw === "" ? null : Math.max(0, parseInt(bfRaw, 10) || 0),
        sell_fee: sfRaw === "" ? null : Math.max(0, parseInt(sfRaw, 10) || 0),
        sell_tax: stRaw === "" ? null : Math.max(0, parseInt(stRaw, 10) || 0),
        fee_discount: isNaN(disc) ? DEFAULT_DISC : disc,
        cash_dividend: Math.max(0, parseInt(dvRaw, 10) || 0),
        note: note
      }};
      var ev = evalRealizedJs(rzObj);
      if (isRzEdit) {{
        realizedTrades[pfRzEditingIdx] = rzObj;
      }} else {{
        realizedTrades.unshift(rzObj);
      }}
      saveBookDrafts();
      resetPfRzEditForm();
      renderPfRealizedTable();
      renderMainPortfolioSection();
      showPfStatus(
        (isRzEdit ? "✓ 已更新已實現賣出：" : "✓ 已登錄已實現賣出：") + name + " (" + code + ") @ " + sp.toFixed(2) +
        "，稅後淨損益 " + (ev.pnl >= 0 ? "+" : "") + ev.pnl.toLocaleString() + " 元 (" + (ev.roi >= 0 ? "+" : "") + ev.roi.toFixed(2) + "%)！",
        "ok"
      );
    }});
  }}
  var pfRzTbodyEl = document.getElementById("pf-rz-tbody");
  if (pfRzTbodyEl) {{
    pfRzTbodyEl.addEventListener("click", function(e) {{
      var editBtn = e.target.closest("button[data-pf-rz-edit]");
      if (editBtn) {{
        var eIdx = parseInt(editBtn.getAttribute("data-pf-rz-edit"), 10);
        if (!isNaN(eIdx)) startEditRealizedTrade(eIdx);
        return;
      }}
      var b = e.target.closest("button[data-pf-rz-del]");
      if (!b) return;
      var idx = parseInt(b.getAttribute("data-pf-rz-del"), 10);
      if (!isNaN(idx) && realizedTrades[idx]) {{
        realizedTrades.splice(idx, 1);
        if (pfRzEditingIdx === idx) resetPfRzEditForm();
        else if (pfRzEditingIdx > idx) pfRzEditingIdx--;
        saveBookDrafts();
        renderPfRealizedTable();
        renderMainPortfolioSection();
        showPfStatus("已移除該筆已實現賣出紀錄並同步重算總損益。", "warn");
      }}
    }});
  }}

  document.getElementById("pf-export-yaml-btn").addEventListener("click", function() {{
    downloadFile("holdings.yaml", pfBookToYaml(), "text/yaml;charset=utf-8");
    showPfStatus("已匯出完整 holdings.yaml（含庫存持股、已實現賣出損益與配息）。", "ok");
  }});
  document.getElementById("pf-export-csv-btn").addEventListener("click", function() {{
    if (activePfModalTab === "realized") {{
      downloadFile("realized_trades.csv", "\\uFEFF" + pfRealizedToCsv(realizedTrades), "text/csv;charset=utf-8");
      showPfStatus("已匯出 realized_trades.csv（已實現賣出損益明細）。", "ok");
    }} else {{
      downloadFile("holdings.csv", "\\uFEFF" + pfToCsv(holdings), "text/csv;charset=utf-8");
      showPfStatus("已匯出 holdings.csv。", "ok");
    }}
  }});

  var pfImport = document.getElementById("pf-import-file");
  document.getElementById("pf-import-btn").addEventListener("click", function() {{ pfImport.click(); }});
  pfImport.addEventListener("change", function() {{
    var f = pfImport.files && pfImport.files[0];
    if (!f) return;
    var reader = new FileReader();
    reader.onload = function() {{
      try {{
        var parsedBook = parsePortfolioBookFileText(reader.result, f.name);
        holdings = parsedBook.holdings;
        if (parsedBook.hasRealized) realizedTrades = parsedBook.realized;
        saveLocalDraft();
        saveBookDrafts();
        renderPfTable();
        renderPfRealizedTable();
        renderMainPortfolioSection();
        holdings.forEach(function(l) {{
          if (!KNOWN_PRICES[l.code]) fetchLiveQuoteIfNeeded(l.code, l.market, function() {{ renderPfTable(); renderMainPortfolioSection(); }});
        }});
        showPfStatus("✓ 成功匯入 " + holdings.length + " 筆持股" + (parsedBook.hasRealized ? (" ＋ " + realizedTrades.length + " 筆已實現賣出") : "") + "！", "ok");
      }} catch (err) {{ showPfStatus("匯入失敗：" + err.message, "warn"); }}
      pfImport.value = "";
    }};
    reader.readAsText(f, "utf-8");
  }});

  pfSaveBtn.addEventListener("click", function() {{
    saveLocalDraft();
    saveBookDrafts();
    if (IS_SERVER_MODE) {{
      fetch("/api/holdings", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ holdings: holdings, realized_trades: realizedTrades, dividends: cashDividends }})
      }}).then(function(r) {{ return r.json(); }}).then(function(res) {{
        if (res.ok) {{
          holdings = res.holdings || holdings;
          if (Array.isArray(res.realized_trades)) realizedTrades = res.realized_trades;
          normalizeLotNames(holdings);
          renderPfTable();
          renderPfRealizedTable();
          renderMainPortfolioSection();
          showPfStatus("✓ 已寫入 config/holdings.yaml（" + holdings.length + " 筆庫存 ＋ " + realizedTrades.length + " 筆已實現賣出）！", "ok");
        }} else showPfStatus("儲存失敗：" + (res.error || ""), "warn");
      }});
    }} else {{
      downloadFile("holdings.yaml", pfBookToYaml(), "text/yaml;charset=utf-8");
      showPfStatus("已匯出完整 holdings.yaml（同時已暫存於本機瀏覽器），請覆蓋至 config/holdings.yaml。", "ok");
    }}
  }});

  // 持股與分組草稿於檔案結尾完成所有事件與 M5 擴充初始化後，由 renderWlOwnerTabs() / renderPortfolioBook() 統一渲染

  function triggerScan(useAi) {{
    if (!IS_SERVER_MODE) return;
    modeBadge.textContent = useAi ? "Strata 掃描中（請稍候）..." : "快速純量化＋全市場績優股＋持股損益重算中...";
    modeBadge.className = "badge warn";
    fetch("/api/scan", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ use_ai: useAi }})
    }}).then(function(r) {{ return r.json(); }}).then(function(res) {{
      if (!res.ok) {{ modeBadge.textContent = "掃描啟動失敗：" + (res.error || ""); modeBadge.className = "badge bad"; return; }}
      var timer = setInterval(function() {{
        fetch("/api/scan/status").then(function(r) {{ return r.json(); }}).then(function(st) {{
          if (!st.running) {{
            clearInterval(timer);
            if (st.last_error) {{ modeBadge.textContent = "掃描錯誤：" + st.last_error; modeBadge.className = "badge bad"; }}
            else window.location.reload();
          }}
        }}).catch(function() {{ clearInterval(timer); }});
      }}, 2500);
    }});
  }}
  rescanFastBtn.addEventListener("click", function() {{ triggerScan(false); }});
  rescanAiBtn.addEventListener("click", function() {{ triggerScan(true); }});

  // === Phase 6：多購買者跨分組自選股切換（自選股1~5+自訂，同股可同時屬於多個分組）===
  // （DEFAULT_OWNERS / customOwners / wlGroupOverrides / activeWlOwner / activePfOwner 已於頂端完成安全初始化）

  function getItemGroups(code, fallbackAttr) {{
    var c = String(code || "").trim().toUpperCase();
    var ov = wlGroupOverrides[c] || wlGroupOverrides[code];
    if (Array.isArray(ov) && ov.length) return dedupeGroupListJs(ov);
    if (typeof ov === "string" && ov.trim()) return dedupeGroupListJs([ov.trim()]);
    if (fallbackAttr) {{
      var arr = String(fallbackAttr).split("|").map(function(s) {{ return s.trim(); }}).filter(Boolean);
      if (arr.length) return dedupeGroupListJs(arr);
    }}
    var it = watchlist.find(function(x) {{ return String(x.code || "").toUpperCase() === c; }});
    if (it) {{
      if (Array.isArray(it.groups) && it.groups.length) return dedupeGroupListJs(it.groups);
      if (it.group && String(it.group).trim()) return dedupeGroupListJs([String(it.group).trim()]);
    }}
    return [DEFAULT_OWNERS[0] || "自選股1"];
  }}

  function getAllOwners() {{
    var list = DEFAULT_OWNERS.slice();
    function add(o) {{
      var s = String(o || "").trim();
      if (s && list.indexOf(s) < 0) list.push(s);
    }}
    customOwners.forEach(add);
    watchlist.forEach(function(it) {{
      var gs = Array.isArray(it.groups) && it.groups.length ? it.groups : [it.group || "自選股1"];
      gs.forEach(add);
    }});
    holdings.forEach(function(l) {{ add(l.owner); }});
    realizedTrades.forEach(function(t) {{ add(t.owner); }});
    cashDividends.forEach(function(d) {{ add(d.owner); }});
    return list;
  }}

  var ovSafetyOnly = false;
  function rowPassesSafetyValves(tr) {{
    if (!tr) return false;
    var code = String(tr.getAttribute("data-wl-code") || "").toUpperCase();
    var pack = (STOCK_SERIES && STOCK_SERIES[code]) ? STOCK_SERIES[code] : null;
    var cand = (typeof findMarketRowByCode === "function") ? findMarketRowByCode(code) : null;
    var tfInfo = (typeof getActiveTfInfo === "function") ? getActiveTfInfo() : {{ key: "1m", bars: 22 }};
    var m = (pack && pack.tf && pack.tf[tfInfo.key]) ? pack.tf[tfInfo.key] : null;
    var sc = (m && m.score !== null && m.score !== undefined) ? Number(m.score) : ((pack && pack.score !== null && pack.score !== undefined) ? Number(pack.score) : null);
    var rr = (m && m.rr !== null && m.rr !== undefined) ? Number(m.rr) : null;
    var riskLvl = (m && m.risk_level) || (pack && pack.risk_level) || "medium";
    var tags = (pack && Array.isArray(pack.sig_tags)) ? pack.sig_tags : [];
    var hasEsc = tags.some(function(t) {{ return t && t.key === "3esc"; }});
    var hasChWeak = tags.some(function(t) {{ return t && t.key === "chweak"; }});
    if (sc === null || sc < 60 || rr === null || rr < 1.5 || riskLvl === "high" || hasEsc || hasChWeak) return false;
    var volNow = (pack && Number(pack.vol_lots)) || 0;
    var volMa5 = (pack && Number(pack.vol_ma5_lots)) || 0;
    if (!volMa5 && pack && Array.isArray(pack.vols) && pack.vols.length) {{
      var vs = pack.vols.slice(-5);
      var s = 0; vs.forEach(function(v) {{ s += Number(v) || 0; }});
      volMa5 = s / vs.length;
    }}
    var effVol = Math.max(volNow, volMa5);
    var closeP = (pack && Number(pack.close)) || (cand && Number(cand.p)) || 0;
    var estTm = (cand && Number(cand.tm) > 0) ? Number(cand.tm) : (effVol > 0 && closeP > 0 ? (effVol * closeP) / 1000.0 : 0);
    return (estTm >= 500 || effVol >= 5000);
  }}

  function applyWatchlistGroupOverrides() {{
    var visRank = 0;
    var tbody = document.getElementById("overview-tbody");
    var oldEmpty = document.getElementById("ov-safety-empty-row");
    if (oldEmpty && oldEmpty.parentNode) oldEmpty.parentNode.removeChild(oldEmpty);
    document.querySelectorAll("#overview-tbody tr[data-wl-code]").forEach(function(tr) {{
      if (tr.getAttribute("data-wl-removed") === "1") {{ tr.style.display = "none"; return; }}
      var code = tr.getAttribute("data-wl-code");
      var grps = getItemGroups(code, tr.getAttribute("data-wl-groups"));
      tr.setAttribute("data-wl-groups", "|" + grps.join("|") + "|");
      var editBtn = tr.querySelector("button.wl-edit-grp-btn");
      if (editBtn) {{
        editBtn.setAttribute("title", "目前分組：" + grps.join("、") + "（點擊編輯或移動所屬自選分組）");
      }}
      var show = (activeWlOwner === "all" || grps.indexOf(activeWlOwner) >= 0);
      if (show && ovSafetyOnly) show = rowPassesSafetyValves(tr);
      tr.style.display = show ? "" : "none";
      if (show) {{
        visRank++;
        tr.classList.toggle("wl-row-pinned", isWlCodePinnedJs(code));
        var rTd = tr.querySelector("td.tf-rank");
        if (rTd) rTd.innerHTML = renderWlRankCellHtml(code, visRank);
      }}
    }});
    updateWlPinStatusBtn();
    if (ovSafetyOnly && visRank === 0 && tbody) {{
      var emptyTr = document.createElement("tr");
      emptyTr.id = "ov-safety-empty-row";
      emptyTr.innerHTML = '<td colspan="14" class="l" style="padding:14px;color:var(--warn);">🛡️ <b>嚴選安全閥開啟中</b>：目前自選分組中<b>尚無同時符合三道硬性條件</b>（綜合分 ≥ 60 ＋ 風報比 ≥ 1.5x ＋ 日成交額 ≥ 5 億或 ≥ 5,000 張，且非高風險/三逃/籌弱）之標的，建議耐心保留現金等待拉回！</td>';
      tbody.appendChild(emptyTr);
    }}
    document.querySelectorAll("#details article.stock-card[data-wl-code]").forEach(function(card) {{
      var code = card.getAttribute("data-wl-code");
      if (localWlRemoved.indexOf(String(code || "").toUpperCase()) >= 0) {{ card.style.display = "none"; return; }}
      var grps = getItemGroups(code, card.getAttribute("data-wl-groups"));
      card.setAttribute("data-wl-groups", "|" + grps.join("|") + "|");
      card.style.display = (activeWlOwner === "all" || grps.indexOf(activeWlOwner) >= 0) ? "" : "none";
    }});
    return visRank;
  }}

  var ovSafetyBtn = document.getElementById("ov-safety-filter-btn");
  if (ovSafetyBtn) {{
    ovSafetyBtn.addEventListener("click", function() {{
      ovSafetyOnly = !ovSafetyOnly;
      ovSafetyBtn.classList.toggle("primary", ovSafetyOnly);
      ovSafetyBtn.textContent = ovSafetyOnly ? "🛡️安全閥✓" : "🛡️安全閥";
      var cnt = applyWatchlistGroupOverrides();
      if (ovSafetyOnly) {{
        if (cnt > 0) showToast("🛡️ 嚴選安全閥：篩出 " + cnt + " 檔符合「綜合分≥60＋風報≥1.5x＋機構流動性」之標的");
        else showToast("🛡️ 目前尚無同時通過三道安全閥之標的，建議耐心等待拉回");
      }} else {{
        showToast("已解除安全閥過濾，恢復顯示全部自選股");
      }}
    }});
  }}

  function renderWlOwnerTabs() {{
    var host = document.getElementById("wl-owner-tabs");
    if (!host) return;
    var owners = getAllOwners();
    var activeRows = Array.prototype.slice.call(document.querySelectorAll("#overview-tbody tr[data-wl-code]")).filter(function(tr) {{
      return tr.getAttribute("data-wl-removed") !== "1";
    }});
    var totalRows = activeRows.length;
    var html = '<button type="button" class="btn ' + (activeWlOwner === "all" ? "primary" : "") + '" data-wl-owner="all">📋 全部 (' + totalRows + ')</button>';
    owners.forEach(function(o) {{
      var cnt = 0;
      activeRows.forEach(function(tr) {{
        var code = tr.getAttribute("data-wl-code");
        var grps = getItemGroups(code, tr.getAttribute("data-wl-groups"));
        if (grps.indexOf(o) >= 0) cnt++;
      }});
      html += '<button type="button" class="btn ' + (activeWlOwner === o ? "primary" : "") + '" data-wl-owner="' + escHtml(o) + '" title="點擊篩選；點右側 ✏️ 可自由更名">🏷️ ' + escHtml(o) + ' (' + cnt + ')<span class="wl-tab-rename-ic" data-wl-owner-rename="' + escHtml(o) + '" title="自由更名「' + escHtml(o) + '」">✏️</span></button>';
    }});
    html += '<button type="button" class="btn" id="wl-add-owner-btn">＋ 新增分組</button>';
    html += '<button type="button" class="btn primary" id="wl-assign-btn">⚡ 批次加入／分組</button>';
    if (localWlRemoved.length) {{
      html += '<button type="button" class="btn" id="wl-restore-default-btn" title="一鍵還原原本雲端預設清單中曾被移除的標的">↩️ 還原預設 (' + localWlRemoved.length + ')</button>';
    }}
    host.innerHTML = html;
    applyWatchlistGroupOverrides();
  }}

  // ======================== 智慧批次解析（代號 / 股名 / 貼上表格自動過濾價格與漲跌幅） ========================
  var NAME_TO_CODE_ENTRIES = null;
  function getNameToCodeEntries() {{
    if (NAME_TO_CODE_ENTRIES) return NAME_TO_CODE_ENTRIES;
    var map = {{}};
    function reg(name, code, market) {{
      var n = String(name || "").replace(/\\s+/g, "").trim();
      var c = String(code || "").trim().toUpperCase();
      if (!n || n.length < 2 || !c) return;
      if (!map[n]) map[n] = {{ code: c, name: String(name || "").trim(), market: market || "TW" }};
    }}
    Object.keys(SECURITY_DIRECTORY || {{}}).forEach(function(c) {{
      var rec = SECURITY_DIRECTORY[c];
      if (Array.isArray(rec) && rec[0]) reg(rec[0], c, rec[1] || "TW");
    }});
    (ALL_MARKET_CANDIDATES || []).forEach(function(r) {{
      if (r && r.c && r.n) reg(r.n, r.c, r.m || "TW");
    }});
    (INITIAL_WATCHLIST || []).forEach(function(it) {{
      if (it && it.code && it.name) reg(it.name, it.code, it.market || "TW");
    }});
    NAME_TO_CODE_ENTRIES = Object.keys(map).sort(function(a, b) {{ return b.length - a.length; }}).map(function(k) {{
      return {{ key: k, code: map[k].code, name: map[k].name, market: map[k].market }};
    }});
    return NAME_TO_CODE_ENTRIES;
  }}

  function resolveBatchCodeMeta(code, hintName) {{
    var c = String(code || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
    var dir = lookupLocalDir(c);
    var cand = findMarketRowByCode(c);
    var init = INITIAL_WATCHLIST.find(function(x) {{ return String(x.code || "").toUpperCase() === c; }});
    var name = (dir && dir.name) || (cand && cand.n) || (init && init.name) || (hintName && hintName.trim()) || c;
    var market = (dir && dir.market) || (cand && cand.m) || (init && init.market) || "TW";
    var inWl = watchlist.some(function(x) {{ return String(x.code || "").toUpperCase() === c; }});
    var wasRemoved = localWlRemoved.indexOf(c) >= 0;
    return {{ code: c, name: name, market: market, inWl: inWl, wasRemoved: wasRemoved, known: !!(dir || cand || init) }};
  }}

  function parseSmartStockInput(rawText) {{
    var txt = String(rawText || "");
    if (!txt.trim()) return [];
    var seen = {{}};
    var results = [];
    function pushItem(code, hintName) {{
      var c = String(code || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
      if (!/^(?:00\\d{{2,4}}[A-Z]?|[1-9]\\d{{3}})$/.test(c)) return;
      if (seen[c]) return;
      seen[c] = true;
      results.push(resolveBatchCodeMeta(c, hintName));
    }}

    var lines = txt.split(/\\r?\\n/);
    var nameEntries = getNameToCodeEntries();

    lines.forEach(function(rawLine) {{
      var ln = rawLine.trim();
      if (!ln) return;
      // 跳過純表格分隔線或純標題列
      if (/^[\\|\\-\\s:=]+$/.test(ln)) return;
      if (/^(股票代號|代號|證券代號)/.test(ln.replace(/^\\|/, "").trim())) return;

      // 1) 偵測是否為「表格單列」（開頭就是股票/ETF 代號，後面跟著名稱或成交價/漲跌幅，如「2454  聯發科  3680  -0.67%」）
      var cleanTbl = ln.replace(/^\\|+/, "").trim();
      var leadM = cleanTbl.match(/^(00\\d{{2,4}}[A-Z]?|[1-9]\\d{{3}})(?:\\.TWO?|\\b)(.*)$/i);
      var looksLikeTableRow = false;
      if (leadM) {{
        var rest = (leadM[2] || "").replace(/^[\\s\\|,;\\t]+/, "");
        // 若該列含 %、小數價格、Tab 分隔、Markdown | 分隔，或代號後方緊接中文字（如「2454 聯發科 3680」），視為單一標的列，避免把 3680/2180/1125 股價誤判成股票代號！
        if (/%|\\t|\\||\\d+\\.\\d+|[\\u4e00-\\u9fff]/.test(rest)) {{
          // 例外：若是「2330 台積電、2317 鴻海」多檔並排（同一行出現 2 個以上「代號+空白+中文」），則改用並排解析
          var multiPairMatches = cleanTbl.match(/(?:00\\d{{2,4}}[A-Z]?|[1-9]\\d{{3}})\\s*[\\u4e00-\\u9fff]/gi);
          if (!multiPairMatches || multiPairMatches.length <= 1) {{
            looksLikeTableRow = true;
            var colParts = rest.split(/\\t|\\|/);
            var namePart = "";
            if (colParts.length >= 2) {{
              namePart = colParts[0].trim();
            }} else {{
              var nmM = rest.match(/^([^\\d\\t\\|]+?(?:\\s*(?:TOP50|MAG7\\+|S&P500|50|AI[^\\s\\d]*))?)(?=\\s+[+-]?\\d|$)/i);
              namePart = (nmM && nmM[1]) ? nmM[1].trim() : rest.replace(/[+-]?\\d+(?:\\.\\d+)?%?/g, " ").trim();
            }}
            pushItem(leadM[1], namePart);
          }}
        }}
      }}
      if (looksLikeTableRow) return;

      // 2) 多檔並排代號解析（先剔除帶小數點的價格、百分比、帶「元/張/億」的數字）
      var stripped = ln
        .replace(/[+-]?\\d+\\.\\d+%?/g, " ")
        .replace(/[+-]?\\d+(?:,\\d+)*\\s*(?:%|元|張|股|億|萬|百萬)/g, " ");
      var codeRe = /(?:^|[\\s,，、;；\\/|(\\[【])(00\\d{{2,4}}[A-Z]?|[1-9]\\d{{3}})(?:\\.TWO?)?(?=$|[\\s,，、;；\\/|)\\]】\\u4e00-\\u9fff])/gi;
      var m;
      while ((m = codeRe.exec(stripped)) !== null) {{
        var rawC = m[1].toUpperCase();
        // 避免把年份 (2024~2027) 當成代號
        if (rawC === "2024" || rawC === "2025" || rawC === "2026" || rawC === "2027") continue;
        pushItem(rawC, "");
      }}

      // 3) 若該行有中文字，用官方股名反向查表（支援直接貼「台積電、鴻海、廣運、華邦電」！）
      var compact = ln.replace(/\\s+/g, "");
      if (/[\\u4e00-\\u9fff]{{2,}}/.test(compact)) {{
        var workTxt = compact;
        for (var ni = 0; ni < nameEntries.length; ni++) {{
          var ent = nameEntries[ni];
          if (workTxt.indexOf(ent.key) >= 0) {{
            pushItem(ent.code, ent.name);
            workTxt = workTxt.split(ent.key).join(" ");
            if (!/[\\u4e00-\\u9fff]{{2,}}/.test(workTxt)) break;
          }}
        }}
      }}
    }});
    return results;
  }}

  var wbModalEl = document.getElementById("wl-batch-modal");
  var wbRawInput = document.getElementById("wb-raw-input");
  var wbParsedCache = [];

  function renderBatchPreview() {{
    var listEl = document.getElementById("wb-preview-list");
    var sumEl = document.getElementById("wb-preview-summary");
    var btnEl = document.getElementById("wb-confirm-btn");
    if (!listEl || !wbRawInput) return;
    wbParsedCache = parseSmartStockInput(wbRawInput.value);
    if (!wbParsedCache.length) {{
      listEl.innerHTML = '<span class="small dim">貼上代號（如 2330、009816）或股名（如 台積電、廣運、華邦電），系統會自動判別並顯示於此</span>';
      if (sumEl) sumEl.textContent = "尚未辨識出股票代號或股名";
      if (btnEl) btnEl.textContent = "✓ 確認批次加入自選（0 檔）";
      return;
    }}
    var newCnt = 0, restoreCnt = 0, exCnt = 0;
    listEl.innerHTML = wbParsedCache.map(function(it, idx) {{
      var tag = "";
      if (it.wasRemoved) {{ restoreCnt++; tag = '<span class="badge ok" style="font-size:16px;padding:1px 5px;">↩️還原</span>'; }}
      else if (it.inWl) {{ exCnt++; tag = '<span class="badge accent" style="font-size:16px;padding:1px 5px;">已存在</span>'; }}
      else {{ newCnt++; tag = '<span class="badge warn" style="font-size:16px;padding:1px 5px;">⚡新增</span>'; }}
      return '<label class="wb-item"><input type="checkbox" data-wb-idx="' + idx + '" checked><b>' + escHtml(it.name) + '</b> <span class="mono dim small">' + escHtml(it.code) + '.' + escHtml(it.market) + '</span> ' + tag + '</label>';
    }}).join("");
    if (sumEl) {{
      sumEl.innerHTML = '已自動辨識 <b>' + wbParsedCache.length + '</b> 檔（新增 ' + newCnt + ' · 還原 ' + restoreCnt + ' · 已在自選 ' + exCnt + '）';
    }}
    updateBatchConfirmCount();
  }}

  function updateBatchConfirmCount() {{
    var listEl = document.getElementById("wb-preview-list");
    var btnEl = document.getElementById("wb-confirm-btn");
    if (!listEl || !btnEl) return;
    var cnt = listEl.querySelectorAll('input[type="checkbox"]:checked').length;
    btnEl.textContent = "✓ 確認批次加入自選（" + cnt + " 檔）";
  }}

  function openBatchImportModal() {{
    if (!wbModalEl) return;
    var sel = document.getElementById("wb-group-select");
    if (sel) {{
      var owners = getAllOwners();
      var defG = (activeWlOwner && activeWlOwner !== "all") ? activeWlOwner : "自選股1";
      sel.innerHTML = owners.map(function(o) {{
        return '<option value="' + escHtml(o) + '"' + (o === defG ? ' selected' : '') + '>' + escHtml(o) + '</option>';
      }}).join("");
    }}
    var newInp = document.getElementById("wb-new-group-input");
    if (newInp) newInp.value = "";
    wbModalEl.classList.add("open");
    renderBatchPreview();
    if (wbRawInput) setTimeout(function() {{ wbRawInput.focus(); }}, 50);
  }}

  function upsertWatchlistStocksToGroup(items, targetGrp, replaceMode) {{
    if (!items || !items.length) return;
    var grp = String(targetGrp || "自選股1").trim() || "自選股1";
    if (DEFAULT_OWNERS.indexOf(grp) < 0 && customOwners.indexOf(grp) < 0) customOwners.push(grp);
    var needFetch = [];
    var addedCnt = 0, restoredCnt = 0, updatedCnt = 0;

    items.forEach(function(meta) {{
      var code = String(meta.code || "").trim().toUpperCase();
      if (!code) return;
      var wasRem = localWlRemoved.indexOf(code) >= 0;
      if (wasRem) {{
        localWlRemoved = localWlRemoved.filter(function(c) {{ return c !== code; }});
        restoredCnt++;
      }}
      var existing = watchlist.find(function(x) {{ return String(x.code || "").toUpperCase() === code; }});
      var curGrps = existing ? getItemGroups(code, "") : [];
      var nextGrps = replaceMode ? [grp] : (curGrps.indexOf(grp) >= 0 ? curGrps.slice() : curGrps.concat([grp]));
      if (!nextGrps.length) nextGrps = [grp];
      wlGroupOverrides[code] = nextGrps.slice();

      if (existing) {{
        existing.groups = nextGrps.slice();
        existing.group = nextGrps[0];
        if (meta.name && existing.name === code) existing.name = meta.name;
        updatedCnt++;
      }} else {{
        var isCloudInit = INITIAL_WATCHLIST.some(function(x) {{ return String(x.code || "").toUpperCase() === code; }});
        var newItem = {{
          code: code, name: meta.name || code, market: meta.market || "TW",
          en_keywords: "", group: nextGrps[0], groups: nextGrps.slice(),
          is_local_added: (!IS_SERVER_MODE && !isCloudInit)
        }};
        watchlist.push(newItem);
        if (!IS_SERVER_MODE && !isCloudInit) {{
          localWlAdded = localWlAdded.filter(function(x) {{ return String(x.code || "").toUpperCase() !== code; }});
          localWlAdded.push({{ code: code, name: newItem.name, market: newItem.market, en_keywords: "", group: nextGrps[0], groups: nextGrps.slice() }});
        }}
        if (!wasRem) addedCnt++;
      }}
      localWlAdded.forEach(function(it) {{
        if (String(it.code || "").toUpperCase() === code) {{ it.groups = nextGrps.slice(); it.group = nextGrps[0]; }}
      }});

      var wlObj = watchlist.find(function(x) {{ return String(x.code || "").toUpperCase() === code; }});
      ensureOverviewRowForWatchlistItem(wlObj || {{ code: code, name: meta.name, market: meta.market, group: nextGrps[0], groups: nextGrps }});
      if (!STOCK_SERIES[code] || !Array.isArray(STOCK_SERIES[code].ohlc) || !STOCK_SERIES[code].ohlc.length) {{
        needFetch.push(code);
      }}
    }});

    try {{
      localStorage.setItem(LS_WL_GROUPS_KEY, JSON.stringify(wlGroupOverrides));
      localStorage.setItem(LS_OWNERS_KEY, JSON.stringify(customOwners));
      saveLocalWlDraft();
    }} catch (err) {{}}

    activeWlOwner = grp;
    renderWlOwnerTabs();
    syncAllQuickAddButtons();
    updateRefreshLiveBtnVisibility();
    renderPortfolioBook();

    if (needFetch.length) queueFetchLocalStocks(needFetch, false);
    if (IS_SERVER_MODE) {{
      fetch("/api/watchlist", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{ watchlist: watchlist }})
      }}).catch(function() {{}});
    }}
    showToast("✓ 已成功處理 " + items.length + " 檔至「" + grp + "」（新增 " + addedCnt + " · 還原 " + restoredCnt + " · 更新分組 " + updatedCnt + "）" + (needFetch.length ? "，正在即時抓取 K 線 / MACD！" : ""));
  }}

  var closeWbBtn = document.getElementById("close-wb-btn");
  if (closeWbBtn && wbModalEl) closeWbBtn.addEventListener("click", function() {{ wbModalEl.classList.remove("open"); }});
  if (wbModalEl) wbModalEl.addEventListener("click", function(e) {{ if (e.target === wbModalEl) wbModalEl.classList.remove("open"); }});
  if (wbRawInput) wbRawInput.addEventListener("input", renderBatchPreview);
  var wbPrevListEl = document.getElementById("wb-preview-list");
  if (wbPrevListEl) wbPrevListEl.addEventListener("change", updateBatchConfirmCount);
  var wbChkAll = document.getElementById("wb-check-all-btn");
  if (wbChkAll && wbPrevListEl) wbChkAll.addEventListener("click", function() {{
    wbPrevListEl.querySelectorAll('input[type="checkbox"]').forEach(function(cb) {{ cb.checked = true; }});
    updateBatchConfirmCount();
  }});
  var wbUnchkAll = document.getElementById("wb-uncheck-all-btn");
  if (wbUnchkAll && wbPrevListEl) wbUnchkAll.addEventListener("click", function() {{
    wbPrevListEl.querySelectorAll('input[type="checkbox"]').forEach(function(cb) {{ cb.checked = false; }});
    updateBatchConfirmCount();
  }});
  var wbClearBtn = document.getElementById("wb-clear-btn");
  if (wbClearBtn && wbRawInput) wbClearBtn.addEventListener("click", function() {{ wbRawInput.value = ""; renderBatchPreview(); wbRawInput.focus(); }});
  var wbCopyOcrBtn = document.getElementById("wb-copy-ocr-prompt-btn");
  if (wbCopyOcrBtn) wbCopyOcrBtn.addEventListener("click", function() {{
    var pTxt = "請把這張台股截圖中的所有股票整理成每行一筆「代號 股名」的純文字清單（例如：009816 凱基台灣TOP50），不要加上價格或漲跌幅。";
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(pTxt).then(function() {{ showToast("✓ 已複製 AI 截圖辨識提示詞！貼到 Gemini/ChatGPT 辨識後再貼回此框即可一鍵匯入。"); }});
    }} else {{
      prompt("請複製以下提示詞：", pTxt);
    }}
  }});
  var wbConfirmBtn = document.getElementById("wb-confirm-btn");
  if (wbConfirmBtn) wbConfirmBtn.addEventListener("click", function() {{
    if (!wbPrevListEl) return;
    var chosen = [];
    wbPrevListEl.querySelectorAll('input[type="checkbox"]:checked').forEach(function(cb) {{
      var idx = parseInt(cb.getAttribute("data-wb-idx"), 10);
      if (!isNaN(idx) && wbParsedCache[idx]) chosen.push(wbParsedCache[idx]);
    }});
    if (!chosen.length) {{ showToast("請先輸入並勾選至少 1 檔股票。"); return; }}
    var newGrp = (document.getElementById("wb-new-group-input") ? document.getElementById("wb-new-group-input").value.trim() : "");
    var selGrp = (document.getElementById("wb-group-select") ? document.getElementById("wb-group-select").value : "自選股1");
    var targetGrp = newGrp || selGrp || "自選股1";
    var modeRad = document.querySelector('input[name="wb-mode"]:checked');
    var replaceMode = !!(modeRad && modeRad.value === "move");
    upsertWatchlistStocksToGroup(chosen, targetGrp, replaceMode);
    if (wbRawInput) wbRawInput.value = "";
    if (wbModalEl) wbModalEl.classList.remove("open");
  }});
  document.addEventListener("keydown", function(e) {{
    if (e.key === "Escape" && wbModalEl && wbModalEl.classList.contains("open")) wbModalEl.classList.remove("open");
  }});

  var wlTabsEl = document.getElementById("wl-owner-tabs");
  if (wlTabsEl) {{
    wlTabsEl.addEventListener("click", function(e) {{
      var renBtn = e.target.closest("[data-wl-owner-rename]");
      if (renBtn) {{
        e.stopPropagation();
        promptRenameWatchlistGroup(renBtn.getAttribute("data-wl-owner-rename"));
        return;
      }}
      var addBtn = e.target.closest("#wl-add-owner-btn");
      if (addBtn) {{
        var name = prompt("請輸入新分組名稱（例：朋友ETF、半導體權值、期望買進、自選股6）：");
        if (name && name.trim()) {{
          var clean = name.trim();
          if (customOwners.indexOf(clean) < 0) customOwners.push(clean);
          persistAllWatchlistState();
          activeWlOwner = clean;
          renderWlOwnerTabs();
          renderPortfolioBook();
          showToast("已新增分組：" + clean);
        }}
        return;
      }}
      var restoreBtn = e.target.closest("#wl-restore-default-btn");
      if (restoreBtn) {{
        var cntR = localWlRemoved.length;
        localWlRemoved = [];
        saveLocalWlDraft();
        INITIAL_WATCHLIST.forEach(function(it) {{
          var c = String(it.code || "").toUpperCase();
          if (!watchlist.some(function(x) {{ return String(x.code || "").toUpperCase() === c; }})) {{
            watchlist.push(JSON.parse(JSON.stringify(it)));
          }}
          ensureOverviewRowForWatchlistItem(it);
        }});
        activeWlOwner = "all";
        renderWlOwnerTabs();
        syncAllQuickAddButtons();
        showToast("✓ 已還原 " + cntR + " 檔雲端預設自選股！");
        return;
      }}
      var assignBtn = e.target.closest("#wl-assign-btn");
      if (assignBtn) {{
        openBatchImportModal();
        return;
      }}
      var b = e.target.closest("button[data-wl-owner]");
      if (!b) return;
      activeWlOwner = b.getAttribute("data-wl-owner");
      activePfOwner = activeWlOwner;
      renderWlOwnerTabs();
      renderPortfolioBook();
    }});
  }}

  function evalRealizedJs(t) {{
    var code = String(t.code || "").trim().toUpperCase();
    var market = String(t.market || "TW").toUpperCase();
    var isUs = (market === "US");
    var shares = parseInt(t.shares, 10) || 0;
    var bp = Number(t.buy_price) || 0;
    var sp = Number(t.sell_price) || 0;
    var disc = (t.fee_discount !== undefined && t.fee_discount !== null && t.fee_discount !== "") ? Number(t.fee_discount) : DEFAULT_DISC;
    var secType = t.security_type || (code.startsWith("00") ? (/^00\\d+B$/i.test(code) ? "bond_etf" : "etf") : "stock");
    var buyGross = Math.round(bp * shares);
    var sellGross = Math.round(sp * shares);
    var buyFee = (t.buy_fee !== undefined && t.buy_fee !== null && t.buy_fee !== "") ? Math.max(0, Number(t.buy_fee)) : calcFeeJs(buyGross, disc, shares);
    var sellFee = (t.sell_fee !== undefined && t.sell_fee !== null && t.sell_fee !== "") ? Math.max(0, Number(t.sell_fee)) : calcFeeJs(sellGross, disc, shares);
    var sellTax = (t.sell_tax !== undefined && t.sell_tax !== null && t.sell_tax !== "") ? Math.max(0, Number(t.sell_tax)) : (isUs ? 0 : Math.floor(sellGross * calcTaxRateJs(secType)));
    var cashDiv = Math.max(0, parseInt(t.cash_dividend, 10) || 0);
    var totalCost = buyGross + buyFee;
    var netProceeds = sellGross - sellFee - sellTax;
    var pnl = netProceeds - totalCost + cashDiv;
    var roi = totalCost > 0 ? (pnl / totalCost) * 100 : 0;
    var holdDays = calcHoldingDaysJs(t.buy_date, t.sell_date);
    var cagrPct = (holdDays !== null) ? calcAnnualizedRoiJs(roi, holdDays) : null;
    return {{
      owner: t.owner || "自選股1", code: code, name: t.name || code, market: market, secType: secType,
      shares: shares, disc: disc,
      buyDate: t.buy_date || "", sellDate: t.sell_date || "", buyPrice: bp, sellPrice: sp,
      buyFee: buyFee, sellFee: sellFee, sellTax: sellTax, cashDividend: cashDiv,
      totalCost: totalCost, netProceeds: netProceeds, feeAndTax: buyFee + sellFee + sellTax,
      pnl: pnl, roi: roi, holdDays: holdDays, cagrPct: cagrPct, note: t.note || ""
    }};
  }}

  function saveBookDrafts() {{
    try {{
      localStorage.setItem(LS_REALIZED_KEY, JSON.stringify(realizedTrades));
      localStorage.setItem(LS_DIVIDENDS_KEY, JSON.stringify(cashDividends));
    }} catch (e) {{}}
  }}

  function loadBudgetConfigJs() {{
    var def = {{ budgetWan: 300, coreCodes: "2330,0050" }};
    try {{
      var raw = JSON.parse(localStorage.getItem(LS_BUDGET_KEY) || "null");
      if (raw && typeof raw === "object") {{
        var bw = Number(raw.budgetWan);
        if (isFinite(bw) && bw >= 10) def.budgetWan = bw;
        if (typeof raw.coreCodes === "string") def.coreCodes = raw.coreCodes;
      }}
    }} catch (e) {{}}
    return def;
  }}

  function saveBudgetConfigJs(budgetWan, coreCodes) {{
    try {{
      localStorage.setItem(LS_BUDGET_KEY, JSON.stringify({{ budgetWan: budgetWan, coreCodes: coreCodes }}));
    }} catch (e) {{}}
  }}

  (function initBudgetInputs() {{
    var cfg = loadBudgetConfigJs();
    var bwEl = document.getElementById("pf-budget-wan");
    var ccEl = document.getElementById("pf-core-codes");
    if (bwEl) {{
      bwEl.value = String(cfg.budgetWan);
      bwEl.addEventListener("input", function() {{
        var v = Math.max(10, Number(bwEl.value) || 300);
        saveBudgetConfigJs(v, ccEl ? ccEl.value : cfg.coreCodes);
        renderPortfolioBook();
      }});
    }}
    if (ccEl) {{
      ccEl.value = cfg.coreCodes;
      ccEl.addEventListener("input", function() {{
        var v = Math.max(10, Number(bwEl ? bwEl.value : cfg.budgetWan) || 300);
        saveBudgetConfigJs(v, ccEl.value);
        renderPortfolioBook();
      }});
    }}
  }})();

  function renderBudgetGuardrailBar(totalCashCost, totalBookCost, coreCost) {{
    var bwEl = document.getElementById("pf-budget-wan");
    var ccEl = document.getElementById("pf-core-codes");
    var sumEl = document.getElementById("pf-budget-summary");
    var fillEl = document.getElementById("pf-budget-fill");
    var alertEl = document.getElementById("pf-budget-alert");
    if (!sumEl || !fillEl || !alertEl) return;
    var cfg = loadBudgetConfigJs();
    var budgetWan = Math.max(10, Number(bwEl ? bwEl.value : cfg.budgetWan) || 300);
    var coreStr = String(ccEl ? ccEl.value : cfg.coreCodes || "2330,0050").trim();
    var budgetNtd = budgetWan * 10000;
    var usedPct = budgetNtd > 0 ? (totalCashCost / budgetNtd) * 100 : 0;
    var remainNtd = budgetNtd - totalCashCost;
    var corePct = totalCashCost > 0 ? (coreCost / totalCashCost) * 100 : 0;
    var giftDiff = Math.max(0, totalBookCost - totalCashCost);

    var cashWan = (totalCashCost / 10000).toFixed(1);
    var remWan = (remainNtd / 10000).toFixed(1);
    sumEl.innerHTML = '實付投入 <b>' + cashWan + '萬</b>' +
      (giftDiff > 0 ? ' <span class="dim">(另有贈與帳面 ' + (giftDiff / 10000).toFixed(1) + '萬)</span>' : '') +
      ' / 總預算 ' + budgetWan + '萬 · 已動用 <b>' + usedPct.toFixed(1) + '%</b> · 現金緩衝 <b>' + remWan + '萬</b> · 核心佔比 <b>' + corePct.toFixed(1) + '%</b>';

    fillEl.style.width = Math.min(100, Math.max(0, usedPct)).toFixed(1) + "%";
    if (usedPct > 65) {{
      fillEl.style.background = "#ef4444";
      alertEl.style.color = "var(--up)";
      alertEl.innerHTML = '🚨 <b>現金水位警戒（超過 65% 上限）</b>：已動用 ' + usedPct.toFixed(1) + '%，現金緩衝僅剩 ' + remWan + ' 萬！建議停止追高或無腦攤平弱勢股，先守住現金紀律。';
    }} else if (usedPct > 50) {{
      fillEl.style.background = "#f59e0b";
      alertEl.style.color = "var(--warn)";
      alertEl.innerHTML = '⚠️ <b>資金水位偏高（50%～65%）</b>：已動用 ' + usedPct.toFixed(1) + '%，剩餘現金緩衝 ' + remWan + ' 萬；加碼請嚴格遵守「🛡️ 嚴選安全閥」。';
    }} else {{
      fillEl.style.background = "#10b981";
      alertEl.style.color = "var(--down)";
      var extraCore = (totalCashCost > 0 && corePct < 30 && coreStr)
        ? (' <span class="dim">｜ 💡 核心權值（' + escHtml(coreStr) + '）目前佔比 ' + corePct.toFixed(1) + '% 偏低，建議保留核心額度。</span>')
        : '';
      alertEl.innerHTML = '✅ <b>資金水位健康</b>：已動用 ' + usedPct.toFixed(1) + '%，保留 ' + remWan + ' 萬現金緩衝彈性。' + extraCore;
    }}
  }}

  function renderPortfolioBook() {{
    var ownerTabs = document.getElementById("pf-owner-tabs");
    var kpiStrip = document.getElementById("pf-kpi-strip");
    var ownerStatsTb = document.getElementById("pf-owner-stats-tbody");
    var holdTb = document.getElementById("pf-holdings-tbody");
    var rzTb = document.getElementById("pf-realized-tbody");
    var dvTb = document.getElementById("pf-dividends-tbody");
    if (!ownerTabs || !kpiStrip) return;

    var owners = getAllOwners();
    var tabHtml = '<button type="button" class="btn ' + (activePfOwner === "all" ? "primary" : "") + '" data-pf-owner="all">全部購買者</button>';
    owners.forEach(function(o) {{
      tabHtml += '<button type="button" class="btn ' + (activePfOwner === o ? "primary" : "") + '" data-pf-owner="' + escHtml(o) + '">' + escHtml(o) + '</button>';
    }});
    ownerTabs.innerHTML = tabHtml;

    // 計算每個購買者統計
    var statsMap = {{}};
    owners.forEach(function(o) {{
      statsMap[o] = {{ owner: o, hCnt: 0, rCnt: 0, dCnt: 0, hCost: 0, cashCost: 0, pricedCost: 0, mv: 0, unr: 0, rCost: 0, rPnl: 0, div: 0, exitCost: 0 }};
    }});
    function ensureOwner(o) {{
      var k = String(o || "自選股1").trim() || "自選股1";
      if (!statsMap[k]) statsMap[k] = {{ owner: k, hCnt: 0, rCnt: 0, dCnt: 0, hCost: 0, cashCost: 0, pricedCost: 0, mv: 0, unr: 0, rCost: 0, rPnl: 0, div: 0, exitCost: 0 }};
      return statsMap[k];
    }}

    // 預先彙整每檔股票的總股數與實付現金成本（用於含贈與張數的合併實付保本掛單試算）
    var codeCashMap = {{}};
    var ccEl = document.getElementById("pf-core-codes");
    var coreSet = {{}};
    String((ccEl ? ccEl.value : loadBudgetConfigJs().coreCodes) || "2330,0050")
      .split(/[,，\\s;]+/)
      .forEach(function(x) {{ var cx = x.trim().toUpperCase(); if (cx) coreSet[cx] = true; }});

    var evalList = holdings.map(function(l) {{ return {{ lot: l, ev: evalLotJs(l) }}; }});
    evalList.forEach(function(item) {{
      var o = item.lot.owner || "自選股1";
      if (activePfOwner !== "all" && o !== activePfOwner) return;
      var ev = item.ev;
      if (!codeCashMap[ev.code]) {{
        codeCashMap[ev.code] = {{ totalShares: 0, cashCost: 0, bookCost: 0, hasGift: false, lotCnt: 0, disc: ev.disc, secType: ev.secType }};
      }}
      var cm = codeCashMap[ev.code];
      cm.totalShares += ev.shares;
      cm.cashCost += ev.cashCost;
      cm.bookCost += ev.totalCost;
      cm.lotCnt++;
      if (ev.isGift) cm.hasGift = true;
    }});
    Object.keys(codeCashMap).forEach(function(c) {{
      var cm = codeCashMap[c];
      cm.combinedCashBe = (cm.hasGift && cm.cashCost > 0 && cm.totalShares > 0)
        ? computeTwBreakevenTickJs(cm.cashCost, cm.totalShares, cm.disc, cm.secType)
        : null;
    }});

    var holdHtml = "";
    var missingHoldCodes = [];
    var visCashCost = 0, visBookCost = 0, visCoreCost = 0;
    function renderHoldingRiskCellHtml(rawCode) {{
      var hc = String(rawCode || "").trim().toUpperCase();
      var pack = (STOCK_SERIES && STOCK_SERIES[hc]) ? STOCK_SERIES[hc] : null;
      if (!pack) {{
        if (hc && missingHoldCodes.indexOf(hc) < 0) missingHoldCodes.push(hc);
        return '<span class="small dim">⏳分析中</span>';
      }}
      var m1 = (pack.tf && pack.tf["1m"]) ? pack.tf["1m"] : null;
      var act = (m1 && m1.action) || pack.action || "觀望";
      var rLvl = (m1 && m1.risk_level) || pack.risk_level || "medium";
      var tags = Array.isArray(pack.sig_tags) ? pack.sig_tags : [];
      var rHtml = (typeof riskBadgeJs === "function") ? riskBadgeJs(rLvl) : '<span class="badge">' + escHtml(rLvl) + '</span>';
      var aHtml = (typeof badgeHtmlJs === "function") ? badgeHtmlJs(act) : '<span class="badge">' + escHtml(act) + '</span>';
      var sHtml = (typeof sigBadgesHtmlJs === "function") ? sigBadgesHtmlJs(tags) : "";
      return '<div>' + aHtml + ' ' + rHtml + '</div>' + sHtml;
    }}
    evalList.forEach(function(item) {{
      var l = item.lot;
      var o = l.owner || "自選股1";
      var ev = item.ev;
      var st = ensureOwner(o);
      st.hCnt++; st.hCost += ev.totalCost; st.cashCost += ev.cashCost;
      if (ev.mv !== null && ev.pnl !== null) {{
        st.pricedCost += ev.totalCost; st.mv += ev.mv; st.unr += ev.pnl; st.exitCost += (ev.sellFee || 0) + (ev.sellTax || 0);
      }}
      if (activePfOwner !== "all" && o !== activePfOwner) return;
      visCashCost += ev.cashCost;
      visBookCost += ev.totalCost;
      if (coreSet[ev.code]) visCoreCost += ev.cashCost;

      var typeLbl = ev.secType === "etf" ? "ETF(0.1%稅)" : (ev.secType === "bond_etf" ? "債券ETF(0%稅)" : "個股(0.3%稅)");
      var giftBadge = ev.isGift ? ' <span class="badge sig-gold" style="padding:0 5px;font-size:16px;" title="贈與/零現金成本部位：不計入實付現金預算水位，勿因券商帳面虧損而情緒性攤平">🎁贈與</span>' : '';
      var cm = codeCashMap[ev.code];
      var beTip = "理論兩平 " + ev.breakeven.toFixed(2) + "；掛此台股升降單位賣出淨損益 " + (ev.breakevenTickPnl >= 0 ? "+" : "") + ev.breakevenTickPnl + " 元";
      var beSub = '<div class="small dim" title="' + escHtml(beTip) + '">保本掛單 <b>' + ev.breakevenTick.toFixed(2) + '</b></div>';
      if (ev.isGift) {{
        beSub += '<div class="small" style="color:var(--down);">0現金成本（賣即淨入帳）</div>';
      }} else if (cm && cm.combinedCashBe && cm.lotCnt > 1) {{
        beSub += '<div class="small" style="color:var(--accent-hi);" title="合併此代號全部贈與＋實付張數後之真實現金保本掛單價">合併實付保本 ' + cm.combinedCashBe.price.toFixed(2) + '</div>';
      }}
      var costCellHtml = ev.isGift
        ? ('<span class="dim" style="text-decoration:line-through;" title="券商帳面參考成本">' + ev.totalCost.toLocaleString() + '</span><div class="small" style="color:var(--down);">實付 0</div>')
        : ev.totalCost.toLocaleString();
      var lotIdx = holdings.indexOf(l);
      holdHtml += '<tr>' +
        '<td class="l"><span class="badge accent">' + escHtml(o) + '</span><div class="mono small dim">' + escHtml(l.buy_date || "") + (ev.holdDays !== null ? " (" + ev.holdDays + "天)" : "") + '</div>' +
        (lotIdx >= 0 ? '<div class="no-print" style="margin-top:3px;"><button type="button" class="btn sell-btn wl-row-btn" data-sec3-sell="' + lotIdx + '" title="賣出此筆持股並結算已實現損益">📤 賣出</button></div>' : '') + '</td>' +
        '<td class="l"><a href="javascript:void(0)" class="wl-stock-link" data-stock-code="' + escHtml(ev.code) + '" title="點擊在右欄即時顯示詳細資料"><b>' + escHtml(ev.name) + '</b></a> <span class="mono dim small">' + escHtml(ev.code) + '.' + escHtml(ev.market) + '</span>' + giftBadge + '<div class="small dim">' + typeLbl + (l.note ? " · " + escHtml(l.note) : "") + '</div></td>' +
        '<td class="mono">' + ev.shares.toLocaleString() + '<div class="small dim">' + (ev.shares / 1000).toFixed(2) + '張</div></td>' +
        '<td class="mono">' + ev.buyPrice.toFixed(2) + beSub + '</td>' +
        '<td class="mono">' + ev.buyFee.toLocaleString() + '<div class="small dim">' + (ev.isAutoFee ? "自動" : "實付") + '(' + ev.disc + '折)</div></td>' +
        '<td class="mono">' + costCellHtml + '</td>' +
        '<td class="mono"><b>' + (ev.curPrice ? ev.curPrice.toFixed(2) : "–") + '</b><div class="small dim">市值 ' + (ev.mv !== null ? ev.mv.toLocaleString() : "–") + '</div></td>' +
        '<td class="mono dim">' + (ev.sellFee !== null ? ev.sellFee.toLocaleString() : "–") + ' / ' + (ev.sellTax !== null ? ev.sellTax.toLocaleString() : "–") + '</td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.pnl, false) + '</b></td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.roi, true) + '</b></td>' +
        '<td class="pf-risk-cell">' + renderHoldingRiskCellHtml(ev.code) + '</td></tr>';
    }});
    if (holdTb) holdTb.innerHTML = holdHtml || '<tr><td colspan="11" class="l dim">此購買者目前尚無持股紀錄</td></tr>';
    renderBudgetGuardrailBar(visCashCost, visBookCost, visCoreCost);
    if (missingHoldCodes.length && typeof queueFetchLocalStocks === "function") {{
      queueFetchLocalStocks(missingHoldCodes, false);
    }}

    var rzHtml = "";
    realizedTrades.forEach(function(t, idx) {{
      var ev = evalRealizedJs(t);
      var st = ensureOwner(ev.owner);
      st.rCnt++; st.rCost += ev.totalCost; st.rPnl += ev.pnl;
      if (activePfOwner !== "all" && ev.owner !== activePfOwner) return;
      var holdTxt = (ev.holdDays !== null) ? (" (" + ev.holdDays + "天)") : "";
      var divBadge = (ev.cashDividend > 0) ? ' <span class="badge ok" style="padding:0 4px;font-size:16px;">含息+' + ev.cashDividend.toLocaleString() + '</span>' : '';
      var cagrSub = (ev.cagrPct !== null) ? ('<div class="small">' + fmtCagrTagJs(ev.cagrPct, ev.holdDays) + '</div>') : '';
      rzHtml += '<tr>' +
        '<td class="l"><span class="badge accent">' + escHtml(ev.owner) + '</span><div class="mono small dim">' + escHtml(ev.buyDate) + ' → ' + escHtml(ev.sellDate) + holdTxt + '</div></td>' +
        '<td class="l"><b>' + escHtml(ev.name) + '</b> <span class="mono dim small">' + escHtml(ev.code) + '.' + escHtml(ev.market) + '</span>' + divBadge + (ev.note ? '<div class="small dim">' + escHtml(ev.note) + '</div>' : '') + '</td>' +
        '<td class="mono">' + ev.shares.toLocaleString() + '</td>' +
        '<td class="mono">' + ev.buyPrice.toFixed(2) + ' → <b>' + ev.sellPrice.toFixed(2) + '</b></td>' +
        '<td class="mono">' + ev.totalCost.toLocaleString() + '</td>' +
        '<td class="mono">' + ev.netProceeds.toLocaleString() + '</td>' +
        '<td class="mono dim" title="買費 ' + ev.buyFee + ' + 賣費 ' + ev.sellFee + ' + 稅 ' + ev.sellTax + '">' + ev.feeAndTax.toLocaleString() + '</td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.pnl, false) + '</b></td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ev.roi, true) + '</b>' + cagrSub + '</td>' +
        '<td class="no-print" style="white-space:nowrap;"><button type="button" class="btn wl-row-btn" data-sec3-rz-edit="' + idx + '" title="開啟帳本修改此筆賣出日期、調整價與稅費">編輯</button> <button type="button" class="btn danger wl-row-btn" data-del-rz="' + idx + '">刪除</button></td></tr>';
    }});
    if (rzTb) rzTb.innerHTML = rzHtml || '<tr><td colspan="10" class="l dim">尚無已實現賣出紀錄</td></tr>';

    var dvHtml = "";
    cashDividends.forEach(function(d, idx) {{
      var o = d.owner || "自選股1";
      var cash = Number(d.total_cash) || Math.floor((Number(d.cash_per_share) || 0) * (parseInt(d.shares, 10) || 0));
      var st = ensureOwner(o);
      st.dCnt++; st.div += cash;
      if (activePfOwner !== "all" && o !== activePfOwner) return;
      dvHtml += '<tr>' +
        '<td class="l"><span class="badge accent">' + escHtml(o) + '</span><div class="mono small dim">' + escHtml(d.ex_date || "") + '</div></td>' +
        '<td class="l"><b>' + escHtml(d.name || d.code) + '</b> <span class="mono dim small">' + escHtml(d.code) + '</span></td>' +
        '<td class="mono">' + Number(d.cash_per_share || 0).toFixed(2) + '</td>' +
        '<td class="mono">' + (parseInt(d.shares, 10) || 0).toLocaleString() + '</td>' +
        '<td class="mono up"><b>+' + cash.toLocaleString() + '</b></td>' +
        '<td class="l small dim">' + escHtml(d.note || "") + '</td>' +
        '<td class="no-print"><button type="button" class="btn danger" data-del-dv="' + idx + '">刪除</button></td></tr>';
    }});
    if (dvTb) dvTb.innerHTML = dvHtml || '<tr><td colspan="7" class="l dim">尚無現金股利配息紀錄</td></tr>';

    // 更新依購買者統計總表
    var statRowsHtml = "";
    var agg = {{ hCost: 0, pricedCost: 0, mv: 0, unr: 0, rCost: 0, rPnl: 0, div: 0, exitCost: 0 }};
    Object.keys(statsMap).forEach(function(k) {{
      var s = statsMap[k];
      if (s.hCnt === 0 && s.rCnt === 0 && s.dCnt === 0) return;
      var cap = s.pricedCost + s.rCost;
      var totPnl = s.unr + s.rPnl + s.div;
      var ret = cap > 0 ? (totPnl / cap) * 100 : null;
      statRowsHtml += '<tr>' +
        '<td class="l"><b>' + escHtml(s.owner) + '</b> <span class="small dim">(' + s.hCnt + '持股 / ' + s.rCnt + '賣出 / ' + s.dCnt + '配息)</span></td>' +
        '<td class="mono">' + s.hCost.toLocaleString() + '</td>' +
        '<td class="mono">' + s.mv.toLocaleString() + '</td>' +
        '<td class="mono"><b>' + fmtSignedHtml(s.unr, false) + '</b></td>' +
        '<td class="mono"><b>' + fmtSignedHtml(s.rPnl, false) + '</b></td>' +
        '<td class="mono up">+' + s.div.toLocaleString() + '</td>' +
        '<td class="mono"><b>' + fmtSignedHtml(totPnl, false) + '</b></td>' +
        '<td class="mono"><b>' + fmtSignedHtml(ret, true) + '</b></td></tr>';
      if (activePfOwner === "all" || activePfOwner === s.owner) {{
        agg.hCost += s.hCost; agg.pricedCost += s.pricedCost; agg.mv += s.mv; agg.unr += s.unr;
        agg.rCost += s.rCost; agg.rPnl += s.rPnl; agg.div += s.div; agg.exitCost += s.exitCost;
      }}
    }});
    if (ownerStatsTb) ownerStatsTb.innerHTML = statRowsHtml || '<tr><td colspan="8" class="l dim">尚無購買者交易紀錄</td></tr>';

    var aggCap = agg.pricedCost + agg.rCost;
    var aggTot = agg.unr + agg.rPnl + agg.div;
    var aggRet = aggCap > 0 ? (aggTot / aggCap) * 100 : null;
    kpiStrip.innerHTML =
      '<div class="p-cell"><div class="lbl">持股成本 / 現值</div><div class="val mono">NT$ ' + agg.hCost.toLocaleString() + ' / ' + agg.mv.toLocaleString() + '</div></div>' +
      '<div class="p-cell"><div class="lbl">未實現淨損益 (扣稅費 ' + agg.exitCost.toLocaleString() + ')</div><div class="val mono">NT$ ' + fmtSignedHtml(agg.unr, false) + '</div></div>' +
      '<div class="p-cell"><div class="lbl">已實現賣出淨損益</div><div class="val mono">NT$ ' + fmtSignedHtml(agg.rPnl, false) + '</div></div>' +
      '<div class="p-cell"><div class="lbl">累計現金股利配息</div><div class="val mono up">NT$ +' + agg.div.toLocaleString() + '</div></div>' +
      '<div class="p-cell"><div class="lbl">含息總損益 / 總報酬率</div><div class="val mono">NT$ ' + fmtSignedHtml(aggTot, false) + ' (' + fmtSignedHtml(aggRet, true) + ')</div></div>';
  }}

  var pfOwnerTabsEl = document.getElementById("pf-owner-tabs");
  if (pfOwnerTabsEl) {{
    pfOwnerTabsEl.addEventListener("click", function(e) {{
      var b = e.target.closest("button[data-pf-owner]");
      if (!b) return;
      activePfOwner = b.getAttribute("data-pf-owner");
      renderPortfolioBook();
    }});
  }}

  var pfSubtabsEl = document.getElementById("pf-subtabs");
  if (pfSubtabsEl) {{
    pfSubtabsEl.addEventListener("click", function(e) {{
      var b = e.target.closest("button[data-pf-tab]");
      if (!b) return;
      var t = b.getAttribute("data-pf-tab");
      pfSubtabsEl.querySelectorAll("button").forEach(function(btn) {{ btn.classList.toggle("primary", btn === b); }});
      ["holdings", "realized", "dividends"].forEach(function(k) {{
        var p = document.getElementById("pf-pane-" + k);
        if (p) p.style.display = (k === t) ? "" : "none";
      }});
    }});
  }}

  ["rz", "dv"].forEach(function(prefix) {{
    var codeInput = document.getElementById(prefix + "-code");
    var nameInput = document.getElementById(prefix + "-name");
    if (codeInput && nameInput) {{
      codeInput.addEventListener("blur", function() {{
        lookupOfficialCode(codeInput.value, function(info) {{
          if (info && info.name && !nameInput.value.trim()) nameInput.value = info.name;
        }});
      }});
    }}
  }});

  var rzAddBtn = document.getElementById("rz-add-btn");
  if (rzAddBtn) {{
    rzAddBtn.addEventListener("click", function() {{
      var owner = (document.getElementById("rz-owner").value || "自選股1").trim();
      var code = (document.getElementById("rz-code").value || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
      var hit = lookupLocalDir(code);
      var name = (document.getElementById("rz-name").value || (hit ? hit.name : code)).trim();
      var shares = parseInt(document.getElementById("rz-shares").value, 10) || 0;
      var bd = document.getElementById("rz-buy-date").value || new Date().toISOString().slice(0, 10);
      var sd = document.getElementById("rz-sell-date").value || new Date().toISOString().slice(0, 10);
      var bp = Number(document.getElementById("rz-buy-price").value) || 0;
      var sp = Number(document.getElementById("rz-sell-price").value) || 0;
      var note = (document.getElementById("rz-note").value || "").trim();
      if (!code || shares <= 0 || bp <= 0 || sp <= 0) {{ showToast("請填寫完整代號、股數與買賣價格"); return; }}
      realizedTrades.push({{
        trade_id: "R_" + Date.now().toString(36), owner: owner, code: code, name: name,
        market: hit ? hit.market : "TW", security_type: hit ? hit.security_type : (code.startsWith("00") ? "etf" : "stock"),
        buy_date: bd, sell_date: sd, buy_price: bp, sell_price: sp, shares: shares, fee_discount: DEFAULT_DISC, note: note
      }});
      saveBookDrafts();
      renderPortfolioBook();
      showToast("已新增已實現賣出紀錄：" + name + " (" + owner + ")");
    }});
  }}

  var dvAddBtn = document.getElementById("dv-add-btn");
  if (dvAddBtn) {{
    dvAddBtn.addEventListener("click", function() {{
      var owner = (document.getElementById("dv-owner").value || "自選股1").trim();
      var code = (document.getElementById("dv-code").value || "").trim().toUpperCase().replace(/\\.TWO$|\\.TW$/i, "");
      var hit = lookupLocalDir(code);
      var name = (document.getElementById("dv-name").value || (hit ? hit.name : code)).trim();
      var exDate = document.getElementById("dv-date").value || new Date().toISOString().slice(0, 10);
      var cps = Number(document.getElementById("dv-cps").value) || 0;
      var shares = parseInt(document.getElementById("dv-shares").value, 10) || 0;
      var note = (document.getElementById("dv-note").value || "").trim();
      if (!code || cps <= 0 || shares <= 0) {{ showToast("請填寫完整代號、每股配息與股數"); return; }}
      cashDividends.push({{
        div_id: "D_" + Date.now().toString(36), owner: owner, code: code, name: name,
        ex_date: exDate, cash_per_share: cps, shares: shares, total_cash: Math.floor(cps * shares), note: note
      }});
      saveBookDrafts();
      renderPortfolioBook();
      showToast("已新增現金股利紀錄：" + name + " +" + Math.floor(cps * shares).toLocaleString() + "元");
    }});
  }}

  var pfSecEl = document.getElementById("portfolio");
  if (pfSecEl) {{
    pfSecEl.addEventListener("click", function(e) {{
      var sellSec3 = e.target.closest("button[data-sec3-sell]");
      if (sellSec3) {{
        var sIdx3 = parseInt(sellSec3.getAttribute("data-sec3-sell"), 10);
        if (!isNaN(sIdx3)) openPfModal(sIdx3);
        return;
      }}
      var editRzSec3 = e.target.closest("button[data-sec3-rz-edit]");
      if (editRzSec3) {{
        var rIdx3 = parseInt(editRzSec3.getAttribute("data-sec3-rz-edit"), 10);
        if (!isNaN(rIdx3)) openPfModal(null, rIdx3);
        return;
      }}
      var delRz = e.target.closest("button[data-del-rz]");
      if (delRz) {{
        realizedTrades.splice(parseInt(delRz.getAttribute("data-del-rz"), 10), 1);
        saveBookDrafts(); renderPortfolioBook(); showToast("已刪除已實現賣出紀錄"); return;
      }}
      var delDv = e.target.closest("button[data-del-dv]");
      if (delDv) {{
        cashDividends.splice(parseInt(delDv.getAttribute("data-del-dv"), 10), 1);
        saveBookDrafts(); renderPortfolioBook(); showToast("已刪除配息紀錄"); return;
      }}
      if (e.target.closest("#pf-export-book-btn")) {{
        downloadFile("holdings.yaml", pfBookToYaml(), "text/yaml;charset=utf-8");
        showToast("已匯出完整帳本 holdings.yaml（含持股、已實現賣出、稅費與配息）");
      }}
    }});
  }}

  // === 多週期迷你 K 線 / 迷你 MACD 即時重繪（5日 / 10日 / 20日 / 1月 / 3月 / 半年 / 1年）===
  var TF_LABELS = {{ "5": "5日", "10": "10日", "20": "20日", "22": "1月", "63": "3月", "126": "半年", "250": "1年" }};

  function downsampleOhlc(bars, maxCount) {{
    if (!bars || bars.length <= maxCount) return bars || [];
    var out = [];
    var step = bars.length / maxCount;
    for (var i = 0; i < maxCount; i++) {{
      var s = Math.floor(i * step);
      var e = Math.min(bars.length, Math.floor((i + 1) * step));
      if (e <= s) e = s + 1;
      var o = bars[s][0], h = bars[s][1], l = bars[s][2], c = bars[e - 1][3];
      for (var j = s; j < e; j++) {{
        if (bars[j][1] > h) h = bars[j][1];
        if (bars[j][2] < l) l = bars[j][2];
      }}
      out.push([o, h, l, c]);
    }}
    return out;
  }}

  function downsampleMacd(bars, maxCount) {{
    if (!bars || bars.length <= maxCount) return bars || [];
    var out = [];
    var step = bars.length / maxCount;
    for (var i = 0; i < maxCount; i++) {{
      var idx = Math.min(bars.length - 1, Math.floor((i + 0.5) * step));
      out.push(bars[idx]);
    }}
    return out;
  }}

  function buildMiniKlineSvgJs(rawBars) {{
    var bars = downsampleOhlc(rawBars, 36);
    if (!bars.length) return '<span class="dim">–</span>';
    var lo = bars[0][2], hi = bars[0][1];
    bars.forEach(function(b) {{ if (b[2] < lo) lo = b[2]; if (b[1] > hi) hi = b[1]; }});
    var span = Math.max(hi - lo, Math.abs(hi) * 0.005, 1e-6);
    var w = 112, h = 32, pad = 2;
    var step = (w - pad * 2) / bars.length;
    var bw = Math.max(1.8, Math.min(18, step * 0.65));
    var shapes = [];
    bars.forEach(function(b, i) {{
      var cx = pad + (i + 0.5) * step;
      var col = (b[3] >= b[0]) ? "var(--up)" : "var(--down)";
      var yHi = pad + (1 - (b[1] - lo) / span) * (h - pad * 2);
      var yLo = pad + (1 - (b[2] - lo) / span) * (h - pad * 2);
      var yTop = pad + (1 - (Math.max(b[0], b[3]) - lo) / span) * (h - pad * 2);
      var yBot = pad + (1 - (Math.min(b[0], b[3]) - lo) / span) * (h - pad * 2);
      var bh = Math.max(1.5, yBot - yTop);
      shapes.push('<line x1="' + cx.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y1="' + yHi.toFixed(1) + '" y2="' + yLo.toFixed(1) + '" stroke="' + col + '" stroke-width="1"/>');
      shapes.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + bh.toFixed(1) + '" rx="0.6" fill="' + col + '"/>');
    }});
    return '<svg class="kline" viewBox="0 0 ' + w + ' ' + h + '" aria-label="Mini K-Line">' + shapes.join("") + '</svg>';
  }}

  function buildMiniMacdSvgJs(rawBars) {{
    var bars = downsampleMacd(rawBars, 36);
    if (!bars.length) return '<span class="dim">–</span>';
    var maxAbs = 0;
    bars.forEach(function(b) {{
      maxAbs = Math.max(maxAbs, Math.abs(b[0]), Math.abs(b[1]), Math.abs(b[2]));
    }});
    if (maxAbs <= 1e-9) maxAbs = 1;
    var w = 112, h = 32, pad = 2, midY = h / 2, halfH = (h - pad * 2) / 2;
    var step = (w - pad * 2) / bars.length;
    var bw = Math.max(1.8, Math.min(18, step * 0.62));
    var shapes = ['<line x1="' + pad + '" x2="' + (w - pad) + '" y1="' + midY.toFixed(1) + '" y2="' + midY.toFixed(1) + '" stroke="rgba(255,255,255,0.18)" stroke-width="0.8"/>'];
    var difPts = [], sigPts = [];
    bars.forEach(function(b, i) {{
      var cx = pad + (i + 0.5) * step;
      var col = (b[2] >= 0) ? "var(--up)" : "var(--down)";
      var bh = Math.max(1.2, (Math.abs(b[2]) / maxAbs) * halfH);
      var yTop = (b[2] >= 0) ? (midY - bh) : midY;
      shapes.push('<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + bh.toFixed(1) + '" rx="0.5" fill="' + col + '" fill-opacity="0.78"/>');
      difPts.push(cx.toFixed(1) + "," + (midY - (b[0] / maxAbs) * halfH).toFixed(1));
      sigPts.push(cx.toFixed(1) + "," + (midY - (b[1] / maxAbs) * halfH).toFixed(1));
    }});
    if (difPts.length >= 2) {{
      shapes.push('<polyline fill="none" stroke="#60a5fa" stroke-width="1.2" points="' + difPts.join(" ") + '"/>');
      shapes.push('<polyline fill="none" stroke="#fbbf24" stroke-width="1.0" points="' + sigPts.join(" ") + '"/>');
    }} else if (difPts.length === 1) {{
      var dp0 = difPts[0].split(","), sp0 = sigPts[0].split(",");
      shapes.push('<circle cx="' + dp0[0] + '" cy="' + dp0[1] + '" r="2.6" fill="#60a5fa"/>');
      shapes.push('<circle cx="' + sp0[0] + '" cy="' + sp0[1] + '" r="2.6" fill="#fbbf24"/>');
    }}
    return '<svg class="kline" viewBox="0 0 ' + w + ' ' + h + '" aria-label="Mini MACD">' + shapes.join("") + '</svg>';
  }}

  // === 16 週期全表同步連動（預設鎖定標的順序不跳動，欄位固定寬度不晃動）===
  var masterTfEl = document.getElementById("master-tf-tabs");
  var tfAutoSort = false;
  var tfSortBtn = document.getElementById("tf-sort-toggle-btn");
  var tbodyInit = document.getElementById("overview-tbody");
  if (tbodyInit) {{
    Array.prototype.slice.call(tbodyInit.querySelectorAll("tr[data-wl-code]")).forEach(function(tr, idx) {{
      tr.setAttribute("data-orig-idx", String(idx));
    }});
  }}

  function badgeHtmlJs(action) {{
    var map = {{ "分批低接": "ok", "建議加碼": "ok", "續抱": "accent", "觀望": "neutral", "減碼": "warn", "避開": "bad" }};
    return '<span class="badge ' + (map[action] || "neutral") + '">' + escHtml(action) + '</span>';
  }}
  function riskBadgeJs(level) {{
    var m = {{ "low": ["低風險", "ok"], "medium": ["中風險", "warn"], "high": ["高風險", "bad"] }};
    var pair = m[level] || [level || "中風險", "neutral"];
    return '<span class="badge ' + pair[1] + '">' + escHtml(pair[0]) + '</span>';
  }}
  function sigBadgesHtmlJs(tags) {{
    if (!Array.isArray(tags) || !tags.length) return "";
    var clsMap = {{
      "gold": "sig-gold", "5add": "sig-5add", "wkup": "sig-wkup",
      "3esc": "sig-3esc", "long": "sig-long", "wait": "sig-wait",
      "knife": "sig-knife", "lowliq": "sig-lowliq", "cyc": "sig-cyc",
      "chweak": "sig-chweak", "chdiv": "sig-chdiv", "techweak": "sig-techweak", "revweak": "sig-revweak",
      "trap_reg": "sig-trap-block", "trap_pledge": "sig-trap-block",
      "trap_margin": "sig-trap-warn", "trap_pledge_w": "sig-trap-warn",
      "trap_broker": "sig-trap-warn", "trap_fake": "sig-trap-warn",
      "trap_daytrade": "sig-trap-warn", "trap_insider": "sig-trap-warn", "trap_sbl": "sig-trap-warn"
    }};
    var html = "";
    tags.forEach(function(t) {{
      var lbl = t && (t.short || t.label);
      if (!lbl || t.key === "knife") return;
      var cls = (t.cls) || clsMap[t.key] || "accent";
      var ttl = t.reason || t.tip || t.label || lbl;
      html += '<span class="badge ' + cls + '" title="' + escHtml(ttl) + '">' + escHtml(lbl) + '</span>';
    }});
    return html ? ('<div class="sig-tag-row">' + html + '</div>') : "";
  }}

  var ovThead = document.getElementById("overview-thead");
  var ovSortKey = null;
  var ovSortDir = -1; // -1=遞減, +1=遞增

  function getActiveTfInfo() {{
    var b = document.querySelector("#master-tf-tabs button.primary[data-tf-key]");
    return {{
      key: b ? (b.getAttribute("data-tf-key") || "1m") : "1m",
      bars: b ? (parseInt(b.getAttribute("data-tf-bars"), 10) || 22) : 22
    }};
  }}

  function getOvRowSortVal(tr, key) {{
    if (!tr) return null;
    if (key === "rank") return parseInt(tr.getAttribute("data-orig-idx"), 10) || 0;
    var code = String(tr.getAttribute("data-wl-code") || "").toUpperCase();
    if (key === "code") return code;
    var pack = (STOCK_SERIES && STOCK_SERIES[code]) ? STOCK_SERIES[code] : null;
    var tfInfo = getActiveTfInfo();
    var m = (pack && pack.tf && pack.tf[tfInfo.key]) ? pack.tf[tfInfo.key] : null;
    var cand = (!pack && typeof findMarketRowByCode === "function") ? findMarketRowByCode(code) : null;

    if (key === "close") {{
      if (pack && pack.close > 0) return Number(pack.close);
      if (cand && cand.p > 0) return Number(cand.p);
      var cTxt = (tr.cells && tr.cells[2]) ? tr.cells[2].textContent.replace(/,/g, "").trim() : "";
      var cv = parseFloat(cTxt);
      return isNaN(cv) ? null : cv;
    }}
    if (key === "pct") {{
      if (m && m.pct_change !== null && m.pct_change !== undefined) return Number(m.pct_change);
      if (cand && cand.pct !== null && cand.pct !== undefined) return Number(cand.pct);
      return null;
    }}
    if (key === "kline") {{
      if (pack && Array.isArray(pack.ohlc) && pack.ohlc.length) {{
        var effB = (m && m.bars) ? Math.max(1, parseInt(m.bars, 10) || tfInfo.bars) : tfInfo.bars;
        var sl = pack.ohlc.slice(-effB);
        if (sl.length && sl[0][0] > 0) return ((sl[sl.length - 1][3] - sl[0][0]) / sl[0][0]) * 100;
      }}
      return null;
    }}
    if (key === "macd") {{
      if (pack && Array.isArray(pack.macd) && pack.macd.length) {{
        var lm = pack.macd[pack.macd.length - 1];
        return Number(lm[2]) * 1000 + Number(lm[0]) * 0.01;
      }}
      return null;
    }}
    if (key === "score") {{
      if (m && m.score !== null && m.score !== undefined) return Number(m.score);
      if (pack && pack.score !== null && pack.score !== undefined) return Number(pack.score);
      return null;
    }}
    if (key === "blade") {{
      var t60 = (pack && pack.tech_60m) ? pack.tech_60m : null;
      return calcBladeSortRankJs(
        t60 && t60.formation,
        !!(t60 && t60.reclaimed_ma240),
        !!(t60 && t60.broke_ma60),
        !!(pack && pack.bobo_cao && pack.bobo_cao.tagged)
      );
    }}
    if (key === "bias") {{
      return (m && m.bias_pct !== null && m.bias_pct !== undefined) ? Number(m.bias_pct) : null;
    }}
    if (key === "pe") {{
      if (pack && pack.pe !== null && pack.pe !== undefined) return Number(pack.pe);
      if (cand && cand.pe !== null && cand.pe !== undefined) return Number(cand.pe);
      var peCell = tr.querySelector("td.tf-pe");
      var pTxt = peCell ? peCell.textContent.replace(/,/g, "").trim() : "";
      var pv = parseFloat(pTxt);
      return isNaN(pv) ? null : pv;
    }}
    if (key === "chips") {{
      if (m && m.foreign_lots !== null && m.foreign_lots !== undefined) {{
        return Number(m.foreign_lots) + Number(m.trust_lots || 0);
      }}
      if (cand && (cand.f5 !== undefined || cand.t5 !== undefined)) {{
        return Number(cand.f5 || 0) + Number(cand.t5 || 0);
      }}
      return null;
    }}
    if (key === "ov") {{
      return (m && m.overhead_pct !== null && m.overhead_pct !== undefined) ? Number(m.overhead_pct) : null;
    }}
    if (key === "action") {{
      var actMap = {{ "分批低接": 5, "建議加碼": 5, "續抱": 4, "觀望": 3, "減碼": 2, "避開": 1 }};
      var riskMap = {{ "low": 3, "medium": 2, "high": 1 }};
      var sigW = {{ "gold": 8, "5add": 4, "wkup": 2, "long": 1, "wait": -2, "lowliq": -3, "chweak": -2, "revweak": -5, "3esc": -8, "knife": -10 }};
      var aStr = (m && m.action) || (pack && pack.action) || "";
      var rStr = (m && m.risk_level) || (pack && pack.risk_level) || "";
      if (!aStr) return null;
      var boost = 0;
      if (pack && Array.isArray(pack.sig_tags)) {{
        pack.sig_tags.forEach(function(t) {{ boost += (sigW[t && t.key] || 0); }});
      }}
      return (actMap[aStr] || 0) * 100 + (riskMap[rStr] || 0) * 10 + boost;
    }}
    if (key === "rr") {{
      return (m && m.rr !== null && m.rr !== undefined) ? Number(m.rr) : null;
    }}
    return null;
  }}

  function updateOvSortHeaders() {{
    if (!ovThead) return;
    ovThead.querySelectorAll("[data-ov-sort]").forEach(function(th) {{
      var k = th.getAttribute("data-ov-sort");
      var ind = th.querySelector(".sort-ind");
      var isAct = (k === ovSortKey);
      th.classList.toggle("sort-active", isAct);
      if (ind) ind.textContent = isAct ? (ovSortDir < 0 ? "▼" : "▲") : "⇅";
    }});
  }}

  function applyOverviewRowOrder() {{
    var tbody = document.getElementById("overview-tbody");
    if (!tbody) return;
    var allRows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-wl-code]"));
    var pinnedRows = [];
    var unpinnedRows = [];
    allRows.forEach(function(tr) {{
      var code = normCodeJs(tr.getAttribute("data-wl-code"));
      if (isWlCodePinnedJs(code)) pinnedRows.push(tr);
      else unpinnedRows.push(tr);
    }});
    pinnedRows.sort(function(a, b) {{
      var ia = pinnedWlCodes.indexOf(normCodeJs(a.getAttribute("data-wl-code")));
      var ib = pinnedWlCodes.indexOf(normCodeJs(b.getAttribute("data-wl-code")));
      return ia - ib;
    }});
    if (ovSortKey) {{
      unpinnedRows.sort(function(a, b) {{
        var d = compareSortVals(getOvRowSortVal(a, ovSortKey), getOvRowSortVal(b, ovSortKey), ovSortDir);
        if (d !== 0) return d;
        if (ovSortKey === "blade") {{
          var ds = compareSortVals(getOvRowSortVal(a, "score"), getOvRowSortVal(b, "score"), -1);
          if (ds !== 0) return ds;
        }}
        return (Number(a.getAttribute("data-orig-idx")) || 0) - (Number(b.getAttribute("data-orig-idx")) || 0);
      }});
    }} else if (tfAutoSort) {{
      unpinnedRows.sort(function(a, b) {{
        return (Number(b.getAttribute("data-sort-score")) || 0) - (Number(a.getAttribute("data-sort-score")) || 0);
      }});
    }} else {{
      unpinnedRows.sort(function(a, b) {{
        return (Number(a.getAttribute("data-orig-idx")) || 0) - (Number(b.getAttribute("data-orig-idx")) || 0);
      }});
    }}
    var orderedRows = pinnedRows.concat(unpinnedRows);
    var visIdx = 0;
    orderedRows.forEach(function(tr) {{
      tbody.appendChild(tr);
      if (tr.getAttribute("data-wl-removed") === "1") return;
      visIdx++;
      var code = tr.getAttribute("data-wl-code");
      tr.classList.toggle("wl-row-pinned", isWlCodePinnedJs(code));
      var rTd = tr.querySelector("td.tf-rank");
      if (rTd) rTd.innerHTML = renderWlRankCellHtml(code, visIdx);
    }});
    updateWlPinStatusBtn();
    updateOvSortHeaders();
    applyWatchlistGroupOverrides();
  }}

  var ovTbodyForPin = document.getElementById("overview-tbody");
  if (ovTbodyForPin) {{
    ovTbodyForPin.addEventListener("click", function(e) {{
      var pinBtn = e.target.closest("button.wl-pin-dot[data-pin-code]");
      if (!pinBtn) return;
      e.preventDefault();
      e.stopPropagation();
      var c = normCodeJs(pinBtn.getAttribute("data-pin-code"));
      if (!c) return;
      var idx = pinnedWlCodes.indexOf(c);
      if (idx >= 0) {{
        pinnedWlCodes.splice(idx, 1);
        showToast("🔓 已解除固定：" + c + "（恢復參與連動排序）");
      }} else {{
        pinnedWlCodes.push(c);
        showToast("🔒 已固定置頂：" + c + "（其餘未鎖定標的仍可自由排序）");
      }}
      persistAllWatchlistState();
      applyOverviewRowOrder();
    }});
  }}

  var wlPinStatusBtn = document.getElementById("wl-pin-status-btn");
  if (wlPinStatusBtn) {{
    wlPinStatusBtn.addEventListener("click", function() {{
      if (!pinnedWlCodes.length) return;
      pinnedWlCodes = [];
      persistAllWatchlistState();
      applyOverviewRowOrder();
      showToast("🔓 已解除全部序列鎖定固定");
    }});
  }}
  if (pinnedWlCodes.length) {{
    applyOverviewRowOrder();
  }} else {{
    updateWlPinStatusBtn();
  }}

  if (ovThead) {{
    ovThead.addEventListener("click", function(e) {{
      var th = e.target.closest("[data-ov-sort]");
      if (!th) return;
      var k = th.getAttribute("data-ov-sort");
      if (ovSortKey === k) ovSortDir = -ovSortDir;
      else {{ ovSortKey = k; ovSortDir = -1; }}
      tfAutoSort = false;
      if (tfSortBtn) {{
        tfSortBtn.classList.remove("primary");
        tfSortBtn.textContent = "📌恢復預設";
      }}
      applyOverviewRowOrder();
    }});
  }}

  if (tfSortBtn) {{
    tfSortBtn.addEventListener("click", function() {{
      if (ovSortKey) {{
        ovSortKey = null;
        tfAutoSort = false;
        tfSortBtn.classList.remove("primary");
        tfSortBtn.textContent = "📌鎖定";
        applyOverviewRowOrder();
        return;
      }}
      tfAutoSort = !tfAutoSort;
      tfSortBtn.classList.toggle("primary", tfAutoSort);
      tfSortBtn.textContent = tfAutoSort ? "⇅週期重排" : "📌鎖定";
      applyOverviewRowOrder();
    }});
  }}

  var activeOvTfKey = "1m";
  var activeOvTfLabel = "近1個月";

  if (masterTfEl) {{
    masterTfEl.addEventListener("click", function(e) {{
      var b = e.target.closest("button[data-tf-key]");
      if (!b) return;
      var tfKey = b.getAttribute("data-tf-key");
      var nBars = parseInt(b.getAttribute("data-tf-bars"), 10) || 22;
      var lbl = b.textContent.trim();
      activeOvTfKey = tfKey;
      activeOvTfLabel = lbl;
      masterTfEl.querySelectorAll("button[data-tf-key]").forEach(function(btn) {{ btn.classList.toggle("primary", btn === b); }});

      var elPct = document.getElementById("th-pct-lbl");
      var elKl = document.getElementById("th-kline-lbl");
      var elMc = document.getElementById("th-macd-lbl");
      var elBs = document.getElementById("th-bias-lbl");
      var elCh = document.getElementById("th-chips-lbl");
      if (elPct) elPct.textContent = lbl + "漲跌";
      if (elKl) elKl.textContent = lbl + "K線";
      if (elMc) elMc.textContent = lbl + "MACD";
      if (elBs) elBs.textContent = lbl + "乖離";
      if (elCh) elCh.textContent = lbl + "外/投(張)";

      var tbody = document.getElementById("overview-tbody");
      if (!tbody) return;
      var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-wl-code]"));
      rows.forEach(function(tr) {{
        var code = tr.getAttribute("data-wl-code");
        var pack = (STOCK_SERIES && STOCK_SERIES[code]) ? STOCK_SERIES[code] : null;
        if (!pack) return;
        var m = (pack.tf && pack.tf[tfKey]) ? pack.tf[tfKey] : null;
        var effBars = (m && m.bars) ? Math.max(1, parseInt(m.bars, 10) || nBars) : nBars;
        var ohlc = Array.isArray(pack.ohlc) ? pack.ohlc.slice(-effBars) : [];
        var macd = Array.isArray(pack.macd) ? pack.macd.slice(-effBars) : [];
        var klTd = tr.querySelector("td.kline-cell");
        var mcTd = tr.querySelector("td.macd-cell");
        if (klTd) klTd.innerHTML = '<div class="spark-frame">' + buildMiniKlineSvgJs(ohlc) + '</div>';
        if (mcTd) mcTd.innerHTML = '<div class="spark-frame">' + buildMiniMacdSvgJs(macd) + '</div>';

        if (!m) return;
        tr.setAttribute("data-sort-score", String(m.score));
        var pctTd = tr.querySelector("td.tf-pct");
        var scTd = tr.querySelector("td.tf-score");
        var bsTd = tr.querySelector(".tf-bias");
        var chTd = tr.querySelector("td.tf-chips");
        var ovTd = tr.querySelector(".tf-ov");
        var actTd = tr.querySelector("td.tf-act");
        var rrTd = tr.querySelector("td.tf-rr");
        if (pctTd) pctTd.innerHTML = fmtSignedHtml(m.pct_change, true);
        if (scTd) scTd.innerHTML = "<b>" + Number(m.score).toFixed(1) + "</b>";
        if (bsTd) bsTd.innerHTML = fmtSignedHtml(m.bias_pct, true);
        if (chTd) {{
          if (m.foreign_lots === null || m.foreign_lots === undefined) {{
            chTd.innerHTML = '<span class="dim">無' + escHtml(lbl) + '歷史籌碼</span>';
          }} else {{
            var chSum = Number(m.foreign_lots || 0) + Number(m.trust_lots || 0);
            var subLbl = (!m.chips_exact && m.chips_days)
              ? ('合 ' + fmtSignedHtml(chSum, false) + '張·' + m.chips_days + '日')
              : ('合 ' + fmtSignedHtml(chSum, false) + '張');
            chTd.innerHTML = '<div>' + fmtSignedHtml(m.foreign_lots, false) + ' / ' + fmtSignedHtml(m.trust_lots, false) + '</div><div class="uni-sub dim">' + subLbl + '</div>';
          }}
        }}
        if (ovTd) ovTd.textContent = Math.round(Number(m.overhead_pct || 0)) + "%";
        if (actTd) actTd.innerHTML = "<div>" + badgeHtmlJs(m.action) + " " + riskBadgeJs(m.risk_level) + "</div><span class='risk-badge-container' data-code='" + escHtml(code) + "'>" + sigBadgesHtmlJs(pack.sig_tags) + "</span>";
        if (rrTd) rrTd.innerHTML = formatRrCellHtmlJs(m.rr, m.score, m.risk_level, pack.sig_tags);
      }});

      applyOverviewRowOrder();
    }});
  }}

  // === 盤中／最新市場即時報價同步引擎（CNYES CORS* API，同步大盤加權/櫃買＋全部自選股現價、今日漲跌、49週期與體質標籤）===
  var LIVE_QUOTE_API_BASE = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/";
  var liveQuoteBusy = false;

  function pad2(n) {{ return (n < 10 ? "0" : "") + n; }}

  function getTaipeiClockParts(epochSec) {{
    var ms = (Number(epochSec) + 8 * 3600) * 1000;
    var d = new Date(ms);
    var y = d.getUTCFullYear(), mo = d.getUTCMonth() + 1, da = d.getUTCDate();
    var h = d.getUTCHours(), mi = d.getUTCMinutes(), s = d.getUTCSeconds();
    return {{
      iso: y + "-" + pad2(mo) + "-" + pad2(da),
      hhmmss: pad2(h) + ":" + pad2(mi) + ":" + pad2(s),
      hhmm: pad2(h) + ":" + pad2(mi),
      weekday: d.getUTCDay(),
      minsFromOpen: (h - 9) * 60 + mi
    }};
  }}

  function isTaipeiTradingHoursNow() {{
    var nowSec = Math.floor(Date.now() / 1000);
    var c = getTaipeiClockParts(nowSec);
    return (c.weekday >= 1 && c.weekday <= 5 && c.minsFromOpen >= -2 && c.minsFromOpen <= 276);
  }}

  function updateMarketCardWithLiveQuote(sym, q) {{
    if (!q || !(q.price > 0)) return;
    var ms = (typeof MARKET_INDEX_SERIES !== "undefined" && MARKET_INDEX_SERIES) ? MARKET_INDEX_SERIES[sym] : null;
    if (ms && ms.trade_date && q.iso < ms.trade_date) return;
    if (ms) {{
      ms.close = Number(q.price.toFixed(2));
      ms.change = Number(q.chg.toFixed(2));
      ms.pct_change = Number(q.pct.toFixed(2));
      ms.trade_date = q.iso;
      if (q.turnoverB > 0) ms.turnover_b = q.turnoverB;
      var bar = [Number(q.open.toFixed(2)), Number(q.high.toFixed(2)), Number(q.low.toFixed(2)), Number(q.price.toFixed(2))];
      if (Array.isArray(ms.dates) && Array.isArray(ms.ohlc)) {{
        if (ms.dates.length && ms.dates[ms.dates.length - 1] === q.iso) {{
          ms.ohlc[ms.ohlc.length - 1] = bar;
          if (Array.isArray(ms.vols) && ms.vols.length && q.turnoverB > 0) ms.vols[ms.vols.length - 1] = q.turnoverB;
          if (Array.isArray(ms.sparkline) && ms.sparkline.length) ms.sparkline[ms.sparkline.length - 1] = ms.close;
        }} else {{
          ms.ohlc.push(bar);
          ms.dates.push(q.iso);
          if (Array.isArray(ms.vols)) ms.vols.push(q.turnoverB || 0);
          if (Array.isArray(ms.sparkline)) {{
            ms.sparkline.push(ms.close);
            if (ms.sparkline.length > 20) ms.sparkline = ms.sparkline.slice(-20);
          }}
        }}
      }}
    }}
    var card = document.querySelector('.mkt-card[data-mkt-sym="' + sym + '"]');
    if (!card) return;
    var valEl = card.querySelector(".mkt-val");
    var chgEl = card.querySelector(".mkt-chg");
    var extEl = card.querySelector(".mkt-extra");
    var cls = q.pct > 0 ? "up" : (q.pct < 0 ? "down" : "");
    var sgnC = q.chg > 0 ? "+" : "";
    var sgnP = q.pct > 0 ? "+" : "";
    if (valEl) {{
      valEl.className = "mkt-val mono " + cls;
      valEl.textContent = q.price.toLocaleString("en-US", {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }});
    }}
    if (chgEl) {{
      chgEl.innerHTML = '<span class="' + cls + '">' + sgnC + q.chg.toLocaleString("en-US", {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }}) + '</span> (<span class="' + cls + '">' + sgnP + q.pct.toFixed(2) + '%</span>)';
    }}
    if (extEl) {{
      var bits = [];
      if (q.turnoverB > 0) bits.push("成交 " + q.turnoverB.toLocaleString("en-US", {{ minimumFractionDigits: 1, maximumFractionDigits: 1 }}) + "億");
      bits.push((q.isLiveSession ? "🔴盤中 " : "收盤 ") + q.hhmmss);
      bits.push(q.iso);
      extEl.textContent = bits.join(" · ");
    }}
  }}

  function reconcileLiveSigTagsJs(code, pack, cand) {{
    if (!pack || !Array.isArray(pack.ohlc) || pack.ohlc.length < 5) return pack ? (pack.sig_tags || []) : [];
    var prevTags = Array.isArray(pack.sig_tags) ? pack.sig_tags : [];
    var prevLong = prevTags.find(function(t) {{ return t && t.key === "long"; }});
    var fresh = computeClientConstitutionTagsJs(code, pack.ohlc, pack.macd, pack.tf, cand, pack);
    var hasEsc = fresh.some(function(t) {{ return t && t.key === "3esc"; }});
    if (hasEsc) return fresh;
    var isCyc = isCyclicalIndustryJs(pack.industry || (cand && cand.ind) || "", pack.name || (cand && cand.n) || "");
    if (prevLong && !isCyc && !fresh.some(function(t) {{ return t && t.key === "long"; }})) {{
      fresh.push(prevLong);
    }}
    return fresh;
  }}

  function updatePackWithLiveQuote(code, q) {{
    if (!q || !(q.price > 0)) return false;
    var c = String(code || "").toUpperCase();
    var pack = (STOCK_SERIES && STOCK_SERIES[c]) ? STOCK_SERIES[c] : null;
    if (pack && Array.isArray(pack.dates) && pack.dates.length && q.iso < pack.dates[pack.dates.length - 1]) {{
      return false;
    }}
    KNOWN_PRICES[c] = Number(q.price.toFixed(2));
    if (!pack) {{
      var trOnly = document.querySelector('#overview-tbody tr[data-wl-code="' + c + '"]');
      if (trOnly) {{
        var cTd = trOnly.querySelector("td.tf-close");
        if (cTd) cTd.innerHTML = '<div>' + q.price.toFixed(2) + '</div><div class="today-chg">今 ' + fmtSignedHtml(q.pct, true) + '</div>';
        var mRow = trOnly.querySelector(".wl-meta-row");
        if (mRow && typeof renderWlTargetMetaHtmlJs === "function") {{
          mRow.outerHTML = renderWlTargetMetaHtmlJs(c, {{ pct: q.pct, vol_lots: q.volLots }}, null);
        }}
      }}
      return true;
    }}
    pack.close = Number(q.price.toFixed(2));
    pack.pct = Number(q.pct.toFixed(2));
    if (q.prev > 0) pack.prev_close = Number(q.prev.toFixed(2));
    pack.day_open = Number(q.open.toFixed(2));
    pack.day_high = Number(q.high.toFixed(2));
    pack.day_low = Number(q.low.toFixed(2));
    if (q.volLots > 0) pack.vol_lots = q.volLots;

    if (Array.isArray(pack.ohlc) && pack.ohlc.length && Array.isArray(pack.dates)) {{
      var liveBar = [pack.day_open, pack.day_high, pack.day_low, pack.close];
      if (pack.dates.length && pack.dates[pack.dates.length - 1] === q.iso) {{
        pack.ohlc[pack.ohlc.length - 1] = liveBar;
        if (Array.isArray(pack.vols) && pack.vols.length && q.volLots > 0) pack.vols[pack.vols.length - 1] = q.volLots;
      }} else {{
        pack.ohlc.push(liveBar);
        pack.dates.push(q.iso);
        if (Array.isArray(pack.vols)) pack.vols.push(q.volLots || 0);
        if (pack.ohlc.length > 255) {{
          pack.ohlc.shift();
          pack.dates.shift();
          if (Array.isArray(pack.vols) && pack.vols.length > 255) pack.vols.shift();
        }}
      }}
      var closes = pack.ohlc.map(function(b) {{ return Number(b[3]) || 0; }});
      pack.macd = computeMacdSeriesJs(closes);

      if (pack.tf && typeof pack.tf === "object") {{
        Object.keys(pack.tf).forEach(function(tfKey) {{
          var m = pack.tf[tfKey];
          if (!m) return;
          if (tfKey === "1d") {{
            m.pct_change = pack.pct;
            return;
          }}
          var winN = Math.min(closes.length, Math.max(1, parseInt(m.bars, 10) || 22));
          var startPos = Math.max(0, closes.length - winN);
          var subC = closes.slice(startPos);
          var refIdx = Math.max(0, startPos - 1);
          var cRef = closes[refIdx] || subC[0] || pack.close;
          m.pct_change = cRef > 0 ? Number((((pack.close - cRef) / cRef) * 100).toFixed(2)) : 0;
          var sumC = 0, aboveCnt = 0;
          subC.forEach(function(v) {{ sumC += v; if (v > pack.close) aboveCnt++; }});
          var maN = subC.length ? (sumC / subC.length) : pack.close;
          m.bias_pct = maN > 0 ? Number((((pack.close - maN) / maN) * 100).toFixed(1)) : 0;
          m.overhead_pct = Math.round((aboveCnt / Math.max(subC.length, 1)) * 100);
        }});
      }}
      var cand = (typeof findMarketRowByCode === "function") ? findMarketRowByCode(c) : null;
      pack.sig_tags = reconcileLiveSigTagsJs(c, pack, cand);
    }}
    applySeriesToOverviewRow(c);
    return true;
  }}

  function refreshLiveRealtimeQuotes(isManual) {{
    if (liveQuoteBusy) return Promise.resolve();
    var badgeEl = document.getElementById("live-quote-badge");
    var btnTop = document.getElementById("live-quote-refresh-btn");
    var btnOv = document.getElementById("ov-live-quote-btn");
    var codeMap = {{}};
    document.querySelectorAll("#overview-tbody tr[data-wl-code]").forEach(function(tr) {{
      if (tr.getAttribute("data-wl-removed") === "1") return;
      var c = String(tr.getAttribute("data-wl-code") || "").trim().toUpperCase();
      if (c) codeMap[c] = true;
    }});
    if (Array.isArray(watchlist)) {{
      watchlist.forEach(function(it) {{
        var c = String((it && it.code) || "").trim().toUpperCase();
        if (c) codeMap[c] = true;
      }});
    }}
    if (Array.isArray(holdings)) {{
      holdings.forEach(function(l) {{
        var c = String((l && l.code) || "").trim().toUpperCase();
        if (c) codeMap[c] = true;
      }});
    }}
    var syms = ["TWS:TSE01:INDEX", "TWS:OTC01:INDEX"];
    Object.keys(codeMap).forEach(function(c) {{ syms.push("TWS:" + c + ":STOCK"); }});

    var chunks = [];
    for (var i = 0; i < syms.length; i += 40) chunks.push(syms.slice(i, i + 40));

    liveQuoteBusy = true;
    if (isManual && badgeEl) badgeEl.textContent = "⏳ 正在同步即時盤價...";
    if (btnTop) btnTop.disabled = true;
    if (btnOv) btnOv.disabled = true;

    return Promise.all(chunks.map(function(ch) {{
      return fetch(LIVE_QUOTE_API_BASE + encodeURIComponent(ch.join(",")))
        .then(function(r) {{ return r.ok ? r.json() : null; }})
        .catch(function() {{ return null; }});
    }})).then(function(results) {{
      var updatedCnt = 0;
      var latestTs = 0;
      results.forEach(function(payload) {{
        var rows = (payload && Array.isArray(payload.data)) ? payload.data : [];
        rows.forEach(function(item) {{
          if (!item || typeof item !== "object") return;
          var sid = String(item["0"] || "");
          var price = Number(item["6"]);
          var ts = Number(item["200007"] || 0);
          if (!isFinite(price) || price <= 0 || !ts) return;
          if (ts > latestTs) latestTs = ts;
          var clk = getTaipeiClockParts(ts);
          var prev = Number(item["21"] || 0);
          var chg = (item["11"] !== null && item["11"] !== undefined && isFinite(Number(item["11"]))) ? Number(item["11"]) : (prev > 0 ? (price - prev) : 0);
          var pct = (item["56"] !== null && item["56"] !== undefined && isFinite(Number(item["56"]))) ? Number(item["56"]) : (prev > 0 ? (chg / prev * 100) : 0);
          var openP = Number(item["19"] || price);
          var highP = Number(item["12"] || Math.max(openP, price));
          var lowP = Number(item["13"] || Math.min(openP, price));
          var volLots = Math.round(Number(item["200013"] || item["800001"] || 0));
          var tvNtd = Number(item["200067"] || 0);
          var qObj = {{
            price: price, chg: chg, pct: pct, prev: prev, open: openP, high: highP, low: lowP,
            volLots: isFinite(volLots) ? volLots : 0,
            turnoverB: (isFinite(tvNtd) && tvNtd > 0) ? Number((tvNtd / 1e8).toFixed(1)) : 0,
            iso: clk.iso, hhmmss: clk.hhmmss,
            isLiveSession: (clk.weekday >= 1 && clk.weekday <= 5 && clk.minsFromOpen >= 0 && clk.minsFromOpen < 270)
          }};
          if (sid === "TWS:TSE01:INDEX") {{
            updateMarketCardWithLiveQuote("TAIEX", qObj);
            updatedCnt++;
          }} else if (sid === "TWS:OTC01:INDEX") {{
            updateMarketCardWithLiveQuote("TPEX", qObj);
            updatedCnt++;
          }} else if (sid.indexOf("TWS:") === 0) {{
            var code = String(item["200010"] || sid.split(":")[1] || "").trim().toUpperCase();
            if (code && updatePackWithLiveQuote(code, qObj)) updatedCnt++;
          }}
        }});
      }});
      if (updatedCnt > 0 && latestTs > 0) {{
        var lk = getTaipeiClockParts(latestTs);
        var liveNow = isTaipeiTradingHoursNow();
        if (badgeEl) {{
          badgeEl.innerHTML = (liveNow ? '<span class="up"><b>🟢 盤中即時</b></span> ' : '<span>🕒 最新報價</span> ') +
            '<b>' + lk.iso + ' ' + lk.hhmmss + '</b> · 已同步 ' + updatedCnt + ' 檔';
        }}
        if (typeof applyOverviewRowOrder === "function") applyOverviewRowOrder();
        if (typeof renderMainPortfolioSection === "function") try {{ renderMainPortfolioSection(); }} catch (e) {{}}
        if (typeof renderPortfolioBook === "function") try {{ renderPortfolioBook(); }} catch (e) {{}}
        if (typeof wlViewMode !== "undefined" && wlViewMode === "split" && typeof renderSplitLeftList === "function") try {{ renderSplitLeftList(); }} catch (e) {{}}
        if (isManual) showToast("⚡ 已同步最新市場即時報價（" + lk.hhmmss + "，共 " + updatedCnt + " 檔含大盤）");
      }} else if (badgeEl) {{
        badgeEl.textContent = "🕒 使用報表快照價（離線或即時源暫無回應）";
      }}
    }}).finally(function() {{
      liveQuoteBusy = false;
      if (btnTop) btnTop.disabled = false;
      if (btnOv) btnOv.disabled = false;
    }});
  }}

  var lqTopBtn = document.getElementById("live-quote-refresh-btn");
  var lqOvBtn = document.getElementById("ov-live-quote-btn");
  if (lqTopBtn) lqTopBtn.addEventListener("click", function() {{ refreshLiveRealtimeQuotes(true); }});
  if (lqOvBtn) lqOvBtn.addEventListener("click", function() {{ refreshLiveRealtimeQuotes(true); }});

  // ======================== 綜合分 / 02 評分 即時浮動拆解小卡 ========================
  var scorePopEl = document.getElementById("score-hover-popover");
  var scorePopActiveTarget = null;

  function spBarCls(val) {{
    var v = Number(val || 0);
    if (v >= 72) return "hi";
    if (v >= 55) return "ok";
    if (v >= 40) return "";
    return "warn";
  }}

  function spGradeBadge(score) {{
    var s = Number(score || 0);
    if (s >= 70) return '<span class="badge ok">強勢多頭 (≥70)</span>';
    if (s >= 60) return '<span class="badge accent">偏多達標 (60~69)</span>';
    if (s >= 45) return '<span class="badge warn">中性觀望 (45~59)</span>';
    return '<span class="badge bad">偏弱警戒 (&lt;45)</span>';
  }}

  function buildOvScorePopoverHtml(code) {{
    var c = normCodeJs(code);
    var pack = (typeof STOCK_SERIES === "object" && STOCK_SERIES && STOCK_SERIES[c]) ? STOCK_SERIES[c] : null;
    if (!pack) {{
      return '<div class="sp-title">綜合分即時分析中</div><div class="small dim">此標的為本機即時新增，等待官方 K 線與法人籌碼補抓完成後將顯示完整四因子拆解。</div>';
    }}
    var m = (pack.tf && pack.tf[activeOvTfKey]) ? pack.tf[activeOvTfKey] : ((pack.tf && pack.tf["1m"]) ? pack.tf["1m"] : null);
    var dispScore = (m && m.score !== undefined && m.score !== null) ? Number(m.score) : Number(pack.score || 0);
    var baseAdj = Number(pack.score || 0);
    var f = pack.factors || null;
    var mom = f ? Number(f.momentum || 0) : null;
    var stab = f ? Number(f.stability || 0) : null;
    var chp = f ? Number(f.chips || 0) : null;
    var val = f ? Number(f.value || 0) : null;
    var comp = (f && f.composite !== undefined && f.composite !== null) ? Number(f.composite) : (f ? Math.round((mom * 0.30 + stab * 0.20 + chp * 0.25 + val * 0.25) * 10) / 10 : null);
    var pen = Number(pack.risk_penalty || 0);
    var safetyOk = dispScore >= 60;
    function barRow(lbl, v) {{
      if (v === null || v === undefined || !isFinite(v)) return "";
      var pctW = Math.max(4, Math.min(100, Math.round(v)));
      return '<div class="sp-row"><span>' + lbl + '</span><div class="sp-bar-track"><div class="sp-bar-fill ' + spBarCls(v) + '" style="width:' + pctW + '%"></div></div><b class="mono" style="text-align:right;">' + v.toFixed(1) + '</b></div>';
    }}
    var barsHtml = f
      ? (barRow("📈 動能趨勢 30%", mom) + barRow("🛡️ 穩定抗震 20%", stab) + barRow("🏛️ 法人籌碼 25%", chp) + barRow("💎 估值基本面 25%", val))
      : '<div class="small dim">（本機即時快算模式：依週期趨勢、均線乖離、波動率與法人淨買賣超綜合計算）</div>';
    var tfInfo = [];
    if (m && m.pct_change !== undefined && m.pct_change !== null) tfInfo.push(activeOvTfLabel + "漲跌 " + (Number(m.pct_change) >= 0 ? "+" : "") + Number(m.pct_change).toFixed(2) + "%");
    if (m && m.bias_pct !== undefined && m.bias_pct !== null) tfInfo.push("乖離 " + (Number(m.bias_pct) >= 0 ? "+" : "") + Number(m.bias_pct).toFixed(1) + "%");
    if (m && (m.foreign_lots !== undefined || m.trust_lots !== undefined)) tfInfo.push("當期外/投 " + fmtSignIntJs(m.foreign_lots || 0) + "/" + fmtSignIntJs(m.trust_lots || 0) + "張");
    var fundInfo = [];
    if (pack.pe !== null && pack.pe !== undefined) fundInfo.push("PE " + Number(pack.pe).toFixed(1));
    if (pack.dy !== null && pack.dy !== undefined) fundInfo.push("殖 " + Number(pack.dy).toFixed(1) + "%");
    if (pack.rev_yoy !== null && pack.rev_yoy !== undefined) fundInfo.push("營收YoY " + (Number(pack.rev_yoy) >= 0 ? "+" : "") + Number(pack.rev_yoy).toFixed(1) + "%");
    if (f && f.mdd_20d !== undefined && f.mdd_20d !== null) fundInfo.push("20日回撤 " + Number(f.mdd_20d).toFixed(1) + "%");
    var formulaLine = (comp !== null)
      ? ('加權原分 <b>' + comp.toFixed(1) + '</b> − 風險扣分 <b>' + pen.toFixed(1) + '</b> = 基準分 <b>' + baseAdj.toFixed(1) + '</b>' + (Math.abs(dispScore - baseAdj) >= 0.15 ? (' → ' + escHtml(activeOvTfLabel) + '連動 <b>' + dispScore.toFixed(1) + '</b>') : ''))
      : (escHtml(activeOvTfLabel) + '綜合分 <b>' + dispScore.toFixed(1) + '</b>');
    var flags = [].concat(Array.isArray(pack.red_flags) ? pack.red_flags : [], Array.isArray(pack.risk_flags) ? pack.risk_flags : []).filter(Boolean).slice(0, 3);
    var flagHtml = flags.length
      ? ('<div class="sp-flag">⚠️ 扣分／風險提醒：' + escHtml(flags.join("；")) + '</div>')
      : '<div style="color:var(--down);font-size:16px;margin-top:4px;">✓ 無重大紅旗或高風險扣分項</div>';
    if (pack.red_flag_capped) flagHtml += '<div class="sp-flag">🚫 觸發排雷紅旗上限：綜合分強制鎖定 ≤ 38.0</div>';
    return '<div class="sp-head">' +
      '<div class="sp-title">' + escHtml(pack.name || c) + ' <span class="mono dim">' + escHtml(c) + '</span> · <span class="mono">' + dispScore.toFixed(1) + '</span></div>' +
      spGradeBadge(dispScore) +
      '</div>' +
      barsHtml +
      '<div class="sp-meta">' +
      '<div>' + formulaLine + '</div>' +
      (tfInfo.length ? ('<div>⏱️ ' + escHtml(tfInfo.join(" ｜ ")) + '</div>') : '') +
      (fundInfo.length ? ('<div>📊 ' + escHtml(fundInfo.join(" ｜ ")) + '</div>') : '') +
      ((pack.tm && pack.tm.mc && pack.tm.mc.available)
        ? ('<div style="margin-top:2px;">⏱️ <b>萬次模擬</b>：目標 <b class="up">' + Number(pack.tm.mc.p_target_pct).toFixed(1) + '%</b> · 停損 <b class="down">' + Number(pack.tm.mc.p_stop_pct).toFixed(1) + '%</b> · 勝率 <b>' + Number(pack.tm.mc.p_green_pct).toFixed(1) + '%</b> · 期望 <b>' + (Number(pack.tm.mc.avg_R) >= 0 ? '+' : '') + Number(pack.tm.mc.avg_R).toFixed(2) + 'R</b>（' + escHtml(pack.tm.mc.verdict_short || '') + '）</div>')
        : '') +
      '<div style="margin-top:2px;">🛡️ 嚴選安全閥門檻（≥60）：' + (safetyOk ? '<b style="color:var(--down);">✓ 通過</b>' : '<b style="color:var(--warn);">✗ 未達標</b>') + '</div>' +
      '</div>' + flagHtml;
  }}

  function buildScrScorePopoverHtml(code) {{
    var p = findScrPickByCodeJs(code);
    if (!p) return "";
    var d = parseInt(activeScrChipsDays, 10) || 5;
    var ch = getScrChipsForDaysJs(p, d);
    var dynScore = computeDynamicScrScoreJs(p, d, ch);
    var baseScore = Number(p.score || 0);
    var fundScore = (p.fundamental_score !== null && p.fundamental_score !== undefined) ? Number(p.fundamental_score) : baseScore;
    var techAdj = Number(p.tech_adjustment || 0);
    var diff = Math.round((dynScore - baseScore) * 10) / 10;
    var reasonsFull = getDynamicScrReasonsJs(p, d, ch);
    var fCur = (d === 5 || !ch || !ch.exact || ch.f === null) ? Number(p.foreign_5d_lots || 0) : Number(ch.f || 0);
    var tCur = (d === 5 || !ch || !ch.exact || ch.t === null) ? Number(p.trust_5d_lots || 0) : Number(ch.t || 0);
    var divCur = detectChipsDivergenceJs(fCur, tCur);
    var divTag = divCur.conflict ? ' <span class="badge sig-chdiv" style="padding:0 5px;font-size:16px;">⚠️ 土洋對作</span>' : ((fCur > 0 && tCur > 0) ? ' <span class="badge ok" style="padding:0 5px;font-size:16px;">土洋同買</span>' : '');
    var chipNote = "";
    if (d === 5) {{
      chipNote = "基準 5 日外資 " + fmtSignIntJs(fCur) + " / 投信 " + fmtSignIntJs(tCur) + " 張（合計 " + fmtSignIntJs(fCur + tCur) + " 張）" + divTag;
    }} else if (ch && ch.exact && ch.f !== null && ch.t !== null) {{
      var diffCls = diff > 0 ? "up" : (diff < 0 ? "down" : "");
      chipNote = '切換近 ' + d + ' 日（外 ' + fmtSignIntJs(fCur) + ' / 投 ' + fmtSignIntJs(tCur) + '，合計 ' + fmtSignIntJs(fCur + tCur) + ' 張）→ 評分變動 <b class="' + diffCls + '">' + (diff >= 0 ? '+' : '') + diff.toFixed(1) + '</b>' + divTag;
    }} else {{
      chipNote = "近 " + d + " 日籌碼補算中或日數不足，暫維持基準 5 日評分" + divTag;
    }}
    var tsMap = {{ "bullish": ["均線多頭", "ok"], "neutral": ["震盪整理", "accent"], "weak": ["技術轉弱", "warn"], "breakdown": ["破線轉空", "bad"], "unverified": ["未附日線", "neutral"] }};
    var tsPair = tsMap[p.tech_status || "unverified"] || ["未附日線", "neutral"];
    var techParts = [];
    if (p.pct_5d !== null && p.pct_5d !== undefined) techParts.push("5日 " + (Number(p.pct_5d) >= 0 ? "+" : "") + Number(p.pct_5d).toFixed(1) + "%");
    if (p.pct_20d !== null && p.pct_20d !== undefined) techParts.push("20日 " + (Number(p.pct_20d) >= 0 ? "+" : "") + Number(p.pct_20d).toFixed(1) + "%");
    if (p.close_vs_ma20_pct !== null && p.close_vs_ma20_pct !== undefined) techParts.push("月線 " + (Number(p.close_vs_ma20_pct) >= 0 ? "+" : "") + Number(p.close_vs_ma20_pct).toFixed(1) + "%");
    if (p.close_vs_ma60_pct !== null && p.close_vs_ma60_pct !== undefined) techParts.push("季線 " + (Number(p.close_vs_ma60_pct) >= 0 ? "+" : "") + Number(p.close_vs_ma60_pct).toFixed(1) + "%");
    if (Number(p.down_streak_days || 0) >= 2) techParts.push("股價連跌 " + Number(p.down_streak_days) + " 日");
    var techAdjCls = techAdj > 0 ? "up" : (techAdj < 0 ? "down" : "dim");
    var techLine = '<div style="margin-top:4px;">📈 <b>多日技術面校正</b>：<span class="badge ' + tsPair[1] + '" style="padding:0 5px;font-size:16px;">' + tsPair[0] + '</span> ' +
      '<b class="mono ' + techAdjCls + '">' + (techAdj >= 0 ? '+' : '') + techAdj.toFixed(1) + '</b>' +
      (techParts.length ? (' <span class="dim">(' + escHtml(techParts.join(" · ")) + ')</span>') : '') + '</div>';
    return '<div class="sp-head">' +
      '<div class="sp-title">' + escHtml(p.name) + ' <span class="mono dim">' + escHtml(p.code) + '</span> · <span class="mono">' + dynScore.toFixed(1) + '</span></div>' +
      spGradeBadge(dynScore) +
      '</div>' +
      '<div class="small"><div>📊 <b>基本面＋籌碼初篩底分</b>：<span class="mono">' + fundScore.toFixed(1) + '</span> → <b>校正後總分</b>：<span class="mono">' + dynScore.toFixed(1) + '</span></div>' +
      techLine +
      '<div style="margin-top:4px;">🏦 <b>法人籌碼狀態</b>：' + chipNote + '</div></div>' +
      '<div class="sp-meta"><b>📋 完整篩選依據：</b><div style="margin-top:2px;color:var(--ink-2);">' + escHtml(reasonsFull || "–") + '</div></div>';
  }}

  function positionScorePopover(clientX, clientY) {{
    if (!scorePopEl || !scorePopEl.classList.contains("show")) return;
    var pad = 14;
    var w = scorePopEl.offsetWidth || 328;
    var h = scorePopEl.offsetHeight || 220;
    var left = clientX + 14;
    var top = clientY + 14;
    if (left + w + pad > window.innerWidth) left = Math.max(pad, clientX - w - 14);
    if (top + h + pad > window.innerHeight) top = Math.max(pad, clientY - h - 14);
    scorePopEl.style.left = left + "px";
    scorePopEl.style.top = top + "px";
  }}

  function hideScorePopover() {{
    scorePopActiveTarget = null;
    if (scorePopEl) scorePopEl.classList.remove("show");
  }}

  if (scorePopEl) {{
    document.addEventListener("mouseover", function(e) {{
      var ovCell = e.target.closest("td.tf-score[data-ov-score-code]");
      var scrCell = e.target.closest("td.col-scr-score[data-scr-score-code]");
      var hit = ovCell || scrCell;
      if (!hit) return;
      if (hit === scorePopActiveTarget) return;
      scorePopActiveTarget = hit;
      var htmlStr = ovCell
        ? buildOvScorePopoverHtml(ovCell.getAttribute("data-ov-score-code"))
        : buildScrScorePopoverHtml(scrCell.getAttribute("data-scr-score-code"));
      if (!htmlStr) {{ hideScorePopover(); return; }}
      scorePopEl.innerHTML = htmlStr;
      scorePopEl.classList.add("show");
      positionScorePopover(e.clientX, e.clientY);
    }});
    document.addEventListener("mousemove", function(e) {{
      if (scorePopActiveTarget) positionScorePopover(e.clientX, e.clientY);
    }});
    document.addEventListener("mouseout", function(e) {{
      if (!scorePopActiveTarget) return;
      var rel = e.relatedTarget;
      if (rel && scorePopActiveTarget.contains(rel)) return;
      hideScorePopover();
    }});
    window.addEventListener("scroll", hideScorePopover, {{ passive: true }});
  }}

  document.addEventListener("click", function(e) {{
    var tmBtn = e.target.closest(".sc-open-tm-btn[data-tm-code]");
    if (tmBtn && typeof window.openStockInWorkbench === "function") {{
      window.openStockInWorkbench(tmBtn.getAttribute("data-tm-code"), "timemachine");
    }}
  }});

{PRO_VIEWS_JS}
{PRO_WORKBENCH_JS}
{PORTFOLIO_M5_JS}

  try {{ hydrateLocalWatchlistRows(); }} catch (e) {{ console.error("hydrateLocalWatchlistRows init error:", e); }}
  try {{ applySavedWatchlistOrder(); }} catch (e) {{ console.error("applySavedWatchlistOrder init error:", e); }}
  try {{ renderWlOwnerTabs(); }} catch (e) {{ console.error("renderWlOwnerTabs init error:", e); }}
  try {{ syncAllQuickAddButtons(); }} catch (e) {{ console.error("syncAllQuickAddButtons init error:", e); }}
  try {{ renderPortfolioBook(); }} catch (e) {{ console.error("renderPortfolioBook init error:", e); }}
  setTimeout(function() {{
    try {{ refreshLiveRealtimeQuotes(false); }} catch (e) {{ console.error("live quote init error:", e); }}
  }}, 400);
  setInterval(function() {{
    if (document.visibilityState === "visible" && isTaipeiTradingHoursNow()) {{
      try {{ refreshLiveRealtimeQuotes(false); }} catch (e) {{}}
    }}
  }}, 30000);
}})();
</script>
</body>
</html>
"""


def write_html_report(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)
    return path
