from __future__ import annotations
from typing import Optional
import numpy as np
import pandas as pd
from radar.schemas import TechSnapshot


def compute_technicals(
    df: pd.DataFrame,
    intraday_elapsed_ratio: Optional[float] = None,
) -> TechSnapshot:
    if df is None or df.empty or len(df) < 21:
        raise ValueError("樣本不足：至少需 21 筆日線資料才可計算技術面與月線斜率")

    work = df.copy()
    if isinstance(work.columns, pd.MultiIndex):
        work.columns = work.columns.get_level_values(0)

    required = ["Open", "High", "Low", "Close", "Volume"]
    missing_cols = [c for c in required if c not in work.columns]
    if missing_cols:
        raise ValueError(f"行情缺少必要欄位: {missing_cols}")

    close = work["Close"].astype(float)
    high = work["High"].astype(float)
    low = work["Low"].astype(float)
    vol = work["Volume"].astype(float)

    # 前置資料防呆 (D02)
    if close.tail(2).isna().any() or (close.tail(2) <= 0).any():
        raise ValueError("最新收盤價包含 NaN 或非正數")
    if (high < low).any():
        raise ValueError("發現最高價低於最低價之異常資料")
    if pd.isna(vol.iloc[-1]) or vol.iloc[-1] < 0:
        raise ValueError("最新成交量為 NaN 或負數")

    # 均線（嚴格檢查 MA60 樣本數，杜絕 NaN 誤判）
    ma5 = close.rolling(5).mean()
    ma10 = close.rolling(10).mean()
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean() if len(work) >= 60 else pd.Series([np.nan] * len(work), index=work.index)
    vol_ma5 = vol.rolling(5).mean()

    # KD(9) 含除零防護 (D04)
    low_9 = low.rolling(9).min()
    high_9 = high.rolling(9).max()
    denom = high_9 - low_9
    safe_denom = denom.replace(0, np.nan)
    rsv = ((close - low_9) / safe_denom * 100.0).where(denom != 0, 50.0)
    k_val = rsv.ewm(com=2, adjust=False).mean()
    d_val = k_val.ewm(com=2, adjust=False).mean()

    # MACD(12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    macd_signal = dif.ewm(span=9, adjust=False).mean()
    macd_hist = dif - macd_signal

    # Wilder RSI(14) 含除零防護 (D04)
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta.clip(upper=0.0))
    avg_gain = gain.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / 14.0, adjust=False).mean()
    ag_now = float(avg_gain.iloc[-1])
    al_now = float(avg_loss.iloc[-1])
    if al_now == 0.0:
        rsi14_now = 50.0 if ag_now == 0.0 else 100.0
    else:
        rs = ag_now / al_now
        rsi14_now = 100.0 - (100.0 / (1.0 + rs))

    # ATR(14) 供後續停損與波動評估使用
    tr = pd.concat(
        [high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()],
        axis=1,
    ).max(axis=1)
    atr14_now = float(tr.ewm(alpha=1.0 / 14.0, adjust=False).mean().iloc[-1])

    c_now = float(close.iloc[-1])
    c_prev = float(close.iloc[-2])
    pct_change = (c_now - c_prev) / c_prev * 100.0

    ma5_now = float(ma5.iloc[-1])
    ma10_now = float(ma10.iloc[-1])
    ma20_now = float(ma20.iloc[-1])
    ma20_prev = float(ma20.iloc[-2])
    ma60_now = float(ma60.iloc[-1]) if pd.notna(ma60.iloc[-1]) else None

    vol_now = int(round(float(vol.iloc[-1]) / 1000.0))
    vol_ma5_val = float(vol_ma5.iloc[-1]) if pd.notna(vol_ma5.iloc[-1]) else 0.0
    vol_ma5_now = int(round(vol_ma5_val / 1000.0))
    is_intraday_partial = (
        intraday_elapsed_ratio is not None
        and 0.0 < float(intraday_elapsed_ratio) < 0.98
    )
    eff_vol_scale = max(float(intraday_elapsed_ratio), 0.08) if is_intraday_partial else 1.0
    eff_vol_now = int(round(vol_now / eff_vol_scale)) if is_intraday_partial else vol_now

    hist_now = float(macd_hist.iloc[-1])
    hist_prev = float(macd_hist.iloc[-2])

    # 確定性規則計分
    tech_score = 0
    reasons: list[str] = []

    if c_now < ma20_now:
        tech_score -= 1
        reasons.append(f"-1 收盤 {c_now:.2f} 跌破月線 (MA20 {ma20_now:.2f})")
    else:
        tech_score += 1
        reasons.append(f"+1 收盤 {c_now:.2f} 站穩月線 (MA20 {ma20_now:.2f})")

    if ma60_now is None:
        reasons.append("0 交易日未滿 60 日，季線樣本不足（不計分）")
    elif c_now < ma60_now:
        tech_score -= 1
        reasons.append(f"-1 位於季線 (MA60 {ma60_now:.2f}) 之下，中期趨勢偏弱")
    else:
        tech_score += 1
        reasons.append(f"+1 站穩季線 (MA60 {ma60_now:.2f}) 之上，中期趨勢偏多")

    if ma20_now < ma20_prev:
        tech_score -= 1
        reasons.append("-1 月線下彎形成壓力")
    else:
        tech_score += 1
        reasons.append("+1 月線翻揚助漲")

    if hist_now > 0 and hist_prev <= 0:
        tech_score += 2
        reasons.append("+2 MACD 柱狀體剛由負翻正（短線轉折）")
    elif hist_now > hist_prev:
        tech_score += 1
        reasons.append("+1 MACD 動能轉強")
    elif hist_now < hist_prev:
        tech_score -= 1
        reasons.append("-1 MACD 動能轉弱")
    else:
        reasons.append("0 MACD 動能持平")

    if c_now > c_prev and eff_vol_now < vol_ma5_now:
        tech_score -= 1
        if is_intraday_partial:
            reasons.append(f"-1 盤中價漲量縮（目前 {vol_now} 張，估量約 {eff_vol_now} 張低於 5 日均量 {vol_ma5_now} 張）")
        else:
            reasons.append(f"-1 價漲量縮（今日 {vol_now} 張低於 5 日均量 {vol_ma5_now} 張）")

    # 融入 daily_stock_analysis 紀律：MA5 乖離率防追高 & 均線多頭排列
    bias_ma5_pct = ((c_now - ma5_now) / ma5_now * 100.0) if ma5_now > 0 else 0.0
    ma_bull_aligned = bool(ma5_now > ma10_now > ma20_now)
    if ma_bull_aligned:
        tech_score += 1
        reasons.append("+1 均線多頭排列 (MA5 > MA10 > MA20)")
    if bias_ma5_pct > 5.0:
        tech_score -= 1
        reasons.append(f"-1 短線乖離過大 (MA5 乖離 +{bias_ma5_pct:.1f}% > 5%)，嚴禁追高，等待回踩均線")

    # 融入 mlouielu/twstock 經典四大買賣點 (BestFourPoint)；盤中以估量比較避免誤判量縮
    open_s = work["Open"].astype(float)
    o_now = float(open_s.iloc[-1])
    o_prev = float(open_s.iloc[-2])
    v_now_raw = float(vol.iloc[-1]) / eff_vol_scale if is_intraday_partial else float(vol.iloc[-1])
    v_prev_raw = float(vol.iloc[-2])
    ma3 = close.rolling(3).mean()
    ma6 = close.rolling(6).mean()
    ma3_now = float(ma3.iloc[-1])
    ma3_prev = float(ma3.iloc[-2])
    ma3_prev2 = float(ma3.iloc[-3])
    ma6_now = float(ma6.iloc[-1])

    best_four_buy: list[str] = []
    best_four_sell: list[str] = []
    if v_now_raw > v_prev_raw and c_now > o_now:
        best_four_buy.append("量大收紅")
    if v_now_raw < v_prev_raw and c_now > o_prev:
        best_four_buy.append("量縮價不跌")
    if ma3_now > ma3_prev and ma3_prev <= ma3_prev2:
        best_four_buy.append("三日均價由下往上")
    if ma3_now > ma6_now:
        best_four_buy.append("三日均價大於六日均價")

    if v_now_raw > v_prev_raw and c_now < o_now:
        best_four_sell.append("量大收黑")
    if v_now_raw < v_prev_raw and c_now < o_prev:
        best_four_sell.append("量縮價跌")
    if ma3_now < ma3_prev and ma3_prev >= ma3_prev2:
        best_four_sell.append("三日均價由上往下")
    if ma3_now < ma6_now:
        best_four_sell.append("三日均價小於六日均價")

    date_str = str(work.index[-1].date()) if hasattr(work.index[-1], "date") else str(work.index[-1])

    return TechSnapshot(
        date=date_str,
        close=round(c_now, 2),
        pct_change=round(pct_change, 2),
        volume_lots=vol_now,
        vol_ma5_lots=vol_ma5_now,
        ma5=round(ma5_now, 2),
        ma10=round(ma10_now, 2),
        ma20=round(ma20_now, 2),
        ma60=round(ma60_now, 2) if ma60_now is not None else None,
        kd_k=round(float(k_val.iloc[-1]), 1),
        kd_d=round(float(d_val.iloc[-1]), 1),
        rsi14=round(rsi14_now, 1),
        macd_hist=round(hist_now, 2),
        atr14=round(atr14_now, 2),
        support_20d=round(float(low.tail(20).min()), 2),
        resistance_20d=round(float(high.tail(20).max()), 2),
        bias_ma5_pct=round(bias_ma5_pct, 2),
        ma_bull_aligned=ma_bull_aligned,
        best_four_buy=best_four_buy,
        best_four_sell=best_four_sell,
        tech_score=tech_score,
        tech_reasons=reasons,
    )
