from __future__ import annotations
import datetime
from typing import Optional
import numpy as np
import pandas as pd
from radar.fetchers.tw_calendar import count_tw_trading_days_between, latest_tw_trading_day
from radar.schemas import DataGateResult, SourceHealth, WatchlistItem


def _extract_latest_date(df: pd.DataFrame) -> Optional[datetime.date]:
    if df is None or df.empty:
        return None
    idx_val = df.index[-1]
    if hasattr(idx_val, "date"):
        return idx_val.date()
    try:
        return datetime.date.fromisoformat(str(idx_val)[:10])
    except ValueError:
        return None


def verify_input_data(
    item: WatchlistItem,
    price_df: pd.DataFrame,
    source_healths: list[SourceHealth],
    reference_date: Optional[datetime.date] = None,
    max_lag_calendar_days: int = 6,
) -> DataGateResult:
    """第 1 層前置資料守門員：實作 D01/D02/D03/D05 確定性檢查。"""
    blocking: list[str] = []
    warnings: list[str] = []
    ref_date = reference_date or datetime.date.today()

    if price_df is None or price_df.empty:
        blocking.append(f"D03 違規：{item.code}.{item.market} 行情資料為空")
    else:
        work = price_df.copy()
        if isinstance(work.columns, pd.MultiIndex):
            work.columns = work.columns.get_level_values(0)

        if len(work) < 21:
            blocking.append(f"D03 違規：{item.code} 日線僅 {len(work)} 筆，不足 21 筆無法計算月線與動能")
        elif len(work) < 60:
            warnings.append(f"D03 提醒：{item.code} 日線僅 {len(work)} 筆，未滿 60 日（MA60 季線將不計分）")

        latest_date = _extract_latest_date(work)
        if latest_date is None:
            blocking.append("D01 違規：無法解析行情最新交易日期")
        else:
            lag_days = (ref_date - latest_date).days
            eff_ref_td = latest_tw_trading_day(ref_date)
            trading_lag = count_tw_trading_days_between(latest_date, eff_ref_td)
            # STK-04 R-12: reject future dates (lag < 0) and evaluate lag in trading days so long holidays never false-block
            if lag_days < 0:
                blocking.append(
                    f"D01 違規：最新交易日 {latest_date} 超前基準日 {ref_date}（未來日期異常）"
                )
            elif trading_lag > max(1, min(max_lag_calendar_days, 4)) and lag_days > max_lag_calendar_days:
                blocking.append(
                    f"D01 違規：最新交易日 {latest_date} 落後基準日 {ref_date} 達 {lag_days} 日曆天（{trading_lag} 交易日，上限 {max_lag_calendar_days} 天）"
                )

        required = ["Open", "High", "Low", "Close", "Volume"]
        missing_cols = [c for c in required if c not in work.columns]
        if missing_cols:
            blocking.append(f"D02 違規：行情缺少必要欄位 {missing_cols}")
        else:
            close = work["Close"].astype(float)
            high = work["High"].astype(float)
            low = work["Low"].astype(float)
            vol = work["Volume"].astype(float)

            if not np.isfinite(close.tail(2)).all() or (close.tail(2) <= 0).any():
                blocking.append("D02 違規：近兩日收盤價包含 NaN / Inf 或非正數")
            if (high < low).any():
                blocking.append("D02 違規：行情出現最高價低於最低價之異常列")
            if not np.isfinite(vol.iloc[-1]) or float(vol.iloc[-1]) < 0:
                blocking.append("D02 違規：最新成交量包含 NaN / Inf 或負數")

    for sh in source_healths:
        if not sh.ok:
            if sh.source_name.startswith("price:"):
                blocking.append(f"D05 違規：主行情來源 [{sh.source_name}] 失敗 -> {sh.error}")
            else:
                warnings.append(
                    f"D05 警示：[{sh.source_name}] 取得失敗（{sh.error}），請勿誤判為無重大訊息或籌碼無變動"
                )

    return DataGateResult(
        passed=len(blocking) == 0,
        blocking_errors=blocking,
        warnings=warnings,
        source_health=source_healths,
    )


def verify_pcr_records(
    records: list["PcrDailyRecord"],
    health: Optional[SourceHealth] = None,
    reference_date: Optional[datetime.date] = None,
    max_lag_calendar_days: int = 6,
) -> DataGateResult:
    """台指選 PCR 序列守門員（D01 時效／D02 數值有效性；沿用 D01/D02/D03 編號）。

    - 空序列 → blocking（D03）。
    - 最新交易日落後基準日超過上限 → blocking（D01）。
    - 最新日成交量 PCR 缺失或非正 → blocking（D02）。
    - 5 日均缺失（樣本不足 5 個交易日）→ warning，不阻擋（低位區改顯示「資料不足」）。
    - 來源 health 不 ok → warning（PCR 為輔助訊號，不阻擋主流程）。
    """
    from radar.schemas import PcrDailyRecord  # 延遲匯入，避免循環依賴

    blocking: list[str] = []
    warnings: list[str] = []
    ref_date = reference_date or datetime.date.today()
    source_healths: list[SourceHealth] = [health] if health is not None else []

    if not records:
        blocking.append("D03 違規：台指選 PCR 資料為空")
        return DataGateResult(
            passed=False,
            blocking_errors=blocking,
            warnings=warnings,
            source_health=source_healths,
        )

    latest = records[-1]
    try:
        latest_date = datetime.date.fromisoformat(latest.date[:10])
    except ValueError:
        blocking.append("D01 違規：台指選 PCR 無法解析最新交易日期")
        latest_date = None
    if latest_date is not None:
        lag_days = (ref_date - latest_date).days
        eff_ref_td = latest_tw_trading_day(ref_date)
        trading_lag = count_tw_trading_days_between(latest_date, eff_ref_td)
        if lag_days < 0:
            blocking.append(
                f"D01 違規：台指選 PCR 最新交易日 {latest_date} 超前基準日 {ref_date}（未來日期異常）"
            )
        elif trading_lag > max(1, min(max_lag_calendar_days, 4)) and lag_days > max_lag_calendar_days:
            blocking.append(
                f"D01 違規：台指選 PCR 最新交易日 {latest_date} 落後基準日 "
                f"{ref_date} 達 {lag_days} 天（{trading_lag} 交易日，上限 {max_lag_calendar_days} 天）"
            )
    if latest.volume_pcr is None or latest.volume_pcr <= 0:
        blocking.append("D02 違規：台指選 PCR 最新日成交量比缺失或非正數")
    if latest.volume_pcr_ma5 is None:
        warnings.append("D02 提醒：台指選 PCR 樣本不足 5 個交易日，5 日均暫缺")
    if health is not None and not health.ok:
        warnings.append(
            f"D05 警示：[options_pcr] 取得失敗（{health.error}），低位區判斷改用快取資料"
        )
    return DataGateResult(
        passed=len(blocking) == 0,
        blocking_errors=blocking,
        warnings=warnings,
        source_health=source_healths,
    )
