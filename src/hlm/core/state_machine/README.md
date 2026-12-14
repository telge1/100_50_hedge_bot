# State machine

## Purpose
S0–S10 derivation facade over verified legacy snapshot code.

## Owned state
Derived snapshot fields (not session persistence).

## Public interface
`CentralStateDerivationEvaluator`, `StateDerivationRequest`, `TradingStateMachineFacade`.

## Allowed dependencies
`legacy_bridge.py` → `hlm_central_state_snapshot_v1`, `hlm_hedge_lifecycle_v1` (LEG-003 only).
`hlm.core.models`, `hlm.observability`, `hlm.positions.constants` (evidence freshness strings).

## Forbidden dependencies
execution, persistence, preview writes.

## Tests
`tests/hlm_v2/test_state_machine_equivalence.py`, `tests/hlm_v2/test_central_state_machine_foundation.py`.

## Migration status
Phase 3d.1: typed boundary + evidence guards; legacy derive body unchanged in `dashboard/research_charts/`.
