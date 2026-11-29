from __future__ import annotations
import datetime
import json
from pathlib import Path
from radar.schemas import StockReportRecord


def append_signals_ledger(ledger_path: Path, records: list[StockReportRecord]) -> Path:
    """公開驗證帳本（參考 AlphaSift track-record）：紀錄每日可驗證訊號供未來 T+5/T+10 回測。"""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    run_ts = datetime.datetime.now().isoformat(timespec="seconds")

    lines: list[str] = []
    for rec in records:
        if rec.tech is None or rec.factors is None or rec.risk is None:
            continue
        action = rec.signal_gate.final_action if rec.signal_gate else "觀望"
        stop_loss = rec.ai_draft.stop_loss if rec.ai_draft else rec.factors.ref_stop_loss
        target_price = rec.ai_draft.target_price if rec.ai_draft else rec.factors.ref_target_price
        rr = rec.signal_gate.computed_rr if rec.signal_gate else None
        entry = {
            "recorded_at": run_ts,
            "trade_date": rec.tech.date,
            "code": rec.item.code,
            "name": rec.item.name,
            "market": rec.item.market,
            "close": rec.tech.close,
            "adjusted_score": rec.risk.adjusted_score,
            "risk_level": rec.risk.risk_level,
            "ai_mode": rec.ai_mode,
            "final_action": action,
            "stop_loss": stop_loss,
            "target_price": target_price,
            "computed_rr": rr,
            "red_flags": rec.risk.red_flags,
        }
        lines.append(json.dumps(entry, ensure_ascii=False))

    if lines:
        with ledger_path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return ledger_path
