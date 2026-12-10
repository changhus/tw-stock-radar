"""Phase 18：統一 01/02 金融終端表格、三刀流排序、02 迷你 K 線／MACD、
1~20 日雙段法人表、精簡 K 線、單行三閘門彈窗、國際股市大盤同款卡與頂部 DSA 連結回歸測試。"""
from __future__ import annotations

from radar.fetchers.price import _compute_macd_series
from radar.reporters.html_report import render_html_report
from radar.reporters.pro_views import PRO_VIEWS_CSS
from radar.schemas import (
    GlobalMarketQuote,
    MarketDashboardData,
    MarketIndexQuote,
    MarketScreenerResult,
    ScreenerPick,
    StockReportRecord,
)


def _sample_ohlc(n: int = 25, base: float = 100.0) -> list[list[float]]:
    out: list[list[float]] = []
    px = base
    for i in range(n):
        o = round(px, 2)
        c = round(px + (0.8 if i % 2 == 0 else -0.3), 2)
        h = round(max(o, c) + 0.5, 2)
        lo = round(min(o, c) - 0.5, 2)
        out.append([o, h, lo, c])
        px = c
    return out


def _sample_record(code: str = "2330", name: str = "台積電") -> StockReportRecord:
    ohlc = _sample_ohlc(30, 900.0)
    closes = [b[3] for b in ohlc]
    macd = _compute_macd_series(closes, 30)
    daily_chips = [
        {
            "date": f"2026-11-{i + 1:02d}",
            "foreign_lots": 1000 + i * 50,
            "trust_lots": -120 + i * 10,
            "dealer_lots": 45 - i,
            "total_lots": 925 + i * 59,
        }
        for i in range(20)
    ]
    return StockReportRecord.model_validate(
        {
            "item": {"code": code, "name": name, "market": "TW", "group": "自選股1", "groups": ["自選股1"]},
            "data_gate": {"passed": True},
            "tech": {
                "code": code,
                "market": "TW",
                "date": "2026-12-09",
                "close": closes[-1],
                "change": 5.0,
                "pct_change": 0.55,
                "volume_lots": 25000,
                "vol_ma5_lots": 22000,
                "ma5": closes[-1] - 2,
                "ma10": closes[-1] - 5,
                "ma20": closes[-1] - 8,
                "kd_k": 62.0,
                "kd_d": 58.0,
                "rsi14": 60.0,
                "macd_hist": macd[-1][2],
                "bias_ma5_pct": 0.22,
                "atr14": 15.0,
                "support_20d": 880.0,
                "resistance_20d": 940.0,
                "tech_score": 3,
                "tech_reasons": ["多頭排列"],
            },
            "tech_60m": {
                "code": code,
                "last_bar": "2026-12-09 13:00",
                "bars_count": 260,
                "close": closes[-1],
                "ma20": closes[-1] - 3,
                "ma60": closes[-1] - 8,
                "ma240": closes[-1] - 18,
                "formation": "多方排列",
                "reclaimed_ma240": True,
                "broke_ma60": False,
            },
            "chips": {
                "code": code,
                "market": "TW",
                "latest_date": "2026-12-09",
                "days_collected": 20,
                "foreign_1d_lots": daily_chips[-1]["foreign_lots"],
                "trust_1d_lots": daily_chips[-1]["trust_lots"],
                "dealer_1d_lots": daily_chips[-1]["dealer_lots"],
                "total_1d_lots": daily_chips[-1]["total_lots"],
                "foreign_5d_lots": sum(d["foreign_lots"] for d in daily_chips[-5:]),
                "trust_5d_lots": sum(d["trust_lots"] for d in daily_chips[-5:]),
                "dealer_5d_lots": sum(d["dealer_lots"] for d in daily_chips[-5:]),
                "total_5d_lots": sum(d["total_lots"] for d in daily_chips[-5:]),
                "foreign_streak_days": 5,
                "trust_streak_days": 2,
                "daily_records": daily_chips,
            },
            "valuation": {
                "code": code,
                "market": "TW",
                "industry": "半導體業",
                "pe_ratio": 19.5,
                "pb_ratio": 5.2,
                "dividend_yield_pct": 1.8,
            },
            "factors": {
                "momentum": 78.0,
                "stability": 72.0,
                "chips": 80.0,
                "value": 68.0,
                "composite_score": 75.0,
                "volatility_20d_pct": 18.0,
                "max_drawdown_20d_pct": -4.5,
                "overhead_supply_pct": 12.0,
                "ref_buy_low": 890.0,
                "ref_buy_high": 910.0,
                "ref_stop_loss": 865.0,
                "ref_target_price": 980.0,
            },
            "risk": {
                "risk_level": "low",
                "risk_score": 18.0,
                "risk_penalty": 0.0,
                "adjusted_score": 75.0,
            },
            "signal_gate": {"passed": True, "final_action": "分批低接", "computed_rr": 2.1},
            "ohlc_1y": ohlc,
            "ohlc_dates_1y": [f"2026-11-{i + 1:02d}" for i in range(30)],
            "volumes_1y": [20000] * 30,
            "macd_1y": macd,
        }
    )


def test_phase18_unified_terminal_ui_all_upgrades() -> None:
    rec = _sample_record()
    ohlc_20 = _sample_ohlc(20, 200.0)
    macd_20 = _compute_macd_series([b[3] for b in ohlc_20], 20)
    assert len(macd_20) == 20 and len(macd_20[0]) == 3

    pick = ScreenerPick(
        code="2603",
        name="長榮",
        market="TW",
        industry="航運業",
        theme_tags=["海運航運"],
        recommendation="建議加碼",
        score=100.0,
        close=263.0,
        pct_change=1.35,
        turnover_m=1472.0,
        volume_lots=5600,
        pe_ratio=7.2,
        pb_ratio=0.94,
        dividend_yield_pct=6.1,
        rev_yoy_pct=96.13,
        rev_cum_yoy_pct=22.25,
        foreign_5d_lots=9850,
        trust_5d_lots=1840,
        dealer_5d_lots=419,
        total_5d_lots=12109,
        blade_formation="多方排列",
        blade_reclaimed_ma240=True,
        kline_20d=ohlc_20,
        macd_20d=macd_20,
        reasons=["月營收YoY +96.1%", "土洋同買"],
    )
    scr = MarketScreenerResult(
        generated_at="2026-12-09 18:00:00",
        universe_scanned=1953,
        passed_liquidity=416,
        red_flag_excluded=28,
        add_picks=[pick],
        industry_top_picks={"航運業": [pick]},
    )
    dash = MarketDashboardData.model_validate(
        {
            "generated_at": "2026-12-09 18:00:00",
            "trade_date": "2026-12-09",
            "major_indices": [
                MarketIndexQuote(
                    symbol="TAIEX",
                    name="加權指數",
                    category="tw_index",
                    trade_date="2026-12-09",
                    close=23100.0,
                    change=120.0,
                    pct_change=0.52,
                    sparkline=[22800.0, 22950.0, 23100.0],
                ).model_dump()
            ],
            "low_zone": {"state": "正常", "volume_pcr": 0.78, "volume_pcr_ma5": 0.91, "vix": 20.73, "trade_date": "2026-12-09"},
            "ma_tui_tui": {"realtime_feed_status": "待即時報價", "trade_date": "2026-12-09"},
            "market_margin": {
                "trade_date": "2026-12-09",
                "maintenance_ratio_estimate": 158.7,
                "margin_money_balance": 4292e8,
                "margin_money_5d_change_pct": -1.15,
                "market_gate_passed": False,
                "data_status": "完整",
            },
        }
    )
    globals_list = [
        GlobalMarketQuote(
            symbol="NVDA",
            name="輝達 NVDA",
            region="US",
            trade_date="2026-12-09",
            close=132.82,
            change=2.96,
            pct_change=2.28,
            sparkline=[125.0, 129.0, 132.82],
            ohlc_1y=ohlc_20,
            dates_1y=[f"2026-11-{i + 1:02d}" for i in range(20)],
            volumes_1y=[1e7] * 20,
            macd_1y=macd_20,
        ),
        GlobalMarketQuote(
            symbol="^NSEI",
            name="印度 Nifty 50",
            region="IN",
            trade_date="2026-12-09",
            close=25883.25,
            change=-12.0,
            pct_change=-0.05,
            sparkline=[26000.0, 25920.0, 25883.25],
            ohlc_1y=ohlc_20,
            dates_1y=[f"2026-11-{i + 1:02d}" for i in range(20)],
            volumes_1y=[1e6] * 20,
            macd_1y=macd_20,
        ),
    ]

    html = render_html_report(
        records=[rec],
        generated_at="2026-12-09 18:00:00",
        model_id="test",
        elapsed_sec=0.5,
        global_markets=globals_list,
        screener=scr,
        market_dashboard=dash,
    )

    # 1. Topbar DSA link
    assert 'id="dsa-nav-link"' in html
    assert 'href="https://changhus.github.io/daily-stock-analysis-tw/"' in html
    assert "DSA 戰情室 ↗" in html

    # 2. Section 00 slim 3-in-1 gate strip + floating modal (keeping all 3 legacy IDs inside)
    assert 'id="mkt-gate-strip"' in html
    assert 'id="mkt-gate-modal"' in html
    assert 'data-gate-open="lowzone"' in html
    assert 'data-gate-open="matuitui"' in html
    assert 'data-gate-open="bobo"' in html
    assert 'id="low-zone-box"' in html
    assert 'id="ma-tui-tui-box"' in html
    assert 'id="bobo-market-gate-box"' in html

    # 3. Global markets unified .mkt-card 4-col grid + sparklines + no duplicate "NVDA NVDA"
    assert 'class="global-mkt-grid"' in html
    assert 'data-mkt-sym="NVDA"' in html
    assert 'data-mkt-sym="^NSEI"' in html
    assert 'mkt-sym-sub">NVDA<' not in html  # symbol already in name -> not duplicated
    assert "mkt-spark" in html

    # 4. Unified 01/02 tables + clickable blade sort + 02 mini K-line & MACD + slim industry ribbon
    assert html.count('class="radar-unified-table"') >= 2
    assert 'data-ov-sort="blade"' in html
    assert 'data-scr-sort="blade"' in html
    assert 'data-scr-sort="kline"' in html
    assert 'data-scr-sort="macd"' in html
    assert "calcBladeSortRankJs" in html
    assert 'id="scr-ind-ribbon"' in html
    assert 'id="scr-ind-expand-btn"' in html
    assert 'class="spark-frame"' in html

    # 5. Zero-duplication 1~20d two-tier institutional chips matrix + compact K-line caps
    assert 'class="sc-chips-tier"' in html
    assert "20日(月)" in html
    assert 'class="sc-chips-days-bar"' not in html
    assert "sc-kline-stage svg" in PRO_VIEWS_CSS and "max-height: 195px" in PRO_VIEWS_CSS
    assert "sc-macd-stage svg" in PRO_VIEWS_CSS and "max-height: 82px" in PRO_VIEWS_CSS
