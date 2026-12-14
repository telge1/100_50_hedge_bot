# Phase 3e.1 — Central Trading Manager Foundation

**Verdict:** `HLM_MODULAR_V2_PHASE3E1_CENTRAL_TRADING_MANAGER_FOUNDATION_DEV_VERIFIED`

## Reused decision logic

| Legacy | V2 boundary |
|--------|-------------|
| `evaluate_trade_coordinator` | `legacy_coordinator_bridge.py` → `CentralTradingManagerEvaluator` |
| S0–S10 + lifecycle merge (inside coordinator) | Unchanged |
| Strategy calculators (F0–F4, close_rest, G1, BE) | Referenced via `strategy_family` on intents; math still via legacy/coordinator path |

## Typed outputs

- `TradingActionIntent` — `action`, `action_id` (coordinator), `reason`, `strategy_family`, stable `operation_key`
- `TradingDecisionOutcome` — `execution_authorization_eligible` always **False** in 3e.1
- Evidence deferral when `CentralTradingStateView.decision_evidence_ready` is false

## Action priorities

Mirrors coordinator `primary_next_action` and `allowed_actions` ordering — no new priorities introduced.

## Baseline parity

Foundation tests compare intent action sets to `evaluate_trade_coordinator` on the same session fixtures (P5-style evidence: fresh PA, `real_session_active`, preview action lines with operator trigger prices).

## Unresolved (documented — not invented)

- **SHORT primary Close Rest:** parity note attached on SHORT profile decisions (`unresolved_notes`); coordinator remains authoritative.
- **Close Rest vs Re-Hedge primary** when both active: follows legacy coordinator (e.g. `CLOSE_REST_CANCEL` / `REHEDGE_QTY_AMEND` scenarios in P5 tests), not reimplemented in V2.

## Phase 3d.2 checkpoint

Tag `HLM_MODULAR_V2_PHASE3D2_CENTRAL_STATE_MACHINE_INTEGRATION_DEV_VERIFIED` on `46a6e706`.

## Remaining blockers

Production worker dispatch, `require_coordinator_write_authorization`, execution port, Chart Line Manager — unchanged.

## Tests

`tests/hlm_v2/test_central_trading_manager_foundation.py`