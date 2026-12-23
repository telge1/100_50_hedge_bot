# TG58 — final independent DEV verification

**Verdict:** `TG58_INDEPENDENT_DEV_VERIFIED`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED  
**Baseline:** `44a27613a3e95b75e37e2b65b92b7fb48817cbe9` (TG57)  
**RCA:** `TG58_BE_OVERLAY_REGRESSION_ROOT_CAUSE_CONFIRMED`  
**SHORT:** untouched

## Runtime correction

One line added to `_P1HFG_WORKER_OWNED_SESSION_KEYS` in `hlm_live_real_worker_bridge_v1.py`: `"dynamic_exits_armed"`.

SHA256 (candidate bridge): `65e9399b8467acd1c34ffc22439501e8ad9731ac74d5e185de43a14177cd6a17`

## Mandatory regression batch — 30/30 PASS

Executed from candidate worktree (`PYTHONPATH=dashboard:src:.`):

```
dashboard/research_charts/tests/test_hlm_tg58_minimal_be_phase_persistence_v1.py (7)
dashboard/research_charts/tests/test_hlm_tg55_confirmed_long_tp_price_after_operator_amend_v1.py (3)
dashboard/research_charts/tests/test_hlm_tg56_minimal_correction_v1.py (4)
dashboard/research_charts/tests/test_hlm_tg57_minimal_correction_v1.py (9)
dashboard/research_charts/tests/test_hlm_tg57_simplified_price_authority_v1.py (6)
dashboard/research_charts/tests/test_hlm_tg57_planner_post_fill_be_targets_v1.py (1)
```

Individual tests:

- `test_ownership_tuple_includes_dynamic_exits_armed`
- `test_tg61_baseline_repro_owned_diff_persisted_flag_and_overlays`
- `test_second_arm_after_reload_is_noop`
- `test_production_sequence_initial_through_reload_overlays`
- `test_dynamic_phase_stable_100_ticks_with_manual_amend`
- `test_subsequent_fill_clears_overrides_and_replans_be`
- `test_closure_removes_dynamic_phase`
- `test_operator_long_tp_amend_updates_confirmed_despite_stale_rest`
- `test_short_sl_persist_still_sets_confirmed_when_reconcile_fresh`
- `test_rejected_exit_drag_does_not_update_confirmed`
- `test_tg57_stale_worker_persist_preserves_operator_fields`
- `test_zero_write_rebuild_preserves_override_confirmed_prices`
- `test_superseded_override_not_promoted_without_matching_request`
- `test_tg55_operator_bind_still_updates_confirmed_on_stale_rest`
- `test_tg59_baseline_whole_doc_persist_reproduces_override_loss[short_sl-0.04965]`
- `test_tg59_baseline_whole_doc_persist_reproduces_override_loss[long_tp-0.04973]`
- `test_short_sl_override_survives_ws_ingest_persist`
- `test_long_tp_override_survives_ws_ingest_persist`
- `test_sequence_long_tp_then_short_sl_amendments`
- `test_sequence_short_sl_then_long_tp_amendments`
- `test_ws_order_map_amend_evidence_persisted_without_wiping_overrides`
- `test_ws_ingest_result_row_owned_accepts_dict_or_string`
- `test_replay_matches_snapshot_delta_keys`
- `test_acceptance_scenario_probe_steps`
- `test_qa_race_interleave_survives_ws_persist`
- `test_post_fill_owned_diff_preserves_concurrent_drag`
- `test_post_fill_override_unset_on_fill_clear_only`
- `test_closure_unset_pops_without_resurrection`
- `test_chart_trading_box_price_equality_dynamic`
- `test_planner_be_targets_after_fill_override_clear`

## Remaining risks

- LIVE operator acceptance (BE overlays visible on chart after hedge fill) not claimed from pytest alone.
- TG61-class sessions on production need one-file bridge byte-deploy before overlays recover on disk-reload path.
- Broader historical pytest batteries outside the mandatory 30-test batch not re-run for this finalization.
- `dynamic_exits_armed` closure/generation reset relies on existing closure owned-diff (covered by TG58 closure test).

## Production compatibility (read-only)

Current :3000 disk matches TG57 deploy (bridge `ac913301…`). TG58 deploy replaces **only** bridge with candidate `65e9399…`; TG57 session, TG56 exit_leg, TG55 lifecycle, TG53 JS/worker unchanged — see `manifests/tg58_production_stack_compatibility.sha256`.