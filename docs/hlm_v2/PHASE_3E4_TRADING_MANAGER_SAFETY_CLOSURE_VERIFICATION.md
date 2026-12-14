# Phase 3e.4 — Trading Manager Safety Closure

**Verdict:** `HLM_MODULAR_V2_PHASE3E4_TRADING_MANAGER_SAFETY_FINAL_ACCEPTED`

## Ambiguous acknowledgement

- `ACK_AMBIGUOUS` → `pending_ambiguous_operation_keys` + `InFlightOperationGuard._ambiguous_blocked` — **no automatic resubmit**
- `authorize_operations_after_reconciliation()` marks operations executed after REST reconciliation without duplicate transport
- `OperationIdentity.operation_id` hashes full correlation (includes logical `operation_key`)
- Not marked as successfully executed on ambiguous phase

## Same trade_generation hedge cycles

- `rehedge_cycle_gen` suffix on cycle-scoped logical keys (`:hc{N}`)
- Three consecutive `RE_HEDGE_50` creates under `tg1` (LONG + SHORT fixtures)

## Execution mappings (isolated pipeline)

| Action | Transport |
|--------|-----------|
| `ORDER_TRIGGER_AMEND` | `/v5/order/amend` (trigger) |
| `ENTRY_LIMIT_AMEND` | `/v5/order/amend` (price) |
| `DYNAMIC_BE_EXIT_SYNC` | 2× `/v5/position/trading-stop` (operator `exit_levels` long TP + short SL) |

DL006 full-close and cancel-replace branches remain legacy-only — not invented in V2.

## Checkpoints

Post-implementation recovery tags on origin:
- `recovery-pre-hlm-v2-phase3e2-central-trading-manager-integration-20261214T0915Z`
- `recovery-pre-hlm-v2-phase3e3-trading-manager-finalization-20261214T0940Z`

## Tests

- `tests/hlm_v2/test_central_trading_manager_safety_closure.py`
- Full V2: **504 passed**
- Mandatory legacy gates: **HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS**

## Remaining limitations

- `DYNAMIC_BE_EXIT_SYNC`: Full-position trading-stop only when operator `exit_levels` supplies long TP and short SL; DL006 / cancel-replace paths not mapped (legacy-owned).
- Production worker cutover unchanged; SHORT REAL still blocked.