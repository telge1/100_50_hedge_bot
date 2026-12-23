# Operator acceptance — HLM LONG @ TG60 runtime authority

**Assignment:** FINAL_OPERATOR_ACCEPTANCE · **Runtime authority:** `4b670573`  
**Date:** 2026-12-23

## Explicit operator statements (this assignment)

1. Operator **accepts** the current **LONG** hedge-manager functionality on production `:3000`.
2. Operator **accepts** **improved chart stability** following TG60 (unified poll/SSE `state_revision` apply gate).
3. Operator **accepts minor line-drawing latency** for now; dedicated latency reduction is **not** required before this checkpoint.

## Operator observations incorporated (high level only)

- Chart overlay behavior is **usable** for LONG REAL operation after TG60; prior **price alternation** between poll and SSE producers (documented TG59 RCA part B, TG63 trace shape) is addressed at the revision gate in `hlm_hedge_manager_v1.js` (`4b670573`).
- Backend REAL chain delivered through TG59 (Re-Hedge `orderLinkId` generation threading) remains the **execution authority** on disk alongside TG58/TG57/TG56/TG55 layers in the eight-file manifest.

## What is **not** claimed here

Per assignment: **no** per-scenario LIVE test matrix is certified unless the operator named it in this acceptance. Specifically **not** asserted from this document alone:

- Individual trade generations (TG61, TG63, etc.) as globally “passed” acceptance suites.
- Formal ≥5 min trace proof of zero overlay price alternation post-TG60 (node tests + operator summary acceptance only).
- Formal TG60 `PRODUCTION_DEPLOY_DISARMED` deploy lineage (see production runtime reconciliation: unauthorized in-place JS edit disclosed, bytes reconciled to `4b670573`).
- SHORT PRIMARY behavior or any SHORT development outcomes.

## Production byte record (transparent)

- **Authorized documented deploys:** TG55 → TG59 Python/worker/JS layers per respective `PRODUCTION_DEPLOY_DISARMED` checkpoints.
- **TG60 JS:** reconciled to `4b670573` on disk/HTTP; path included an **unauthorized in-place edit** during DEV (documented in `HLM_V2_TG60_PRODUCTION_RUNTIME_ACCEPTANCE_20261223`). Operator acceptance here **does not** reclassify that edit as an approved deploy procedure.