from __future__ import annotations
import datetime
from typing import Optional
from radar.engines.scoring import is_cyclical_industry
from radar.schemas import (
    DailyChipsRecord,
    MarketCandidateRow,
    MarketScreenerResult,
    RegulatoryAlertItem,
    ScreenerPick,
)

SCREENER_CHIPS_WINDOWS: tuple[int, ...] = (1, 2, 3, 4, 5, 7, 10, 14, 15, 20, 30, 40, 60)

SCREENER_THEME_ORDER = [
    "半導體",
    "AI概念",
    "金融",
    "電子零組件",
    "網通光電",
    "傳產航運",
    "生技醫療",
    "其他",
]


def sanitize_market_dividend_yield(dy: Optional[float], name: str = "") -> Optional[float]:
    """過濾面額變更／股票分割造成的極端異常殖利率（如低面額 * 股 150.6% 失真），與 valuation.py <=25% 口徑一致。"""
    if dy is None:
        return None
    try:
        val = float(dy)
    except (TypeError, ValueError):
        return None
    if val < 0.0 or val > 25.0:
        return None
    return round(val, 2)


def compute_chips_windows(
    daily_records: list[DailyChipsRecord],
    windows: tuple[int, ...] = SCREENER_CHIPS_WINDOWS,
) -> tuple[dict[str, list[int]], int]:
    """純離線確定性精算多週期三大法人累計買賣超（張）：
    回傳 ({"1": [外資張, 投信張, 實計日數, 自營張, 三大合計張], ...}, 可用交易日數)。
    前 3 欄維持相容；嚴禁估算或倍數推算，僅輸出交易日數確實足夠（avail >= w）之精準視窗。
    """
    if not daily_records:
        return {}, 0
    by_date: dict[str, DailyChipsRecord] = {}
    for rec in daily_records:
        if rec and rec.date:
            by_date[str(rec.date)[:10]] = rec
    ordered = [by_date[d] for d in sorted(by_date.keys())]
    avail = len(ordered)
    if avail == 0:
        return {}, 0
    out: dict[str, list[int]] = {}
    for w in windows:
        if avail >= w:
            sl = ordered[-w:]
            f_sum = sum(int(x.foreign_lots) for x in sl)
            t_sum = sum(int(x.trust_lots) for x in sl)
            d_sum = sum(int(x.dealer_lots) for x in sl)
            tot_sum = sum(int(x.total_lots) for x in sl)
            out[str(w)] = [f_sum, t_sum, w, d_sum, tot_sum]
    return out, avail


def extract_chips_daily_60d(
    daily_records: list[DailyChipsRecord],
    max_days: int = 60,
) -> tuple[list[list[object]], dict[str, object]]:
    """純離線擷取近 60 交易日每日三大法人明細 [date, 外資張, 投信張, 自營張, 合計張] 與最新一日／5日摘要。"""
    if not daily_records:
        return [], {}
    by_date: dict[str, DailyChipsRecord] = {}
    for rec in daily_records:
        if rec and rec.date:
            by_date[str(rec.date)[:10]] = rec
    ordered = [by_date[d] for d in sorted(by_date.keys())][-max(1, int(max_days)) :]
    if not ordered:
        return [], {}
    rows: list[list[object]] = [
        [r.date, int(r.foreign_lots), int(r.trust_lots), int(r.dealer_lots), int(r.total_lots)]
        for r in ordered
    ]
    latest = ordered[-1]
    win5 = ordered[-5:]
    meta: dict[str, object] = {
        "latest_date": latest.date,
        "foreign_1d_lots": int(latest.foreign_lots),
        "trust_1d_lots": int(latest.trust_lots),
        "dealer_1d_lots": int(latest.dealer_lots),
        "total_1d_lots": int(latest.total_lots),
        "foreign_5d_lots": sum(int(x.foreign_lots) for x in win5),
        "trust_5d_lots": sum(int(x.trust_lots) for x in win5),
        "dealer_5d_lots": sum(int(x.dealer_lots) for x in win5),
        "total_5d_lots": sum(int(x.total_lots) for x in win5),
    }
    return rows, meta

_AI_CONCEPT_CODES = {
    "2330", "2317", "2382", "3231", "2356", "2308", "2376", "2301", "6669",
    "3017", "3324", "2383", "3661", "3443", "2454", "3711", "2345", "3035",
    "5274", "6239", "2449", "2368", "3037", "3653", "6515", "6139", "6414",
}


def classify_screener_themes(code: str, name: str, industry: str) -> list[str]:
    """確定性產業與題材分類器（供全市場雷達依半導體、AI概念、金融等標籤篩選）。"""
    ind = (industry or "").strip()
    nm = (name or "").strip()
    cd = (code or "").strip().upper()
    tags: list[str] = []

    if "半導體" in ind or any(k in nm for k in ("台積", "聯發", "聯電", "日月光", "南亞科", "瑞昱", "矽創", "精測", "京元")):
        tags.append("半導體")
    if (
        cd in _AI_CONCEPT_CODES
        or "電腦及週邊" in ind
        or "資訊服務" in ind
        or any(k in nm for k in ("AI", "伺服器", "散熱", "奇鋐", "雙鴻", "緯穎", "緯創", "廣達", "技嘉", "台達", "川湖", "世芯", "創意", "智邦"))
    ):
        tags.append("AI概念")
    if "金融" in ind or any(k in nm for k in ("金", "銀", "保", "證券", "票券")) and "金屬" not in ind and "五金" not in nm:
        tags.append("金融")
    if "電子零組件" in ind or "其他電子" in ind or "電子通路" in ind or any(k in nm for k in ("日電貿", "國巨", "台光電", "金像電", "欣興", "臻鼎")):
        tags.append("電子零組件")
    if "通信網路" in ind or "光電" in ind or any(k in nm for k in ("電信", "中華電", "億光", "大立光", "元太", "普萊德", "光電")):
        tags.append("網通光電")
    if any(k in ind for k in ("航運", "鋼鐵", "塑膠", "水泥", "紡織", "電機", "電器", "建材", "營造", "食品", "化工", "貿易", "橡膠", "汽車", "油電")):
        tags.append("傳產航運")
    if "生技" in ind or "醫療" in ind or any(k in nm for k in ("生技", "藥", "醫")):
        tags.append("生技醫療")

    if not tags:
        tags.append("其他")
    return tags


def detect_chips_divergence(foreign_lots: int, trust_lots: int) -> tuple[bool, str, str, float]:
    """純離線確定性判定「土洋對作／法人分歧」：
    回傳 (is_conflict, severity['none'|'moderate'|'severe'], consensus_code, score_penalty)。
    範例：外資 +5,000 張、投信 -3,009 張 -> ratio = 60.2% >= 45% 且賣超 >= 300 張 -> 嚴重土洋對作（扣 6 分）。
    """
    f = int(foreign_lots or 0)
    t = int(trust_lots or 0)
    if f > 0 and t > 0:
        return False, "none", "both_buy", 0.0
    if f < 0 and t < 0:
        return False, "none", "both_sell", 0.0
    if f > 0 and t < 0:
        opp = abs(t)
        ratio = opp / max(1, f)
        if opp >= 300 and ratio >= 0.45:
            return True, "severe", "conflict_foreign_buy_trust_sell", 6.0
        if opp >= 150 and ratio >= 0.25:
            return True, "moderate", "conflict_foreign_buy_trust_sell", 3.5
        return False, "none", "foreign_only", 0.0
    if t > 0 and f < 0:
        opp = abs(f)
        ratio = opp / max(1, t)
        if opp >= 300 and ratio >= 0.45:
            return True, "severe", "conflict_trust_buy_foreign_sell", 6.0
        if opp >= 150 and ratio >= 0.25:
            return True, "moderate", "conflict_trust_buy_foreign_sell", 3.5
        return False, "none", "trust_only", 0.0
    if f > 0:
        return False, "none", "foreign_only", 0.0
    if t > 0:
        return False, "none", "trust_only", 0.0
    return False, "none", "neutral", 0.0


def evaluate_screener_technicals(closes: list[float]) -> dict[str, object]:
    """純離線確定性多日技術面健康度評核（嚴禁偽造缺失數值）：
    輸入按時間由舊到新排序的真實收盤價序列，計算近 5/20 日漲跌、連跌天數、MA5/MA20/MA60 乖離，
    並輸出 tech_status ('bullish'|'neutral'|'weak'|'breakdown'|'unverified') 與 tech_adjustment 扣/加分。
    """
    clean: list[float] = []
    for v in closes or []:
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if fv > 0 and fv == fv and fv < 1e9:
            clean.append(fv)

    if len(clean) < 6:
        return {
            "tech_status": "unverified",
            "tech_adjustment": 0.0,
            "pct_5d": None,
            "pct_20d": None,
            "close_vs_ma20_pct": None,
            "close_vs_ma60_pct": None,
            "down_streak_days": 0,
            "tech_reasons": [],
        }

    last = clean[-1]
    pct_5d = round(((last / clean[-6]) - 1.0) * 100.0, 2) if clean[-6] > 0 else None
    pct_20d = round(((last / clean[-21]) - 1.0) * 100.0, 2) if len(clean) >= 21 and clean[-21] > 0 else None

    down_streak = 0
    for idx in range(len(clean) - 1, 0, -1):
        if clean[idx] < clean[idx - 1]:
            down_streak += 1
        else:
            break

    ma5 = sum(clean[-5:]) / 5.0
    ma20 = (sum(clean[-20:]) / 20.0) if len(clean) >= 20 else None
    ma60 = (sum(clean[-60:]) / 60.0) if len(clean) >= 60 else None
    ma20_prev5 = (sum(clean[-25:-5]) / 20.0) if len(clean) >= 25 else None

    vs_ma20 = round(((last / ma20) - 1.0) * 100.0, 2) if (ma20 and ma20 > 0) else None
    vs_ma60 = round(((last / ma60) - 1.0) * 100.0, 2) if (ma60 and ma60 > 0) else None
    below_ma20 = vs_ma20 is not None and vs_ma20 < 0.0
    below_ma60 = vs_ma60 is not None and vs_ma60 < 0.0
    ma5_below_ma20 = ma20 is not None and ma5 < ma20
    ma20_slope_neg = (ma20 is not None and ma20_prev5 is not None and ma20 < ma20_prev5)

    adj = 0.0
    flags: list[str] = []

    if vs_ma20 is not None and vs_ma20 < 0.0:
        if vs_ma20 <= -3.0:
            adj -= 10.0
        else:
            adj -= 6.0
        flags.append(f"破月線{vs_ma20:+.1f}%")

    if vs_ma60 is not None and vs_ma60 < 0.0:
        if vs_ma60 <= -3.0:
            adj -= 8.0
        else:
            adj -= 5.0
        flags.append(f"破季線{vs_ma60:+.1f}%")

    if ma5_below_ma20:
        adj -= 3.0
        if ma20_slope_neg:
            adj -= 2.0
            flags.append("均線空頭下彎")

    if down_streak >= 4:
        adj -= 8.0
        flags.append(f"股價連跌{down_streak}日")
    elif down_streak == 3:
        adj -= 5.0
        flags.append("股價連跌3日")
    elif down_streak == 2 and pct_5d is not None and pct_5d <= -3.0:
        adj -= 3.0
        flags.append("連跌轉弱")

    if pct_5d is not None:
        if pct_5d <= -7.0:
            adj -= 8.0
            flags.append(f"5日{pct_5d:+.1f}%")
        elif pct_5d <= -4.0:
            adj -= 4.5
            flags.append(f"5日{pct_5d:+.1f}%")

    if pct_20d is not None:
        if pct_20d <= -10.0:
            adj -= 6.0
            flags.append(f"20日{pct_20d:+.1f}%")
        elif pct_20d <= -5.0:
            adj -= 3.0
            flags.append(f"20日{pct_20d:+.1f}%")

    adj = max(-32.0, adj)

    is_breakdown = (
        (below_ma20 and below_ma60)
        or (below_ma20 and (down_streak >= 3 or (pct_5d is not None and pct_5d <= -4.0)))
        or (pct_5d is not None and pct_5d <= -7.0)
        or (down_streak >= 4)
    )
    is_weak = (
        below_ma20
        or below_ma60
        or down_streak >= 3
        or (pct_5d is not None and pct_5d <= -3.0)
        or adj <= -6.0
    )

    if is_breakdown:
        status = "breakdown"
    elif is_weak:
        status = "weak"
    elif (
        not below_ma20
        and not below_ma60
        and not ma5_below_ma20
        and down_streak <= 1
        and (pct_5d is None or pct_5d >= -1.0)
    ):
        status = "bullish"
        if vs_ma20 is not None and 0.0 <= vs_ma20 < 18.0 and down_streak == 0 and (pct_5d is not None and pct_5d >= 0.0):
            adj = min(4.0, adj + 4.0)
    else:
        status = "neutral"

    return {
        "tech_status": status,
        "tech_adjustment": round(adj, 1),
        "pct_5d": pct_5d,
        "pct_20d": pct_20d,
        "close_vs_ma20_pct": vs_ma20,
        "close_vs_ma60_pct": vs_ma60,
        "down_streak_days": down_streak,
        "tech_reasons": flags[:3],
    }


def apply_technical_audit_to_screener(
    screener: MarketScreenerResult,
    price_history_map: dict[str, list[float]],
    max_per_sector: int = 20,
) -> MarketScreenerResult:
    """純離線確定性多日技術面複合校正：
    對全市場初篩精選股執行 MA5/MA20/MA60、連跌天數與 5/20 日動能驗證；
    技術破線／連跌轉空標的強制扣分、封頂分數、移除多頭標籤並降級為「趨勢觀察」，避免基本面高分掩蓋空頭走勢。
    """
    if not price_history_map:
        return screener

    norm_hist: dict[str, list[float]] = {
        str(k).strip().upper(): v for k, v in price_history_map.items() if v
    }
    if not norm_hist:
        return screener

    audited_codes: set[str] = set()
    downgraded_codes: set[str] = set()
    _REC_RANK = {"建議加碼": 0, "建議續抱": 1, "趨勢觀察": 2}
    _RISK_RANK = {"low": 1, "medium": 2, "high": 3}

    def _audit_pick(p: ScreenerPick) -> ScreenerPick:
        cu = p.code.upper()
        closes = norm_hist.get(cu)
        if not closes:
            return p
        t = evaluate_screener_technicals(closes)
        status = str(t["tech_status"])
        if status == "unverified":
            return p

        audited_codes.add(cu)
        base_f = float(p.fundamental_score if p.fundamental_score is not None else p.score)
        adj = float(t["tech_adjustment"])
        new_score = round(max(10.0, min(100.0, base_f + adj)), 1)

        if status == "breakdown":
            new_score = min(new_score, 62.0)
        elif status == "weak":
            new_score = min(new_score, 74.0)

        new_rec = p.recommendation
        if status == "breakdown":
            if new_rec in ("建議加碼", "建議續抱"):
                new_rec = "趨勢觀察"
                downgraded_codes.add(cu)
        elif status == "weak":
            if new_rec == "建議加碼" and (p.chips_conflict or new_score < 68.0):
                new_rec = "趨勢觀察"
                downgraded_codes.add(cu)

        cur_r = _RISK_RANK.get(p.risk_level, 2)
        if status == "breakdown":
            new_risk: str = "high"
        elif status == "weak":
            new_risk = "high" if cur_r >= 3 else "medium"
        else:
            new_risk = p.risk_level

        new_tags = [dict(x) for x in (p.sig_tags or []) if isinstance(x, dict) and x.get("key") != "techweak"]
        t_flags = list(t["tech_reasons"] or [])
        flag_txt = "／".join(t_flags) if t_flags else ("均線破線轉空" if status == "breakdown" else "短線技術面轉弱")

        if status in ("weak", "breakdown"):
            drop_keys = {"5add", "wkup", "long"} if status == "breakdown" else {"5add", "wkup"}
            new_tags = [x for x in new_tags if x.get("key") not in drop_keys]
            new_tags.append(
                {
                    "key": "techweak",
                    "short": "破線弱" if status == "breakdown" else "技弱",
                    "label": "技術面破線轉空" if status == "breakdown" else "技術面轉弱警示",
                    "reason": (
                        f"多日技術面警示（{flag_txt}）：評分由基本面底分 {base_f:.1f} 校正為 {new_score:.1f}"
                        + ("，已降級為趨勢觀察，基本面佳不等於進場時點" if new_rec != p.recommendation else "，建議待止跌站回均線再評估")
                    ),
                }
            )

        new_reasons = [
            r_txt for r_txt in (p.reasons or [])
            if not str(r_txt).startswith(("破線弱(", "技弱("))
        ]
        if status == "breakdown":
            new_reasons.append(f"破線弱({flag_txt})")
        elif status == "weak":
            new_reasons.append(f"技弱({flag_txt})")

        return p.model_copy(
            update={
                "recommendation": new_rec,
                "score": new_score,
                "fundamental_score": round(base_f, 1),
                "tech_adjustment": adj,
                "tech_status": status,
                "pct_5d": t["pct_5d"],
                "pct_20d": t["pct_20d"],
                "close_vs_ma20_pct": t["close_vs_ma20_pct"],
                "close_vs_ma60_pct": t["close_vs_ma60_pct"],
                "down_streak_days": int(t["down_streak_days"] or 0),
                "risk_level": new_risk,
                "sig_tags": new_tags,
                "reasons": new_reasons[:5],
            }
        )

    new_add: list[ScreenerPick] = []
    new_hold: list[ScreenerPick] = []
    new_watch: list[ScreenerPick] = []

    for pk in screener.add_picks or []:
        ap = _audit_pick(pk)
        if ap.recommendation == "建議加碼":
            new_add.append(ap)
        else:
            new_watch.append(ap)

    for pk in screener.hold_picks or []:
        ap = _audit_pick(pk)
        if ap.recommendation == "建議續抱":
            new_hold.append(ap)
        else:
            new_watch.append(ap)

    for pk in screener.watch_picks or []:
        new_watch.append(_audit_pick(pk))

    new_add.sort(key=lambda p: (-p.score, -p.total_5d_lots, p.code))
    new_hold.sort(key=lambda p: (-p.score, -p.total_5d_lots, p.code))
    new_watch.sort(key=lambda p: (-p.score, -p.total_5d_lots, p.code))

    new_ind_map: dict[str, list[ScreenerPick]] = {}
    for ind_name, picks in (screener.industry_top_picks or {}).items():
        audited_ind = [_audit_pick(pk) for pk in picks]
        audited_ind.sort(
            key=lambda p: (_REC_RANK.get(p.recommendation, 9), -p.score, -p.total_5d_lots, p.code)
        )
        new_ind_map[ind_name] = audited_ind

    notes = list(screener.notes or [])
    if audited_codes:
        notes.append(
            f"多日技術面與土洋對作校正：已完成 {len(audited_codes)} 檔近 60 日均線／連跌／土洋分歧複核"
            + (f"，其中 {len(downgraded_codes)} 檔技術破線轉弱已自動扣分並降級為「趨勢觀察」" if downgraded_codes else "，無破線降級標的")
            + "。"
        )

    return screener.model_copy(
        update={
            "add_picks": new_add,
            "hold_picks": new_hold,
            "watch_picks": new_watch,
            "industry_top_picks": new_ind_map,
            "notes": notes,
        }
    )


def evaluate_screener_risk_and_tags(
    r: MarketCandidateRow,
    *,
    recommendation: str,
    score: float,
    is_cyclical: bool,
    is_inst_liquid: bool,
) -> tuple[str, list[dict[str, str]]]:
    """純離線確定性計算 02 全市場初篩標的之「風險等級」與「體質／防呆標籤」（與 01 看盤室語意對齊）。"""
    is_low_liq = (r.turnover_m < 100.0) and (r.volume_lots < 1000)
    chips_div, chips_div_sev, _, _ = detect_chips_divergence(r.foreign_5d_lots, r.trust_5d_lots)
    smr = r.short_margin_ratio_pct
    rev_crash = r.rev_yoy_pct is not None and r.rev_yoy_pct <= -40.0
    rev_severe_drop = (
        (r.rev_yoy_pct is not None and r.rev_yoy_pct <= -20.0)
        or (r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct <= -15.0)
    )
    rev_moderate_drop = (
        r.rev_yoy_pct is not None
        and r.rev_yoy_pct <= -10.0
        and not (r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct >= 10.0)
    )
    rev_deteriorating = rev_severe_drop or rev_moderate_drop

    # 1. 風險等級判定 (low / medium / high)
    if (
        r.is_disposal
        or r.has_red_flag
        or r.is_notice
        or r.pct_change <= -4.5
        or rev_crash
        or (is_low_liq and r.total_5d_lots < 0)
        or (smr is not None and smr >= 25.0)
    ):
        risk_level = "high"
    elif (
        is_low_liq
        or is_cyclical
        or rev_deteriorating
        or chips_div_sev == "severe"
        or abs(r.pct_change) >= 5.5
        or r.total_5d_lots < 0
        or r.foreign_streak_days <= -3
        or (r.pe_ratio is not None and r.pe_ratio > 26.0)
        or score < 62.0
    ):
        risk_level = "medium"
    else:
        risk_level = "low"

    tags: list[dict[str, str]] = []
    if r.is_notice:
        tags.append(
            {
                "key": "3esc",
                "short": "注意股",
                "label": "官方注意股",
                "reason": "名列證交所／櫃買中心最新注意股名單，短線波動與過熱風險偏高",
            }
        )

    # 2. 5加（初篩 5日短線加抱）：須非高風險、非低量、非嚴重土洋對作、法人強買超且今日不破弱
    if (
        risk_level != "high"
        and not is_low_liq
        and chips_div_sev != "severe"
        and score >= 66.0
        and recommendation == "建議加碼"
        and r.pct_change >= 0.0
        and r.total_5d_lots > 0
        and (
            (r.foreign_5d_lots > 0 and r.trust_5d_lots > 0)
            or r.trust_streak_days >= 2
            or r.foreign_streak_days >= 2
        )
    ):
        tags.append(
            {
                "key": "5add",
                "short": "5加",
                "label": "5日短線加抱(初篩)",
                "reason": f"初篩強勢＋近5日法人淨買超({r.total_5d_lots:+d}張)且當日維持偏多，可納自選確認風報比",
            }
        )

    # 3. 周上（初篩短線動能偏多）
    if risk_level != "high" and r.pct_change > 0.0 and r.total_5d_lots > 0 and score >= 60.0:
        tags.append(
            {
                "key": "wkup",
                "short": "周上",
                "label": "1周往上(初篩)",
                "reason": f"當日收紅({r.pct_change:+.2f}%)且近5日三大法人合計偏多({r.total_5d_lots:+d}張)",
            }
        )

    # 4. 長投（嚴禁月營收大幅衰退股靠歷史低PE/高殖利率假象混入長投；景氣循環股亦須高殖利率>=5%）
    if risk_level != "high" and not is_low_liq and not rev_deteriorating:
        if is_cyclical:
            if (
                r.dividend_yield_pct is not None
                and r.dividend_yield_pct >= 5.0
                and score >= 64.0
                and r.total_5d_lots >= 0
            ):
                tags.append(
                    {
                        "key": "long",
                        "short": "長投",
                        "label": "長期投資(循環嚴審)",
                        "reason": f"景氣循環股嚴審通過：高殖利率 {r.dividend_yield_pct:.1f}% ≥ 5%、營收無明顯衰退且籌碼穩健",
                    }
                )
        elif score >= 60.0 and (r.pe_ratio is not None and 0 < r.pe_ratio <= 25.0):
            pillars: list[str] = []
            if r.pe_ratio <= 18.0:
                pillars.append(f"合理PE({r.pe_ratio:.1f})")
            elif r.pb_ratio is not None and 0 < r.pb_ratio <= 2.2:
                pillars.append(f"合理PB({r.pb_ratio:.2f})")
            if r.dividend_yield_pct is not None and r.dividend_yield_pct >= 3.5:
                pillars.append(f"殖利率{r.dividend_yield_pct:.1f}%")
            if (r.rev_yoy_pct is not None and r.rev_yoy_pct >= 8.0) or (
                r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct >= 8.0
            ):
                pillars.append("營收穩健成長")
            if risk_level == "low":
                pillars.append("低風險")
            if len(pillars) >= 2:
                tags.append(
                    {
                        "key": "long",
                        "short": "長投",
                        "label": "長期投資(初篩)",
                        "reason": "長期投資初篩：" + "、".join(pillars[:3]),
                    }
                )

    # 5. 防呆警訊標籤（營收弱 / 低量 / 循環 / 籌弱）
    if rev_deteriorating:
        y_str = f"單月YoY {r.rev_yoy_pct:+.1f}%" if r.rev_yoy_pct is not None else ""
        c_str = f"累計YoY {r.rev_cum_yoy_pct:+.1f}%" if r.rev_cum_yoy_pct is not None else ""
        detail = "、".join(x for x in (y_str, c_str) if x)
        tags.append(
            {
                "key": "revweak",
                "short": "營收弱",
                "label": "月營收衰退警示",
                "reason": f"基本面營收衰退警示（{detail}）：低本益比與高殖利率恐屬歷史基期假象，禁發長投",
            }
        )
    if is_low_liq:
        tags.append(
            {
                "key": "lowliq",
                "short": "低量",
                "label": "低流動性警示",
                "reason": f"日成交額僅 {r.turnover_m:.0f} 百萬 / {r.volume_lots:,} 張（<1億且<1,000張），大單進出慎防滑價",
            }
        )
    if is_cyclical:
        tags.append(
            {
                "key": "cyc",
                "short": "循環",
                "label": "景氣循環/入帳型產業",
                "reason": f"循環/入帳型產業（{r.industry or r.name}）：慎防單月暴衝營收或低PE反指標陷阱",
            }
        )
    if r.total_5d_lots < 0 or r.foreign_streak_days <= -3:
        tags.append(
            {
                "key": "chweak",
                "short": "籌弱",
                "label": "5日籌碼偏弱",
                "reason": f"近5日法人合計賣超({r.total_5d_lots:+d}張)或外資連賣({r.foreign_streak_days}日)，宜觀望勿追高",
            }
        )
    if chips_div:
        tags.append(
            {
                "key": "chdiv",
                "short": "土洋對作",
                "label": "土洋對作警示",
                "reason": f"近5日外資({r.foreign_5d_lots:+d}張)與投信({r.trust_5d_lots:+d}張)明顯分歧對作，非同步共識買盤，需防對倒震盪",
            }
        )

    return risk_level, tags


def screen_quality_trend_stocks(
    rows: list[MarketCandidateRow],
    min_turnover_m: float = 50.0,
    max_pe: float = 35.0,
    max_per_sector: int = 20,
    top_n_add: int = 50,
    top_n_hold: int = 50,
    top_n_industry: int = 35,
    disposal_list: Optional[list[RegulatoryAlertItem]] = None,
    notice_list: Optional[list[RegulatoryAlertItem]] = None,
) -> MarketScreenerResult:
    """純離線確定性全市場績優股初篩器：分成「建議加碼（成長＋法人買超）」與「建議續抱（低估＋高殖利率）」，精選合計最多 100 檔。"""
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    universe = len(rows)
    passed_liq = 0
    red_excluded = 0

    add_pool: list[ScreenerPick] = []
    hold_pool: list[ScreenerPick] = []
    watch_pool: list[ScreenerPick] = []

    def _norm_industry(raw_ind: str) -> str:
        s = (raw_ind or "").strip()
        if not s or s == "其他":
            return "其他業"
        return s

    for r in rows:
        clean_dy = sanitize_market_dividend_yield(r.dividend_yield_pct, r.name)
        if clean_dy != r.dividend_yield_pct:
            r = r.model_copy(update={"dividend_yield_pct": clean_dy})
        if r.has_red_flag:
            red_excluded += 1
            continue
        if r.turnover_m < min_turnover_m or r.volume_lots < 300:
            continue
        passed_liq += 1

        if r.pe_ratio is None or r.pe_ratio <= 0 or r.pe_ratio > max_pe:
            continue
        # 剔除單日漲停追高過熱或長黑破線崩跌
        if r.pct_change >= 8.5 or r.pct_change <= -5.5:
            continue

        norm_ind = _norm_industry(r.industry)
        is_cyc = is_cyclical_industry(norm_ind, r.name)
        is_inst_liq = (r.turnover_m >= 500.0) or (r.volume_lots >= 5000)
        is_low_liq = (r.turnover_m < 100.0) and (r.volume_lots < 1000)
        chips_div, chips_div_sev, chips_cons, chips_div_pen = detect_chips_divergence(
            r.foreign_5d_lots, r.trust_5d_lots
        )
        matched_add_or_hold = False

        # --- 軌道 A：趨勢強勢初篩候選（績優營收成長 + 三大法人近 5 日買超 + 合理本益比；最新單月衰退>10%一票否決）---
        rev_growth_ok = (
            (r.rev_yoy_pct is not None and r.rev_yoy_pct >= 10.0)
            or (
                r.rev_cum_yoy_pct is not None
                and r.rev_cum_yoy_pct >= 10.0
                and (r.rev_yoy_pct is None or r.rev_yoy_pct >= -10.0)
            )
        )
        chips_bull_ok = r.total_5d_lots > 0 and (r.foreign_5d_lots > 0 or r.trust_5d_lots > 0)
        if rev_growth_ok and chips_bull_ok and r.pe_ratio <= 28.0 and r.pct_change >= -2.5:
            matched_add_or_hold = True
            score = 52.0
            reasons: list[str] = []
            if is_cyc and r.rev_yoy_pct is not None and r.rev_yoy_pct > 200.0:
                score += 6.0
                reasons.append(f"循環/入帳跳升YoY +{r.rev_yoy_pct:.0f}%(慎防基期)")
            elif r.rev_yoy_pct is not None and r.rev_yoy_pct >= 25.0:
                score += 14.0
                reasons.append(f"月營收YoY +{r.rev_yoy_pct:.1f}%")
            elif r.rev_yoy_pct is not None and r.rev_yoy_pct >= 10.0:
                score += 8.0
                reasons.append(f"月營收YoY +{r.rev_yoy_pct:.1f}%")
            if r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct >= 15.0:
                score += (3.5 if (is_cyc and r.rev_cum_yoy_pct > 200.0) else 7.0)
                reasons.append(f"累計營收+{r.rev_cum_yoy_pct:.1f}%")

            if r.foreign_5d_lots > 0 and r.trust_5d_lots > 0:
                score += 14.0
                reasons.append(f"土洋同買(外{r.foreign_5d_lots:+d}/投{r.trust_5d_lots:+d}張)")
            elif chips_div:
                base_chip = 10.0 if (r.trust_5d_lots > 0) else 7.0
                score += max(0.0, base_chip - chips_div_pen)
                reasons.append(f"土洋對作(外{r.foreign_5d_lots:+d}/投{r.trust_5d_lots:+d}張)")
            elif r.trust_streak_days >= 2 or r.trust_5d_lots > 0:
                score += 10.0
                reasons.append(f"投信5日買超{r.trust_5d_lots:+d}張")
            else:
                score += 7.0
                reasons.append(f"外資5日買超{r.foreign_5d_lots:+d}張")

            pe_mult = 0.5 if is_cyc else 1.0
            if r.pe_ratio <= 16.0:
                score += 9.0 * pe_mult
                reasons.append(f"{'循環低PE ' if is_cyc else '低PE '}{r.pe_ratio:.1f}")
            elif r.pe_ratio <= 22.0:
                score += 5.0 * pe_mult
                reasons.append(f"合理PE {r.pe_ratio:.1f}")

            if r.dividend_yield_pct is not None and r.dividend_yield_pct >= 3.5:
                score += 4.0
                reasons.append(f"殖利率 {r.dividend_yield_pct:.1f}%")

            if is_inst_liq:
                score += 6.0
            elif is_low_liq:
                score -= 10.0
                reasons.append("低量警示(<1億)")

            final_score_a = round(max(10.0, min(score, 100.0)), 1)
            r_lvl_a, s_tags_a = evaluate_screener_risk_and_tags(
                r,
                recommendation="建議加碼",
                score=final_score_a,
                is_cyclical=is_cyc,
                is_inst_liquid=is_inst_liq,
            )
            add_pool.append(
                ScreenerPick(
                    code=r.code,
                    name=r.name,
                    market=r.market,
                    industry=norm_ind,
                    recommendation="建議加碼",
                    score=final_score_a,
                    close=r.close,
                    pct_change=r.pct_change,
                    turnover_m=r.turnover_m,
                    volume_lots=r.volume_lots,
                    is_cyclical=is_cyc,
                    is_inst_liquid=is_inst_liq,
                    risk_level=r_lvl_a,
                    sig_tags=s_tags_a,
                    pe_ratio=r.pe_ratio,
                    pb_ratio=r.pb_ratio,
                    dividend_yield_pct=r.dividend_yield_pct,
                    rev_yoy_pct=r.rev_yoy_pct,
                    rev_cum_yoy_pct=r.rev_cum_yoy_pct,
                    foreign_5d_lots=r.foreign_5d_lots,
                    trust_5d_lots=r.trust_5d_lots,
                    total_5d_lots=r.total_5d_lots,
                    chips_windows={k: list(v) for k, v in (r.chips_windows or {}).items()},
                    chips_days=r.chips_days,
                    theme_tags=classify_screener_themes(r.code, r.name, norm_ind),
                    reasons=reasons[:4],
                    fundamental_score=final_score_a,
                    chips_conflict=chips_div,
                    chips_consensus=chips_cons,
                    foreign_streak_days=r.foreign_streak_days,
                    trust_streak_days=r.trust_streak_days,
                )
            )

        # --- 軌道 B：穩健續抱候選（價值低估 + 高殖利率保護 + 單月與累計營收均無顯著衰退 + 籌碼無大賣）---
        value_ok = r.pe_ratio <= 18.0 and (
            (r.dividend_yield_pct is not None and r.dividend_yield_pct >= 3.8)
            or (r.pb_ratio is not None and r.pb_ratio <= 1.8)
        )
        rev_cum_ok = (r.rev_cum_yoy_pct is None) or (r.rev_cum_yoy_pct >= -5.0)
        rev_mo_ok = (r.rev_yoy_pct is None) or (r.rev_yoy_pct >= -15.0)
        rev_not_bad = rev_cum_ok and rev_mo_ok
        chips_stable = r.total_5d_lots >= -500 and r.foreign_streak_days > -4
        if value_ok and rev_not_bad and chips_stable:
            matched_add_or_hold = True
            score = 54.0
            reasons = []
            if r.dividend_yield_pct is not None and r.dividend_yield_pct >= 5.0:
                score += 15.0
                reasons.append(f"高殖利率 {r.dividend_yield_pct:.1f}%")
            elif r.dividend_yield_pct is not None and r.dividend_yield_pct >= 3.8:
                score += 10.0
                reasons.append(f"穩健殖利率 {r.dividend_yield_pct:.1f}%")

            pe_mult_b = 0.5 if is_cyc else 1.0
            if r.pe_ratio <= 12.0:
                score += 12.0 * pe_mult_b
                reasons.append(f"{'循環低PE ' if is_cyc else '低PE '}{r.pe_ratio:.1f}")
            else:
                score += 7.0 * pe_mult_b
                reasons.append(f"PE {r.pe_ratio:.1f}")

            if r.pb_ratio is not None and r.pb_ratio <= 1.5:
                score += 7.0
                reasons.append(f"低PB {r.pb_ratio:.2f}")

            if r.foreign_5d_lots > 0 and r.trust_5d_lots > 0:
                score += 8.0
                reasons.append(f"土洋同買(外{r.foreign_5d_lots:+d}/投{r.trust_5d_lots:+d}張)")
            elif chips_div:
                score += max(0.0, 8.0 - chips_div_pen) if r.total_5d_lots > 0 else -chips_div_pen
                reasons.append(f"土洋對作(外{r.foreign_5d_lots:+d}/投{r.trust_5d_lots:+d}張)")
            elif r.total_5d_lots > 0:
                score += 8.0
                reasons.append(f"法人5日淨買{r.total_5d_lots:+d}張")
            if r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct >= 5.0:
                score += (2.5 if (is_cyc and r.rev_cum_yoy_pct > 200.0) else 5.0)
                reasons.append(f"累計營收+{r.rev_cum_yoy_pct:.1f}%")
            if r.rev_yoy_pct is not None and r.rev_yoy_pct < -5.0:
                pen_rev = 6.0 if (r.rev_cum_yoy_pct is not None and r.rev_cum_yoy_pct >= 10.0) else 12.0
                score -= pen_rev
                reasons.append(f"單月營收YoY {r.rev_yoy_pct:+.1f}%(承壓)")

            if is_inst_liq:
                score += 6.0
            elif is_low_liq:
                score -= 10.0
                reasons.append("低量警示(<1億)")

            final_score_b = round(max(10.0, min(score, 100.0)), 1)
            r_lvl_b, s_tags_b = evaluate_screener_risk_and_tags(
                r,
                recommendation="建議續抱",
                score=final_score_b,
                is_cyclical=is_cyc,
                is_inst_liquid=is_inst_liq,
            )
            hold_pool.append(
                ScreenerPick(
                    code=r.code,
                    name=r.name,
                    market=r.market,
                    industry=norm_ind,
                    recommendation="建議續抱",
                    score=final_score_b,
                    close=r.close,
                    pct_change=r.pct_change,
                    turnover_m=r.turnover_m,
                    volume_lots=r.volume_lots,
                    is_cyclical=is_cyc,
                    is_inst_liquid=is_inst_liq,
                    risk_level=r_lvl_b,
                    sig_tags=s_tags_b,
                    pe_ratio=r.pe_ratio,
                    pb_ratio=r.pb_ratio,
                    dividend_yield_pct=r.dividend_yield_pct,
                    rev_yoy_pct=r.rev_yoy_pct,
                    rev_cum_yoy_pct=r.rev_cum_yoy_pct,
                    foreign_5d_lots=r.foreign_5d_lots,
                    trust_5d_lots=r.trust_5d_lots,
                    total_5d_lots=r.total_5d_lots,
                    chips_windows={k: list(v) for k, v in (r.chips_windows or {}).items()},
                    chips_days=r.chips_days,
                    theme_tags=classify_screener_themes(r.code, r.name, norm_ind),
                    reasons=reasons[:4],
                    fundamental_score=final_score_b,
                    chips_conflict=chips_div,
                    chips_consensus=chips_cons,
                    foreign_streak_days=r.foreign_streak_days,
                    trust_streak_days=r.trust_streak_days,
                )
            )

        # --- 軌道 C：產業 Top 20 補齊候選（通過流動性＋排雷＋合理PE，供各官方產業展開完整 Top 20）---
        if not matched_add_or_hold:
            w_score = 45.0
            w_reasons: list[str] = []
            if r.rev_yoy_pct is not None and r.rev_yoy_pct > 0:
                w_score += min(12.0, r.rev_yoy_pct * 0.4)
                w_reasons.append(f"月營收YoY +{r.rev_yoy_pct:.1f}%")
            elif r.rev_yoy_pct is not None and r.rev_yoy_pct <= -30.0:
                w_score -= 18.0
                w_reasons.append(f"月營收驟降 {r.rev_yoy_pct:+.1f}%")
            elif r.rev_yoy_pct is not None and r.rev_yoy_pct <= -15.0:
                w_score -= 12.0
                w_reasons.append(f"月營收衰退 {r.rev_yoy_pct:+.1f}%")
            if chips_div:
                w_score += max(0.0, 8.0 - chips_div_pen) if r.total_5d_lots > 0 else -chips_div_pen
                w_reasons.append(f"土洋對作(外{r.foreign_5d_lots:+d}/投{r.trust_5d_lots:+d}張)")
            elif r.total_5d_lots > 0:
                w_score += 8.0
                w_reasons.append(f"法人5日淨買{r.total_5d_lots:+d}張")
            if r.pe_ratio <= 18.0:
                w_score += 7.0
                w_reasons.append(f"PE {r.pe_ratio:.1f}")
            if r.dividend_yield_pct is not None and r.dividend_yield_pct >= 3.0:
                w_score += 5.0
                w_reasons.append(f"殖利率 {r.dividend_yield_pct:.1f}%")
            if not w_reasons:
                w_reasons.append(f"通過流動性與排雷 (PE {r.pe_ratio:.1f})")
            final_score_c = round(max(10.0, min(w_score, 85.0)), 1)
            r_lvl_c, s_tags_c = evaluate_screener_risk_and_tags(
                r,
                recommendation="趨勢觀察",
                score=final_score_c,
                is_cyclical=is_cyc,
                is_inst_liquid=is_inst_liq,
            )
            watch_pool.append(
                ScreenerPick(
                    code=r.code,
                    name=r.name,
                    market=r.market,
                    industry=norm_ind,
                    recommendation="趨勢觀察",
                    score=final_score_c,
                    close=r.close,
                    pct_change=r.pct_change,
                    turnover_m=r.turnover_m,
                    volume_lots=r.volume_lots,
                    is_cyclical=is_cyc,
                    is_inst_liquid=is_inst_liq,
                    risk_level=r_lvl_c,
                    sig_tags=s_tags_c,
                    pe_ratio=r.pe_ratio,
                    pb_ratio=r.pb_ratio,
                    dividend_yield_pct=r.dividend_yield_pct,
                    rev_yoy_pct=r.rev_yoy_pct,
                    rev_cum_yoy_pct=r.rev_cum_yoy_pct,
                    foreign_5d_lots=r.foreign_5d_lots,
                    trust_5d_lots=r.trust_5d_lots,
                    total_5d_lots=r.total_5d_lots,
                    chips_windows={k: list(v) for k, v in (r.chips_windows or {}).items()},
                    chips_days=r.chips_days,
                    theme_tags=classify_screener_themes(r.code, r.name, norm_ind),
                    reasons=w_reasons[:4],
                    fundamental_score=final_score_c,
                    chips_conflict=chips_div,
                    chips_consensus=chips_cons,
                    foreign_streak_days=r.foreign_streak_days,
                    trust_streak_days=r.trust_streak_days,
                )
            )

    def _diversified_top(pool: list[ScreenerPick], limit: int, exclude_codes: set[str]) -> list[ScreenerPick]:
        ordered = sorted(pool, key=lambda p: (-p.score, -p.total_5d_lots, p.code))
        selected: list[ScreenerPick] = []
        sector_cnt: dict[str, int] = {}
        for pick in ordered:
            if pick.code in exclude_codes:
                continue
            ind = pick.industry or "其他"
            if sector_cnt.get(ind, 0) >= max_per_sector:
                continue
            sector_cnt[ind] = sector_cnt.get(ind, 0) + 1
            selected.append(pick)
            if len(selected) >= limit:
                break
        return selected

    add_picks = _diversified_top(add_pool, top_n_add, exclude_codes=set())
    add_codes = {p.code for p in add_picks}
    hold_picks = _diversified_top(hold_pool, top_n_hold, exclude_codes=add_codes)

    # 跨軌彈性補齊至 target_total（預設 100 檔），同時嚴格遵守 max_per_sector 與營收／紅旗安全閥
    target_total = max(0, top_n_add + top_n_hold)
    used_codes = {p.code for p in add_picks} | {p.code for p in hold_picks}
    if len(used_codes) < target_total:
        sec_add: dict[str, int] = {}
        for p in add_picks:
            sec_add[p.industry or "其他"] = sec_add.get(p.industry or "其他", 0) + 1
        for pick in sorted(add_pool, key=lambda p: (-p.score, -p.total_5d_lots, p.code)):
            if len(used_codes) >= target_total:
                break
            if pick.code in used_codes:
                continue
            ind = pick.industry or "其他"
            if sec_add.get(ind, 0) >= max_per_sector:
                continue
            sec_add[ind] = sec_add.get(ind, 0) + 1
            add_picks.append(pick)
            used_codes.add(pick.code)

    if len(used_codes) < target_total:
        sec_hold: dict[str, int] = {}
        for p in hold_picks:
            sec_hold[p.industry or "其他"] = sec_hold.get(p.industry or "其他", 0) + 1
        for pick in sorted(hold_pool, key=lambda p: (-p.score, -p.total_5d_lots, p.code)):
            if len(used_codes) >= target_total:
                break
            if pick.code in used_codes:
                continue
            ind = pick.industry or "其他"
            if sec_hold.get(ind, 0) >= max_per_sector:
                continue
            sec_hold[ind] = sec_hold.get(ind, 0) + 1
            hold_picks.append(pick)
            used_codes.add(pick.code)

    # 若盤勢偏弱使初篩強勢+穩健續抱仍未滿 target_total，僅以「非高風險＋非營收衰退＋法人淨買超」嚴審趨勢觀察補齊
    watch_picks: list[ScreenerPick] = []
    if len(used_codes) < target_total:
        sec_watch: dict[str, int] = {}
        for pick in sorted(watch_pool, key=lambda p: (-p.score, -p.total_5d_lots, p.code)):
            if len(used_codes) >= target_total:
                break
            if pick.code in used_codes:
                continue
            if pick.risk_level == "high" or pick.score < 52.0 or pick.total_5d_lots <= 0:
                continue
            if pick.rev_yoy_pct is not None and pick.rev_yoy_pct < -10.0:
                continue
            if pick.rev_cum_yoy_pct is not None and pick.rev_cum_yoy_pct < -5.0:
                continue
            ind = pick.industry or "其他"
            if sec_watch.get(ind, 0) >= max_per_sector:
                continue
            sec_watch[ind] = sec_watch.get(ind, 0) + 1
            watch_picks.append(pick)
            used_codes.add(pick.code)

    # 依台灣官方產業別各自保留 Top N（預設 35 檔）績優推薦清單（建議加碼 -> 建議續抱 -> 趨勢觀察）
    by_industry: dict[str, dict[str, ScreenerPick]] = {}
    for pool in (add_pool, hold_pool, watch_pool):
        for pick in sorted(pool, key=lambda p: (-p.score, -p.total_5d_lots, p.code)):
            ind = _norm_industry(pick.industry)
            bucket = by_industry.setdefault(ind, {})
            if pick.code not in bucket:
                bucket[pick.code] = pick

    _PRIORITY_INDUSTRIES = [
        "半導體業", "金融保險業", "電腦及週邊設備業", "電子零組件業",
        "光電業", "通信網路業", "航運業", "其他電子業", "電機機械", "生技醫療業",
    ]
    _REC_RANK = {"建議加碼": 0, "建議續抱": 1, "趨勢觀察": 2}

    def _ind_sort_key(kv: tuple[str, dict[str, ScreenerPick]]) -> tuple[int, int, str]:
        name, cmap = kv
        if name == "其他業":
            return (2, -len(cmap), name)
        if name in _PRIORITY_INDUSTRIES:
            return (0, _PRIORITY_INDUSTRIES.index(name), name)
        return (1, -len(cmap), name)

    industry_top_picks: dict[str, list[ScreenerPick]] = {}
    for ind, code_map in sorted(by_industry.items(), key=_ind_sort_key):
        ranked = sorted(
            code_map.values(),
            key=lambda p: (_REC_RANK.get(p.recommendation, 9), -p.score, -p.total_5d_lots, p.code),
        )[:top_n_industry]
        if ranked:
            industry_top_picks[ind] = ranked

    theme_counts: dict[str, int] = {t: 0 for t in SCREENER_THEME_ORDER}
    for p in list(add_picks) + list(hold_picks) + list(watch_picks):
        for tag in p.theme_tags:
            theme_counts[tag] = theme_counts.get(tag, 0) + 1

    ordered_candidates = sorted(rows, key=lambda r: (-r.turnover_m, -r.volume_lots, r.code))
    return MarketScreenerResult(
        generated_at=now_str,
        universe_scanned=universe,
        passed_liquidity=passed_liq,
        red_flag_excluded=red_excluded,
        add_picks=add_picks,
        hold_picks=hold_picks,
        watch_picks=watch_picks,
        industry_top_picks=industry_top_picks,
        theme_counts=theme_counts,
        disposal_list=list(disposal_list or []),
        notice_list=list(notice_list or []),
        all_candidates=ordered_candidates,
        notes=[
            f"初篩條件：排除處置股與重訊紅旗、日成交額 >= {min_turnover_m:.0f} 百萬元、0 < PE <= {max_pe:.0f}、不追單日漲停 (>=+8.5%)；面額分割異常殖利率(>25%)自動剔除不採計。",
            f"全市場精選最高收錄 {target_total} 檔（初篩強勢＋穩健續抱，各官方產業標籤可展開該產業 Top {top_n_industry} 績優清單）。",
            "法人買賣超欄位支援自選 1／2／3／4／5／7／10／14／15／20／30／40／60 個交易日同步精準累加與點擊表頭排序。",
        ],
    )
