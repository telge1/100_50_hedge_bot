# Position authority

## Purpose

Central confirmed exchange exposure for physical LONG (idx 1) and SHORT (idx 2) legs. Primary versus hedge roles are derived via `DirectionProfile`; quantities are never collapsed into a single synthetic ledger.

## Owned state

In-process confirmed observation bundles keyed by `EvidenceScope` (`symbol`, `live_setup_id`, `trade_generation`, `account_scope`). **Production** still uses `hlm_position_authority_v1._CONFIRMED_STORE` until an authorized cutover adapter.

## Public interface

| API | Role |
|-----|------|
| `CentralPositionAuthority` | REST reconcile ingest + read |
| `EvidenceScope` | Evidence binding |
| `normalize_reconcile_positions_bundle` | Fail-closed REST parse |
| `reconcile_dict_from_positions_read` | V2 `PositionsReadResult` → reconcile dict |
| `role_quantities_from_bundle` | Primary / hedge view |
| `safe_leg_*` / `is_rest_confirmed_flat` | Defensive reads |

## Allowed dependencies

`hlm.core.direction`, `hlm.exchange.bybit.rest.models`, `hlm.observability` (component diagnostics only).

## Forbidden dependencies

Strategy calculators, trading manager, state machine orchestration, chart/preview session writes, legacy runtime imports.

## Tests

`tests/hlm_v2/test_position_authority_foundation.py`, `test_position_authority_legacy_parity.py`

## Migration status

Phase **3b.1** foundation — logic extracted; legacy ingest remains authoritative for worker / reconcile paths.