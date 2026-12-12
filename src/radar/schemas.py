from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field

MarketType = Literal["TW", "TWO"]
HoldingMarketType = Literal["TW", "TWO", "US"]
ActionType = Literal["分批低接", "續抱", "觀望", "減碼", "避開", "風控迴避"]
ConfidenceType = Literal["高", "中", "低"]
CredibilityType = Literal["官方", "已確認", "多方報導", "未證實"]
RiskLevelType = Literal["low", "medium", "high"]
SecurityCategoryType = Literal["stock", "etf", "bond_etf"]
ScreenerActionType = Literal["建議加碼", "建議續抱", "趨勢觀察", "風控迴避"]

# 三刀流（60 分 K）顏色固定不變：張飛 20MA 藍、關羽 60MA 綠、劉備 240MA 橘。
# 台股 09:00–13:30 一天約 4 根完整 60 分 K 加一根 30 分鐘尾巴，
# 故 240MA ≈ 53–60 個交易日 ≈ 季線（海外期貨近 24 小時交易，同名均線對應天數不同）。
BLADE_COLORS: dict[str, str] = {"ma20": "#3B82F6", "ma60": "#22C55E", "ma240": "#F59E0B"}
BladeFormationType = Literal["多方排列", "空方排列", "糾結", "資料不足"]
LowZoneStateType = Literal["正常", "恐慌區", "投降日", "資料不足"]


class WatchlistItem(BaseModel):
    code: str
    name: str
    market: MarketType = "TW"
    en_keywords: Optional[str] = None
    group: str = "自選股1"
    groups: list[str] = Field(default_factory=lambda: ["自選股1"])


class GlobalMarketQuote(BaseModel):
    symbol: str
    name: str
    region: Literal["US", "IN"]
    trade_date: str = ""
    close: float
    change: float = 0.0
    pct_change: float = 0.0
    sparkline: list[float] = Field(default_factory=list)
    ohlc_1y: list[list[float]] = Field(default_factory=list)
    dates_1y: list[str] = Field(default_factory=list)
    volumes_1y: list[float] = Field(default_factory=list)
    macd_1y: list[list[float]] = Field(default_factory=list)


class MarketIndexQuote(BaseModel):
    symbol: str
    name: str
    category: Literal["tw_index", "tw_sector", "futures", "fx", "macro"]
    trade_date: str = ""
    close: float
    change: float = 0.0
    pct_change: float = 0.0
    turnover_b: Optional[float] = None
    sparkline: list[float] = Field(default_factory=list)
    ohlc_1y: list[list[float]] = Field(default_factory=list)
    dates_1y: list[str] = Field(default_factory=list)
    volumes_1y: list[float] = Field(default_factory=list)
    note: str = ""


class FuturesChipsSummary(BaseModel):
    trade_date: str
    contract: str = "TX"
    foreign_net_oi: int = 0
    trust_net_oi: int = 0
    dealer_net_oi: int = 0
    foreign_daily_net: int = 0


class MarketBreadthBucket(BaseModel):
    label: str
    count: int
    tone: Literal["up", "flat", "down"]


class MarketBreadthSnapshot(BaseModel):
    trade_date: str = ""
    total_stocks: int = 0
    limit_up_count: int = 0
    limit_down_count: int = 0
    up_count: int = 0
    flat_count: int = 0
    down_count: int = 0
    buckets: list[MarketBreadthBucket] = Field(default_factory=list)


class HotStockItem(BaseModel):
    code: str
    name: str
    market: MarketType
    industry: str = ""
    close: float
    change: float = 0.0
    pct_change: float = 0.0
    volume_lots: int = 0
    turnover_m: float = 0.0
    is_limit_up: bool = False
    is_limit_down: bool = False
    margin_balance: Optional[int] = None
    short_margin_ratio_pct: Optional[float] = None
    whale_400_pct: Optional[float] = None
    whale_1000_pct: Optional[float] = None


class PcrDailyRecord(BaseModel):
    """台指選（TXO）單日 Put/Call 彙總。成交量比為主指標（含夜盤），未平倉量比僅供參考。

    來源：FinMind TaiwanOptionDaily（data_id=TXO），以 date 彙總全部 call_put 與
    trading_session（日盤 position＋夜盤 after_market），與期交所公布之成交量比一致
    （2026-12-01 驗證：1.1584＝115.84%；2026-12-02：0.9732＝97.32%）。
    """

    date: str
    put_volume: int = 0
    call_volume: int = 0
    volume_pcr: Optional[float] = None
    put_oi: int = 0
    call_oi: int = 0
    oi_pcr: Optional[float] = None
    volume_pcr_ma5: Optional[float] = None


class MarketMarginDaily(BaseModel):
    """全市場融資融券總量單日紀錄（上市）。

    來源：FinMind TaiwanStockTotalMarginPurchaseShortSale（免費層級，無需 token）。
    name=MarginPurchaseMoney 為上市融資餘額「金額」（元）；
    name=MarginPurchase 為上市融資餘額（張）；name=ShortSale 為上市融券餘額（張）。
    2026-12-07 驗證：MarginPurchaseMoney TodayBalance=427,640,528,000 元，
    與公開報導之上市融資餘額 4,276.4 億元一致。
    """

    date: str
    margin_money_balance: Optional[int] = None
    margin_lots_balance: Optional[int] = None
    short_lots_balance: Optional[int] = None


class MarketMarginState(BaseModel):
    """馬克羊心法「波波操」市場閘門狀態（純確定性計算；詳見 docs/ma-xinfa.md）。

    市場閘門須同時通過：大盤融資維持率（估算值）＜130%，且融資餘額金額
    5 個交易日減少 ≥5%（「大幅減少」的明確定義）。
    維持率為估算值：證交所未每日公布全市場整戶維持率，FinMind 的
    TaiwanTotalExchangeMarginMaintenance 需付費層級；本值以公開資料估算——
    分子＝上市每檔融資今日餘額（張）×1000×當日收盤價之總和（TWSE MI_MARGN），
    分母＝上市融資餘額金額（FinMind MarginPurchaseMoney）。不同平台算法
    結果會有數個百分點差異，本值僅供閘門參考，不得視為官方數字。
    任一數據缺失時對應閘門不通過，data_status 註明「資料不足」，絕不編數字。
    """

    trade_date: str = ""
    maintenance_ratio_estimate: Optional[float] = None
    margin_money_balance: Optional[int] = None
    margin_money_5d_change_pct: Optional[float] = None
    margin_money_history_days: int = 0
    maintenance_ratio_gate: bool = False
    margin_drop_gate: bool = False
    market_gate_passed: bool = False
    data_status: str = "資料不足"
    source: str = (
        "FinMind TaiwanStockTotalMarginPurchaseShortSale + "
        "TWSE MI_MARGN + 全市場收盤價（維持率為估算值，非官方公布）"
    )
    notes: list[str] = Field(default_factory=list)


class MaTuiTuiCard(BaseModel):
    """馬克羊心法「馬推推」市場層級監控卡（事件套利；詳見 docs/ma-xinfa.md）。

    兩個招式皆需即時報價（期貨各規格買賣價、TXO 各履約價報價），目前系統
    沒有這個 feed；未接通時 realtime_feed_status 為「待即時報價」，
    絕不編造即時觸發訊號。日資料只能事後標記：limit_down_dates 列出
    最近兩個交易日中加權指數單日收盤跌幅達 9% 的日期（大盤跌停日，
    僅為事後標記，不代表當下可交易；盤中觸及跌停無法由日資料觀測）。
    display_lines / risk_notes 為卡片固定顯示文字（中文原文），
    「穩賺不賠」僅作暱稱，顯示中不得寫成保證獲利。
    """

    trade_date: str = ""
    realtime_feed_status: str = "待即時報價"
    limit_down_dates: list[str] = Field(default_factory=list)
    display_lines: list[str] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)
    source: str = "日資料（加權指數收盤）；即時報價 feed 未接通"


class BoboCaoTag(BaseModel):
    """馬克羊心法「波波操」個股標籤（季節性＋籌碼洗盤波段多單；詳見 docs/ma-xinfa.md）。

    三層閘門缺一不可：市場閘門（大盤融資維持率估算值＜130% 且融資餘額金額
    5 個交易日減少 ≥5%）、季節閘門（12 月）、個股條件（低估值代理＋強剛需
    電子鏈，避開高本益比夢想股）。forward PE 系統沒有，本益比為代理指標：
    pe_proxy 優先用 forward EPS（收盤價／forward EPS），缺時用 trailing PE，
    pe_proxy_kind 註明來源。季節性與籌碼訊號是歷史傾向，不是保證。
    """

    tagged: bool = False
    market_gate_passed: bool = False
    season_gate_passed: bool = False
    stock_gate_passed: bool = False
    maintenance_ratio_estimate: Optional[float] = None
    margin_money_5d_change_pct: Optional[float] = None
    pe_proxy: Optional[float] = None
    pe_proxy_kind: str = ""
    revenue_yoy_pct: Optional[float] = None
    industry: str = ""
    reasons: list[str] = Field(default_factory=list)
    data_status: str = "資料不足"


class LowZoneState(BaseModel):
    """低位區綜合判斷：TAIFEX 台指選 PCR（5 日均、單日）＋美股 VIX（全球恐慌輸入）。

    門檻以百分位法校準（FinMind TXO，2024-01-02～2026-12-07，709 個交易日）：
    單日成交量 PCR p50=1.00／p90=1.17／p95=1.22；5 日均 p50=1.00／p90=1.10／p95=1.13。
    恐慌區＝5 日均 >= 1.10；投降日＝單日 >= 1.22 且同日 VIX >= 30。
    重要限制：台股三次重挫日（2024-08-05、2025-04-07、2026-07-29）單日 PCR 為
    0.69／0.91／1.00，均未達投降門檻；本訊號尚未驗證為台股底部指標，門檻為暫定值，
    詳見 docs/LOW_ZONE_CALIBRATION.md，不得單獨作為買進依據。
    """

    trade_date: str = ""
    state: LowZoneStateType = "資料不足"
    volume_pcr: Optional[float] = None
    volume_pcr_ma5: Optional[float] = None
    oi_pcr: Optional[float] = None
    vix: Optional[float] = None
    panic_ma5_threshold: float = 1.10
    capitulation_day_threshold: float = 1.22
    vix_capitulation_threshold: float = 30.0
    history_days: int = 0
    source: str = "FinMind TaiwanOptionDaily (TXO)"
    notes: list[str] = Field(default_factory=list)


class TechSnapshot60m(BaseModel):
    """60 分 K 三刀流快照（另立於日線 TechSnapshot 之外，避免與日線 MA240＝年線混淆）。

    張飛 20MA（藍）／關羽 60MA（綠）／劉備 240MA（橘）。台股 09:00–13:30 一天約
    4 根完整 60 分 K 加一根 30 分鐘尾巴，故 240MA ≈ 53–60 個交易日 ≈ 季線。
    樣本不足時 ma240 為 None、formation 為「資料不足」，絕不編數字。
    """

    code: str
    date: str = ""
    last_bar: str = ""
    bars_count: int = 0
    close: Optional[float] = None
    ma20: Optional[float] = None
    ma60: Optional[float] = None
    ma240: Optional[float] = None
    formation: BladeFormationType = "資料不足"
    above_ma20: Optional[bool] = None
    above_ma60: Optional[bool] = None
    above_ma240: Optional[bool] = None
    reclaimed_ma240: bool = False
    broke_ma60: bool = False
    notes: list[str] = Field(default_factory=list)


class SixtyMinChart(BaseModel):
    """60 分 K 三刀流圖表資料（伺服器端確定性計算，JS 只負責繪圖、絕不重算均線）。

    ohlc 為 [開, 高, 低, 收]；ma20／ma60／ma240 為與 ohlc 對齊的均線序列，
    樣本不足處為 None；bars_count < 240 時 ma240 全為 None，前端顯示「資料不足」。
    僅保留最近 max_bars 根（預設 300 根，約 60 個交易日），避免頁面過大。
    """

    code: str
    dates: list[str] = Field(default_factory=list)
    ohlc: list[list[float]] = Field(default_factory=list)
    volumes: list[int] = Field(default_factory=list)
    ma20: list[Optional[float]] = Field(default_factory=list)
    ma60: list[Optional[float]] = Field(default_factory=list)
    ma240: list[Optional[float]] = Field(default_factory=list)
    bars_count: int = 0


class ActionListPick(BaseModel):
    """一鍵選／一鍵賣清單的單一條目。買進需三層皆過（市場層／個股層／風險層），
    賣出任一觸發條件成立即列入；reasons 逐條列出通過／觸發的條件，方便核對。"""

    code: str
    name: str
    market: MarketType = "TW"
    action: Literal["買進", "賣出"]
    score: Optional[float] = None
    close: Optional[float] = None
    pct_change: Optional[float] = None
    gates_passed: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    risk_reward: Optional[float] = None
    unrealized_roi_pct: Optional[float] = None
    # 三刀流（60 分 K）判讀：由 engines/action_lists.py 自 TechSnapshot60m 複製，
    # 僅供列表顯示，絕不以日線 MA20／MA60 冒充；None 表示 60 分 K 資料不足。
    blade_formation: Optional[str] = None
    blade_reclaimed_ma240: bool = False
    blade_broke_ma60: bool = False


class MarketDashboardData(BaseModel):
    generated_at: str = ""
    trade_date: str = ""
    major_indices: list[MarketIndexQuote] = Field(default_factory=list)
    sector_indices: list[MarketIndexQuote] = Field(default_factory=list)
    macro_indicators: list[MarketIndexQuote] = Field(default_factory=list)
    futures_chips: Optional[FuturesChipsSummary] = None
    breadth: Optional[MarketBreadthSnapshot] = None
    hot_rankings: dict[str, list[HotStockItem]] = Field(default_factory=dict)
    usd_twd_rate: float = 32.5
    low_zone: Optional[LowZoneState] = None
    # 馬克羊心法「馬推推」市場層級監控卡（事件套利；即時報價未接通時顯示「待即時報價」）。
    ma_tui_tui: Optional[MaTuiTuiCard] = None
    # 馬克羊心法「波波操」市場閘門狀態（全市場融資維持率估算＋融資餘額變化）。
    market_margin: Optional[MarketMarginState] = None


class DailyMarginRecord(BaseModel):
    date: str
    margin_balance: int
    margin_change: int = 0
    short_balance: int = 0
    short_change: int = 0
    offset_lots: int = 0


class MarginSnapshot(BaseModel):
    code: str
    market: MarketType
    latest_date: str = ""
    margin_balance: int = 0
    margin_change_1d: int = 0
    margin_change_5d: Optional[int] = None
    margin_utilization_pct: Optional[float] = None
    short_balance: int = 0
    short_change_1d: int = 0
    short_change_5d: Optional[int] = None
    short_margin_ratio_pct: Optional[float] = None
    daily_records: list[DailyMarginRecord] = Field(default_factory=list)


class TdccWeeklyRecord(BaseModel):
    date: str
    total_holders: int = 0
    retail_under10_pct: float = 0.0
    mid_10_400_pct: float = 0.0
    whale_400_pct: float = 0.0
    whale_1000_pct: float = 0.0
    whale_400_holders: int = 0
    whale_1000_holders: int = 0


class TdccSnapshot(BaseModel):
    code: str
    latest_date: str = ""
    total_holders: int = 0
    retail_under10_pct: float = 0.0
    mid_10_400_pct: float = 0.0
    whale_400_pct: float = 0.0
    whale_1000_pct: float = 0.0
    whale_400_holders: int = 0
    whale_1000_holders: int = 0
    whale_400_wow_diff: Optional[float] = None
    whale_1000_wow_diff: Optional[float] = None
    weekly_history: list[TdccWeeklyRecord] = Field(default_factory=list)


class RegulatoryAlertItem(BaseModel):
    code: str
    name: str
    market: MarketType
    alert_type: Literal["disposal", "notice"]
    announce_date: str = ""
    period: str = ""
    measures: str = ""
    reason: str = ""
    count: int = 1
    close: Optional[float] = None
    is_active: bool = True


class SecurityInfo(BaseModel):
    code: str
    name: str
    market: MarketType
    industry: str = ""
    security_type: SecurityCategoryType = "stock"


class TechSnapshot(BaseModel):
    date: str
    close: float
    pct_change: float
    volume_lots: int
    vol_ma5_lots: int
    ma5: float
    ma10: float
    ma20: float
    ma60: Optional[float] = None
    kd_k: float
    kd_d: float
    rsi14: float
    macd_hist: float
    atr14: float
    support_20d: float
    resistance_20d: float
    bias_ma5_pct: float = 0.0
    ma_bull_aligned: bool = False
    best_four_buy: list[str] = Field(default_factory=list)
    best_four_sell: list[str] = Field(default_factory=list)
    tech_score: int
    tech_reasons: list[str]


class QuarterlyEpsItem(BaseModel):
    period: str
    eps: Optional[float] = None
    revenue_b: Optional[float] = None
    net_income_b: Optional[float] = None


class ValuationSnapshot(BaseModel):
    code: str
    sector: str = ""
    industry: str = ""
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    dividend_yield_pct: Optional[float] = None
    trailing_eps: Optional[float] = None
    forward_eps: Optional[float] = None
    book_value: Optional[float] = None
    market_cap_b: Optional[float] = None
    quarterly_history: list[QuarterlyEpsItem] = Field(default_factory=list)


class FactorScores(BaseModel):
    momentum: float
    stability: float
    chips: float
    value: float
    composite_score: float
    volatility_20d_pct: Optional[float] = None
    max_drawdown_20d_pct: Optional[float] = None
    pullback_to_ma20_pct: Optional[float] = None
    overhead_supply_pct: Optional[float] = None
    ref_buy_low: float
    ref_buy_high: float
    ref_stop_loss: float
    ref_target_price: float


class RiskAssessment(BaseModel):
    risk_score: float
    risk_level: RiskLevelType
    risk_penalty: float
    red_flags: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    red_flag_capped: bool = False
    adjusted_score: float


class MopsRecord(BaseModel):
    news_id: str
    code: str
    company_name: str
    market: MarketType
    announce_date: str
    announce_time: str = ""
    subject: str


class MonthlyRevenueSnapshot(BaseModel):
    code: str
    company_name: str
    market: MarketType
    year_month: str
    revenue_k: Optional[float] = None
    mom_pct: Optional[float] = None
    yoy_pct: Optional[float] = None
    cum_revenue_k: Optional[float] = None
    cum_yoy_pct: Optional[float] = None


class DailyChipsRecord(BaseModel):
    date: str
    foreign_lots: int
    trust_lots: int
    dealer_lots: int
    total_lots: int


class ChipsSnapshot(BaseModel):
    code: str
    market: MarketType
    latest_date: str
    days_collected: int
    foreign_1d_lots: int
    trust_1d_lots: int
    dealer_1d_lots: int
    total_1d_lots: int
    foreign_5d_lots: int
    trust_5d_lots: int
    dealer_5d_lots: int
    total_5d_lots: int
    foreign_streak_days: int
    trust_streak_days: int
    has_full_5d: bool = True
    daily_records: list[DailyChipsRecord] = Field(default_factory=list)


class NewsItem(BaseModel):
    news_id: str
    source: str
    published_at: str
    title: str
    is_official: bool = False


class SourceHealth(BaseModel):
    source_name: str
    ok: bool
    record_count: int = 0
    from_cache: bool = False
    error: Optional[str] = None


class DataGateResult(BaseModel):
    passed: bool
    blocking_errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    source_health: list[SourceHealth] = Field(default_factory=list)


class StockDataBundle(BaseModel):
    item: WatchlistItem
    tech: Optional[TechSnapshot] = None
    valuation: Optional[ValuationSnapshot] = None
    mops: list[MopsRecord] = Field(default_factory=list)
    revenue: Optional[MonthlyRevenueSnapshot] = None
    chips: Optional[ChipsSnapshot] = None
    margin: Optional[MarginSnapshot] = None
    tdcc: Optional[TdccSnapshot] = None
    news: list[NewsItem] = Field(default_factory=list)
    data_gate: DataGateResult


class NewsVerdict(BaseModel):
    news_id: str
    sentiment: Literal[-1, 0, 1]
    credibility: CredibilityType
    summary: str


class AISignalDraft(BaseModel):
    action: ActionType
    confidence: ConfidenceType
    buy_low: Optional[float] = None
    buy_high: Optional[float] = None
    stop_loss: float
    target_price: float
    thesis: str = ""
    catalysts: list[str] = Field(default_factory=list)
    watch_items: list[str] = Field(default_factory=list)
    invalidators: list[str] = Field(default_factory=list)
    news_verdicts: list[NewsVerdict] = Field(default_factory=list)
    rationale: str


class GateResult(BaseModel):
    passed: bool
    violations: list[str] = Field(default_factory=list)
    final_action: ActionType
    override_reason: Optional[str] = None
    computed_rr: Optional[float] = None
    computed_news_score: float = 0.0


class MustbuyAlert(BaseModel):
    """STK-09 強勢警示（未回測）v1 payload (engine: radar.engines.mustbuy_alert)."""

    label: str = "強勢警示（未回測）"
    price_basis: str = "unadjusted"
    data_status: str = "資料不足"
    any_triggered: bool = False
    greyed_out: bool = False
    overrides_anti_trap: bool = False
    anti_trap_status: str = "unknown"
    anti_trap_severity: Optional[str] = None
    anti_trap_excluded: bool = True
    metrics: dict[str, object] = Field(default_factory=dict)
    alerts: list[dict[str, object]] = Field(default_factory=list)
    display: list[dict[str, object]] = Field(default_factory=list)
    params: dict[str, float] = Field(default_factory=dict)


class StockReportRecord(BaseModel):
    item: WatchlistItem
    data_gate: DataGateResult
    tech: Optional[TechSnapshot] = None
    valuation: Optional[ValuationSnapshot] = None
    revenue: Optional[MonthlyRevenueSnapshot] = None
    chips: Optional[ChipsSnapshot] = None
    margin: Optional[MarginSnapshot] = None
    tdcc: Optional[TdccSnapshot] = None
    news: list[NewsItem] = Field(default_factory=list)
    kline_20d: list[list[float]] = Field(default_factory=list)
    ohlc_1y: list[list[float]] = Field(default_factory=list)
    ohlc_dates_1y: list[str] = Field(default_factory=list)
    volumes_1y: list[int] = Field(default_factory=list)
    macd_1y: list[list[float]] = Field(default_factory=list)
    intraday_5m: list[list[object]] = Field(default_factory=list)
    tech_60m: Optional[TechSnapshot60m] = None
    chart_60m: Optional[SixtyMinChart] = None
    prev_close: Optional[float] = None
    day_open: Optional[float] = None
    day_high: Optional[float] = None
    day_low: Optional[float] = None
    prev_volume_lots: Optional[int] = None
    regulatory_alerts: list[RegulatoryAlertItem] = Field(default_factory=list)
    tf_metrics: dict[str, dict[str, object]] = Field(default_factory=dict)
    constitution_tags: list[dict[str, str]] = Field(default_factory=list)
    time_machine: Optional[dict[str, object]] = None
    factors: Optional[FactorScores] = None
    risk: Optional[RiskAssessment] = None
    ai_draft: Optional[AISignalDraft] = None
    signal_gate: Optional[GateResult] = None
    ai_mode: Literal["strata_verified", "rule_fallback", "blocked"] = "rule_fallback"
    ai_attempts: int = 0
    ai_elapsed_sec: float = 0.0
    ai_error: Optional[str] = None
    # 馬克羊心法「波波操」個股標籤（同 ScreenerPick.bobo_cao；None 表示未計算）。
    bobo_cao: Optional[BoboCaoTag] = None
    # 反養套殺籌碼風控與黑名單隔日沖分點評估（None 表示未計算）
    anti_trap: Optional[AntiTrapAssessment] = None
    # STK-09 強勢警示（未回測）A/B（None 表示未計算；與 anti_trap 並列，不覆蓋）
    mustbuy_alert: Optional[MustbuyAlert] = None



class DataFreshness(BaseModel):
    """v2.0 第 4 節固定時效標註物件（缺資料一律 None，不得以空字串偽造）。"""

    margin_date: Optional[str] = None
    notice_date: Optional[str] = None
    pledge_month: Optional[str] = None
    broker_csv_loaded: bool = False


class AntiTrapAssessment(BaseModel):
    """反養套殺籌碼風控評估結果（完整符合 v2.0 第 4 節輸出 Schema，比率統一 0.0–1.0 小數，缺資料為 None 而非 0）。"""

    code: str
    risk_tags: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)  # alias of risk_tags for backward compatibility
    severity: Literal["none", "warn", "block"] = "none"
    score_penalty: float = 0.0
    reasons: list[str] = Field(default_factory=list)
    badges: list[dict[str, str]] = Field(default_factory=list)
    summary: str = ""
    risk_data_date: Optional[str] = None
    data_freshness: DataFreshness = Field(default_factory=DataFreshness)
    is_disposal: bool = False
    notice_count_5d: int = 0
    notice_count_10d: int = 0
    notice_reasons: list[str] = Field(default_factory=list)
    margin_utilization_rate: Optional[float] = None
    margin_5d_change: Optional[float] = None
    margin_balance_lots: Optional[int] = None
    short_balance_lots: Optional[int] = None
    margin_short_ratio: Optional[float] = None
    director_pledge_ratio: Optional[float] = None
    related_pledge_ratio: Optional[float] = None
    chairman_related_pledge_ratio: Optional[float] = None
    pledge_month: Optional[str] = None
    pledge_data_month: Optional[str] = None  # deprecated alias; strictly Optional[str] = None
    foreign_5d_buy_share: Optional[float] = None
    daytrade_ratio: Optional[float] = None
    upper_shadow_ratio: Optional[float] = None
    amplitude: Optional[float] = None
    fake_foreign_suspected: bool = False
    blacklist_broker_dump: bool = False
    daytrade_pump_trace: bool = False
    blacklist_brokers_hit: list[str] = Field(default_factory=list)
    blacklist_broker_traces: list[dict[str, object]] = Field(default_factory=list)
    insider_transfer_sell_lots: Optional[int] = None
    insider_transfer_method: Optional[str] = None
    insider_transfer_period: Optional[str] = None
    insider_transfer_date: Optional[str] = None
    insider_transfer_filings: list[dict[str, object]] = Field(default_factory=list)
    insider_transfer_alert: bool = False
    sbl_sell_lots: Optional[int] = None
    sbl_return_lots: Optional[int] = None
    sbl_balance_lots: Optional[int] = None
    sbl_net_change_lots: Optional[int] = None
    sbl_sell_volume_ratio: Optional[float] = None
    sbl_date: Optional[str] = None
    sbl_short_surge: bool = False
    anti_pump_dump: dict[str, object] = Field(default_factory=dict)
    data_notes: list[str] = Field(default_factory=list)


class SectorExposureItem(BaseModel):
    bucket: str
    count: int
    share_pct: float
    codes: list[str] = Field(default_factory=list)
    overconcentrated: bool = False


class BacktestTradeEval(BaseModel):
    trade_date: str
    code: str
    name: str
    market: MarketType
    final_action: str
    adjusted_score: Optional[float] = None
    horizon: int
    status: Literal["evaluated", "pending", "untradable_limit_up", "missing_data"]
    entry_date: Optional[str] = None
    entry_open: Optional[float] = None
    exit_date: Optional[str] = None
    exit_close: Optional[float] = None
    gross_return_pct: Optional[float] = None
    net_return_pct: Optional[float] = None
    benchmark_return_pct: Optional[float] = None
    excess_return_pct: Optional[float] = None
    remaining_trading_days: Optional[int] = None
    note: str = ""


class BacktestHorizonSummary(BaseModel):
    horizon: int
    total_signals: int = 0
    evaluated_count: int = 0
    pending_count: int = 0
    untradable_count: int = 0
    missing_count: int = 0
    avg_gross_return_pct: Optional[float] = None
    avg_net_return_pct: Optional[float] = None
    avg_benchmark_return_pct: Optional[float] = None
    avg_excess_return_pct: Optional[float] = None
    win_rate_pct: Optional[float] = None
    beat_benchmark_rate_pct: Optional[float] = None
    actionable_count: int = 0
    actionable_avg_net_return_pct: Optional[float] = None
    actionable_avg_excess_pct: Optional[float] = None
    trades: list[BacktestTradeEval] = Field(default_factory=list)


class BacktestReport(BaseModel):
    generated_at: str
    entry_mode: str = "next_open"
    cost_bps_stock: int = 45
    cost_bps_etf: int = 25
    benchmark_symbol: str = "^TWII"
    benchmark_name: str = "台灣加權指數"
    ledger_records_total: int = 0
    unique_signal_days: int = 0
    horizons: dict[str, BacktestHorizonSummary] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class MarketCandidateRow(BaseModel):
    code: str
    name: str
    market: MarketType
    industry: str = ""
    close: float
    change: float = 0.0
    pct_change: float = 0.0
    volume_lots: int = 0
    turnover_m: float = 0.0
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    dividend_yield_pct: Optional[float] = None
    rev_mom_pct: Optional[float] = None
    rev_yoy_pct: Optional[float] = None
    rev_cum_yoy_pct: Optional[float] = None
    foreign_5d_lots: int = 0
    trust_5d_lots: int = 0
    total_5d_lots: int = 0
    foreign_streak_days: int = 0
    trust_streak_days: int = 0
    chips_windows: dict[str, list[int]] = Field(default_factory=dict)
    chips_days: int = 0
    volume_5d_lots: Optional[int] = None
    has_red_flag: bool = False
    is_disposal: bool = False
    is_notice: bool = False
    alert_summary: str = ""
    is_limit_up: bool = False
    is_limit_down: bool = False
    margin_balance: Optional[int] = None
    short_margin_ratio_pct: Optional[float] = None
    whale_400_pct: Optional[float] = None
    whale_1000_pct: Optional[float] = None


class ScreenerPick(BaseModel):
    code: str
    name: str
    market: MarketType
    industry: str
    recommendation: ScreenerActionType
    score: float
    close: float
    pct_change: float
    turnover_m: float
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    dividend_yield_pct: Optional[float] = None
    rev_yoy_pct: Optional[float] = None
    rev_cum_yoy_pct: Optional[float] = None
    foreign_5d_lots: int = 0
    trust_5d_lots: int = 0
    dealer_5d_lots: int = 0
    total_5d_lots: int = 0
    foreign_1d_lots: int = 0
    trust_1d_lots: int = 0
    dealer_1d_lots: int = 0
    total_1d_lots: int = 0
    chips_latest_date: str = ""
    chips_windows: dict[str, list[int]] = Field(default_factory=dict)
    chips_days: int = 0
    volume_5d_lots: Optional[int] = None
    chips_daily_60d: list[list[object]] = Field(default_factory=list)
    volume_lots: int = 0
    is_cyclical: bool = False
    is_inst_liquid: bool = False
    risk_level: Literal["low", "medium", "high"] = "medium"
    sig_tags: list[dict[str, str]] = Field(default_factory=list)
    theme_tags: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    fundamental_score: Optional[float] = None
    tech_adjustment: float = 0.0
    tech_status: Literal["bullish", "neutral", "weak", "breakdown", "unverified"] = "unverified"
    pct_5d: Optional[float] = None
    pct_20d: Optional[float] = None
    close_vs_ma20_pct: Optional[float] = None
    close_vs_ma60_pct: Optional[float] = None
    down_streak_days: int = 0
    chips_conflict: bool = False
    chips_consensus: str = "neutral"
    foreign_streak_days: int = 0
    trust_streak_days: int = 0
    # 三刀流（60 分 K）判讀：涵蓋自選股與全市場精選 100 檔，由 main.py 以
    # TechSnapshot60m 填入；資料不足時為 None，列表顯示「資料不足」。
    # 絕不以日線 MA20／MA60 冒充三刀流。
    blade_formation: Optional[str] = None
    blade_reclaimed_ma240: bool = False
    blade_broke_ma60: bool = False
    # 馬克羊心法「波波操」個股標籤：三層閘門（市場／季節／個股）全過才 tagged；
    # 由 main.py 以 engines/ma_xinfa.py 確定性計算後填入，None 表示未計算。
    bobo_cao: Optional[BoboCaoTag] = None
    # 02 初篩迷你走勢圖（近 20 日真實 OHLC 與 MACD 12/26/9，由既有 4 個月日線批次抓取零額外成本產出）
    kline_20d: list[list[float]] = Field(default_factory=list)
    macd_20d: list[list[float]] = Field(default_factory=list)
    # 反養套殺籌碼風控與黑名單隔日沖分點評估
    anti_trap: Optional[AntiTrapAssessment] = None


class MarketScreenerResult(BaseModel):
    generated_at: str
    universe_scanned: int = 0
    passed_liquidity: int = 0
    red_flag_excluded: int = 0
    add_picks: list[ScreenerPick] = Field(default_factory=list)
    hold_picks: list[ScreenerPick] = Field(default_factory=list)
    watch_picks: list[ScreenerPick] = Field(default_factory=list)
    buy_list: list[ActionListPick] = Field(default_factory=list)
    sell_list: list[ActionListPick] = Field(default_factory=list)
    industry_top_picks: dict[str, list[ScreenerPick]] = Field(default_factory=dict)
    theme_counts: dict[str, int] = Field(default_factory=dict)
    disposal_list: list[RegulatoryAlertItem] = Field(default_factory=list)
    notice_list: list[RegulatoryAlertItem] = Field(default_factory=list)
    all_candidates: list[MarketCandidateRow] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class RadarDsaBridgePick(BaseModel):
    """Typed bridge record exported from tw_stock_radar Section 02 to DSA."""

    rank: int = 1
    stock_code: str
    code: str
    name: str
    market: MarketType = "TW"
    industry: str = ""
    recommendation: ScreenerActionType = "趨勢觀察"
    score: float = 0.0
    close: Optional[float] = None
    pct_change: Optional[float] = None
    turnover_m: Optional[float] = None
    volume_lots: int = 0
    pe_ratio: Optional[float] = None
    pb_ratio: Optional[float] = None
    dividend_yield_pct: Optional[float] = None
    rev_yoy_pct: Optional[float] = None
    rev_cum_yoy_pct: Optional[float] = None
    foreign_5d_lots: int = 0
    trust_5d_lots: int = 0
    dealer_5d_lots: int = 0
    total_5d_lots: int = 0
    foreign_1d_lots: int = 0
    trust_1d_lots: int = 0
    dealer_1d_lots: int = 0
    total_1d_lots: int = 0
    chips_latest_date: str = ""
    chips_windows: dict[str, list[int]] = Field(default_factory=dict)
    chips_days: int = 0
    volume_5d_lots: Optional[int] = None
    chips_daily_60d: list[list[object]] = Field(default_factory=list)
    blade_formation: Optional[str] = None
    blade_reclaimed_ma240: bool = False
    blade_broke_ma60: bool = False
    is_cyclical: bool = False
    is_inst_liquid: bool = False
    risk_level: Literal["low", "medium", "high"] = "medium"
    sig_tags: list[dict[str, str]] = Field(default_factory=list)
    theme_tags: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    is_disposal: bool = False
    is_notice: bool = False
    fundamental_score: Optional[float] = None
    tech_adjustment: float = 0.0
    tech_status: Literal["bullish", "neutral", "weak", "breakdown", "unverified"] = "unverified"
    pct_5d: Optional[float] = None
    pct_20d: Optional[float] = None
    close_vs_ma20_pct: Optional[float] = None
    close_vs_ma60_pct: Optional[float] = None
    down_streak_days: int = 0
    chips_conflict: bool = False
    chips_consensus: str = "neutral"
    foreign_streak_days: int = 0
    trust_streak_days: int = 0
    # v2.0 規格書第 4 節固定欄位（比率統一 0.0–1.0 小數，缺資料固定為 None，絕不以 0 冒充）
    risk_tags: list[str] = Field(default_factory=list)
    risk_data_date: Optional[str] = None
    data_freshness: DataFreshness = Field(default_factory=DataFreshness)
    notice_count_5d: int = 0
    notice_count_10d: int = 0
    notice_reasons: list[str] = Field(default_factory=list)
    margin_utilization_rate: Optional[float] = None
    margin_5d_change: Optional[float] = None
    margin_balance_lots: Optional[int] = None
    short_balance_lots: Optional[int] = None
    margin_short_ratio: Optional[float] = None
    director_pledge_ratio: Optional[float] = None
    related_pledge_ratio: Optional[float] = None
    chairman_related_pledge_ratio: Optional[float] = None
    foreign_5d_buy_share: Optional[float] = None
    daytrade_ratio: Optional[float] = None
    upper_shadow_ratio: Optional[float] = None
    amplitude: Optional[float] = None
    fake_foreign_suspected: bool = False
    blacklist_broker_dump: bool = False
    daytrade_pump_trace: bool = False
    insider_transfer_sell_lots: Optional[int] = None
    insider_transfer_alert: bool = False
    sbl_balance_lots: Optional[int] = None
    sbl_net_change_lots: Optional[int] = None
    sbl_short_surge: bool = False
    anti_trap: Optional[AntiTrapAssessment] = None
    anti_pump_dump: dict[str, object] = Field(default_factory=dict)


class RadarDsaBridgeExportV1(BaseModel):
    """Versioned exchange payload bridging tw_stock_radar Top 100/Industry Top 35 to DSA."""

    schema_version: Literal["radar_dsa_bridge.v1"] = "radar_dsa_bridge.v1"
    source: str = "tw_stock_radar"
    generated_at: str = ""
    trade_date: str = ""
    scope: str = "all"
    universe_scanned: int = 0
    passed_liquidity: int = 0
    red_flag_excluded: int = 0
    picks: list[RadarDsaBridgePick] = Field(default_factory=list)
    industry_top_picks: dict[str, list[RadarDsaBridgePick]] = Field(default_factory=dict)
    disposal_codes: list[str] = Field(default_factory=list)
    notice_codes: list[str] = Field(default_factory=list)
    watchlist: list[WatchlistItem] = Field(default_factory=list)
    watchlist_chips_60d: dict[str, dict[str, object]] = Field(default_factory=dict)
    watchlist_ai_notes: dict[str, dict[str, object]] = Field(default_factory=dict)
    anti_trap_by_code: dict[str, dict[str, object]] = Field(default_factory=dict)
    anti_trap_status: Literal["ok", "partial", "unavailable", "disabled"] = "ok"
    anti_trap_source_status: dict[str, dict[str, object]] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class HoldingLot(BaseModel):
    lot_id: str
    owner: str = "自選股1"
    code: str
    name: str
    market: HoldingMarketType = "TW"
    security_type: SecurityCategoryType = "stock"
    buy_date: str
    buy_price: float
    shares: int
    buy_fee: Optional[int] = None
    fee_discount: float = 0.6
    is_gift: bool = False
    cash_dividend: int = 0
    note: str = ""


class RealizedTrade(BaseModel):
    trade_id: str
    owner: str = "自選股1"
    code: str
    name: str
    market: HoldingMarketType = "TW"
    security_type: SecurityCategoryType = "stock"
    buy_date: str
    sell_date: str
    buy_price: float
    sell_price: float
    shares: int
    buy_fee: Optional[int] = None
    sell_fee: Optional[int] = None
    sell_tax: Optional[int] = None
    fee_discount: float = 0.6
    cash_dividend: int = 0
    note: str = ""


class RealizedTradePnLRow(BaseModel):
    trade: RealizedTrade
    holding_days: Optional[int] = None
    buy_gross: int
    buy_fee_used: int
    sell_gross: int
    sell_fee_used: int
    sell_tax_used: int
    total_cost: int
    net_proceeds: int
    realized_net_pnl: int
    realized_roi_pct: float


class DividendRecord(BaseModel):
    div_id: str
    owner: str = "自選股1"
    code: str
    name: str
    ex_date: str
    cash_per_share: float
    shares: int
    total_cash: int
    note: str = ""


class OwnerPortfolioStats(BaseModel):
    owner: str
    holding_count: int = 0
    realized_count: int = 0
    dividend_count: int = 0
    holding_cost: int = 0
    holding_market_value: int = 0
    unrealized_net_pnl: int = 0
    realized_cost: int = 0
    realized_net_pnl: int = 0
    total_cash_dividends: int = 0
    total_capital_deployed: int = 0
    total_pnl_with_dividends: int = 0
    total_return_with_dividends_pct: Optional[float] = None


class HoldingPnLRow(BaseModel):
    lot: HoldingLot
    current_price: Optional[float] = None
    price_date: str = ""
    holding_days: Optional[int] = None
    buy_gross: int
    buy_fee_used: int
    buy_fee_is_auto: bool
    total_cost: int
    market_value: Optional[int] = None
    est_sell_fee: Optional[int] = None
    est_sell_tax: Optional[int] = None
    tax_rate_pct: float
    net_proceeds: Optional[int] = None
    unrealized_net_pnl: Optional[int] = None
    net_roi_pct: Optional[float] = None
    breakeven_price: float
    breakeven_tick_price: float = 0.0
    breakeven_tick_net_pnl: int = 0
    cash_cost: int = 0


class PortfolioSummary(BaseModel):
    as_of_date: str
    lot_count: int = 0
    priced_lot_count: int = 0
    total_cost: int = 0
    total_market_value: int = 0
    total_buy_fees: int = 0
    total_est_sell_fees: int = 0
    total_est_sell_tax: int = 0
    total_unrealized_net_pnl: int = 0
    total_net_roi_pct: Optional[float] = None
    total_realized_net_pnl: int = 0
    total_cash_dividends: int = 0
    total_pnl_with_dividends: int = 0
    total_return_with_dividends_pct: Optional[float] = None
    rows: list[HoldingPnLRow] = Field(default_factory=list)
    realized_rows: list[RealizedTradePnLRow] = Field(default_factory=list)
    dividends: list[DividendRecord] = Field(default_factory=list)
    owner_stats: list[OwnerPortfolioStats] = Field(default_factory=list)
