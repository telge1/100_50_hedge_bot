# Component: Trading State Machine

## Responsibility

Derive S0–S10 main state, order substates, flat evidence, and S10 eligibility from session + exchange book inputs. **No exchange writes.**

## Public interface (V2)

- `hlm.core.state_machine.CentralStateDerivationEvaluator` + `StateDerivationRequest`
- `hlm.core.state_machine.TradingStateMachineFacade` (`build_snapshot`, `derive_main_state`, `merge_order_lifecycle`, `evaluate_s10_eligibility`)
- Evidence overlays: `PositionAuthorityDerivationInput`, `ReconciliationDerivationInput`, `AccountingDerivationInput`

## Legacy implementation (reused via `legacy_bridge.py`)

- `derive_hlm_main_state`, `build_central_state_snapshot`, `merge_lifecycle` — **one** bridge module (LEG-003)

## Owned state (derived, written to session only via legacy persistence paths)

- `hlm_main_state`, `hlm_state_snapshot_meta`, lifecycle flags in session dict

## Allowed dependencies

- `hlm_central_state_snapshot_v1`, `hlm_hedge_lifecycle_v1`

## Forbidden

- Execution, OM, preview mutation, filesystem

## Tests

- `tests/hlm_v2/test_state_machine_equivalence.py`
- `tests/hlm_v2/test_central_state_machine_foundation.py`
- `tests/hlm_v2/test_central_state_machine_integration.py` (isolated worker harness)
- Legacy: `test_hlm_trade_coordinator_p5_enforcement_v1.py`, `test_hlm_tg21_lifecycle_accounting_gate_v1.py`

## Docs

- `docs/hlm_v2/STATE_MACHINE_INTERFACE_OWNERSHIP.md`
- `docs/hlm_v2/PHASE_3D1_CENTRAL_STATE_MACHINE_FOUNDATION_VERIFICATION.md`