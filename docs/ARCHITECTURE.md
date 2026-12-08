# `tw_stock_radar` System Architecture

> Maintained under **AI Engineering Framework 1.0** (Gate 2: Architecture Approval).

## 1. High-Level Layered Architecture

```text
[External Official APIs & Feeds]
  TWSE / TPEx OpenAPI · TAIFEX · FinMind · Yahoo Finance · CNYES Live Quote · MOPS · RSS
            │
            ▼
[src/radar/fetchers/]  (Network I/O + Local Disk Cache + SourceHealth tracking)
  price.py · chips.py · fundamentals.py · valuation.py · margin_tdcc.py
  market_overview.py · market_snapshot.py · global_markets.py · regulatory.py · mops.py · news.py
  options_pcr.py     — TAIFEX 台指選 PCR 日資料（FinMind TXO）
  margin_market.py   — 全市場融資融券總量日資料（FinMind；供波波操市場閘門）
            │  (Typed Pydantic models via src/radar/schemas.py)
            ▼
[src/radar/engines/]   (100% Network-Free, Pure Deterministic Quantitative Math)
  technicals.py      — MA, KD, RSI, MACD, ATR, 4-buy/4-sell, intraday volume projection
  chart_analytics.py — Bollinger(20,2), 20d VWAP, OBV, DMI(+DI/-DI/ADX), Bias,
                       Candlestick & Chart Patterns, Bull/Bear Volume Energy,
                       Volume-by-Price Heat Zones, 6-Axis Radar & 4-Light Traffic Signals
  scoring.py         — 4-factor scoring, cyclical anti-trap, 16-TF metrics,
                       SpaceX 3 hard safety valves & constitution badges
  screener.py        — Whole-market 1,900+ stock 3-track screener + institutional liquidity filters
  portfolio.py       — TWSE official tick breakeven, integer-floor broker fee/tax, gift cash-cost split
  market_board.py    — Market dashboard & macro regime classification
  low_zone.py        — 低位區綜合判斷（TAIFEX 台指選 PCR＋VIX；百分位校準，尚未驗證）
  ma_xinfa.py        — 馬克羊心法：馬推推事件套利監控卡（即時報價未接通時顯示「待即時報價」）、
                       波波操三層閘門（市場融資閘門／12 月／低估值強剛需電子鏈）；詳見 docs/ma-xinfa.md
            │
            ▼
[src/radar/ai/]        (Optional Local LLM — Strata Verified Gate; NEVER computes raw math)
            │
            ▼
[src/radar/reporters/] (Modular HTML / Markdown Reporting & Client-Side Interactive Console)
  html_report.py     — Main report orchestrator, Section 01/02/03/04, live quote sync, modals
  pro_views.py       — Market dashboard, cloud lamp, 16-TF controls, split view, custom screener
  pro_workbench.py   — Wave 1+2 Interactive Workbench: K-Line Lab (D/W/M + Bollinger/VWAP/Patterns
                       + ATR/OBV/DMI/Bias + Drawing Tools), 6-Axis Radar/Energy/Traffic-Light Panel,
                       Industry Starlink Galaxy & Peer Relative Strength, Fundamental 4-Charts
  portfolio_m5.py    — Portfolio calendar, privacy mask, cash-flow analytics
  markdown_report.py — Compact Markdown / notification digest
```

## 2. Data & Execution Flows
1. **Batch Cloud Pipeline (`daily_radar.yml` → `src/radar/main.py`)**:
   - Fetches official market snapshots, watchlist 250-day OHLCV, institutional chips, margin/TDCC, MOPS/regulatory alerts, and macro indices.
   - Runs pure-offline engines in `src/radar/engines/` and appends signals to `outputs/ledger/signals_ledger.jsonl`.
   - Renders static self-contained `docs/index.html` deployed to GitHub Pages.
2. **Client-Side Real-Time & Lazy Hydration (Browser)**:
   - **Live Intraday Quotes**: 30s polling to CNYES CORS`*` endpoint updating TAIEX/TPEx + all watchlist/holding prices and today's `%` change.
   - **On-Demand Watchlist Addition**: FinMind public API hydrates 250-day OHLCV + institutional chips into `localStorage`.
   - **Fundamental 4-Charts & Peer Correlation (Wave 2)**: Lazy-loaded per-symbol from FinMind public endpoints with same-day `localStorage` caching and graceful fallback (zero build-time penalty on GitHub Actions).
   - **User Preferences**: Theme (`tw_stock_radar_theme_v1`), custom watchlist order (`tw_stock_radar_wl_order_v1`), budget guardrail (`tw_stock_radar_budget_v1`), and K-line drawings (`tw_stock_radar_drawings_v1`) persist locally.

## 3. Core Invariants
- Adding a new indicator or visual tab MUST NOT break existing `00`–`04` layouts or require modifying legacy tests.
- All client-side calculations must guard every division and array access against `null`, `undefined`, `0`, and `NaN`.
- Private portfolio holdings (`config/holdings.yaml`) remain local-only and are never committed to the public repository.
