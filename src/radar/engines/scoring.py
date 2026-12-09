from __future__ import annotations
import math
import re
from typing import Optional
import numpy as np
import pandas as pd
from radar.schemas import (
    ChipsSnapshot,
    FactorScores,
    MarginSnapshot,
    MonthlyRevenueSnapshot,
    NewsItem,
    RegulatoryAlertItem,
    RiskAssessment,
    SectorExposureItem,
    StockReportRecord,
    TdccSnapshot,
    TechSnapshot,
    ValuationSnapshot,
)

# 參考 AlphaSift ranker.py，擴充為台股繁簡體公告／新聞排雷紅旗關鍵字
ADVERSE_MARKERS: tuple[str, ...] = (
    "立案調查", "立案调查", "檢調搜索", "检调搜索", "遭到搜索", "遭搜索",
    "金管會裁罰", "裁罰", "行政處分", "行政处罚", "警示函", "處置股票", "全額交割",
    "下市", "終止上市", "终止上市", "退市", "下櫃", "終止上櫃",
    "跳票", "違約", "违约", "債務違約", "財務危機", "掏空", "內線交易", "假帳", "財報不實", "重編財報",
    "大股東減持", "大股东减持", "申報轉讓", "大幅虧損", "大幅亏损", "業績預虧", "业绩预亏",
    "停工", "火災", "勒索軟體", "重訊澄清異常",
)

# 否定句濾除正則（避免把「未涉及訴訟」「已解除處置」誤判為紅旗）
_NEGATED_RISK_RE = re.compile(
    r"(?:無涉及|无涉及|未涉及|並未涉及|并未涉及|不涉及|不存在|未發生|未发生|未遭到|未遭|並未|并未|澄清無|澄清无|免於|已解除|已撤銷|已撤销|無|无|未)"
    r"(?:任何|重大|相關|相关|新的)?"
    r"(?:立案調查|立案调查|檢調搜索|检调搜索|搜索|裁罰|行政處分|處分|處置股票|全額交割處置|全額交割|處置|下市|下櫃|終止上市|終止上櫃|退市|債務違約|違約|违约|大幅虧損|虧損|亏损|停工|大股東減持|減持|减持|申報轉讓|跳票|掏空|內線交易|訴訟|诉讼)"
    r"(?:(?:或|及|與|、)(?:立案調查|立案调查|檢調搜索|搜索|裁罰|處分|處置|全額交割|違約|訴訟|诉讼))*",
    re.IGNORECASE,
)

RED_FLAG_SCORE_CAP = 38.0

# 參考 AlphaSift 8 產業桶概念，在地化為台股核心產業桶
TW_SECTOR_BUCKETS: dict[str, tuple[str, ...]] = {
    "半導體": ("semiconductor", "半導體", "晶圓", "ic", "台積", "聯發", "日月光", "聯電", "瑞昱"),
    "AI與電子硬體": ("electronic", "technology", "hardware", "computer", "power", "台達", "緯穎", "鴻海", "廣達", "元太", "光電", "電子"),
    "金融保險": ("financial", "bank", "insurance", "金控", "銀行", "證券", "保險"),
    "航運與工業傳產": ("industrial", "shipping", "marine", "steel", "material", "chemical", "長榮", "陽明", "萬海", "鋼鐵", "塑膠", "水泥"),
    "生技醫療": ("healthcare", "biotech", "pharma", "生技", "醫療", "製藥"),
    "電信與公用防禦": ("communication", "telecom", "utilities", "consumer defensive", "電信", "食品", "公用"),
    "能源與重電": ("energy", "solar", "heavy", "重電", "電力", "綠能"),
}


def classify_tw_sector_bucket(
    code: str,
    name: str,
    valuation: Optional[ValuationSnapshot] = None,
) -> str:
    if code.startswith("00"):
        return "ETF與大盤指數"
    haystack = " ".join(
        [
            name or "",
            valuation.sector if valuation else "",
            valuation.industry if valuation else "",
        ]
    ).lower()
    for bucket, keywords in TW_SECTOR_BUCKETS.items():
        if any(kw in haystack for kw in keywords):
            return bucket
    return "其他產業"


def compute_sector_concentration(
    records: list[StockReportRecord],
    warn_share_pct: float = 50.0,
) -> list[SectorExposureItem]:
    """統計自選股產業桶集中度（單桶 >= 2 檔且佔比 >= 50% 標記為過度集中警示）。"""
    total = len(records)
    if total == 0:
        return []
    grouped: dict[str, list[str]] = {}
    for rec in records:
        bucket = classify_tw_sector_bucket(rec.item.code, rec.item.name, rec.valuation)
        grouped.setdefault(bucket, []).append(f"{rec.item.code} {rec.item.name}")

    items: list[SectorExposureItem] = []
    for bucket, codes in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        cnt = len(codes)
        share = round(cnt / total * 100.0, 1)
        is_over = (bucket != "ETF與大盤指數") and (cnt >= 2) and (share >= warn_share_pct)
        items.append(
            SectorExposureItem(
                bucket=bucket,
                count=cnt,
                share_pct=share,
                codes=codes,
                overconcentrated=is_over,
            )
        )
    return items


def extract_kline_20d(df: pd.DataFrame) -> list[list[float]]:
    if df is None or df.empty:
        return []
    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)
    tail = work.tail(20)
    bars: list[list[float]] = []
    for _, row in tail.iterrows():
        vals = [float(row[c]) for c in ("Open", "High", "Low", "Close")]
        if all(math.isfinite(v) and v > 0 for v in vals):
            bars.append([round(v, 2) for v in vals])
    return bars


def compute_overhead_supply_pct(df: pd.DataFrame, lookback: int = 60) -> Optional[float]:
    if df is None or df.empty or len(df) < 10:
        return None
    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)
    tail = work.tail(lookback)
    close_now = float(tail["Close"].iloc[-1])
    if not math.isfinite(close_now) or close_now <= 0:
        return None
    typical_price = (tail["High"].astype(float) + tail["Low"].astype(float) + tail["Close"].astype(float)) / 3.0
    vol = tail["Volume"].astype(float).clip(lower=0.0).fillna(0.0)
    total_vol = float(vol.sum())
    if total_vol <= 0:
        return None
    above_vol = float(vol[typical_price > close_now * 1.005].sum())
    return round(above_vol / total_vol * 100.0, 1)


# 官方處置／全額交割已有證交所與櫃買官方清單 (regulatory_alerts) 精準判定，
# 避免一般盤面新聞標題同時提及權值股與他檔「處置股票」而造成誤殺（如聯發科 2454）
_OFFICIAL_ONLY_ADVERSE_MARKERS: frozenset[str] = frozenset({"處置股票", "全額交割"})


def scan_adverse_red_flags(news_items: list[NewsItem]) -> list[str]:
    hits: list[str] = []
    seen: set[str] = set()
    for item in news_items:
        stripped = _NEGATED_RISK_RE.sub(" ", item.title or "")
        for marker in ADVERSE_MARKERS:
            if marker in _OFFICIAL_ONLY_ADVERSE_MARKERS and not item.is_official:
                continue
            if marker in stripped:
                label = f"{'官方重訊' if item.is_official else '新聞'}命中[{marker}]({item.news_id})"
                if label not in seen:
                    seen.add(label)
                    hits.append(label)
                break
    return hits


# 景氣循環／建案完工入帳型產業：不應以一般成長股「低本益比／極端高YoY」滿分加權
CYCLICAL_INDUSTRY_KEYWORDS: tuple[str, ...] = (
    "建材", "營造", "營建", "建設", "航運", "海運", "鋼鐵", "水泥", "面板",
    "塑膠", "塑化", "橡膠", "紡織", "造紙", "玻璃",
)


def is_cyclical_industry(industry: str = "", name: str = "") -> bool:
    hay = f"{industry or ''} {name or ''}"
    return any(k in hay for k in CYCLICAL_INDUSTRY_KEYWORDS)


def check_institutional_liquidity(
    close: float,
    volume_lots: int,
    turnover_m: Optional[float] = None,
) -> tuple[bool, bool, float]:
    """回傳 (是否通過機構主流流動性門檻 >=5億或>=5000張, 是否低量警示 <1億且<1000張, 估計成交金額百萬)。"""
    est_tm = float(turnover_m) if (turnover_m is not None and turnover_m >= 0) else round(max(float(close), 0.0) * max(int(volume_lots), 0) * 1000.0 / 1e6, 1)
    passes_inst = (est_tm >= 500.0) or (int(volume_lots) >= 5000)
    is_low = (est_tm < 100.0) and (int(volume_lots) < 1000)
    return passes_inst, is_low, est_tm


def compute_factor_scores(
    df: pd.DataFrame,
    tech: TechSnapshot,
    valuation: Optional[ValuationSnapshot] = None,
    revenue: Optional[MonthlyRevenueSnapshot] = None,
    chips: Optional[ChipsSnapshot] = None,
    industry: str = "",
    name: str = "",
) -> FactorScores:
    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)
    close = work["Close"].astype(float)
    tail20 = close.tail(21)
    rets = tail20.pct_change().dropna()

    vol_20d_pct = round(float(rets.std() * math.sqrt(252) * 100.0), 1) if len(rets) >= 5 else None
    roll_max = tail20.cummax()
    dd_series = (tail20 / roll_max - 1.0) * 100.0
    max_dd_20d_pct = round(float(dd_series.min()), 1) if len(dd_series) >= 2 else None
    pullback_ma20_pct = round((tech.close / tech.ma20 - 1.0) * 100.0, 2) if tech.ma20 > 0 else None
    overhead_pct = compute_overhead_supply_pct(work, lookback=60)

    mom = 55.0 + tech.tech_score * 8.0
    if tech.pct_change > 5.0:
        mom -= (tech.pct_change - 5.0) * 4.5
    elif tech.pct_change < -5.0:
        mom -= (-tech.pct_change - 5.0) * 3.0
    if tech.rsi14 >= 75.0:
        mom -= 10.0
    elif 30.0 <= tech.rsi14 <= 45.0 and tech.macd_hist > 0:
        mom += 6.0
    mom = float(np.clip(mom, 5.0, 100.0))

    stab = 78.0 - min(abs(tech.pct_change), 10.0) * 2.5
    if vol_20d_pct is not None and vol_20d_pct > 40.0:
        stab -= (vol_20d_pct - 40.0) * 0.55
    if max_dd_20d_pct is not None and max_dd_20d_pct < -10.0:
        stab -= (-10.0 - max_dd_20d_pct) * 1.2
    if overhead_pct is not None and overhead_pct > 35.0:
        stab -= (overhead_pct - 35.0) * 0.35
    stab = float(np.clip(stab, 5.0, 100.0))

    chips_score = 50.0
    if chips is not None:
        if chips.total_5d_lots > 0:
            chips_score += 14.0
        elif chips.total_5d_lots < 0:
            chips_score -= 14.0
        if chips.trust_5d_lots > 0:
            chips_score += 10.0
        elif chips.trust_5d_lots < 0:
            chips_score -= 8.0
        chips_score += float(np.clip(chips.foreign_streak_days * 3.5, -14.0, 14.0))
        chips_score += float(np.clip(chips.trust_streak_days * 3.0, -12.0, 12.0))
    chips_score = float(np.clip(chips_score, 5.0, 100.0))

    val_score = 52.0
    ind_str = industry or (valuation.industry if valuation and valuation.industry else "")
    is_cyc = is_cyclical_industry(ind_str, name)
    pe_scale = 0.5 if is_cyc else 1.0  # 營建／景氣循環股低 PE 往往反映一次性認列或景氣高點，加權折半防陷阱
    if valuation is not None:
        if valuation.pe_ratio is not None:
            if valuation.pe_ratio <= 12.0:
                val_score += 16.0 * pe_scale
            elif valuation.pe_ratio <= 20.0:
                val_score += 9.0 * pe_scale
            elif valuation.pe_ratio <= 30.0:
                val_score += 2.0 * pe_scale
            elif valuation.pe_ratio >= 45.0:
                val_score -= 12.0
        if valuation.pb_ratio is not None:
            if valuation.pb_ratio <= 1.5:
                val_score += 8.0
            elif valuation.pb_ratio >= 8.0:
                val_score -= 10.0
        if valuation.dividend_yield_pct is not None and valuation.dividend_yield_pct >= 4.0:
            val_score += 6.0
    if revenue is not None and revenue.yoy_pct is not None:
        if is_cyc and revenue.yoy_pct > 200.0:
            val_score += 6.0  # 營建交屋等極端基期跳升 YoY 封頂防失真
        elif revenue.yoy_pct >= 20.0:
            val_score += 12.0
        elif revenue.yoy_pct >= 5.0:
            val_score += 6.0
        elif revenue.yoy_pct <= -30.0:
            val_score -= 22.0
        elif revenue.yoy_pct <= -15.0:
            val_score -= 14.0
        elif revenue.yoy_pct <= -5.0:
            val_score -= 6.0
    if revenue is not None and revenue.cum_yoy_pct is not None and revenue.cum_yoy_pct <= -10.0:
        val_score -= 8.0
    val_score = float(np.clip(val_score, 5.0, 100.0))

    composite = round(mom * 0.30 + stab * 0.20 + chips_score * 0.25 + val_score * 0.25, 1)

    atr = max(tech.atr14, tech.close * 0.015)
    ref_stop = round(max(min(tech.support_20d * 0.985, tech.close - 1.5 * atr), tech.close * 0.80), 2)
    if ref_stop >= tech.close:
        ref_stop = round(tech.close * 0.94, 2)
    ref_buy_low = round(max(ref_stop * 1.02, min(tech.close * 0.97, tech.ma20 * 0.99)), 2)
    ref_buy_high = round(min(tech.close * 1.01, max(ref_buy_low * 1.015, tech.close)), 2)
    if ref_buy_low > ref_buy_high:
        ref_buy_low = round(ref_buy_high * 0.98, 2)
    ref_target = round(max(tech.resistance_20d * 1.03, tech.close + 2.2 * atr), 2)
    if ref_target <= max(tech.close, ref_buy_high):
        ref_target = round(tech.close * 1.10, 2)

    return FactorScores(
        momentum=round(mom, 1),
        stability=round(stab, 1),
        chips=round(chips_score, 1),
        value=round(val_score, 1),
        composite_score=composite,
        volatility_20d_pct=vol_20d_pct,
        max_drawdown_20d_pct=max_dd_20d_pct,
        pullback_to_ma20_pct=pullback_ma20_pct,
        overhead_supply_pct=overhead_pct,
        ref_buy_low=ref_buy_low,
        ref_buy_high=ref_buy_high,
        ref_stop_loss=ref_stop,
        ref_target_price=ref_target,
    )


def assess_deterministic_risk(
    tech: TechSnapshot,
    factors: FactorScores,
    news_items: list[NewsItem],
    valuation: Optional[ValuationSnapshot] = None,
    chips: Optional[ChipsSnapshot] = None,
    regulatory_alerts: Optional[list[RegulatoryAlertItem]] = None,
    margin: Optional[MarginSnapshot] = None,
    tdcc: Optional[TdccSnapshot] = None,
    max_penalty: float = 18.0,
    industry: str = "",
    name: str = "",
    code: str = "",
) -> RiskAssessment:
    points = 0.0
    flags: list[str] = []
    floor_medium = False

    if tech.pct_change >= 7.5:
        points += 4.5
        flags.append("單日大漲追高風險")
    elif tech.pct_change <= -6.5:
        points += 4.0
        flags.append("單日長黑破線風險")

    if tech.rsi14 >= 75.0:
        points += 2.5
        flags.append("RSI過熱超買")

    if tech.macd_hist < 0 and tech.close < tech.ma20:
        points += 2.5
        flags.append("月線下且MACD偏空")

    if tech.ma60 is not None and tech.ma60 > 0 and tech.close < tech.ma20 and tech.close < tech.ma60:
        points += 2.5
        flags.append("跌破月線與季線偏空")

    if factors.overhead_supply_pct is not None:
        if factors.overhead_supply_pct >= 75.0:
            points += 3.5
            flags.append(f"上方重度套牢籌碼({factors.overhead_supply_pct:.0f}%)")
        elif factors.overhead_supply_pct >= 45.0:
            points += 2.5
            flags.append(f"上方套牢籌碼偏重({factors.overhead_supply_pct:.0f}%)")

    # 近 20 日最大回撤與年化波動率（堵住「暴跌 20%~35% 卻標低風險」的重大盲點）
    dd20 = factors.max_drawdown_20d_pct
    if dd20 is not None:
        if dd20 <= -25.0:
            points += 5.5
            flags.append(f"近20日重挫回撤({dd20:.1f}%)")
            floor_medium = True
        elif dd20 <= -15.0:
            points += 3.5
            flags.append(f"近20日顯著回撤({dd20:.1f}%)")
            floor_medium = True

    vol20 = factors.volatility_20d_pct
    if vol20 is not None:
        if vol20 >= 55.0:
            points += 3.0
            flags.append(f"高波動劇烈震盪(波動{vol20:.0f}%)")
        elif vol20 >= 40.0:
            points += 1.5
            flags.append(f"波動偏高(波動{vol20:.0f}%)")

    # 高淨值比校準：PB >= 10 必扣；PB 8~10 僅於高本益比 (>=30) 或無 PE 時扣分，避免誤殺低 PE 高 ROE 科技龍頭
    if valuation is not None and valuation.pb_ratio is not None:
        if valuation.pb_ratio >= 10.0:
            points += 2.5
            flags.append(f"高股價淨值比(PB {valuation.pb_ratio})")
        elif valuation.pb_ratio >= 8.0 and (valuation.pe_ratio is None or valuation.pe_ratio >= 30.0):
            points += 2.0
            flags.append(f"高股價淨值比(PB {valuation.pb_ratio})")

    if chips is not None and chips.foreign_streak_days <= -4:
        points += 3.0
        flags.append(f"外資連續賣超({abs(chips.foreign_streak_days)}日)")

    if margin is not None and margin.margin_balance >= 500 and margin.margin_change_5d > 0:
        prev_m = max(margin.margin_balance - margin.margin_change_5d, 1)
        surge_pct = margin.margin_change_5d / prev_m * 100.0
        if surge_pct >= 15.0 and tech.close < tech.ma20:
            points += 2.0
            flags.append(f"月線下融資5日急增(+{margin.margin_change_5d}張)")

    if tdcc is not None and tdcc.whale_400_wow_diff is not None and tdcc.whale_400_wow_diff <= -1.0:
        points += 2.0
        flags.append(f"集保400張大戶週減({tdcc.whale_400_wow_diff:+.2f}%)")

    # 與 02 全市場初篩對齊：低流動性 (<1億且<1000張) 與景氣循環產業至少標記中風險
    eff_vol = max(int(tech.volume_lots or 0), int(tech.vol_ma5_lots or 0))
    if tech.close > 0 and eff_vol > 0:
        _, is_low_liq, _ = check_institutional_liquidity(tech.close, eff_vol)
        if is_low_liq:
            points += 2.0
            flags.append("低流動性滑價風險")
            floor_medium = True

    ind_str = industry or (valuation.industry if valuation and valuation.industry else "")
    if (ind_str or name) and is_cyclical_industry(ind_str, name):
        points += 1.5
        flags.append("景氣循環波動產業")
        floor_medium = True

    red_flags = scan_adverse_red_flags(news_items)
    if regulatory_alerts:
        for alert in regulatory_alerts:
            if alert.alert_type == "disposal" and alert.is_active:
                lbl = f"官方處置股[{alert.measures or '分盤處置'}] {alert.period}".strip()
                if lbl not in red_flags:
                    red_flags.append(lbl)
            elif alert.alert_type == "notice":
                points += 3.0
                flags.append(f"官方注意股(累計{alert.count}次)")
    red_flag_capped = len(red_flags) > 0
    if red_flag_capped:
        points += 10.0
        flags.append("公告/處置排雷紅旗")

    penalty = round(min(points, max_penalty), 1)
    risk_score = round(min(points / max_penalty * 100.0, 100.0), 1) if max_penalty > 0 else 0.0
    adjusted = round(max(0.0, factors.composite_score - penalty), 1)
    if red_flag_capped:
        adjusted = min(adjusted, RED_FLAG_SCORE_CAP)

    if red_flag_capped or risk_score >= 60.0:
        level = "high"
    elif risk_score >= 30.0:
        level = "medium"
    else:
        level = "low"

    # 硬性安全護欄：
    # 1) 近20日重挫 >= 25% 且體質綜合分 < 45 -> 強制升級高風險
    if dd20 is not None and dd20 <= -25.0 and adjusted < 45.0:
        level = "high"
        risk_score = max(risk_score, 62.0)
    # 2) 綜合分 < 50（涵蓋所有接刀警與減碼標的）或觸發回撤／低量／循環地板 -> 嚴禁標示低風險
    elif level == "low" and (floor_medium or adjusted < 50.0):
        level = "medium"
        risk_score = max(risk_score, 32.0)
        if adjusted < 50.0 and not any(
            k in f for f in flags for k in ("回撤", "偏空", "套牢", "波動", "低流動性", "循環")
        ):
            flags.append(f"體質評分偏弱({adjusted:.1f}分)")

    return RiskAssessment(
        risk_score=risk_score,
        risk_level=level,
        risk_penalty=penalty,
        red_flags=red_flags,
        risk_flags=flags,
        red_flag_capped=red_flag_capped,
        adjusted_score=adjusted,
    )


def extract_full_series_1y(
    df: pd.DataFrame,
    max_bars: int = 300,
) -> tuple[list[list[float]], list[list[float]], list[str], list[int]]:
    """確定性擷取 OHLC、MACD(12,26,9)、交易日期與成交量(張)，供 M2 大 K 線與分價量圖使用（最多 300 個交易日，約 14 個月；函式名保留 1y 為歷史名稱）。"""
    if df is None or df.empty:
        return [], [], [], []
    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)
    for col in ("Open", "High", "Low", "Close"):
        if col not in work.columns:
            return [], [], [], []

    close = work["Close"].astype(float)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    sig = dif.ewm(span=9, adjust=False).mean()
    hist = dif - sig

    tail_w = work.tail(max_bars)
    tail_dif = dif.tail(max_bars)
    tail_sig = sig.tail(max_bars)
    tail_hist = hist.tail(max_bars)

    ohlc_out: list[list[float]] = []
    macd_out: list[list[float]] = []
    dates_out: list[str] = []
    vols_out: list[int] = []
    has_vol = "Volume" in tail_w.columns
    for i in range(len(tail_w)):
        row = tail_w.iloc[i]
        o, h, l_v, c = float(row["Open"]), float(row["High"]), float(row["Low"]), float(row["Close"])
        if any(math.isnan(x) or not math.isfinite(x) for x in (o, h, l_v, c)):
            continue
        d_v = float(tail_dif.iloc[i])
        s_v = float(tail_sig.iloc[i])
        h_v = float(tail_hist.iloc[i])
        if any(math.isnan(x) or not math.isfinite(x) for x in (d_v, s_v, h_v)):
            d_v, s_v, h_v = 0.0, 0.0, 0.0
        idx_val = tail_w.index[i]
        dt_str = str(idx_val.date()) if hasattr(idx_val, "date") else str(idx_val)[:10]
        v_raw = float(row["Volume"]) if (has_vol and pd.notna(row["Volume"])) else 0.0
        v_lots = int(round(max(v_raw, 0.0) / 1000.0)) if math.isfinite(v_raw) else 0
        ohlc_out.append([round(o, 2), round(h, 2), round(l_v, 2), round(c, 2)])
        macd_out.append([round(d_v, 3), round(s_v, 3), round(h_v, 3)])
        dates_out.append(dt_str)
        vols_out.append(v_lots)
    return ohlc_out, macd_out, dates_out, vols_out


def extract_series_1y(
    df: pd.DataFrame,
    max_bars: int = 300,
) -> tuple[list[list[float]], list[list[float]]]:
    """確定性擷取（最多 300 個交易日，約 14 個月）OHLC 與 MACD(12,26,9) [dif, signal, hist] 序列。"""
    ohlc_out, macd_out, _, _ = extract_full_series_1y(df, max_bars=max_bars)
    return ohlc_out, macd_out


TIMEFRAME_WINDOWS: list[tuple[str, str, int]] = [
    ("1d", "1日", 1),
    ("2d", "近2日", 2),
    ("3d", "近3日", 3),
    ("4d", "近4日", 4),
    ("5d", "近5日", 5),
    ("6d", "近6日", 6),
    ("7d", "近7日", 7),
    ("8d", "近8日", 8),
    ("9d", "近9日", 9),
    ("10d", "近10日", 10),
    ("11d", "近11日", 11),
    ("12d", "近12日", 12),
    ("13d", "近13日", 13),
    ("2w", "近2週", 10),
    ("15d", "近15日", 15),
    ("16d", "近16日", 16),
    ("17d", "近17日", 17),
    ("18d", "近18日", 18),
    ("19d", "近19日", 19),
    ("20d", "近20日", 20),
    ("3w", "近3週", 15),
    ("22d", "近22日", 22),
    ("23d", "近23日", 23),
    ("24d", "近24日", 24),
    ("25d", "近25日", 25),
    ("26d", "近26日", 26),
    ("27d", "近27日", 27),
    ("4w", "近4週", 20),
    ("29d", "近29日", 29),
    ("1m", "近1個月", 22),
    ("1.5m", "近1.5個月", 33),
    ("2m", "近2個月", 44),
    ("2.5m", "近2.5個月", 55),
    ("3m", "近3個月", 63),
    ("3.5m", "近3.5個月", 74),
    ("4m", "近4個月", 84),
    ("4.5m", "近4.5個月", 95),
    ("5m", "近5個月", 105),
    ("5.5m", "近5.5個月", 116),
    ("6m", "近6個月", 126),
    ("6.5m", "近6.5個月", 137),
    ("7m", "近7個月", 147),
    ("8m", "近8個月", 168),
    ("9m", "近9個月", 189),
    ("10m", "近10個月", 210),
    ("11m", "近11個月", 231),
    ("1y", "近1年", 250),
    ("13m", "近13個月", 272),
    ("14m", "近14個月", 294),
]


# 短天期 (1d~10d) 嚴格取近 N 個交易日；週/月/年 (2w~1y) 改採日曆回溯區間，讓「近10日」與「近2週」有明確區隔
CALENDAR_LOOKBACK_DAYS: dict[str, int] = {
    "2w": 14,
    "3w": 21,
    "4w": 28,
    "1m": 30,
    "1.5m": 45,
    "2m": 60,
    "2.5m": 75,
    "3m": 90,
    "3.5m": 105,
    "4m": 120,
    "4.5m": 135,
    "5m": 150,
    "5.5m": 165,
    "6m": 180,
    "6.5m": 195,
    "7m": 210,
    "8m": 240,
    "9m": 270,
    "10m": 300,
    "11m": 330,
    "1y": 365,
    "13m": 390,
    "14m": 420,
}


def compute_timeframe_metrics(
    df: pd.DataFrame,
    tech: TechSnapshot,
    factors: FactorScores,
    risk: RiskAssessment,
    chips: Optional[ChipsSnapshot] = None,
    base_action: str = "觀望",
    base_rr: Optional[float] = None,
) -> dict[str, dict[str, object]]:
    """純 Python 確定性計算 49 個週期的連動指標（短天期交易日 / 週月年日曆回溯）。"""
    if df is None or df.empty:
        return {}
    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)
    if not all(c in work.columns for c in ("High", "Low", "Close")):
        return {}

    closes = work["Close"].astype(float).dropna()
    highs = work["High"].astype(float).dropna()
    lows = work["Low"].astype(float).dropna()
    if len(closes) < 2:
        return {}

    c_now = float(closes.iloc[-1])
    has_dt_index = hasattr(closes.index[-1], "date")
    end_dt = closes.index[-1].date() if has_dt_index else None
    out: dict[str, dict[str, object]] = {}

    for key, label, n_bars in TIMEFRAME_WINDOWS:
        cal_days = CALENDAR_LOOKBACK_DAYS.get(key)
        if cal_days is not None and has_dt_index and end_dt is not None:
            cutoff_iso = (end_dt - pd.Timedelta(days=cal_days)).isoformat()
            pos_list = [i for i, idx_v in enumerate(closes.index) if idx_v.date().isoformat() >= cutoff_iso]
            start_pos = pos_list[0] if pos_list else 0
            win_n = max(1, len(closes) - start_pos)
        else:
            win_n = min(len(closes), max(1, n_bars))
            start_pos = max(0, len(closes) - win_n)
        sub_c = closes.iloc[start_pos:]
        sub_h = highs.iloc[start_pos:]
        sub_l = lows.iloc[start_pos:]
        start_iso_lbl = sub_c.index[0].date().isoformat() if has_dt_index else ""
        end_iso_lbl = sub_c.index[-1].date().isoformat() if has_dt_index else ""

        # 1. 週期漲跌幅 %
        ref_idx = max(0, start_pos - 1) if cal_days is None else max(0, start_pos)
        if cal_days is not None and start_pos > 0 and has_dt_index and end_dt is not None:
            cutoff_d = (end_dt - pd.Timedelta(days=cal_days)).isoformat()
            if closes.index[start_pos].date().isoformat() > cutoff_d:
                ref_idx = start_pos - 1
        c_ref = float(closes.iloc[ref_idx])
        pct_chg = round(((c_now - c_ref) / c_ref * 100.0), 2) if c_ref > 0 else 0.0

        # 2. 週期均價乖離率 %（1日無均線乖離，誠實標示為 None）
        if win_n == 1:
            bias_pct: Optional[float] = None
        else:
            ma_n = float(sub_c.mean())
            bias_pct = round(((c_now - ma_n) / ma_n * 100.0), 1) if ma_n > 0 else 0.0

        # 3. 週期上方套牢比例 %
        above_cnt = int((sub_c > c_now).sum())
        overhead_pct = round((above_cnt / max(len(sub_c), 1)) * 100.0, 0)

        # 4. 週期支撐 / 壓力與風報比
        sup = float(sub_l.min())
        res = float(sub_h.max())
        sl = round(min(sup * 0.985, c_now - max(tech.atr14 * 1.2, c_now * 0.03)), 2)
        tp = round(max(res * 1.02, c_now + max(tech.atr14 * 2.0, c_now * 0.06)), 2)
        risk_d = max(c_now - sl, 1e-6)
        rew_d = max(tp - c_now, 0.0)
        rr = round(rew_d / risk_d, 2)

        # 5. 週期三大法人籌碼（嚴格對齊真實交易日期區間；絕不把 5 日籌碼偽裝成長週期！）
        f_lots: Optional[int] = None
        t_lots: Optional[int] = None
        chips_days = 0
        chips_exact = False
        if chips and chips.daily_records:
            ordered_ch = sorted(chips.daily_records, key=lambda d: d.date)
            # 若僅抓到 5 日以下官方資料而查詢超過 5 日，嚴禁拿 5 日假冒長週期
            if n_bars > 5 and len(ordered_ch) <= 5:
                f_lots, t_lots, chips_days, chips_exact = None, None, 0, False
            else:
                has_dt_idx = hasattr(sub_c.index[0], "date") and hasattr(sub_c.index[-1], "date")
                if has_dt_idx:
                    start_iso = sub_c.index[0].date().isoformat()
                    end_iso = sub_c.index[-1].date().isoformat()
                    matched = [d for d in ordered_ch if start_iso <= d.date <= end_iso]
                else:
                    matched = ordered_ch[-win_n:]
                if matched:
                    f_lots = sum(d.foreign_lots for d in matched)
                    t_lots = sum(d.trust_lots for d in matched)
                    chips_days = len(matched)
                    chips_exact = chips_days >= max(1, win_n - 2)

        # 6. 週期綜合分與建議（1個月預設與主模型基準一致，其餘週期依真實週期動能/乖離/套牢/真實籌碼確定性計算）
        if key == "1m":
            adj_score = risk.adjusted_score
            act = base_action
            rr_use = base_rr if base_rr is not None else rr
            risk_lvl = risk.risk_level
        else:
            mom_delta = max(-12.0, min(12.0, pct_chg * 0.6))
            bias_val = bias_pct if bias_pct is not None else 0.0
            bias_pen = -6.0 if bias_val > 5.0 else (2.0 if -3.0 <= bias_val <= 3.0 else 0.0)
            ov_delta = (50.0 - overhead_pct) * 0.12
            chips_delta = 0.0
            if f_lots is not None and t_lots is not None:
                net_inst = f_lots + t_lots
                if f_lots > 0 and t_lots > 0:
                    chips_delta = 4.0
                elif net_inst > 0:
                    chips_delta = 2.0
                elif f_lots < 0 and t_lots < 0:
                    chips_delta = -4.0
                elif net_inst < 0:
                    chips_delta = -2.0
            raw_s = risk.adjusted_score + mom_delta + bias_pen + ov_delta + chips_delta
            adj_score = round(max(5.0, min(98.0, raw_s)), 1)
            if risk.red_flag_capped:
                adj_score = min(adj_score, RED_FLAG_SCORE_CAP)
                act = "避開"
                risk_lvl = "high"
            elif adj_score >= 68.0 and rr >= 1.5 and bias_val <= 5.0:
                act = "分批低接"
                risk_lvl = "high" if risk.risk_level == "high" else ("medium" if risk.risk_level == "medium" else "low")
            elif adj_score >= 55.0:
                act = "續抱"
                risk_lvl = "high" if risk.risk_level == "high" else ("medium" if (risk.risk_level == "medium" or overhead_pct >= 50) else "low")
            elif adj_score <= 35.0:
                act = "避開"
                risk_lvl = "high"
            elif adj_score <= 42.0 or bias_val > 8.0:
                act = "減碼"
                risk_lvl = "high" if risk.risk_level == "high" else "medium"
            else:
                act = "觀望"
                risk_lvl = "high" if risk.risk_level == "high" else ("medium" if adj_score < 50.0 else risk.risk_level)
            rr_use = rr

        out[key] = {
            "label": label,
            "bars": win_n,
            "start_date": start_iso_lbl,
            "end_date": end_iso_lbl,
            "pct_change": pct_chg,
            "bias_pct": bias_pct,
            "overhead_pct": overhead_pct,
            "score": adj_score,
            "action": act,
            "risk_level": risk_lvl,
            "rr": rr_use,
            "foreign_lots": f_lots,
            "trust_lots": t_lots,
            "chips_days": chips_days,
            "chips_exact": chips_exact,
        }
    return out


def compute_constitution_signals(
    tech: Optional[TechSnapshot],
    factors: Optional[FactorScores],
    risk: Optional[RiskAssessment],
    chips: Optional[ChipsSnapshot] = None,
    valuation: Optional[ValuationSnapshot] = None,
    revenue: Optional[MonthlyRevenueSnapshot] = None,
    tf_metrics: Optional[dict[str, dict[str, object]]] = None,
    code: str = "",
    rr: Optional[float] = None,
    industry: str = "",
    name: str = "",
    turnover_m: Optional[float] = None,
) -> list[dict[str, str]]:
    """純 Python 確定性依個股體質與三道安全閥判讀短中長期信號標籤：
    - 核心體質：5加（5日短線加抱）、周上（1周往上）、三逃（三日快逃）、長投（長期投資）
    - 安全閥護欄：黃金買（三道安全閥全過）、等拉回（高分但風報比<1.5x）、接刀警（高風報比但低分/高風險）、低量、循環、籌弱
    嚴格互斥原則：觸發「三逃」時絕不同時輸出「5加 / 周上 / 長投 / 黃金買」。
    """
    if tech is None or factors is None or risk is None:
        return []

    def _tf_pct(tf_key: str, fallback: float) -> float:
        if tf_metrics and tf_key in tf_metrics:
            raw = tf_metrics[tf_key].get("pct_change")
            if raw is not None:
                try:
                    return float(raw)
                except (TypeError, ValueError):
                    pass
        return float(fallback)

    pct_1d = float(tech.pct_change)
    pct_3d = _tf_pct("3d", pct_1d)
    pct_5d = _tf_pct("5d", pct_3d)
    f5 = chips.foreign_5d_lots if chips is not None else None
    t5 = chips.trust_5d_lots if chips is not None else None
    inst_5d = (f5 + t5) if (f5 is not None and t5 is not None) else None
    ov = float(factors.overhead_supply_pct) if factors.overhead_supply_pct is not None else 50.0
    adj_score = float(risk.adjusted_score)
    is_etf = str(code or "").strip().upper().startswith("00")
    ind_str = industry or (valuation.industry if valuation and valuation.industry else "")
    is_cyc = is_cyclical_industry(ind_str, name)
    eff_vol = max(int(tech.volume_lots or 0), int(tech.vol_ma5_lots or 0))
    passes_inst_liq, is_low_liq, est_tm = check_institutional_liquidity(tech.close, eff_vol, turnover_m=turnover_m)

    # 籌碼鈍化檢查：近 1 個月累計法人偏多，但近 5 日已轉賣或外資連賣 >= 3 日
    chips_stalling = False
    if tf_metrics and "1m" in tf_metrics and chips is not None:
        m1_f = tf_metrics["1m"].get("foreign_lots")
        m1_t = tf_metrics["1m"].get("trust_lots")
        if m1_f is not None and m1_t is not None:
            try:
                inst_1m = int(m1_f) + int(m1_t)
                if inst_1m > 0 and ((inst_5d is not None and inst_5d < 0) or chips.foreign_streak_days <= -3):
                    chips_stalling = True
            except (TypeError, ValueError):
                pass

    tags: list[dict[str, str]] = []

    # 1. 三逃（三日快逃）：短線急挫破線 / 法人連倒 / 高風險紅旗破線 / 重套牢破底
    # 防呆：當日大漲 >= +2% 且近3日非負（例如漲停板 +9.96%），除非官方紅旗/處置且下跌，絕不誤標「三逃」
    esc_reasons: list[str] = []
    rally_shield = (pct_1d >= 2.0 and pct_3d >= 0.0 and not risk.red_flag_capped)
    if not rally_shield:
        if pct_3d <= -5.0 and (tech.close < tech.ma5 or tech.close < tech.ma20) and (tech.macd_hist < 0 or pct_1d <= -2.5):
            esc_reasons.append(f"近3日急跌 {pct_3d:+.1f}% 且破短期均線")
        if pct_3d <= -3.5 and tech.close < tech.ma20 and (
            (inst_5d is not None and inst_5d < 0) or (chips is not None and chips.foreign_streak_days <= -3)
        ):
            esc_reasons.append(f"近3日 {pct_3d:+.1f}% 破月線且法人偏空")
        if (risk.red_flag_capped or risk.risk_level == "high") and (pct_3d <= -2.0 or pct_1d <= -3.0):
            esc_reasons.append("高風險/紅旗警訊且走勢轉弱")
        if pct_3d <= -4.0 and ov >= 65.0:
            esc_reasons.append(f"近3日 {pct_3d:+.1f}% 且上方套牢重({ov:.0f}%)")

    if esc_reasons:
        tags.append(
            {
                "key": "3esc",
                "short": "三逃",
                "label": "三日快逃",
                "reason": "三日快逃：" + "；".join(esc_reasons[:2]),
            }
        )
        if rr is not None and rr >= 1.5:
            tags.append(
                {
                    "key": "knife",
                    "short": "接刀警",
                    "label": "跌深接刀警訊",
                    "reason": f"跌深接刀警訊：風報比 {rr:.2f}x 看似誘人但趨勢轉空/三逃，嚴禁接刀",
                }
            )
        return tags

    # 1.5 黃金買點（三道硬性安全閥全數過關：綜合分>=60 + 風報比>=1.5x + 日成交額>=5億或量>=5000張 + 非籌碼鈍化 + 營收未大幅衰退）
    rev_yoy_val = revenue.yoy_pct if (revenue is not None) else None
    rev_cum_val = revenue.cum_yoy_pct if (revenue is not None) else None
    rev_severe_drop = (
        (rev_yoy_val is not None and rev_yoy_val <= -20.0)
        or (rev_cum_val is not None and rev_cum_val <= -15.0)
    )
    rev_moderate_drop = (
        rev_yoy_val is not None
        and rev_yoy_val <= -10.0
        and not (rev_cum_val is not None and rev_cum_val >= 10.0)
    )
    rev_deteriorating = rev_severe_drop or rev_moderate_drop
    if (
        not risk.red_flag_capped
        and risk.risk_level != "high"
        and adj_score >= 60.0
        and rr is not None
        and rr >= 1.5
        and passes_inst_liq
        and not chips_stalling
        and not rev_deteriorating
    ):
        tags.append(
            {
                "key": "gold",
                "short": "黃金買",
                "label": "三道安全閥黃金買點",
                "reason": f"三道安全閥全過：綜合分 {adj_score:.1f} ≥ 60、風報比 {rr:.2f}x ≥ 1.5x、主流流動性({est_tm:.0f}M/{eff_vol:,}張)",
            }
        )

    # 2. 5加（5日短線加抱）：受流動性、風報比與接刀防呆約束（低量、風報比<1.2x、綜合分<50或接刀警一律禁發5加）
    is_knife_cond = (
        rr is not None
        and rr >= 1.5
        and (adj_score < 50.0 or risk.risk_level == "high" or risk.red_flag_capped)
    )
    rr_allows_5add = (rr is None) or (rr >= 1.2)
    if (
        not risk.red_flag_capped
        and risk.risk_level != "high"
        and not is_low_liq
        and not is_knife_cond
        and adj_score >= 50.0
        and rr_allows_5add
    ):
        if pct_5d >= 2.0 and tech.close >= tech.ma5 and tech.bias_ma5_pct <= 7.5:
            confirms: list[str] = []
            if inst_5d is not None and (inst_5d > 0 or (t5 is not None and t5 > 0)):
                confirms.append(f"5日法人偏多({inst_5d:+d}張)")
            if tech.macd_hist > 0 or tech.ma_bull_aligned:
                confirms.append("MACD/均線多頭")
            if adj_score >= 55.0 and ov < 55.0:
                confirms.append(f"綜合分{adj_score:.0f}/輕套牢")
            if len(confirms) >= 2:
                tags.append(
                    {
                        "key": "5add",
                        "short": "5加",
                        "label": "5日短線加抱",
                        "reason": f"5日短線加抱：近5日 {pct_5d:+.1f}% 站穩5日線，" + "、".join(confirms[:2]),
                    }
                )

    # 3. 周上（1周往上）：週線動能翻揚且站穩短期均線
    if not risk.red_flag_capped:
        wk_up_a = pct_5d >= 1.0 and tech.close >= tech.ma5 and (tech.close >= tech.ma10 or tech.macd_hist > 0)
        wk_up_b = pct_5d > 0.0 and pct_3d > 0.0 and tech.macd_hist > 0 and tech.close >= tech.ma20
        if wk_up_a or wk_up_b:
            wk_desc = f"近5日 {pct_5d:+.1f}%"
            if tech.macd_hist > 0:
                wk_desc += "、MACD紅柱"
            if tech.close >= tech.ma10:
                wk_desc += "、站上10日線"
            tags.append(
                {
                    "key": "wkup",
                    "short": "周上",
                    "label": "1周往上",
                    "reason": f"1周往上：{wk_desc}",
                }
            )

    # 4. 長投（長期投資）：月營收顯著衰退股禁發長投；景氣循環／營建入帳股須高殖利率>=5%且低風險高穩定
    if not risk.red_flag_capped and risk.risk_level != "high" and (is_etf or not rev_deteriorating):
        if is_etf:
            if risk.risk_level == "low" and (adj_score >= 52.0 or (tech.ma60 is not None and tech.ma60 > 0 and tech.close >= tech.ma60)):
                tags.append(
                    {
                        "key": "long",
                        "short": "長投",
                        "label": "長期投資",
                        "reason": f"長期投資：ETF 分散穩健且低風險（綜合分 {adj_score:.1f}）",
                    }
                )
        elif is_cyc:
            dy_ok = valuation is not None and valuation.dividend_yield_pct is not None and valuation.dividend_yield_pct >= 5.0
            if dy_ok and risk.risk_level == "low" and adj_score >= 62.0 and factors.stability >= 60.0 and not is_low_liq:
                tags.append(
                    {
                        "key": "long",
                        "short": "長投",
                        "label": "長期投資",
                        "reason": f"長期投資(循環股嚴審)：殖利率 {valuation.dividend_yield_pct:.1f}% ≥ 5% 且低風險高穩定",
                    }
                )
        elif adj_score >= 56.0 and factors.stability >= 52.0:
            pillars: list[str] = []
            if valuation is not None:
                if valuation.pe_ratio is not None and 0.0 < valuation.pe_ratio <= 25.0:
                    pillars.append(f"合理PE({valuation.pe_ratio:.1f})")
                elif valuation.pb_ratio is not None and 0.0 < valuation.pb_ratio <= 2.5:
                    pillars.append(f"合理PB({valuation.pb_ratio:.2f})")
                if valuation.dividend_yield_pct is not None and valuation.dividend_yield_pct >= 3.5:
                    pillars.append(f"殖利率{valuation.dividend_yield_pct:.1f}%")
            if revenue is not None and (
                (revenue.yoy_pct is not None and revenue.yoy_pct >= 8.0)
                or (revenue.cum_yoy_pct is not None and revenue.cum_yoy_pct >= 8.0)
            ):
                yoy_show = revenue.yoy_pct if revenue.yoy_pct is not None else revenue.cum_yoy_pct
                pillars.append(f"營收成長({yoy_show:+.1f}%)")
            if (tech.ma60 is not None and tech.ma60 > 0 and tech.close >= tech.ma60 and factors.value >= 58.0) or factors.value >= 66.0:
                pillars.append(f"基本面/季線穩健(價值分{factors.value:.0f})")
            if risk.risk_level == "low" and (factors.volatility_20d_pct is None or factors.volatility_20d_pct <= 34.0):
                pillars.append("低風險低波動")
            if len(pillars) >= 2:
                tags.append(
                    {
                        "key": "long",
                        "short": "長投",
                        "label": "長期投資",
                        "reason": "長期投資：" + "、".join(pillars[:3]),
                    }
                )

    # 5. 安全閥與盲點防呆警示標籤（高分低風報 / 高風報低分 / 低量 / 循環 / 籌弱）
    if adj_score >= 60.0 and rr is not None and rr < 1.5:
        tags.append(
            {
                "key": "wait",
                "short": "等拉回",
                "label": "體質佳但偏貴",
                "reason": f"體質佳但偏貴：綜合分 {adj_score:.1f}，但風報比僅 {rr:.2f}x (< 1.5x)，離壓力太近勿追高，等拉回支撐再買",
            }
        )
    if rr is not None and rr >= 1.5 and (adj_score < 50.0 or risk.risk_level == "high" or risk.red_flag_capped):
        tags.append(
            {
                "key": "knife",
                "short": "接刀警",
                "label": "跌深接刀警訊",
                "reason": f"跌深接刀警訊：風報比 {rr:.2f}x 係因跌深接近前低所致，綜合分僅 {adj_score:.1f} 且趨勢弱，切勿單看風報比接刀",
            }
        )
    if is_low_liq:
        tags.append(
            {
                "key": "lowliq",
                "short": "低量",
                "label": "低流動性警示",
                "reason": f"低流動性警示：估計日成交僅 {est_tm:.0f} 百萬 / {eff_vol:,} 張（< 1億且< 1,000張），買賣盤稀疏慎防滑價",
            }
        )
    if is_cyc:
        tags.append(
            {
                "key": "cyc",
                "short": "循環",
                "label": "循環/入帳型產業",
                "reason": f"循環/入帳型產業（{ind_str or name}）：低本益比或單月高 YoY 恐為交屋／景氣高峰基期扭曲，請改看產業週期與政策風向",
            }
        )
    if chips_stalling:
        tags.append(
            {
                "key": "chweak",
                "short": "籌弱",
                "label": "籌碼鈍化",
                "reason": "籌碼鈍化警示：近 1 個月法人雖累計買超，但近 5 日已轉賣或外資連賣，慎防買在拉抬尾聲",
            }
        )
    if rev_deteriorating:
        y_str = f"單月YoY {rev_yoy_val:+.1f}%" if rev_yoy_val is not None else ""
        c_str = f"累計YoY {rev_cum_val:+.1f}%" if rev_cum_val is not None else ""
        detail = "、".join(x for x in (y_str, c_str) if x)
        tags.append(
            {
                "key": "revweak",
                "short": "營收弱",
                "label": "月營收衰退警示",
                "reason": f"基本面營收衰退警示（{detail}）：低PE/高殖利率恐屬歷史基期假象，禁發長投與黃金買",
            }
        )

    return tags

