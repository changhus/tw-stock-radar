import datetime
from radar.engines.portfolio import (
    compute_lot_pnl,
    compute_portfolio_summary,
    compute_tw_broker_fee,
    compute_tw_sell_tax,
)
from radar.engines.screener import screen_quality_trend_stocks
from radar.fetchers.registry import SecurityRegistry, parse_registry_payloads
from radar.portfolio_store import export_holdings_csv, load_holdings, save_holdings
from radar.reporters.html_report import render_html_report
from radar.schemas import HoldingLot, MarketCandidateRow, WatchlistItem


def test_registry_auto_fixes_screenshot_names_and_otc_markets():
    """重現截圖中的 2412/2317/2303/00981A 缺名稱與 6263/7717 錯填 TW 的問題，驗證自動校正。"""
    reg = SecurityRegistry(cache=None)
    # 直接注入離線解析結果，不觸碰外網
    reg._entries = parse_registry_payloads(
        twse_daily=[
            {"Code": "2412", "Name": "中華電"},
            {"Code": "2317", "Name": "鴻海"},
            {"Code": "2303", "Name": "聯電"},
            {"Code": "00981A", "Name": "主動統一台股增長"},
        ],
        twse_companies=[{"公司代號": "2412", "公司簡稱": "中華電", "產業別": "27"}],
        tpex_daily=[
            {"SecuritiesCompanyCode": "6263", "CompanyName": "普萊德"},
            {"SecuritiesCompanyCode": "7717", "CompanyName": "萊德光電-KY"},
        ],
        tpex_companies=[
            {"公司代號": "6263", "公司簡稱": "普萊德", "產業別": "27"},
            {"公司代號": "7717", "公司簡稱": "萊德光電-KY", "產業別": "26"},
        ],
    )
    broken_watchlist = [
        WatchlistItem(code="2412", name="2412", market="TW"),
        WatchlistItem(code="2317", name="2317", market="TW"),
        WatchlistItem(code="00981A", name="00981A", market="TW"),
        WatchlistItem(code="6263", name="6263", market="TW"),  # 誤填 TW
        WatchlistItem(code="7717", name="7717", market="TW"),  # 誤填 TW
    ]
    fixed, notes = reg.reconcile_watchlist(broken_watchlist)
    by_code = {x.code: x for x in fixed}
    assert by_code["2412"].name == "中華電" and by_code["2412"].market == "TW"
    assert by_code["2317"].name == "鴻海"
    assert by_code["00981A"].name == "主動統一台股增長"
    assert by_code["6263"].name == "普萊德" and by_code["6263"].market == "TWO"
    assert by_code["7717"].name == "萊德光電-KY" and by_code["7717"].market == "TWO"
    assert len(notes) == 5


def test_screener_classifies_add_vs_hold_excludes_red_flag_and_caps_sector():
    rows = [
        # 紅旗股就算基本面再好也必被剔除
        MarketCandidateRow(
            code="9999", name="地雷股", market="TW", industry="半導體業",
            close=100, pct_change=1.0, volume_lots=5000, turnover_m=500,
            pe_ratio=12, pb_ratio=1.2, dividend_yield_pct=5.0,
            rev_yoy_pct=40, foreign_5d_lots=3000, trust_5d_lots=1000, total_5d_lots=4000,
            has_red_flag=True,
        ),
        # 4 檔半導體成長股 -> 測產業上限 max_per_sector=2
        *[
            MarketCandidateRow(
                code=f"240{i}", name=f"晶片{i}", market="TW", industry="半導體業",
                close=200 + i * 10, pct_change=1.5, volume_lots=4000, turnover_m=800,
                pe_ratio=15.0 + i, pb_ratio=2.5, dividend_yield_pct=3.5,
                rev_yoy_pct=30.0, rev_cum_yoy_pct=25.0,
                foreign_5d_lots=2000, trust_5d_lots=500, total_5d_lots=2500,
            )
            for i in range(4)
        ],
        # 穩健高殖利率價值股 -> 應入選「建議續抱」
        MarketCandidateRow(
            code="2412", name="中華電", market="TW", industry="通信網路業",
            close=125.0, pct_change=0.2, volume_lots=6000, turnover_m=750,
            pe_ratio=16.5, pb_ratio=2.1, dividend_yield_pct=4.8,
            rev_yoy_pct=3.0, rev_cum_yoy_pct=4.0,
            foreign_5d_lots=100, trust_5d_lots=200, total_5d_lots=300,
        ),
    ]
    res = screen_quality_trend_stocks(rows, max_per_sector=2, top_n_add=5, top_n_hold=5)
    assert res.red_flag_excluded == 1
    assert all(p.code != "9999" for p in res.add_picks + res.hold_picks)
    assert len(res.add_picks) == 2  # 半導體上限 2 檔生效
    assert any(p.code == "2412" and p.recommendation == "建議續抱" for p in res.hold_picks)


def test_taiwan_portfolio_pnl_exact_fee_tax_and_breakeven():
    # 驗證個股（0.3% 稅）精算：1000 股 @ 100 元買進 (6折手續費 = floor(100000*0.001425*0.6)=85)，現價 110 元
    lot_stock = HoldingLot(
        lot_id="L1", code="2317", name="鴻海", market="TW", security_type="stock",
        buy_date="2026-10-01", buy_price=100.0, shares=1000, buy_fee=None, fee_discount=0.6,
    )
    row_s = compute_lot_pnl(lot_stock, current_price=110.0, price_date="2026-11-27", as_of_date=datetime.date(2026, 11, 29))
    assert row_s.buy_gross == 100000
    assert row_s.buy_fee_used == 85
    assert row_s.total_cost == 100085
    assert row_s.market_value == 110000
    assert row_s.est_sell_fee == 94  # floor(110000 * 0.001425 * 0.6) = 94
    assert row_s.est_sell_tax == 330  # floor(110000 * 0.003) = 330
    assert row_s.net_proceeds == 109576
    assert row_s.unrealized_net_pnl == 9491
    assert row_s.holding_days == 59
    assert 100.4 < row_s.breakeven_price < 100.6

    # 驗證股票型 ETF（0.1% 稅）+ 實付買進手續費覆蓋 + 零股低消 1 元
    lot_etf = HoldingLot(
        lot_id="L2", code="0050", name="元大台灣50", market="TW", security_type="etf",
        buy_date="2026-11-01", buy_price=90.0, shares=100, buy_fee=15, fee_discount=0.6,
    )
    row_e = compute_lot_pnl(lot_etf, current_price=100.0, as_of_date=datetime.date(2026, 11, 29))
    assert row_e.buy_fee_used == 15 and row_e.buy_fee_is_auto is False
    assert row_e.est_sell_fee == 8  # floor(10000 * 0.001425 * 0.6) = 8 >= min_fee_odd_lot(1)
    assert row_e.est_sell_tax == 10  # floor(10000 * 0.001) = 10

    # 驗證債券 ETF 免證交稅 (0%)
    assert compute_tw_sell_tax(100000, "bond_etf") == 0
    assert compute_tw_broker_fee(5000, fee_discount=0.28, shares=1000, min_fee_regular=20) == 20

    summary = compute_portfolio_summary(
        [lot_stock, lot_etf],
        {"2317": (110.0, "2026-11-27"), "0050": (100.0, "2026-11-27")},
        as_of_date=datetime.date(2026, 11, 29),
    )
    assert summary.lot_count == 2
    assert summary.total_cost == 100085 + 9015
    assert summary.total_est_sell_tax == 340


def test_holdings_store_yaml_and_csv_roundtrip(tmp_path):
    p = tmp_path / "holdings.yaml"
    lots = [
        HoldingLot(
            lot_id="L1", code="2330", name="台積電", market="TW", security_type="stock",
            buy_date="2026-11-01", buy_price=1950.0, shares=1000, buy_fee=1667, fee_discount=0.6, note="長抱",
        )
    ]
    save_holdings(p, lots)
    loaded = load_holdings(p)
    assert len(loaded) == 1
    assert loaded[0].buy_fee == 1667
    csv_txt = export_holdings_csv(loaded)
    assert "2330" in csv_txt and "1667" in csv_txt


def test_html_renders_screener_and_portfolio_sections():
    lot = HoldingLot(
        lot_id="L1", code="2330", name="台積電", market="TW", security_type="stock",
        buy_date="2026-10-15", buy_price=2000.0, shares=1000, buy_fee=None, fee_discount=0.6,
    )
    pf = compute_portfolio_summary([lot], {"2330": (2180.0, "2026-11-27")})
    scr = screen_quality_trend_stocks([
        MarketCandidateRow(
            code="2412", name="中華電", market="TW", industry="通信網路業",
            close=165.5, pct_change=-0.6, volume_lots=5000, turnover_m=800,
            pe_ratio=16.0, pb_ratio=2.0, dividend_yield_pct=4.5,
            rev_yoy_pct=12.0, foreign_5d_lots=1000, trust_5d_lots=500, total_5d_lots=1500,
        )
    ])
    html_out = render_html_report(
        [], "2026-11-29 13:45:00", "unsloth-ud-q4_k_xl", 5.0,
        screener=scr, portfolio=pf, holdings_lots=[lot], reconcile_notes=["6263 自動校正：市場 TW -> TWO"],
    )
    assert 'id="screener"' in html_out
    assert 'id="portfolio"' in html_out
    assert 'id="pf-modal"' in html_out
    assert 'id="wl-reconcile-btn"' in html_out
    assert "6263 自動校正" in html_out
