# Phase 3e.2 — Central Trading Manager Integration

**Verdict:** `HLM_MODULAR_V2_PHASE3E2_CENTRAL_TRADING_MANAGER_INTEGRATION_DEV_VERIFIED`

## Integrated path (isolated harness)

```
CentralTradingStateView + session + preview
  → CentralTradingManagerEvaluator (coordinator)
  → trading_calculator_enrich (F0–F4, close_rest, G1, dynamic BE)
  → build_* order requests (operator trigger prices from preview)
  → credential_for_safety_request + CentralExecutionPort (dry-run / fake transport)
```

## Calculator invocations (actual)

| Intent family | Calculator(s) |
|---------------|-----------------|
| F0 entry | `resolve_main_open_qty` |
| F1 hedge open | `initial_hedge_qty` |
| F2 partial TP | `partial_close_primary_q0_qty` |
| F4 re-hedge / amend | `initial_hedge_qty`, `compute_required_rehedge_qty` |
| Close rest | `compute_close_rest_order_qty` |
| G1 | `emergency_hedge_gap_qty` |
| Dynamic BE | `break_even_input_from_accounting`, `compute_combined_break_even` (0.055% via acct `fees_paid`) |

## Logical operation keys

`{live_setup_id}:tg{trade_generation}:{action}:{target_ref}` — stable across correlation ID changes; dedupe at decision and execution layers.

## Unresolved SHORT Close Rest

Automatic `HEDGE_CLOSE_REST` **create** for SHORT primary is **blocked** in enrich with explicit reason; coordinator may still list the action — V2 does not claim parity.

## Phase 3e.1 checkpoint

Tag `HLM_MODULAR_V2_PHASE3E1_CENTRAL_TRADING_MANAGER_FOUNDATION_DEV_VERIFIED` on `9b31bd18`.

## Tests

- `tests/hlm_v2/test_central_trading_manager_integration.py`
- Full V2: **488 passed**
- Mandatory legacy gates: **HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS** (111 + 62 + 49)

## Blockers (unchanged)

Production worker dispatch, REAL SHORT, Chart Line Manager, production cutover.