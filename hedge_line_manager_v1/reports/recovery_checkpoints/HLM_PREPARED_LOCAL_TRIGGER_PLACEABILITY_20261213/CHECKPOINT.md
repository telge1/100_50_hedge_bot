# HLM prepared-local trigger placeability separation (2026-12-13)

**Scope:** Separate prepared-local drawing price persistence from exchange trigger placeability (backend only).

**Prior deployed functional candidate (browser):** `067f4ff5baef3534f9d38adb9ac20cece0b83cfc`

**Pre-change recovery tag:** `recovery-pre-hlm-prepared-local-trigger-placeability-20261213T1130Z`

## Classification

`prepared_local_price_persistence_eligible()` in `hlm_prepared_local_drawing_mutation_v1.py` — fail-closed blockers:

- `real_session_active`, `pending_entry_session_active`
- `real_execution_armed`, `assert_live_execution_locked` failure
- Session: `accounting_recovery_pending`, `exit_reconciliation_active`, `entry_*_inflight`, `cr_in_flight`, `flat_reconcile_status==UNKNOWN`, non-empty `order_map`
- Preview: in-flight `exchange_status` on any action line
- Line: non-DRAFT in-flight status, bound `order_id`, `order_map` binding
- `initial_long_tp`: ownership retired / bound order id
- Workspace: unresolved exchange hedge drawing bindings (`_append_drawing_exchange_binding_blockers`)

**Not** classified on DRAFT / DISARMED / `preparation_only` alone.

Prepared-local drags use `serialized_setup` when eligible.

## Behavior

- `hlm_live_preview_drag_v1`: skip `trigger_block_for_last_price` when prepared-local eligible; attach `exchange_trigger_placeability` diagnostic
- Order plan: `exchange_placeable` / `placeability_error` on `prepared_orders` and `order_state_matrix`
- Deferred auto-submit: refuses when `exchange_placeable` is false
- Execution paths (CR, amend preflight, `prepare_line_order` hedge open/re-hedge block) unchanged

## Tests

- `test_hlm_prepared_local_trigger_placeability_v1.py` (incident reproduction)
- Regressions: prepared preview revision authority, post-reset chart assign, safe reset revision, P1A CR safety

## Deployment

**Not deployed.** No production restart, RESET, or exchange writes.