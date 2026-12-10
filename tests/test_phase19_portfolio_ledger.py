from __future__ import annotations

from radar.engines.portfolio import compute_lot_pnl, compute_realized_trade_pnl
from radar.portfolio_store import export_portfolio_book_yaml, load_portfolio_book, normalize_holding_lot, normalize_realized_trade
from radar.reporters.html_report import render_html_report
from radar.schemas import HoldingLot, RealizedTrade


def test_realized_and_holding_cash_dividend_and_us_tax():
    lot_tw = HoldingLot(
        lot_id="L1",
        code="2330",
        name="台積電",
        market="TW",
        security_type="stock",
        buy_date="2026-01-10",
        buy_price=1000.0,
        shares=1000,
        fee_discount=0.6,
        cash_dividend=5000,
    )
    row_tw = compute_lot_pnl(lot_tw, current_price=1000.0)
    # Without dividend: net_proceeds - total_cost = (1000000 - 855 - 3000) - (1000000 + 855) = -4710
    # With cash_dividend = 5000: +290
    assert row_tw.unrealized_net_pnl == 290
    assert row_tw.breakeven_price < 1000.0

    trade_us = RealizedTrade(
        trade_id="R_US",
        code="NVDA",
        name="輝達",
        market="US",
        security_type="stock",
        buy_date="2026-01-10",
        sell_date="2026-03-10",
        buy_price=120.0,
        sell_price=150.0,
        shares=100,
        buy_fee=0,
        sell_fee=0,
        cash_dividend=25,
    )
    rz_us = compute_realized_trade_pnl(trade_us)
    assert rz_us.sell_tax_used == 0
    assert rz_us.realized_net_pnl == (15000 - 12000 + 25)


def test_portfolio_store_roundtrip_cash_dividend_and_us_market(tmp_path):
    lot = normalize_holding_lot(
        {
            "code": "TSM",
            "name": "台積電ADR",
            "market": "US",
            "buy_date": "2026-02-01",
            "buy_price": 200.0,
            "shares": 10,
            "cash_dividend": 120,
        }
    )
    rz = normalize_realized_trade(
        {
            "code": "2379",
            "name": "瑞昱",
            "market": "TW",
            "buy_date": "2026-02-01",
            "sell_date": "2026-04-01",
            "buy_price": 500.0,
            "sell_price": 560.0,
            "shares": 1000,
            "sell_tax": 1680,
            "cash_dividend": 15000,
        }
    )
    yaml_text = export_portfolio_book_yaml([lot], realized_trades=[rz])
    p = tmp_path / "holdings.yaml"
    p.write_text(yaml_text, encoding="utf-8")
    lots_out, rz_out, _ = load_portfolio_book(p)
    assert len(lots_out) == 1
    assert lots_out[0].market == "US"
    assert lots_out[0].cash_dividend == 120
    assert len(rz_out) == 1
    assert rz_out[0].cash_dividend == 15000
    assert rz_out[0].sell_tax == 1680


def test_html_report_contains_phase19_portfolio_adjusted_sell_controls():
    html = render_html_report(
        records=[],
        generated_at="2026-12-10 13:30",
        model_id="test",
        elapsed_sec=0.1,
    )
    for token in (
        'id="pf-form-sell-date"',
        'id="pf-form-sell-price"',
        'id="pf-form-sell-fee"',
        'id="pf-form-sell-tax"',
        'id="pf-form-div"',
        'id="pf-form-mode-badge"',
        'id="pf-sell-tax"',
        'id="pf-sell-div"',
        'id="pf-sell-use-date-px"',
        'id="pf-sell-use-cur-px"',
        'id="pf-sell-use-be-px"',
        'id="pf-rz-buy-fee"',
        'id="pf-rz-sell-fee"',
        'id="pf-rz-sell-tax"',
        'id="pf-rz-div"',
        'id="pf-rz-cancel-edit-btn"',
        'function lookupCloseByDateJs',
        'function calcAnnualizedRoiJs',
        'function startEditRealizedTrade',
        'data-pf-rz-edit',
        'data-sec3-rz-edit',
        '<select id="pf-owner"',
        '<select id="pf-rz-owner"',
        '<select id="wl-group"',
        'function syncOwnerSelectsJs',
    ):
        assert token in html, f"Missing expected portfolio token: {token}"
    # Top-pinned sell panel must appear ABOVE #pf-modal-tabs
    assert html.index('id="pf-sell-panel"') < html.index('id="pf-modal-tabs"')
