# Implementation plan

1. Add pure domain tests for exact compound calculation, weekends, positive/negative flows, excluded holdings and broken coverage, then implement pure domain.
2. Add service tests for eligible observations and recorded transaction fields; expose isolated authenticated read-only endpoint. No writes or provider fetch.
3. Add frontend query and third view (default 6%, adjustable, persisted in browser), summary values, timeline and visible date/fallback/partial coverage labels. Add unit and mobile browser tests.
4. Verify all backend/frontend regression tests against isolated DB, build frontend, validate candidate against read-only NAS real records (no production change), commit and ask user to authorize deployment.
