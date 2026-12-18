# HLM V2 — Flat release orphan `close_rest_auto_v1` archive (dev verified)

**Date:** 2026-12-18  
**Branch:** `hlm-v2`  
**Baseline (pre-change):** `a8bffea916c8d6165567ac96e4c9dd3aadac7bfa`  
**Operating mode:** CONTROLLED  
**Deployment:** none (operator STOP)

## Root cause (confirmed)

After full trade flat reconcile, `_apply_flat_session_release` cleared exchange bindings on preview lines but left the synthetic automatic Close Rest row (`live_line_ref=close_rest_auto_v1`, `hedge_close_rest`, no `sim_drawing_id`). `validate_hedge_config` then reported `incomplete_line_ref` and blocked the second productive `live_start` (nine-step integration step 9).

## Correction

In `src/hlm/reconciliation/flat_position_lifecycle.py`:

- Added `_archive_obsolete_preview_lines_after_confirmed_flat`, invoked only from `_apply_flat_session_release` when session/preview are flat-terminal (no active/pending entry session).
- Prefer `archive_obsolete_pre_start_action_lines` with `build_action_lines_from_chart` when workspace is available.
- Narrow fallback (no workspace): archive only orphan `close_rest_auto_v1` / `hedge_close_rest` without `sim_drawing_id` — no fabricated drawing IDs.

**Unchanged:** `validate_hedge_config`; no new lifecycle components or test-harness state manipulation.

## Verification (automated)

Executed on modular integration worktree `feature/hlm-modular-v2-v1` (nine-step test not present on `hlm-v2` root) with identical flat-release hunk and `POOLS_OB_DELTA_BOT_ROOT` set:

| Command | Result |
|---------|--------|
| `tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py` × 8 | **6 passed**, 2 failed |
| `test_execute_start_clean_start_orchestration_v1.py` + `test_trade_generation_production_integrated_lifecycle.py` + `test_real_start_session_revision_conflict.py` + `test_hlm_p1hec_flat_position_reconcile_v1.py` | **23 passed** |

Nine-step failures (2/8): `HlmSessionRevisionStaleError: stale session revision N < on_disk N+1` during `reconcile_flat_position_lifecycle_session` persist — pre-existing `os.replace` + `save_real_session` double-write race; **not** `preview_not_ready_for_start` / Close Rest orphan. Successful runs confirm step 9 reaches `execute_start` with new Buy create.

## Rollback

Restore `src/hlm/reconciliation/flat_position_lifecycle.py` from baseline `a8bffea9` or recovery tag created at commit time.