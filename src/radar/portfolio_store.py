from __future__ import annotations
import csv
import io
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any
from radar.fetchers.registry import infer_security_type
from radar.schemas import HoldingLot, MarketType, SecurityCategoryType

_VALID_CODE_RE = re.compile(r"^[0-9A-Za-z]{4,8}$")


def normalize_holding_lot(raw: dict[str, Any], default_fee_discount: float = 0.6) -> HoldingLot:
    code = str(raw.get("code") or raw.get("代號") or "").strip().upper()
    market_hint = None
    if code.endswith(".TWO"):
        code = code[:-4]
        market_hint = "TWO"
    elif code.endswith(".TW"):
        code = code[:-3]
        market_hint = "TW"
    if not _VALID_CODE_RE.match(code):
        raise ValueError(f"無效的持股代號: {code!r}")

    name = str(raw.get("name") or raw.get("名稱") or code).strip()
    raw_mkt = str(raw.get("market") or raw.get("市場") or market_hint or "TW").strip().upper()
    market: MarketType = "TWO" if raw_mkt in ("TWO", "OTC", "上櫃") else "TW"

    raw_type = str(raw.get("security_type") or raw.get("類別") or "").strip().lower()
    if raw_type in ("stock", "etf", "bond_etf"):
        sec_type: SecurityCategoryType = raw_type  # type: ignore[assignment]
    else:
        sec_type = infer_security_type(code)

    buy_date = str(raw.get("buy_date") or raw.get("購入日期") or "").strip()[:10]
    if not buy_date:
        raise ValueError(f"{code} 缺少購入日期 (YYYY-MM-DD)")

    buy_price = float(str(raw.get("buy_price") or raw.get("購入價格") or 0).replace(",", ""))
    if buy_price <= 0:
        raise ValueError(f"{code} 購入價格必須大於 0")

    shares = int(round(float(str(raw.get("shares") or raw.get("股數") or 0).replace(",", ""))))
    if shares <= 0:
        raise ValueError(f"{code} 持股股數必須大於 0（1張=1000股）")

    raw_fee = raw.get("buy_fee") if "buy_fee" in raw else raw.get("購入手續費")
    buy_fee = None
    if raw_fee is not None and str(raw_fee).strip() != "":
        buy_fee = max(0, int(round(float(str(raw_fee).replace(",", "")))))

    raw_disc = raw.get("fee_discount") if "fee_discount" in raw else raw.get("手續費折數")
    fee_discount = (
        float(raw_disc)
        if (raw_disc is not None and str(raw_disc).strip() != "")
        else default_fee_discount
    )
    lot_id = str(raw.get("lot_id") or "").strip() or f"L_{uuid.uuid4().hex[:8]}"
    note = str(raw.get("note") or raw.get("備註") or "").strip()

    return HoldingLot(
        lot_id=lot_id,
        code=code,
        name=name,
        market=market,
        security_type=sec_type,
        buy_date=buy_date,
        buy_price=round(buy_price, 2),
        shares=shares,
        buy_fee=buy_fee,
        fee_discount=round(fee_discount, 4),
        note=note,
    )


def export_holdings_yaml(lots: list[HoldingLot]) -> str:
    if not lots:
        return "holdings: []\n"
    lines = ["holdings:"]
    for lot in lots:
        lines.append(f'  - lot_id: "{lot.lot_id}"')
        lines.append(f'    code: "{lot.code}"')
        lines.append(f'    name: "{lot.name.replace(chr(34), chr(92) + chr(34))}"')
        lines.append(f'    market: "{lot.market}"')
        lines.append(f'    security_type: "{lot.security_type}"')
        lines.append(f'    buy_date: "{lot.buy_date}"')
        lines.append(f"    buy_price: {lot.buy_price}")
        lines.append(f"    shares: {lot.shares}")
        if lot.buy_fee is not None:
            lines.append(f"    buy_fee: {lot.buy_fee}")
        lines.append(f"    fee_discount: {lot.fee_discount}")
        if lot.note:
            lines.append(f'    note: "{lot.note.replace(chr(34), chr(92) + chr(34))}"')
    return "\n".join(lines) + "\n"


def export_holdings_csv(lots: list[HoldingLot]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["lot_id", "code", "name", "market", "security_type", "buy_date", "buy_price", "shares", "buy_fee", "fee_discount", "note"])
    for lot in lots:
        w.writerow([
            lot.lot_id,
            lot.code,
            lot.name,
            lot.market,
            lot.security_type,
            lot.buy_date,
            lot.buy_price,
            lot.shares,
            "" if lot.buy_fee is None else lot.buy_fee,
            lot.fee_discount,
            lot.note,
        ])
    return buf.getvalue()


def _parse_yaml_holdings(text: str) -> list[dict[str, Any]]:
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text)
        if isinstance(data, dict) and isinstance(data.get("holdings"), list):
            return [r for r in data["holdings"] if isinstance(r, dict)]
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
    except ImportError:
        pass

    rows: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("#") or ln.startswith("holdings:"):
            continue
        if ln.startswith("- "):
            if cur:
                rows.append(cur)
            cur = {}
            ln = ln[2:].strip()
        if cur is not None and ":" in ln:
            k, v = ln.split(":", 1)
            val = v.strip().strip('"').strip("'")
            cur[k.strip()] = None if val in ("null", "None", "") else val
    if cur:
        rows.append(cur)
    return rows


def load_holdings(path: Path, default_fee_discount: float = 0.6) -> list[HoldingLot]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    raw_rows = _parse_yaml_holdings(text)
    return [normalize_holding_lot(r, default_fee_discount=default_fee_discount) for r in raw_rows]


def save_holdings(path: Path, lots: list[Any], default_fee_discount: float = 0.6) -> list[HoldingLot]:
    cleaned = [
        normalize_holding_lot(x.model_dump() if isinstance(x, HoldingLot) else x, default_fee_discount=default_fee_discount)
        for x in lots
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(export_holdings_yaml(cleaned), encoding="utf-8")
    os.replace(tmp, path)
    return cleaned
