# State machine

## Purpose
S0–S10 derivation facade over verified legacy snapshot code.

## Owned state
Derived snapshot fields (not session persistence).

## Public interface
`TradingStateMachineFacade`.

## Allowed dependencies
`hlm_central_state_snapshot_v1`, `hlm_hedge_lifecycle_v1` via bridge only.

## Forbidden dependencies
execution, persistence, preview writes.

## Tests
`tests/hlm_v2/test_state_machine_equivalence.py`.

## Migration status
Phase 1a live; legacy modules remain in `dashboard/research_charts/`.
