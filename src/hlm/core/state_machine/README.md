# State machine

## Purpose
S0–S10 derivation and P1HF-G lifecycle merge (authoritative V2 implementation).

## Owned state
Derived snapshot fields (not session persistence).

## Public interface
`CentralStateDerivationEvaluator`, `StateDerivationRequest`, `TradingStateMachineFacade`.

## Key modules
- `snapshot_derive.py` — `build_central_state_snapshot`, `derive_hlm_main_state`, S10 eligibility
- `lifecycle_merge.py` — `merge_lifecycle`, lifecycle substates
- `pending_entry_gate.py`, `session_primary_side.py` — small session-shape helpers
- `long_exit_evidence.py` — generation-scoped long exit fill store (`get_long_exit_evidence` for S9)

## Allowed dependencies
`hlm.core.models`, `hlm.observability`, `hlm.positions.constants`, `hlm.strategy.hedge.calculator`.

## Forbidden dependencies
`research_charts`, execution, persistence, preview writes.

## Tests
`tests/hlm_v2/test_state_machine_equivalence.py`, `tests/hlm_v2/test_central_state_machine_foundation.py`.

## Migration status
Phase 5b.1: physical migration complete; LEG-003 retired. Production import paths under `dashboard/research_charts/` re-export from this package (worker runtime cutover pending).