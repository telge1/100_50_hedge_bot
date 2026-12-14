# Phase 3e.3 — Trading Manager Finalization

**Verdict:** `HLM_MODULAR_V2_PHASE3E3_TRADING_MANAGER_FINAL_ACCEPTED`

## Quantity amendment

- `AmendOrderRequest.qty` + canonical `dispatch_amend_via_canonical_ops` → `CentralOrderOperations.amend_order(qty=...)`
- `REHEDGE_QTY_AMEND` / `CLOSE_REST_QTY_AMEND` dispatch via `IntegratedTradingExecutionPipeline` (preserve `orderId`, `orderLinkId`, preview trigger)
- Close Rest filled scenario: primary 500, hedge 0 after close rest, re-hedge order 125 → **one amend to qty 250**, trigger unchanged, **zero creates**

## SHORT Close Rest

- `HEDGE_CLOSE_REST` uses `compute_close_rest_order_qty` with `short_primary=True` (mirrored LONG lifecycle); triggers from operator preview only

## Dedupe / ambiguous ack

- Logical keys stable across correlation ID; pipeline persists `prior_executed_operation_keys` per tick
- `InFlightOperationGuard` completes only on acknowledged or dry-run transport (ambiguous ack allows resubmit)
- TM-layer dedupe via `prior_operation_keys`

## Isolated worker harness

- `IsolatedPrivateWsRestWorkerHarness.trading_execution_pipeline` + `trading_preview` → `receipt.trading_execution_outcomes` after integrated central state compose

## Remaining limitations

- `ORDER_TRIGGER_AMEND`, `ENTRY_LIMIT_AMEND`, `DYNAMIC_BE_EXIT_SYNC` remain sync-only in isolated pipeline (no transport mapping)
- Production worker dispatch unchanged; SHORT REAL still blocked by safety policy

## Phase 3e.2 checkpoint

Recovery tag `recovery-pre-hlm-v2-phase3e2-central-trading-manager-integration-20261214T0915Z` → `9b31bd18`

## Tests

- `tests/hlm_v2/test_central_trading_manager_finalization.py`
- Full V2: **497 passed**
- Mandatory legacy gates: **HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS**