"""低位區綜合判斷（純離線、確定性；嚴禁聯網）。

狀態機：TAIFEX 台指選成交量 PCR（5 日均、單日）＋美股 VIX（全球恐慌輸入，
沿用 market_overview.py 的 15／20／30 分段，投降門檻為 VIX >= 30）。

門檻校準（百分位法）：FinMind TaiwanOptionDaily（TXO），2024-01-02～2026-12-07，
709 個交易日。單日成交量 PCR p50=1.00／p90=1.17／p95=1.22；
5 日均 p50=1.00／p90=1.10／p95=1.13。
恐慌區＝5 日均 >= 1.10；投降日＝單日 >= 1.22 且同日 VIX >= 30。

重要限制（詳見 docs/LOW_ZONE_CALIBRATION.md）：台股三次重挫日
（2024-08-05、2025-04-07、2026-07-29）單日 PCR 為 0.69／0.91／1.00，
均未達投降門檻；樣本內 5 日反彈最強的反而是低 PCR 區間（單日 <= 0.75：
+4.21%，n=16）。本訊號尚未驗證為台股底部指標，門檻為百分位暫定值，
狀態僅供參考，不得單獨作為買進依據。
"""
from __future__ import annotations

from typing import Optional

from radar.schemas import LowZoneState, PcrDailyRecord

CALIBRATION_NOTE = (
    "門檻以百分位法校準（FinMind TXO，2024-01-02～2026-12-07，709 個交易日）："
    "恐慌區＝成交量 PCR 5 日均 >= 1.10（p90）；投降日＝單日 >= 1.22（p95）且 VIX >= 30。"
)
UNVALIDATED_NOTE = (
    "尚未驗證為台股底部指標：台股三次重挫日（2024-08-05、2025-04-07、2026-07-29）"
    "單日 PCR 為 0.69／0.91／1.00，均未達投降門檻；詳見 docs/LOW_ZONE_CALIBRATION.md。"
)


def low_zone_thresholds_from_settings(
    settings: Optional[dict] = None,
) -> tuple[float, float, float]:
    """從 settings.yaml 的 low_zone 區塊讀門檻；缺省時用校準預設值。"""
    block = (settings or {}).get("low_zone") or {}
    try:
        panic_ma5 = float(block.get("panic_ma5", 1.10))
    except (TypeError, ValueError):
        panic_ma5 = 1.10
    try:
        capitulation_day = float(block.get("capitulation_day", 1.22))
    except (TypeError, ValueError):
        capitulation_day = 1.22
    try:
        vix_capitulation = float(block.get("vix_capitulation", 30.0))
    except (TypeError, ValueError):
        vix_capitulation = 30.0
    return panic_ma5, capitulation_day, vix_capitulation


def compute_low_zone(
    records: list[PcrDailyRecord],
    vix: Optional[float],
    *,
    panic_ma5: float = 1.10,
    capitulation_day: float = 1.22,
    vix_capitulation: float = 30.0,
) -> LowZoneState:
    """由 PCR 序列（已含 5 日均）與當日 VIX 判定低位區狀態。"""
    notes = [CALIBRATION_NOTE, UNVALIDATED_NOTE]
    if vix is None:
        notes.append(
            "VIX 缺資料：投降日需 VIX ≥ 30，今日無法判定投降日；"
            "恐慌區仍可由 PCR 5 日均判定。"
        )
    base = LowZoneState(
        panic_ma5_threshold=panic_ma5,
        capitulation_day_threshold=capitulation_day,
        vix_capitulation_threshold=vix_capitulation,
        vix=vix,
        notes=notes,
    )
    if not records:
        return base
    latest = records[-1]
    base.trade_date = latest.date
    base.volume_pcr = latest.volume_pcr
    base.volume_pcr_ma5 = latest.volume_pcr_ma5
    base.oi_pcr = latest.oi_pcr
    base.history_days = len(records)
    if latest.volume_pcr is None:
        return base
    if latest.volume_pcr >= capitulation_day and vix is None:
        # 注意：LowZoneState 建構時已複製 notes，清單須掛在 base.notes 上。
        base.notes.append(
            f"單日 PCR {latest.volume_pcr:.2f} 已達投降門檻 {capitulation_day:.2f}，"
            "但 VIX 缺資料，故未判定為投降日。"
        )
    if (
        latest.volume_pcr >= capitulation_day
        and vix is not None
        and vix >= vix_capitulation
    ):
        base.state = "投降日"
        return base
    if latest.volume_pcr_ma5 is None:
        return base
    if latest.volume_pcr_ma5 >= panic_ma5:
        base.state = "恐慌區"
        return base
    base.state = "正常"
    return base
