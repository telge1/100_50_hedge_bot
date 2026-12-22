# TG44 pending intent + recovery status — verification evidence

**Pre-change baseline:** `2446370a` · tag `HLM_V2_TG44_AMEND_FILL_RACE_FIX_DEV_VERIFIED_20261222`  
**Pre-change recovery tag:** `recovery-pre-hlm-v2-tg44-pending-intent-recovery-status-fix-20261222T1406Z` → `2446370a`

## Candidate identity (verified R2)

Functional delta vs `2446370a`:

- `coordinator_pending_intent.py` — `ACTION_DYNAMIC_BE_EXIT_SYNC` completes on `dynamic_be_exit_sync_confirmed`
- `hlm_live_real_dynamic_be_authorization_v1.py` — fail-closed confirm evidence gate + try-finalize hook
- `hlm_live_real_exit_sync_v1.py` / `hlm_live_real_worker_bridge_v1.py` — invoke try-finalize after leg merge
- `hlm_worker_setup_readiness_v1.py` — accounting-only `RECOVERY_PENDING`; informational `unresolved_pending_intent`
- `test_hlm_tg44_dynamic_be_pending_intent_finalize_v1.py` — D1/D2 regression + negative controls

Reproducible snapshot: `candidate_source_snapshot_20261222.tar.gz` (checkpoint directory;
checksum `candidate_source_snapshot_20261222.sha256` committed; `.tar.gz` excluded from Git per hygiene hook).

## Regression command

```bash
cd dashboard && PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_tg44_dynamic_be_pending_intent_finalize_v1.py \
  research_charts/tests/test_hlm_tg44_amend_fill_race_v1.py \
  research_charts/tests/test_hlm_composite_execution_identity_v1.py \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py \
  research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py \
  research_charts/tests/test_hlm_partial_tp_ui_retirement_v1.py \
  research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  research_charts/tests/test_hlm_tg40_b_lifecycle_v1.py \
  research_charts/tests/test_hlm_partial_tp_native_amend_v1.py \
  -rs
```

## Independent operator QA (authoritative)

**79 passed, 5 skipped, 0 failed** (84 collected).

### Skipped tests (pre-existing, env-gated; unchanged modules)

All five skips are in `test_hlm_composite_execution_identity_v1.py` when TG44 terminal
exchange evidence file is absent from the workspace (isolated archive without
`HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_2_20261222/evidence/tg44_terminal_execution_exchange_evidence.json`):

1. `test_tg44_duplicate_exec_id_does_not_collapse_merge_book`
2. `test_two_distinct_orders_same_exec_id_remain_separate_merge_slots`
3. `test_composite_execution_identity_differentiates_orders`
4. `test_recovery_reconcile_does_not_collapse_duplicate_exec_id`
5. `test_lifecycle_writer_retains_distinct_order_id_per_merge_slot`

Skip reason: `pytest.skip("TG44 terminal exchange evidence not in workspace")` from `_terminal_collision_rows()`.

### Implementation agent local run (full workspace)

With evidence present: **84 passed, 0 skipped** (same command, 2026-12-22).

## Out of scope (not in commit)

Chart performance P1, TG44 recovery replay harness, unrelated untracked working-tree artifacts.