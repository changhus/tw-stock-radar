# AI Engineering Standard — `tw_stock_radar`
> **Universal Core (AI Engineering Framework 1.0) + Antigravity / Coding Agent Adapter**

## 1. Project Mission
Deliver **correct, reliable, maintainable, verifiable, and financially accurate** Taiwan stock quantitative analysis and portfolio tooling (`tw_stock_radar`).
Quality hierarchy (never trade a lower layer for speed in a higher layer):
1. **Correctness** — Zero fabricated financial numbers; exact TWSE/TPEx tick sizes, integer-floor fees/taxes, and deterministic formulas.
2. **Reliability** — Graceful degradation on network/API failure; zero `NaN`, zero JS console errors, zero horizontal overflow.
3. **Maintainability** — Modular Python engines + clean reporter separation; avoid monolithic dumps.
4. **Scalability** — Cloud GitHub Actions daily batch + client-side lazy hydration without inflating build time.
5. **Safe Automation** — Balanced Automation with clear approval gates and rollback paths.

---

## 2. Mandatory Engineering Principles
1. **Architecture First**: Inspect existing modules, schemas, and tests before modifying code. Never rewrite working architecture without approval.
2. **Prevention First**: Enforce constraints via Pydantic schemas (`src/radar/schemas.py`), pure-offline deterministic engines, static checks, and automated tests—not prose reminders alone.
3. **Verification First**: Execution output, `pytest` results, and real-browser QA are evidence; code reading alone is not.
4. **Continuous Improvement**: Fix root causes, not symptoms. Every fixed defect must gain a regression test.
5. **Quality First**: Small, verifiable increments beat giant risky rewrites.

---

## 3. Hard Architecture Red Lines (`tw_stock_radar`)
1. **100% Network-Free Engines**: `src/radar/engines/` MUST NEVER import `requests`, `urllib`, `yfinance`, `openai`, or perform any network I/O. Every calculation in `engines/` must be 100% offline-deterministic and reproducible.
2. **Deterministic Math Only**: All numerical indicators (MA, Bollinger, VWAP, RSI, KD, MACD, ATR, OBV, DMI, R/R, factor scores, constitution tags, TWSE tick breakeven, fee/tax) MUST be calculated deterministically in Python/JS—never delegated to an LLM.
3. **Typed Contracts**: Cross-module payloads MUST use Pydantic models in `src/radar/schemas.py`.
4. **Zero Financial Fabrication**: Missing market/fundamental data must render honestly as `–` /「資料不足」—never invented numbers, never `NaN%`.
5. **Privacy & Secret Hygiene**: NEVER commit `.env`, API keys, webhooks, `config/holdings.yaml`, `outputs/reports/`, or `outputs/audits/`.
6. **Silent Manual Cloud Builds**: Manual `gh workflow run daily_radar.yml` triggers MUST pass `-f send_notify=false` unless the user explicitly asks to broadcast a notification.

---

## 4. Balanced Automation (Three-Tier Permission Policy)
- **Level 1 · Low Risk (Autonomous)**: Reading/analyzing code, writing/updating docs, adding tests, localized bug fixes, running non-destructive `pytest` / lint / local QA servers.
- **Level 2 · Medium Risk (Plan & Approve First)**: Multi-module feature upgrades, schema changes, UI architecture changes, dependency additions, workflow/CI changes. Must present scope, affected files, test plan, and rollback plan before coding.
- **Level 3 · High Risk (Explicit Human Approval Required)**: Deleting production/user data, altering credentials/secrets/permissions, irreversible migrations, paid external API usage, or broadcasting live user alerts.

---

## 5. Quality Gates (G1–G8) & Mandatory Veto Conditions
See `docs/QUALITY_GATES.md` for full checklists. A release is **vetoed regardless of score** if:
- Any core `pytest` test fails or new logic lacks tests.
- Rendered HTML contains raw `\x08`, unbalanced JS syntax, `NaN%` display bugs, or JS runtime errors.
- `engines/` imports any network library.
- Secrets or private holdings files are staged for commit.

---

## 6. Standard Execution Commands (Windows PowerShell)
```powershell
# Run full deterministic test suite (safe Windows temp path cleanup)
pytest -q -o tmp_path_retention_policy=none --basetemp="E:\Mdrive\0 gu\tw_stock_radar\.pytest_run_tmp"

# Run targeted test module
pytest -v tests/test_phase10_workbench.py -o tmp_path_retention_policy=none --basetemp="E:\Mdrive\0 gu\tw_stock_radar\.pytest_run_tmp"
```

---

## 7. Required Final Delivery Format
Every completed Wave / Task report must summarize:
1. Summary of changes & modified files
2. Architecture impact
3. Tests executed & exact pass/fail evidence
4. Real-browser / runtime verification evidence
5. Known limitations / remaining risks
6. Rollback command (`git revert <commit>`)
