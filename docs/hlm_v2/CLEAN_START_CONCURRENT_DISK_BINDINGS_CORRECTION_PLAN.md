# Clean-start persist — concurrent disk bindings

**Status:** Implemented in `hlm_live_real_clean_start_v1` (`_disk_clean_start_concurrency_block_reason`) on `37adb8cb`+.

# Clean-start persist — concurrent disk bindings (historical RCA)

**Found during:** observability activation QA (`91baf7c4`+), test `test_qa_flat_reconciled_disk_persist_gap_when_concurrent_bindings_present`

## Scenario

1. Preflight / gate observes flat REST and empty `order_map` on an in-memory session snapshot.
2. Before `persist_automatic_clean_start_session`, a concurrent writer updates **disk** with:
   - `entry_submit_status` still `FLAT_RECONCILE_STATUS` (stale label), **and**
   - non-empty `order_map` + `confirmed_position_snapshot` (new execution).
3. Persist mutator runs `_validate_disk_for_clean_start_persist`.

## Defect

`_validate_disk_for_clean_start_persist` only raises `concurrent_active_execution_on_disk` when **not** `_disk_flat_reconciled_for_clean_start(doc)`. A flat-reconciled **status string** therefore bypasses the concurrent-artifact check even when `order_map` / snapshot are populated on disk.

**Observed behavior:** persist succeeds and wholesale-clears `order_map` via clean-start `cleared_fields` — risking retirement of newer bindings.

## Not in scope of observability activation

Separate functional commit on `feature/hlm-modular-v2-v1` after operator approval.

## Proposed minimal fix (plan only)

In `_validate_disk_for_clean_start_persist`, fail closed when disk has any of:

- non-empty `order_map`,
- non-terminal `confirmed_position_snapshot` (not safely flat-confirmed for proposed TG),
- `position_authority` inconsistent with proposed clean-start TG,

**regardless** of `entry_submit_status` flat label — unless clean-start patch explicitly archives and documents retirement.

Add regression: `test_persist_fail_closed_when_flat_status_but_concurrent_execution_on_disk` (currently documents gap).

## Unchanged safety paths

- `assess_automatic_clean_start_before_real_trade` still blocks `owned_non_terminal_orders` when session **read** includes bindings (API-time, not disk race).