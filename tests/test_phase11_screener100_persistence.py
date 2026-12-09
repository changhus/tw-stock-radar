from __future__ import annotations

import datetime

from radar.engines.screener import (
    SCREENER_CHIPS_WINDOWS,
    compute_chips_windows,
    sanitize_market_dividend_yield,
    screen_quality_trend_stocks,
)
from radar.reporters.html_report import render_html_report
from radar.schemas import DailyChipsRecord, MarketCandidateRow


def _make_cand(
    code: str,
    *,
    industry: str = "半導體業",
    pe: float = 15.0,
    pb: float = 1.6,
    dy: float | None = 4.5,
    yoy: float | None = 20.0,
    cyoy: float | None = 18.0,
    f5: int = 800,
    t5: int = 200,
    tm: float = 600.0,
    vol: int = 6000,
    pct: float = 1.2,
    red_flag: bool = False,
    name: str | None = None,
    chips_windows: dict[str, list[int]] | None = None,
    chips_days: int = 0,
) -> MarketCandidateRow:
    return MarketCandidateRow(
        code=code,
        name=name or f"測試股{code}",
        market="TW",
        industry=industry,
        close=100.0,
        change=1.2,
        pct_change=pct,
        volume_lots=vol,
        turnover_m=tm,
        pe_ratio=pe,
        pb_ratio=pb,
        dividend_yield_pct=dy,
        rev_yoy_pct=yoy,
        rev_cum_yoy_pct=cyoy,
        foreign_5d_lots=f5,
        trust_5d_lots=t5,
        total_5d_lots=f5 + t5,
        foreign_streak_days=2 if f5 > 0 else -1,
        trust_streak_days=2 if t5 > 0 else 0,
        chips_windows=chips_windows or {},
        chips_days=chips_days,
        has_red_flag=red_flag,
    )


def test_screener_expands_to_100_while_blocking_bad_yoy_and_red_flags() -> None:
    industries = [
        "半導體業", "電子零組件業", "電腦及週邊設備業", "金融保險業",
        "光電業", "通信網路業", "航運業", "電機機械", "其他電子業", "生技醫療業",
    ]
    rows: list[MarketCandidateRow] = []
    # 72 Track A growth+chips picks across 10 industries (<=8 per sector)
    for i in range(72):
        rows.append(
            _make_cand(
                f"{2000 + i}",
                industry=industries[i % len(industries)],
                pe=14.0 + (i % 10),
                yoy=18.0 + (i % 30),
                cyoy=16.0,
                f5=500 + i * 10,
                t5=150,
            )
        )
    # 35 Track B value+yield picks (non-overlapping codes)
    for i in range(35):
        rows.append(
            _make_cand(
                f"{3000 + i}",
                industry=industries[i % len(industries)],
                pe=11.0 + (i % 6),
                pb=1.2,
                dy=5.2,
                yoy=2.0,
                cyoy=3.0,
                f5=100,
                t5=50,
            )
        )
    # 5 collapsing-YoY value traps (MUST NOT enter add/hold/watch)
    bad_codes = []
    for i, bad_yoy in enumerate((-358.0, -77.5, -52.8, -47.9, -28.8)):
        c = f"{5800 + i}"
        bad_codes.append(c)
        rows.append(
            _make_cand(
                c,
                industry="金融保險業",
                pe=5.0,
                pb=0.8,
                dy=6.5,
                yoy=bad_yoy,
                cyoy=-20.0,
                f5=900,
                t5=0,
            )
        )
    # 3 red-flag stocks
    for i in range(3):
        rows.append(_make_cand(f"{9900 + i}", red_flag=True))

    res = screen_quality_trend_stocks(rows)
    curated = list(res.add_picks) + list(res.hold_picks) + list(res.watch_picks)
    curated_codes = {p.code for p in curated}

    assert len(curated) == 100
    assert len(curated_codes) == 100
    assert len(res.watch_picks) == 0  # Track A + Track B already filled 100
    for bc in bad_codes:
        assert bc not in curated_codes
    for rc in ("9900", "9901", "9902"):
        assert rc not in curated_codes


def test_screener_watch_picks_backfill_strictly_vetted_to_100() -> None:
    industries = ["半導體業", "電子零組件業", "電腦及週邊設備業", "光電業", "通信網路業"]
    rows: list[MarketCandidateRow] = []
    # 45 Track A
    for i in range(45):
        rows.append(_make_cand(f"{2100 + i}", industry=industries[i % 5], pe=16.0, yoy=22.0, f5=600, t5=100))
    # 30 Track B
    for i in range(30):
        rows.append(_make_cand(f"{3100 + i}", industry=industries[i % 5], pe=12.0, pb=1.1, dy=5.0, yoy=1.0, cyoy=1.0, f5=50, t5=50))
    # 35 healthy Track C (PE=26, YoY=5%, chips net buy -> doesn't match A or B, healthy for watch_picks)
    for i in range(35):
        rows.append(_make_cand(f"{4100 + i}", industry=industries[i % 5], pe=26.0, pb=2.4, dy=2.5, yoy=5.0, cyoy=4.0, f5=400, t5=100))
    # 5 bad Track C (collapsing YoY -35%)
    for i in range(5):
        rows.append(_make_cand(f"{4900 + i}", industry="光電業", pe=24.0, pb=2.5, dy=1.0, yoy=-35.0, cyoy=-20.0, f5=400, t5=100))

    res = screen_quality_trend_stocks(rows)
    curated = list(res.add_picks) + list(res.hold_picks) + list(res.watch_picks)
    assert len(res.add_picks) == 45
    assert len(res.hold_picks) == 30
    assert len(res.watch_picks) == 25
    assert len(curated) == 100
    curated_codes = {p.code for p in curated}
    for i in range(5):
        assert f"{4900 + i}" not in curated_codes


def test_compute_chips_windows_exact_13_periods_and_no_fabrication() -> None:
    assert SCREENER_CHIPS_WINDOWS == (1, 2, 3, 4, 5, 7, 10, 14, 15, 20, 30, 40, 60)

    base = datetime.date(2026, 8, 1)
    recs: list[DailyChipsRecord] = []
    # Build 65 trading days where day k (1..65) has foreign = k*10, trust = -k*2
    for k in range(1, 66):
        d = (base + datetime.timedelta(days=k)).isoformat()
        recs.append(
            DailyChipsRecord(
                date=d,
                foreign_lots=k * 10,
                trust_lots=-k * 2,
                dealer_lots=k,
                total_lots=k * 9,
            )
        )
    # Add duplicate latest date to ensure deduplication keeps latest override
    recs.append(
        DailyChipsRecord(
            date=(base + datetime.timedelta(days=65)).isoformat(),
            foreign_lots=650,
            trust_lots=-130,
            dealer_lots=65,
            total_lots=585,
        )
    )

    wins, avail = compute_chips_windows(recs)
    assert avail == 65
    assert set(wins.keys()) == {str(w) for w in SCREENER_CHIPS_WINDOWS}
    for w in SCREENER_CHIPS_WINDOWS:
        expected_f = sum(k * 10 for k in range(66 - w, 66))
        expected_t = sum(-k * 2 for k in range(66 - w, 66))
        expected_d = sum(k for k in range(66 - w, 66))
        expected_tot = sum(k * 9 for k in range(66 - w, 66))
        assert wins[str(w)] == [expected_f, expected_t, w, expected_d, expected_tot]

    # Only 5 trading days -> MUST NOT fabricate 7..60 day windows!
    wins_5, avail_5 = compute_chips_windows(recs[-6:])  # 5 unique dates
    assert avail_5 == 5
    assert set(wins_5.keys()) == {"1", "2", "3", "4", "5"}
    for missing_w in ("7", "10", "14", "15", "20", "30", "40", "60"):
        assert missing_w not in wins_5


def test_sanitize_market_dividend_yield_blocks_low_par_split_distortion() -> None:
    assert sanitize_market_dividend_yield(150.6, "世紀*") is None
    assert sanitize_market_dividend_yield(159.69, "世紀*") is None
    assert sanitize_market_dividend_yield(-1.5, "測試") is None
    assert sanitize_market_dividend_yield(21.98, "信立") == 21.98
    assert sanitize_market_dividend_yield(4.55, "台積電") == 4.55

    # End-to-end through screen_quality_trend_stocks: 世紀* 150.6% yield must be nullified
    row_5314 = _make_cand(
        "5314",
        name="世紀*",
        industry="其他業",
        pe=23.9,
        pb=13.91,
        dy=150.6,
        yoy=50.72,
        cyoy=121.0,
        f5=1469,
        t5=0,
        tm=662.0,
    )
    res = screen_quality_trend_stocks([row_5314])
    assert len(res.add_picks) == 1
    p = res.add_picks[0]
    assert p.dividend_yield_pct is None
    assert all("150.6%" not in r for r in p.reasons)


def test_html_renders_13_chips_windows_and_bulletproof_watchlist_persistence() -> None:
    cw_sample = {str(w): [w * 100, w * 20, w] for w in SCREENER_CHIPS_WINDOWS}
    rows = [
        _make_cand("2330", name="台積電", chips_windows=cw_sample, chips_days=65),
        _make_cand("2308", name="台達電", chips_windows=cw_sample, chips_days=65, pe=18.0, yoy=25.0),
    ]
    scr = screen_quality_trend_stocks(rows)
    html = render_html_report(
        records=[],
        generated_at="2026-12-01 11:25:00",
        model_id="rule-only",
        elapsed_sec=1.0,
        screener=scr,
    )
    assert "\x08" not in html
    assert 'id="scr-chips-days-bar"' in html
    assert 'id="scr-chips-th-lbl"' in html
    for d in SCREENER_CHIPS_WINDOWS:
        assert f'data-scr-chips-days="{d}"' in html
    assert "function getScrChipsForDaysJs(" in html
    assert "function computeDynamicScrScoreJs(" in html
    assert "function getDynamicScrReasonsJs(" in html
    assert 'scrSortKey = "chips";' in html
    assert "scrSortDir = -1;" in html
    assert 'd + "日籌弱"' in html
    assert "合計 " in html
    assert "function computeChipsWindowsFromDailyJs(" in html
    assert "function queueHydrateScreenerChips(" in html

    # Watchlist persistence bulletproof markers
    assert "function safeReadLsJson(" in html
    assert "function bootRestoreLocalStorage()" in html
    assert "function persistAllWatchlistState()" in html
    assert 'var LS_WL_BACKUP_KEY = "tw_stock_radar_wl_backup_v1";' in html
    assert 'id="wl-export-json-btn"' in html
    assert 'typeof arr === "string"' in html


def test_notify_quiet_hours_blocks_441am_and_workflow_uses_offpeak_daytime_cron() -> None:
    from pathlib import Path
    from radar.notify import TAIPEI_TZ, is_within_notify_window

    # 模擬 4:41 AM 台北時間（以及 UTC 20:41 = 台北 04:41）必須被勿擾時段鎖徹底擋下
    tpe_441 = datetime.datetime(2026, 12, 1, 4, 41, tzinfo=TAIPEI_TZ)
    utc_2041 = datetime.datetime(2026, 11, 30, 20, 41, tzinfo=datetime.timezone.utc)
    assert is_within_notify_window(tpe_441, start_hour=8, end_hour=21) is False
    assert is_within_notify_window(utc_2041, start_hour=8, end_hour=21) is False
    assert is_within_notify_window(datetime.datetime(2026, 12, 1, 7, 59, tzinfo=TAIPEI_TZ)) is False
    assert is_within_notify_window(datetime.datetime(2026, 12, 1, 21, 0, tzinfo=TAIPEI_TZ)) is False
    assert is_within_notify_window(datetime.datetime(2026, 12, 1, 23, 30, tzinfo=TAIPEI_TZ)) is False

    # 正常人白天時段 08:00 ~ 20:59 放行
    assert is_within_notify_window(datetime.datetime(2026, 12, 1, 8, 0, tzinfo=TAIPEI_TZ)) is True
    assert is_within_notify_window(datetime.datetime(2026, 12, 1, 8, 17, tzinfo=TAIPEI_TZ)) is True
    assert is_within_notify_window(datetime.datetime(2026, 12, 1, 16, 17, tzinfo=TAIPEI_TZ)) is True
    assert is_within_notify_window(datetime.datetime(2026, 12, 1, 20, 59, tzinfo=TAIPEI_TZ)) is True

    wf_path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "daily_radar.yml"
    wf_txt = wf_path.read_text(encoding="utf-8")
    assert 'cron: "17 0 * * 1-5"' not in wf_txt
    assert 'cron: "17 8 * * 1-5"' in wf_txt
    assert wf_txt.count("- cron:") == 1
    assert 'export RADAR_NOTIFY_ENABLED="false"' in wf_txt
    assert 'if [ "${{ github.event_name }}" = "schedule" ] || [ "${{ inputs.send_notify }}" = "true" ]; then' not in wf_txt


def test_name_reverse_lookup_clickable_screener_and_sector_volume_bar_html() -> None:
    from radar.reporters.html_report import _render_wl_target_meta_html, _short_industry_label
    from radar.schemas import (
        DataGateResult,
        FactorScores,
        GateResult,
        RiskAssessment,
        StockReportRecord,
        TechSnapshot,
        ValuationSnapshot,
        WatchlistItem,
    )

    assert _short_industry_label("電腦及週邊設備業", "6669") == "電腦週邊"
    assert _short_industry_label("半導體業", "2330") == "半導體"
    assert _short_industry_label("其他", "0050") == "ETF"
    assert _short_industry_label("其他", "00679B") == "債券ETF"

    up_html = _render_wl_target_meta_html("2330", "半導體業", 67300, 48000, 2.35)
    assert "半導體" in up_html and "6.7萬張" in up_html and 'wl-vol-fill up' in up_html
    dn_html = _render_wl_target_meta_html("2308", "電子零組件業", 3200, 5000, -1.8)
    assert "電子零組件" in dn_html and "3,200張" in dn_html and 'wl-vol-fill down' in dn_html
    fl_html = _render_wl_target_meta_html("2412", "通信網路業", 1500, 1500, 0.0)
    assert "通信網路" in fl_html and 'wl-vol-fill flat' in fl_html

    def _rec(code: str, name: str, ind: str, pct: float, vol: int) -> StockReportRecord:
        return StockReportRecord(
            item=WatchlistItem(code=code, name=name, market="TW", group="自選股1", groups=["自選股1"]),
            data_gate=DataGateResult(passed=True),
            tech=TechSnapshot(
                date="2026-12-01", close=100.0, pct_change=pct, volume_lots=vol, vol_ma5_lots=3000,
                ma5=99.0, ma10=98.0, ma20=97.0, ma60=95.0, kd_k=60.0, kd_d=55.0, rsi14=58.0,
                macd_hist=0.5, atr14=2.0, support_20d=94.0, resistance_20d=108.0,
                bias_ma5_pct=1.0, ma_bull_aligned=True, tech_score=70, tech_reasons=["多頭"],
            ),
            valuation=ValuationSnapshot(code=code, industry=ind, pe_ratio=15.0),
            factors=FactorScores(
                momentum=70.0, stability=70.0, chips=70.0, value=70.0, composite_score=70.0,
                ref_buy_low=96.0, ref_buy_high=99.0, ref_stop_loss=92.0, ref_target_price=112.0,
            ),
            risk=RiskAssessment(risk_score=20.0, risk_level="low", risk_penalty=0.0, adjusted_score=70.0),
            signal_gate=GateResult(passed=True, final_action="續抱", computed_rr=2.0),
        )

    scr = screen_quality_trend_stocks([_make_cand("8415", name="大國鋼", industry="鋼鐵工業")])
    html = render_html_report(
        records=[
            _rec("2330", "台積電", "半導體業", 2.5, 45000),
            _rec("2308", "台達電", "電子零組件業", -1.4, 2800),
        ],
        generated_at="2026-12-01 22:45:00",
        model_id="rule-only",
        elapsed_sec=1.0,
        screener=scr,
    )
    assert "標的 / 類股量能" in html
    assert 'class="wl-meta-row"' in html
    assert 'class="wl-cat-tag"' in html
    assert 'class="wl-vol-fill up"' in html
    assert 'class="wl-vol-fill down"' in html
    assert 'class="wl-row-grp-wrap"' not in html
    # Section 02 clickable stock links & modal live loading
    assert 'class="wl-stock-link scr-stock-link" data-stock-code="8415"' in html
    assert "function renderChartDetailLoadingState(" in html
    # Reverse lookup by stock name & suggestion menu
    assert 'id="wl-suggest-menu"' in html
    assert "function normalizeTwSearchTextJs(" in html
    assert "POPULAR_TW_SEARCH_BOOST" in html
    assert 'replace(/正二/g, "正2")' in html
    assert 'replace(/臺/g, "台")' in html
    assert "function searchSecuritiesByQueryJs(" in html
    assert "function lookupByNameOrCodeJs(" in html
    assert "function syncPfNameReverseLookup()" in html
    assert "function syncWlGroupInputWithModalTab()" in html

