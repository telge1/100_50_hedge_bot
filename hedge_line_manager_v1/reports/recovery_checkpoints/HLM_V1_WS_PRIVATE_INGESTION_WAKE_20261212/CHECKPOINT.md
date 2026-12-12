# HLM V1 — Private WS ingestion wake (2026-12-12)

**Verified commit:** `d23ea892` on `feature/hlm-unified-direction-integration-v1` (parent `568e2e4d`)  
**Pre-change tag:** `recovery-pre-hlm-ws-private-ingestion-wake-20261212T1405Z` → `568e2e4d`  
**Frozen REAL baseline (unchanged):** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292`

## Correction

Schedule **ingestion wakes** for `position.linear`, `order.linear`, and `execution.linear` without entry-match / orderLinkId / execId prerequisites. Ingest wakes use coalescing + **ingest-first** `reconcile_owned_session` path (`ws_ingest_only` tick) before heavy periodic lifecycle.

## Verified (focused fake-transport)

- `research_charts/tests/test_hlm_tg20_ws_private_ingestion_wake_v1.py` (9 tests)

## Production

Not deployed. Cooperative Yield unchanged.