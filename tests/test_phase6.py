from pathlib import Path
import numpy as np
import pandas as pd

from radar.engines.portfolio import compute_portfolio_summary, compute_realized_trade_pnl
from radar.engines.screener import classify_screener_themes, screen_quality_trend_stocks
from radar.engines.technicals import compute_technicals
from radar.portfolio_store import load_portfolio_book, save_portfolio_book
from radar.reporters.html_report import render_html_report
from radar.schemas import (
    DividendRecord,
    HoldingLot,
    MarketCandidateRow,
    RealizedTrade,
    WatchlistItem,
)
from radar.watchlist_store import export_watchlist_yaml, parse_imported_watchlist


def test_technicals_best_four_point_and_bias_overheat() -> None:
    dates = pd.bdate_range("2026-06-01", periods=30)
    closes = [100.0 + i * 0.5 for i in range(29)] + [130.0]  # 末日急拉造成 MA5 乖離 > 5%
    opens = [c - 1.0 for c in closes]
    vols = [5_000_000.0] * 29 + [12_000_000.0]
    df = pd.DataFrame(
        {
            "Open": opens,
            "High": [c + 1.5 for c in closes],
            "Low": [o - 0.5 for o in opens],
            "Close": closes,
            "Volume": vols,
        },
        index=dates,
    )
    snap = compute_technicals(df)
    assert snap.bias_ma5_pct > 5.0
    assert snap.ma_bull_aligned is True
    assert "量大收紅" in snap.best_four_buy
    assert "三日均價大於六日均價" in snap.best_four_buy
    assert any("嚴禁追高" in r for r in snap.tech_reasons)


def test_screener_theme_classification_and_counts() -> None:
    assert "半導體" in classify_screener_themes("2330", "台積電", "半導體業")
    assert "AI概念" in classify_screener_themes("2330", "台積電", "半導體業")
    assert "金融" in classify_screener_themes("2881", "富邦金", "金融保險業")

    rows = [
        MarketCandidateRow(
            code="2330", name="台積電", market="TW", industry="半導體業",
            close=1000.0, pct_change=1.2, volume_lots=20000, turnover_m=20000.0,
            pe_ratio=18.0, pb_ratio=5.0, dividend_yield_pct=2.0,
            rev_yoy_pct=30.0, rev_cum_yoy_pct=28.0,
            foreign_5d_lots=5000, trust_5d_lots=1000, total_5d_lots=6000,
        ),
        MarketCandidateRow(
            code="2881", name="富邦金", market="TW", industry="金融保險業",
            close=90.0, pct_change=0.5, volume_lots=15000, turnover_m=1350.0,
            pe_ratio=10.5, pb_ratio=1.3, dividend_yield_pct=5.2,
            rev_yoy_pct=8.0, rev_cum_yoy_pct=10.0,
            foreign_5d_lots=2000, trust_5d_lots=500, total_5d_lots=2500,
        ),
    ]
    res = screen_quality_trend_stocks(rows)
    assert res.theme_counts["半導體"] >= 1
    assert res.theme_counts["AI概念"] >= 1
    assert res.theme_counts["金融"] >= 1


def test_multi_owner_portfolio_realized_dividends_and_total_roi(tmp_path: Path) -> None:
    lots = [
        HoldingLot(
            lot_id="L1", owner="自選股1", code="2330", name="台積電", market="TW",
            security_type="stock", buy_date="2026-01-10", buy_price=1000.0, shares=1000, fee_discount=0.6,
        ),
        HoldingLot(
            lot_id="L2", owner="自選股2", code="0050", name="元大台灣50", market="TW",
            security_type="etf", buy_date="2026-02-01", buy_price=180.0, shares=1000, fee_discount=0.6,
        ),
    ]
    realized = [
        RealizedTrade(
            trade_id="R1", owner="自選股1", code="2317", name="鴻海", market="TW",
            security_type="stock", buy_date="2026-01-02", sell_date="2026-03-02",
            buy_price=150.0, sell_price=200.0, shares=1000, fee_discount=0.6,
        )
    ]
    divs = [
        DividendRecord(
            div_id="D1", owner="自選股1", code="2330", name="台積電",
            ex_date="2026-06-15", cash_per_share=4.5, shares=1000, total_cash=4500,
        ),
        DividendRecord(
            div_id="D2", owner="自選股2", code="0050", name="元大台灣50",
            ex_date="2026-07-15", cash_per_share=3.0, shares=1000, total_cash=3000,
        ),
    ]

    # 檔案讀寫來回驗證
    book_path = tmp_path / "holdings.yaml"
    save_portfolio_book(book_path, lots, realized_trades=realized, dividends=divs)
    l2, r2, d2 = load_portfolio_book(book_path)
    assert len(l2) == 2 and l2[1].owner == "自選股2"
    assert len(r2) == 1 and r2[0].sell_price == 200.0
    assert len(d2) == 2 and d2[0].total_cash == 4500

    # 單筆已實現賣出精算驗證
    rz_row = compute_realized_trade_pnl(realized[0])
    assert rz_row.buy_gross == 150_000
    assert rz_row.sell_gross == 200_000
    assert rz_row.sell_tax_used == 600  # 個股 0.3%
    assert rz_row.realized_net_pnl > 48_000

    # 多購買者彙總與含息總報酬率驗證
    summary = compute_portfolio_summary(
        lots=lots,
        price_map={"2330": (1100.0, "2026-11-29"), "0050": (190.0, "2026-11-29")},
        realized_trades=realized,
        dividends=divs,
    )
    assert summary.total_cash_dividends == 7500
    assert summary.total_realized_net_pnl == rz_row.realized_net_pnl
    assert summary.total_pnl_with_dividends == (
        summary.total_unrealized_net_pnl + summary.total_realized_net_pnl + 7500
    )
    assert len(summary.owner_stats) == 2
    st1 = next(s for s in summary.owner_stats if s.owner == "自選股1")
    st2 = next(s for s in summary.owner_stats if s.owner == "自選股2")
    assert st1.total_cash_dividends == 4500
    assert st1.realized_count == 1
    assert st2.total_cash_dividends == 3000
    assert st1.total_return_with_dividends_pct is not None and st1.total_return_with_dividends_pct > 10.0


def test_watchlist_group_roundtrip_and_html_phase6_elements() -> None:
    items = [
        WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1"),
        WatchlistItem(code="0050", name="元大台灣50", market="TW", group="自選股2"),
    ]
    yaml_txt = export_watchlist_yaml(items)
    parsed = parse_imported_watchlist(yaml_txt, "watchlist.yaml")
    assert parsed[0].group == "自選股1"
    assert parsed[1].group == "自選股2"

    html_out = render_html_report(
        records=[],
        generated_at="2026-11-29 16:40:00",
        model_id="qwen/qwen3.8-27b",
        elapsed_sec=1.2,
        watchlist_items=items,
    )
    assert "font: 17.5px/1.65" in html_out
    assert 'id="wl-owner-tabs"' in html_out
    assert 'id="master-tf-tabs"' in html_out
    assert 'data-tf-key="1d"' in html_out
    assert 'data-tf-key="1y"' in html_out
    assert 'id="pf-owner-tabs"' in html_out
    assert 'id="pf-pane-realized"' in html_out
    assert 'id="pf-pane-dividends"' in html_out


def test_extract_series_1y_and_industry_top20() -> None:
    from radar.engines.scoring import extract_series_1y

    dates = pd.bdate_range("2025-10-01", periods=260)
    closes = [100.0 + i * 0.3 for i in range(260)]
    df = pd.DataFrame(
        {
            "Open": [c - 0.5 for c in closes],
            "High": [c + 1.0 for c in closes],
            "Low": [c - 1.0 for c in closes],
            "Close": closes,
            "Volume": [8_000_000.0] * 260,
        },
        index=dates,
    )
    ohlc, macd = extract_series_1y(df)
    assert len(ohlc) == 252
    assert len(macd) == 252
    assert len(ohlc[-1]) == 4
    assert len(macd[-1]) == 3

    # 測試單一官方產業超過 35 檔時精準保留 Top 35
    semi_rows = [
        MarketCandidateRow(
            code=f"23{i:02d}", name=f"半導體{i}", market="TW", industry="半導體業",
            close=100.0 + i, pct_change=1.0, volume_lots=5000, turnover_m=500.0,
            pe_ratio=15.0, pb_ratio=2.0, dividend_yield_pct=3.5,
            rev_yoy_pct=20.0 + i, rev_cum_yoy_pct=18.0,
            foreign_5d_lots=1000 + i * 10, trust_5d_lots=200, total_5d_lots=1200 + i * 10,
        )
        for i in range(42)
    ]
    res = screen_quality_trend_stocks(semi_rows)
    assert "半導體業" in res.industry_top_picks
    assert len(res.industry_top_picks["半導體業"]) == 35

    html_scr = render_html_report(
        records=[],
        generated_at="2026-11-29 16:55:00",
        model_id="qwen/qwen3.8-27b",
        elapsed_sec=1.0,
        screener=res,
    )
    assert 'id="scr-industry-tabs"' in html_scr
    assert 'data-scr-industry="半導體業"' in html_scr


def test_multi_group_dedupe_and_global_markets_panel() -> None:
    from radar.schemas import GlobalMarketQuote
    from radar.watchlist_store import dedupe_watchlist, load_watchlist

    merged = dedupe_watchlist([
        WatchlistItem(code="2330", name="台積電", market="TW", group="自選股1", groups=["自選股1"]),
        WatchlistItem(code="2330", name="台積電", market="TW", group="自選股3", groups=["自選股3"]),
    ])
    assert len(merged) == 1
    assert merged[0].groups == ["自選股1", "自選股3"]

    wl_path = Path(__file__).resolve().parents[1] / "config" / "watchlist.yaml"
    wl = load_watchlist(wl_path)
    assert len(wl) >= 1
    assert len({x.code.upper() for x in wl}) == len(wl)
    assert all(x.market in ("TW", "TWO") for x in wl)
    assert all(len(x.groups) >= 1 for x in wl)
    assert any(len(x.groups) >= 2 for x in wl)

    html_gm = render_html_report(
        records=[],
        generated_at="2026-11-29 17:04:00",
        model_id="qwen/qwen3.8-27b",
        elapsed_sec=1.0,
        global_markets=[
            GlobalMarketQuote(symbol="^SOX", name="費城半導體", region="US", trade_date="2026-11-27", close=5200.5, change=85.2, pct_change=1.67),
            GlobalMarketQuote(symbol="^NSEI", name="印度 Nifty 50", region="IN", trade_date="2026-11-27", close=24500.0, change=-120.0, pct_change=-0.49),
        ],
    )
    assert 'id="global-markets"' in html_gm
    assert "費城半導體" in html_gm
    assert "印度 Nifty 50" in html_gm
    # SpaceX 防呆：確保前端 JS 函式 escHtml 已定義，且 wlToYaml / renderWlTable 皆支援 groups
    assert "function escHtml(" in html_gm
    assert html_gm.index("function escHtml(") < html_gm.index("escHtml(p.recommendation)")
    assert 'lines.push("    groups: ["' in html_gm
    assert "var grpHtml = grps.map(" in html_gm


def test_timeframe_chips_strict_date_alignment_and_no_5d_fake() -> None:
    from radar.engines.scoring import assess_deterministic_risk, compute_factor_scores, compute_timeframe_metrics
    from radar.fetchers.chips import build_chips_snapshot, merge_chips_records, parse_finmind_insti_payload
    from radar.schemas import DailyChipsRecord

    dates = pd.bdate_range("2025-11-01", periods=255)
    closes = [100.0 + i * 0.2 for i in range(255)]
    df = pd.DataFrame(
        {
            "Open": [c - 0.3 for c in closes],
            "High": [c + 0.8 for c in closes],
            "Low": [c - 0.8 for c in closes],
            "Close": closes,
            "Volume": [5_000_000.0] * 255,
        },
        index=dates,
    )
    tech = compute_technicals(df)
    # 情況 A：僅有 5 日籌碼時，超過 5 日之週期（2w / 1m / 1y）嚴禁偽裝成 5 日籌碼
    recs_5d = [
        DailyChipsRecord(date=d.date().isoformat(), foreign_lots=-100, trust_lots=50, dealer_lots=0, total_lots=-50)
        for d in dates[-5:]
    ]
    snap_5d = build_chips_snapshot("2412", "TW", recs_5d)
    factors = compute_factor_scores(df, tech, None, None, snap_5d)
    risk = assess_deterministic_risk(tech, factors, [], None, snap_5d)
    tf_5d = compute_timeframe_metrics(df, tech, factors, risk, snap_5d)
    assert tf_5d["5d"]["foreign_lots"] == -500
    assert tf_5d["3d"]["foreign_lots"] == -300
    assert tf_5d["2w"]["foreign_lots"] is None  # 嚴禁拿 5 日假冒 2 週
    assert tf_5d["1y"]["foreign_lots"] is None  # 嚴禁拿 5 日假冒 1 年
    assert tf_5d["1d"]["bias_pct"] is None      # 1 日無均線乖離

    # 情況 B：完整 255 日籌碼時，各週期精準對齊加總，且官方資料優先覆蓋同日期
    recs_full = [
        DailyChipsRecord(date=d.date().isoformat(), foreign_lots=10, trust_lots=5, dealer_lots=0, total_lots=15)
        for d in dates
    ]
    official_override = [
        DailyChipsRecord(date=dates[-1].date().isoformat(), foreign_lots=-999, trust_lots=888, dealer_lots=0, total_lots=-111)
    ]
    merged = merge_chips_records(recs_full, official_override)
    assert merged[-1].foreign_lots == -999
    snap_full = build_chips_snapshot("2412", "TW", merged)
    tf_full = compute_timeframe_metrics(df, tech, factors, risk, snap_full)
    assert tf_full["1d"]["foreign_lots"] == -999
    assert tf_full["1d"]["trust_lots"] == 888
    assert tf_full["5d"]["foreign_lots"] == 4 * 10 - 999
    assert 21 <= int(tf_full["1m"]["bars"]) <= 23
    assert tf_full["1m"]["foreign_lots"] == (int(tf_full["1m"]["bars"]) - 1) * 10 - 999
    assert int(tf_full["1y"]["bars"]) >= 250
    assert tf_full["1y"]["foreign_lots"] == (int(tf_full["1y"]["bars"]) - 1) * 10 - 999
    assert tf_full["1y"]["chips_exact"] is True

    # FinMind 解析器驗證（外資含外資自營商，單位換算為張）
    fm_recs = parse_finmind_insti_payload({
        "data": [
            {"date": "2026-11-27", "name": "Foreign_Investor", "buy": 2000000, "sell": 500000},
            {"date": "2026-11-27", "name": "Foreign_Dealer_Self", "buy": 100000, "sell": 0},
            {"date": "2026-11-27", "name": "Investment_Trust", "buy": 0, "sell": 400000},
        ]
    })
    assert len(fm_recs) == 1
    assert fm_recs[0].foreign_lots == 1600
    assert fm_recs[0].trust_lots == -400
