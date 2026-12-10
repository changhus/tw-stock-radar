from __future__ import annotations
import csv
import io
import json
import math
import os
import re
import uuid
from pathlib import Path
from typing import Any
from radar.fetchers.registry import infer_security_type
from radar.schemas import (
    DividendRecord,
    HoldingLot,
    HoldingMarketType,
    MarketType,
    RealizedTrade,
    SecurityCategoryType,
)

_VALID_CODE_RE = re.compile(r"^[0-9A-Za-z.-]{1,10}$")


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
    market: HoldingMarketType = "US" if raw_mkt in ("US", "USA", "美股") else ("TWO" if raw_mkt in ("TWO", "OTC", "上櫃") else "TW")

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
    owner = str(raw.get("owner") or raw.get("購買者") or raw.get("group") or "自選股1").strip() or "自選股1"
    note = str(raw.get("note") or raw.get("備註") or "").strip()
    raw_gift = raw.get("is_gift") if "is_gift" in raw else raw.get("贈與")
    is_gift = bool(raw_gift) if isinstance(raw_gift, bool) else (str(raw_gift or "").strip().lower() in ("1", "true", "yes", "y", "是"))
    raw_div = raw.get("cash_dividend") if "cash_dividend" in raw else raw.get("已領股利")
    cash_dividend = 0
    if raw_div is not None and str(raw_div).strip() != "":
        cash_dividend = max(0, int(round(float(str(raw_div).replace(",", "")))))

    return HoldingLot(
        lot_id=lot_id,
        owner=owner,
        code=code,
        name=name,
        market=market,
        security_type=sec_type,
        buy_date=buy_date,
        buy_price=round(buy_price, 2),
        shares=shares,
        buy_fee=buy_fee,
        fee_discount=round(fee_discount, 4),
        is_gift=is_gift,
        cash_dividend=cash_dividend,
        note=note,
    )


def normalize_realized_trade(raw: dict[str, Any], default_fee_discount: float = 0.6) -> RealizedTrade:
    code = str(raw.get("code") or raw.get("代號") or "").strip().upper()
    market_hint = None
    if code.endswith(".TWO"):
        code = code[:-4]
        market_hint = "TWO"
    elif code.endswith(".TW"):
        code = code[:-3]
        market_hint = "TW"
    if not _VALID_CODE_RE.match(code):
        raise ValueError(f"無效的已實現賣出代號: {code!r}")

    name = str(raw.get("name") or raw.get("名稱") or code).strip()
    raw_mkt = str(raw.get("market") or raw.get("市場") or market_hint or "TW").strip().upper()
    market: HoldingMarketType = "US" if raw_mkt in ("US", "USA", "美股") else ("TWO" if raw_mkt in ("TWO", "OTC", "上櫃") else "TW")
    raw_type = str(raw.get("security_type") or raw.get("類別") or "").strip().lower()
    sec_type: SecurityCategoryType = raw_type if raw_type in ("stock", "etf", "bond_etf") else infer_security_type(code)  # type: ignore[assignment]

    buy_date = str(raw.get("buy_date") or raw.get("購入日期") or "").strip()[:10]
    sell_date = str(raw.get("sell_date") or raw.get("賣出日期") or "").strip()[:10]
    if not buy_date or not sell_date:
        raise ValueError(f"{code} 缺少購入日期或賣出日期 (YYYY-MM-DD)")

    buy_price = float(str(raw.get("buy_price") or raw.get("購入價格") or 0).replace(",", ""))
    sell_price = float(str(raw.get("sell_price") or raw.get("賣出價格") or 0).replace(",", ""))
    shares = int(round(float(str(raw.get("shares") or raw.get("股數") or 0).replace(",", ""))))
    if buy_price <= 0 or sell_price <= 0 or shares <= 0:
        raise ValueError(f"{code} 買賣價格與股數皆須大於 0")

    def _opt_int(val: Any) -> int | None:
        if val is None or str(val).strip() == "":
            return None
        return max(0, int(round(float(str(val).replace(",", "")))))

    raw_disc = raw.get("fee_discount") if "fee_discount" in raw else raw.get("手續費折數")
    fee_discount = float(raw_disc) if (raw_disc is not None and str(raw_disc).strip() != "") else default_fee_discount
    owner = str(raw.get("owner") or raw.get("購買者") or "自選股1").strip() or "自選股1"
    trade_id = str(raw.get("trade_id") or "").strip() or f"R_{uuid.uuid4().hex[:8]}"
    note = str(raw.get("note") or raw.get("備註") or "").strip()

    raw_div = raw.get("cash_dividend") if "cash_dividend" in raw else raw.get("已領股利")
    cash_dividend = _opt_int(raw_div) or 0

    return RealizedTrade(
        trade_id=trade_id,
        owner=owner,
        code=code,
        name=name,
        market=market,
        security_type=sec_type,
        buy_date=buy_date,
        sell_date=sell_date,
        buy_price=round(buy_price, 2),
        sell_price=round(sell_price, 2),
        shares=shares,
        buy_fee=_opt_int(raw.get("buy_fee")),
        sell_fee=_opt_int(raw.get("sell_fee")),
        sell_tax=_opt_int(raw.get("sell_tax")),
        fee_discount=round(fee_discount, 4),
        cash_dividend=cash_dividend,
        note=note,
    )


def normalize_dividend_record(raw: dict[str, Any]) -> DividendRecord:
    code = str(raw.get("code") or raw.get("代號") or "").strip().upper()
    code = re.sub(r"\.(TW|TWO)$", "", code)
    if not _VALID_CODE_RE.match(code):
        raise ValueError(f"無效的配息股票代號: {code!r}")

    name = str(raw.get("name") or raw.get("名稱") or code).strip()
    ex_date = str(raw.get("ex_date") or raw.get("除息日期") or "").strip()[:10]
    if not ex_date:
        raise ValueError(f"{code} 缺少除息日期 (YYYY-MM-DD)")

    cash_per_share = float(str(raw.get("cash_per_share") or raw.get("每股配息") or 0).replace(",", ""))
    shares = int(round(float(str(raw.get("shares") or raw.get("參與股數") or raw.get("股數") or 0).replace(",", ""))))
    if cash_per_share <= 0 or shares <= 0:
        raise ValueError(f"{code} 每股配息與股數須大於 0")

    raw_total = raw.get("total_cash") if "total_cash" in raw else raw.get("實領現金")
    if raw_total is not None and str(raw_total).strip() != "":
        total_cash = max(0, int(round(float(str(raw_total).replace(",", "")))))
    else:
        total_cash = int(math.floor(cash_per_share * shares))

    owner = str(raw.get("owner") or raw.get("購買者") or "自選股1").strip() or "自選股1"
    div_id = str(raw.get("div_id") or "").strip() or f"D_{uuid.uuid4().hex[:8]}"
    note = str(raw.get("note") or raw.get("備註") or "").strip()

    return DividendRecord(
        div_id=div_id,
        owner=owner,
        code=code,
        name=name,
        ex_date=ex_date,
        cash_per_share=round(cash_per_share, 4),
        shares=shares,
        total_cash=total_cash,
        note=note,
    )


def export_portfolio_book_yaml(
    lots: list[HoldingLot],
    realized_trades: list[RealizedTrade] | None = None,
    dividends: list[DividendRecord] | None = None,
) -> str:
    """產出包含 holdings、realized_trades 與 dividends 的完整持股帳本 YAML。"""
    import yaml  # type: ignore

    payload: dict[str, Any] = {
        "holdings": [lot.model_dump(exclude_none=True) for lot in lots],
        "realized_trades": [t.model_dump(exclude_none=True) for t in (realized_trades or [])],
        "dividends": [d.model_dump(exclude_none=True) for d in (dividends or [])],
    }
    return yaml.safe_dump(payload, allow_unicode=True, sort_keys=False)


def load_portfolio_book(
    path: Path,
    default_fee_discount: float = 0.6,
) -> tuple[list[HoldingLot], list[RealizedTrade], list[DividendRecord]]:
    if not path.exists():
        return [], [], []
    text = path.read_text(encoding="utf-8")
    lots = [normalize_holding_lot(r, default_fee_discount=default_fee_discount) for r in _parse_yaml_holdings(text)]
    realized: list[RealizedTrade] = []
    divs: list[DividendRecord] = []
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text)
        if isinstance(data, dict):
            for r in data.get("realized_trades") or []:
                if isinstance(r, dict):
                    realized.append(normalize_realized_trade(r, default_fee_discount=default_fee_discount))
            for d in data.get("dividends") or []:
                if isinstance(d, dict):
                    divs.append(normalize_dividend_record(d))
    except ImportError:
        pass
    return lots, realized, divs


def save_portfolio_book(
    path: Path,
    lots: list[HoldingLot],
    realized_trades: list[RealizedTrade] | None = None,
    dividends: list[DividendRecord] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        export_portfolio_book_yaml(lots, realized_trades=realized_trades, dividends=dividends),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def export_holdings_yaml(lots: list[HoldingLot]) -> str:
    if not lots:
        return "holdings: []\n"
    lines = ["holdings:"]
    for lot in lots:
        lines.append(f'  - lot_id: "{lot.lot_id}"')
        if lot.owner and lot.owner != "自選股1":
            lines.append(f'    owner: "{lot.owner.replace(chr(34), chr(92) + chr(34))}"')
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
