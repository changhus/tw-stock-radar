# Quality Gates & Verification Standard (G1–G8)

> Adapted from **AI Engineering Framework 1.0** for `tw_stock_radar`.

## Gate Matrix

| Gate | Stage | Mandatory Pass Criteria | Failure Action |
|---|---|---|---|
| **G1** | Requirement Approval | Clear scope, explicit non-goals, testable acceptance criteria | Clarify with user before coding |
| **G2** | Architecture Approval | Module boundaries clean; `engines/` stays network-free; rollback plan stated | Revise design before coding |
| **G3** | Environment Readiness | `AGENTS.md`, `docs/ARCHITECTURE.md`, and deterministic `pytest` command ready | Fix setup first |
| **G4** | Implementation Review | Minimal modular edits, typed models, explicit error/NaN guards, no broken legacy flows | Refactor before testing |
| **G5** | Static & Unit Gate | Full `pytest` suite 100% green; zero `\x08` escape artifacts; zero JS syntax errors | Fix root cause + add test |
| **G6** | Real Execution QA | Real-browser verification at `1366×768`: 0 JS console errors, 0 `NaN%`, 0 text overlap, 0px horizontal overflow | Fix & re-verify |
| **G7** | Regression Prevention | Every discovered defect receives a permanent regression test in `tests/` | Add test before merge |
| **G8** | Safe Release | Only tracked source/test/doc files staged (no `.env` / `holdings.yaml` / reports); clean commit + silent Pages deploy (`send_notify=false`) | Block push/deploy |

## Non-Negotiable Veto Rules
Even if all other checks look good, **do not release** if any of the following is true:
1. Any test in `pytest` fails or was skipped to hide a bug.
2. `src/radar/engines/` imports a networking library.
3. Rendered UI displays `NaN`, `undefined`, overlapping text/charts, or throws a JS runtime exception.
4. Any private credential or user holdings file is included in `git diff --cached`.
5. Claims of verification were made without actually running the commands/browser checks.
