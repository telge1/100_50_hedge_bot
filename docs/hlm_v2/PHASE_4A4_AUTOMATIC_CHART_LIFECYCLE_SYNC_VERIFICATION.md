# Phase 4a.4 — Automatic Chart Lifecycle Synchronization

**Verdict:** `HLM_MODULAR_V2_PHASE4A4_AUTOMATIC_CHART_LIFECYCLE_DEV_VERIFIED`

## Objective

Connect confirmed fill events to automatic chart-line projections through `CentralChartLineManagerWriter` (`internal_projection=True`) before browser integration.

## Delivered

| Component | Role |
|-----------|------|
| `ConfirmedFillEvent` / `ConfirmedFillKind` | Typed harness fill ingress |
| `AutomaticChartLifecycleSynchronizer` | Fill → lifecycle patch, Close Rest projection, Re-Hedge qty amend |
| `HarnessExchangeOrderBook` | Fake exchange order qty/trigger ledger vs chart projection |
| `dispatch_chart_line_amend_with_enrichment` | Qty-only lifecycle amends preserve preview trigger |

## Mirrored scenarios (harness)

- Hedge fill → Close Rest calculated line (`+0.3%` / `-0.3%` semantics via 4a.2 calculator) — LONG + SHORT
- Close Rest fill → Re-Hedge qty amend **125 → 250** (one amend, zero creates; same `order_id` / `order_link_id` / trigger)
- Operator `operator_edit_seq` newer than fill → skip automatic Close Rest price overwrite
- RESET → fresh preview seed; stale old-setup WS/REST payload rejected
- REAL session active → reset blocked; accounting preserved

## Transport counts (verified)

- Close Rest → Re-Hedge path: `amend_calls == 1`, `create_calls == 0`
- Hedge-fill projection: no transport (write-only calculated line)

## RESET regression

- `CentralChartLineManagerReset` gates + `reject_stale_preview_rehydrate` after watermark `0`
- New setup `live_setup_id` isolates generation/scope; session `order_map` not cleared on assess-only path

## Remaining limitations

- Production worker fill ingress not wired — harness `ConfirmedFillEvent` only
- Full multi-cycle / Dynamic BE / final-exit matrix delegated to coordinator `run_tick` where not fill-driven in this phase
- Browser RESET / chart UI integration → next dashboard phase
- DL006 / BE cancel-replace remain legacy blockers

## Pre-recovery

`recovery-pre-hlm-v2-phase4a4-automatic-chart-lifecycle-sync-20261214T1212Z` → `5ca28f8b`

## Tests

- `tests/hlm_v2/test_chart_line_automatic_lifecycle_sync.py`
- Full V2: **551 passed**
- Mandatory legacy gates: **PASS**

**STOP** — Phase 4a.4 complete.