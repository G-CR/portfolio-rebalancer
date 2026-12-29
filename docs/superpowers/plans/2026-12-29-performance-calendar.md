# Performance Calendar Implementation Plan

**Goal:** Build a read-only invested-asset return calendar in the approved isolated branch.
**Architecture:** Pure Decimal domain functions reconcile daily snapshot positions with the effective ledger, then aggregate calendar periods. A FastAPI read-only endpoint exposes dated coverage/quality and attributed P&L; a React page consumes it without altering existing analysis or trading.
**Tech Stack:** Python 3.13, Decimal, FastAPI, SQLAlchemy, React, TypeScript, React Query, Vitest.
**Constraints:** No master edits, push, deployment, production DB access or data fabrication. CNY reference valuation, excludes uninvested money/reverse repo. Mid-day-weighted Modified Dietz estimates, link daily returns only with complete coverage; actual holding and ledger quantities must reconcile. Missing inputs show null and reason.

- [x] Domain: add tests for prices, purchase/sale, dividends/fees, split, invalid quantity, no ledger period, missing rates, gap and month/year linking; verify RED using pytest --noconftest in isolated backend. Implement app/domain/performance.py and verify GREEN.
- [x] API: add schemas/performance.py, services/performance.py, api/routes/performance.py and router registration. GET /api/performance?from_date=&to_date= loads daily snapshots and effective ledger entries only, validates range, reports actual dates and completeness. Test service using synthetic fixtures, route using overrides without production DB.
- [x] UI: add frontend/src/features/performance/api.ts and pages/PerformancePage.tsx + CSS module; add route and navigation. Presets, date range, day/month/year/stage, money/return, calendar/bar view, contribution heatmap, detail and empty/loading/error states. Tests with fixture data, no production network.
- [ ] Verify unit tests, typecheck, frontend build, browser mock preview if available. Verify master and worktree state. Commit tested changes locally only.

Verification: 38 isolated backend tests (no live DB), 221 frontend tests, 19 re-run targeted frontend tests, desktop / mobile Playwright test and Vite build pass. TypeScript baseline and modified checkout report the same pre-existing 17 errors; no new TypeScript errors. Real database integration and deployment intentionally not attempted. Mock screenshots are not committed.
