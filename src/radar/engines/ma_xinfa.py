"""馬克羊心法（純離線、確定性；嚴禁聯網）。

心法原文要點（只用以下內容，不編造）：
- 核心：正期望值＋規則套利，長期反覆執行；只做送分題，不強求每題都答；
  長期偏多；槓桿 1.2～1.5 倍，12 月可再加約 0.5 倍，絕不超過 3 倍；
  區分籌碼洗盤與基本面轉壞。
- 馬推推（做法 1，規則綁定事件套利）：招式 A 大台／小台／微台價格脫鉤套利
  （同標的、正常價差極小，某規格貴出 50～60 點等不合理價差時，等量反向、
  沖銷釋放保證金、可重複循環；官方修復後短期難再出現）；招式 B 台指期跌停時
  必歸零 Put 賣方（台股 10% 漲跌幅，履約價低於次日跌停價的 Put 規則上必歸零，
  造市商定價失靈時報價可達 10 點／500 元至 800 元以上，賣出賺權利金）。
- 波波操（做法 2，季節性＋籌碼洗盤波段多單）：大盤融資維持率跌至 130% 以下
  （如 120% 多）且融資餘額大幅減少；12 月統計上漲機率高，可加碼；首選低
  forward PE、強剛需電子鏈（記憶體／HBM、半導體、被動元件），避開高本益比
  夢想股（光通訊為例）。

本模組只實作可由公開日資料確定性判定的部分：
- 馬推推：兩個招式皆需即時報價（期貨各規格買賣價、TXO 各履約價報價），
  系統目前沒有這個 feed，故監控卡一律顯示「待即時報價」，絕不編造即時
  觸發訊號；日資料只能事後標出「出現過跌停日」。
- 波波操：三層閘門（市場／季節／個股）皆為確定性程式計算，絕不由 LLM 計算。
  forward PE 系統沒有，以本益比代理（forward EPS 優先，缺時用 trailing PE），
  並在程式與顯示上誠實註明是代理指標。

門檻定義（皆為明確數字，見常數註解）：
- 維持率閘門：大盤融資維持率「估算值」＜130%（心法原文）。
  證交所未每日公布全市場整戶維持率，FinMind 的
  TaiwanTotalExchangeMarginMaintenance 需付費層級（免費呼叫回 400）；
  估算式＝上市每檔融資今日餘額（張）×1000×當日收盤價之總和 ÷ 上市融資
  餘額金額（TWSE MI_MARGN＋FinMind MarginPurchaseMoney）。不同平台算法
  結果會有數個百分點差異，本值僅供閘門參考，不得視為官方數字。
- 「大幅減少」：融資餘額金額 5 個交易日減少 ≥5%。
  （5 個交易日為一週交易量級；5% 為一週內顯著去槓桿的明確門檻。
  對照：2026-11-17→12-07 上市融資餘額由約 5,087 億元降至約 4,276 億元，
  約 -16%，遠超本門檻。）
- 季節閘門：交易日月份為 12 月。
- 低估值代理：本益比代理值 ≤20（低於初篩 max_pe 35 的嚴格值）；
  高本益比夢想股排除線：代理值 ＞30，或名稱／產業含光通訊相關關鍵字。
- 大盤跌停日（事後標記）：加權指數單日收盤跌幅達 9%（接近 10% 漲跌幅限制；
  指數本身無漲跌幅限制，9% 為事後標記門檻；盤中觸及跌停無法由日資料觀測）。
"""
from __future__ import annotations

import datetime
from typing import Optional

from radar.schemas import (
    BoboCaoTag,
    MaTuiTuiCard,
    MarketMarginDaily,
    MarketMarginState,
)

# --- 門檻常數（settings.yaml 的 ma_xinfa 區塊可覆寫；見 ma_xinfa_thresholds_from_settings）---
MAINTENANCE_RATIO_GATE_PCT = 130.0
MARGIN_MONEY_DROP_5D_PCT = 5.0
SEASON_MONTH = 12
MAX_PE_PROXY = 20.0
DREAM_PE_PROXY = 30.0
LIMIT_DOWN_DAILY_PCT = 9.0

# --- 強剛需電子鏈（官方中文產業／yahoo 英文產業／名稱關鍵字；三者任一命中即算）---
STRONG_CHAIN_INDUSTRY_KEYWORDS: tuple[str, ...] = (
    "半導體",
    "電子零組件",
    "Semiconductor",
    "Electronic Components",
)
STRONG_CHAIN_NAME_KEYWORDS: tuple[str, ...] = (
    "記憶體",
    "HBM",
    "半導體",
    "被動元件",
)
# 高本益比夢想股排除（光通訊為例）：名稱／產業含以下關鍵字即排除，
# 與本益比代理值 ＞30 的排除線並行。
DREAM_STOCK_KEYWORDS: tuple[str, ...] = (
    "光通訊",
    "光纖",
    "Communication Equipment",
)

# --- 馬推推監控卡固定顯示文字（中文原文）---
MA_TUI_TUI_TITLE = "🐑 馬推推 · 事件套利監控"
MA_TUI_TUI_NICKNAME_NOTE = "「穩賺不賠」僅為暱稱，不代表保證獲利。"
MA_TUI_TUI_MOVE_A = (
    "招式 A — 大台／小台／微台價格脫鉤套利：同標的、正常價差極小，"
    "某規格貴出 50～60 點等不合理價差時，等量反向、沖銷釋放保證金、可重複循環；"
    "官方修復後短期難再出現。"
)
MA_TUI_TUI_MOVE_B = (
    "招式 B — 台指期跌停時必歸零 Put 賣方：台股 10% 漲跌幅，"
    "履約價低於次日跌停價的 Put 規則上必歸零，造市商定價失靈時報價可達 "
    "10 點／500 元至 800 元以上，賣出賺權利金。"
)
MA_TUI_TUI_NO_FEED = (
    "待即時報價：需期貨各規格即時買賣價（招式 A）／TXO 各履約價即時報價"
    "（招式 B），目前未接即時報價 feed，不編造即時觸發訊號。"
)
MA_TUI_TUI_RISK_NOTES: tuple[str, ...] = (
    "風險註記：招式 A 交易所可能認定錯誤交易而取消，兩腿成交有時間差風險；"
    "招式 B「必歸零」只對快到期 Put 成立，長到期 Put 之後幾天連續跌停仍可進價內，"
    "大量賣出有尾部風險。",
    "官方修復脫鉤價差後，招式 A 短期難再出現。",
)
BOBO_CAO_WARNING = "季節性與籌碼訊號是歷史傾向，不是保證。"


def ma_xinfa_thresholds_from_settings(
    settings: Optional[dict] = None,
) -> dict[str, float]:
    """從 settings.yaml 的 ma_xinfa 區塊讀門檻；缺省時用本模組常數預設值。"""
    block = (settings or {}).get("ma_xinfa") or {}

    def _f(key: str, default: float) -> float:
        try:
            return float(block.get(key, default))
        except (TypeError, ValueError):
            return default

    return {
        "maintenance_ratio_gate_pct": _f(
            "maintenance_ratio_gate_pct", MAINTENANCE_RATIO_GATE_PCT
        ),
        "margin_money_drop_5d_pct": _f(
            "margin_money_drop_5d_pct", MARGIN_MONEY_DROP_5D_PCT
        ),
        "season_month": _f("season_month", float(SEASON_MONTH)),
        "max_pe_proxy": _f("max_pe_proxy", MAX_PE_PROXY),
        "dream_pe_proxy": _f("dream_pe_proxy", DREAM_PE_PROXY),
        "limit_down_daily_pct": _f("limit_down_daily_pct", LIMIT_DOWN_DAILY_PCT),
    }


def compute_market_margin_state(
    money_records: list[MarketMarginDaily],
    margin_lots_by_code: dict[str, int],
    close_by_code: dict[str, float],
    trade_date: str = "",
    *,
    maintenance_ratio_gate_pct: float = MAINTENANCE_RATIO_GATE_PCT,
    margin_money_drop_5d_pct: float = MARGIN_MONEY_DROP_5D_PCT,
) -> MarketMarginState:
    """由全市場融資餘額金額序列＋上市每檔融資餘額張數＋收盤價，計算市場閘門狀態。

    維持率估算式＝Σ(每檔融資今日餘額張數×1000×收盤價)÷最新融資餘額金額。
    融資餘額 5 日變化＝（最新金額－5 個交易日前金額）÷5 個交易日前金額。
    任一數據缺失時對應閘門不通過，data_status 為「資料不足」。
    """
    notes = [
        "大盤融資維持率為估算值（Σ每檔融資餘額張數×收盤價÷融資餘額金額），"
        "證交所未每日公布全市場整戶維持率；不同平台算法結果會有數個百分點差異，"
        "本值僅供閘門參考，不得視為官方數字。",
        "「大幅減少」定義：融資餘額金額 5 個交易日減少 ≥"
        f"{margin_money_drop_5d_pct:.0f}%。",
    ]
    state = MarketMarginState(
        trade_date=trade_date,
        notes=notes,
    )
    ordered = [r for r in sorted(money_records, key=lambda x: x.date) if r.date]
    state.margin_money_history_days = len(ordered)
    if ordered:
        latest = ordered[-1]
        state.margin_money_balance = latest.margin_money_balance
        if len(ordered) >= 6:
            base = ordered[-6]
            if (
                base.margin_money_balance
                and base.margin_money_balance > 0
                and latest.margin_money_balance is not None
            ):
                state.margin_money_5d_change_pct = round(
                    (latest.margin_money_balance - base.margin_money_balance)
                    / base.margin_money_balance
                    * 100.0,
                    2,
                )
    # 維持率估算：分子需每檔張數與收盤價，分母需最新融資餘額金額。
    if state.margin_money_balance and state.margin_money_balance > 0:
        numerator = 0.0
        matched = 0
        for code, lots in (margin_lots_by_code or {}).items():
            close = close_by_code.get(str(code).upper())
            if close is None or close <= 0 or not lots:
                continue
            numerator += float(lots) * 1000.0 * float(close)
            matched += 1
        if numerator > 0 and matched > 0:
            state.maintenance_ratio_estimate = round(
                numerator / float(state.margin_money_balance) * 100.0, 1
            )
    ratio_ok = (
        state.maintenance_ratio_estimate is not None
        and state.maintenance_ratio_estimate < maintenance_ratio_gate_pct
    )
    drop_ok = (
        state.margin_money_5d_change_pct is not None
        and state.margin_money_5d_change_pct <= -margin_money_drop_5d_pct
    )
    state.maintenance_ratio_gate = bool(ratio_ok)
    state.margin_drop_gate = bool(drop_ok)
    state.market_gate_passed = bool(ratio_ok and drop_ok)
    if state.maintenance_ratio_estimate is not None and state.margin_money_5d_change_pct is not None:
        state.data_status = "完整"
    elif state.maintenance_ratio_estimate is not None or state.margin_money_5d_change_pct is not None:
        state.data_status = "部分缺失"
        notes.append("維持率估算或融資餘額 5 日變化其一缺資料，市場閘門不通過。")
    else:
        state.data_status = "資料不足"
        notes.append("維持率估算與融資餘額 5 日變化皆缺資料，市場閘門不通過。")
    return state


def detect_limit_down_days(
    taiex_closes: list[tuple[str, float]],
    *,
    limit_down_daily_pct: float = LIMIT_DOWN_DAILY_PCT,
    lookback_trading_days: int = 2,
) -> list[str]:
    """由加權指數（日期，收盤）序列，事後標出最近 lookback 個交易日中
    單日收盤跌幅達門檻的日期（大盤跌停日）。僅為事後標記，不代表當下可交易；
    盤中觸及跌停無法由日資料觀測。"""
    if not taiex_closes or lookback_trading_days < 1:
        return []
    ordered = sorted(taiex_closes, key=lambda x: x[0])
    window = ordered[-(lookback_trading_days + 1):]
    out: list[str] = []
    for i in range(1, len(window)):
        prev_date, prev_close = window[i - 1]
        cur_date, cur_close = window[i]
        if prev_close and prev_close > 0 and cur_close:
            pct = (cur_close - prev_close) / prev_close * 100.0
            if pct <= -limit_down_daily_pct:
                out.append(cur_date)
    return out


def build_ma_tui_tui_card(
    trade_date: str = "",
    taiex_closes: Optional[list[tuple[str, float]]] = None,
    *,
    realtime_feed_available: bool = False,
    limit_down_daily_pct: float = LIMIT_DOWN_DAILY_PCT,
) -> MaTuiTuiCard:
    """建立馬推推監控卡。realtime_feed_available 目前恆為 False（系統未接
    即時報價 feed）；接通前兩個招式一律顯示「待即時報價」，絕不編造觸發訊號。"""
    limit_down_dates = detect_limit_down_days(
        list(taiex_closes or []),
        limit_down_daily_pct=limit_down_daily_pct,
    )
    if limit_down_dates:
        limit_note = (
            "日資料事後標記："
            + "、".join(limit_down_dates)
            + " 加權指數單日收盤跌幅達 9%（大盤跌停日，僅為事後標記，"
            "不代表當下可交易；招式 B 仍須即時報價確認）。"
        )
    else:
        limit_note = (
            "日資料事後標記：最近兩個交易日無大盤跌停日"
            "（加權指數單日收盤跌幅未達 9%）。"
        )
    feed_status = "已接通" if realtime_feed_available else "待即時報價"
    return MaTuiTuiCard(
        trade_date=trade_date,
        realtime_feed_status=feed_status,
        limit_down_dates=limit_down_dates,
        display_lines=[
            MA_TUI_TUI_MOVE_A,
            MA_TUI_TUI_MOVE_B,
            MA_TUI_TUI_NO_FEED if not realtime_feed_available else "",
            limit_note,
        ],
        risk_notes=list(MA_TUI_TUI_RISK_NOTES),
    )


def classify_bobo_chain(industry: str = "", name: str = "") -> tuple[bool, str]:
    """判定是否屬於強剛需電子鏈（記憶體／HBM、半導體、被動元件）。

    命中官方產業「半導體業／電子零組件業」（或 yahoo 英文對應產業）或名稱
    含記憶體／HBM／半導體／被動元件關鍵字者為是；其餘產業（如光電業）不算，
    即使名稱含光通訊亦先排除（見 evaluate_bobo_cao 的夢想股排除）。
    """
    hay_ind = (industry or "").strip()
    hay_name = (name or "").strip()
    if any(k in hay_ind for k in STRONG_CHAIN_INDUSTRY_KEYWORDS):
        return True, f"強剛需電子鏈（產業：{hay_ind}）"
    if any(k in hay_name for k in STRONG_CHAIN_NAME_KEYWORDS):
        return True, f"強剛需電子鏈（名稱：{hay_name}）"
    return False, f"非強剛需電子鏈（產業：{hay_ind or '–'}）"


def pe_proxy_value(
    close: Optional[float],
    forward_eps: Optional[float],
    trailing_pe: Optional[float],
) -> tuple[Optional[float], str]:
    """本益比代理值：forward PE 系統沒有，以收盤價／forward EPS 優先，
    缺時用 trailing PE；皆無時回傳 (None, "")，絕不編數字。
    回傳 (代理值, 來源："forward" / "trailing" / "")。"""
    if close and close > 0 and forward_eps and forward_eps > 0:
        return round(close / forward_eps, 1), "forward"
    if trailing_pe is not None and trailing_pe > 0:
        return round(trailing_pe, 1), "trailing"
    return None, ""


def evaluate_bobo_cao(
    *,
    code: str = "",
    name: str = "",
    industry: str = "",
    close: Optional[float] = None,
    forward_eps: Optional[float] = None,
    trailing_pe: Optional[float] = None,
    revenue_yoy_pct: Optional[float] = None,
    revenue_cum_yoy_pct: Optional[float] = None,
    market_state: Optional[MarketMarginState] = None,
    trade_date: str = "",
    thresholds: Optional[dict[str, float]] = None,
) -> BoboCaoTag:
    """三層閘門判定「波波操」標籤（缺一不可；缺資料時該層不通過）。

    - 市場閘門：market_state.market_gate_passed（維持率估算＜130% 且
      融資餘額金額 5 個交易日減少 ≥5%）。
    - 季節閘門：trade_date 月份為 12 月。
    - 個股條件：強剛需電子鏈，且本益比代理值 ≤20 且營收 YoY＞0（累計 YoY
      優先，缺時用單月 YoY）；代理值 ＞30 或名稱／產業含光通訊關鍵字者排除
      （高本益比夢想股）。
    """
    th = thresholds or ma_xinfa_thresholds_from_settings()
    max_pe = th.get("max_pe_proxy", MAX_PE_PROXY)
    dream_pe = th.get("dream_pe_proxy", DREAM_PE_PROXY)
    season_month = int(th.get("season_month", float(SEASON_MONTH)))

    tag = BoboCaoTag(industry=industry or "")
    reasons: list[str] = []
    missing_data = False

    # 市場閘門
    tag.market_gate_passed = bool(market_state and market_state.market_gate_passed)
    if market_state is not None:
        tag.maintenance_ratio_estimate = market_state.maintenance_ratio_estimate
        tag.margin_money_5d_change_pct = market_state.margin_money_5d_change_pct
    if tag.market_gate_passed:
        reasons.append(
            f"市場閘門通過：大盤融資維持率估算值 "
            f"{tag.maintenance_ratio_estimate}%＜130%，融資餘額金額 5 日減少 "
            f"{abs(tag.margin_money_5d_change_pct or 0):.1f}%"
        )
    elif market_state is None or market_state.data_status in ("資料不足", "部分缺失"):
        reasons.append("市場閘門未通過：融資維持率／融資餘額資料不足")
        missing_data = True
    else:
        reasons.append(
            "市場閘門未通過：維持率估算值 "
            f"{tag.maintenance_ratio_estimate if tag.maintenance_ratio_estimate is not None else '–'}%／"
            f"融資餘額 5 日變化 "
            f"{tag.margin_money_5d_change_pct if tag.margin_money_5d_change_pct is not None else '–'}%"
        )

    # 季節閘門
    month: Optional[int] = None
    try:
        month = datetime.date.fromisoformat(str(trade_date)[:10]).month
    except (ValueError, TypeError):
        month = None
    tag.season_gate_passed = month == season_month
    if tag.season_gate_passed:
        reasons.append("季節閘門通過：12 月")
    else:
        reasons.append(f"季節閘門未通過：交易日月份為 {month if month else '–'}，非 12 月")

    # 個股條件
    is_chain, chain_reason = classify_bobo_chain(industry, name)
    pe_val, pe_kind = pe_proxy_value(close, forward_eps, trailing_pe)
    tag.pe_proxy = pe_val
    tag.pe_proxy_kind = pe_kind
    rev_yoy = (
        revenue_cum_yoy_pct
        if revenue_cum_yoy_pct is not None
        else revenue_yoy_pct
    )
    tag.revenue_yoy_pct = rev_yoy
    hay = f"{industry or ''} {name or ''}"
    is_dream = any(k in hay for k in DREAM_STOCK_KEYWORDS) or (
        pe_val is not None and pe_val > dream_pe
    )
    stock_ok = bool(
        is_chain
        and not is_dream
        and pe_val is not None
        and pe_val <= max_pe
        and rev_yoy is not None
        and rev_yoy > 0
    )
    tag.stock_gate_passed = stock_ok
    if stock_ok:
        pe_src = "forward PE" if pe_kind == "forward" else "trailing PE（代理）"
        reasons.append(
            f"個股條件通過：{chain_reason}；本益比代理值 {pe_val}（{pe_src}）≤{max_pe:.0f}；"
            f"營收 YoY {rev_yoy:+.1f}%＞0"
        )
    else:
        detail: list[str] = [chain_reason]
        if is_dream:
            detail.append("屬高本益比夢想股（光通訊為例），排除")
        if pe_val is None:
            detail.append("本益比缺資料（代理值無法計算）")
            missing_data = True
        elif pe_val > max_pe:
            detail.append(f"本益比代理值 {pe_val}＞{max_pe:.0f}")
        if rev_yoy is None:
            detail.append("營收 YoY 缺資料")
            missing_data = True
        elif rev_yoy <= 0:
            detail.append(f"營收 YoY {rev_yoy:+.1f}% 未＞0")
        reasons.append("個股條件未通過：" + "；".join(detail))

    tag.tagged = bool(
        tag.market_gate_passed and tag.season_gate_passed and tag.stock_gate_passed
    )
    if tag.tagged:
        reasons.append(BOBO_CAO_WARNING)
    tag.data_status = (
        "資料不足" if missing_data else ("完整" if tag.tagged else "條件未符")
    )
    tag.reasons = reasons
    return tag
