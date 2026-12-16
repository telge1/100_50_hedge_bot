# Chart baseline restore — test classification (2026-12-16)

## Active functional contracts (must pass)

| Test module | Role |
|-------------|------|
| `tests/hlm_v2/test_chart_baseline_restore_fingerprints_v1.py` | Manifest SHA-256 guard for three core files |
| `tests/hlm_v2/test_chart_baseline_restore_contract_v1.py` | Assign rebind, deliberate drag, LONG/SHORT primary_side |
| `tests/hlm_v2/test_chart_preview_post_reset_sync_v1.py` | `test_stale_geometry_guard_matrix` (guard module unit); `test_assign_realigns_stale_workspace_drawing_to_preview` |
| `tests/hlm_v2/test_chart_sync_integration_obs_v1.py` | `test_integration_paths_emit_chart_preview_persistence_logs` |
| `tests/hlm_v2/test_chart_sync_obs_acceptance_v1.py` | Observability routing (includes manual `stale_chart_drag_blocked` emit) |
| `tests/hlm_v2/test_chart_line_reset_setup.py` | RESET lifecycle |
| `tests/hlm_v2/test_chart_line_*` (other) | Execution sync where not Dec-16-client-specific |
| Legacy bundle + full `tests/hlm_v2/` | Execution/safety/modular gates |

## Intentionally deactivated Dec 16 chart features (deselected)

| Test | Reason |
|------|--------|
| `test_chart_preview_post_reset_sync_v1.py::test_drag_rejects_stale_partial_tp_commit` | **Dec 16 stale-geometry drag block** removed with `hlm_live_preview_drag_v1.py` restore |
| `test_chart_sync_integration_obs_v1.py::test_integration_drag_emits_stale_chart_warning_obs` | Same — drag path no longer emits `stale_chart_drag_blocked` |
| `tests/hlm_v2/test_preview_drag_disarmed_idempotent_v1.py` (entire module) | **Phase A DISARMED idempotent noop** not in Dec 15 preview_drag |
| `dashboard/tests/test_hlm_live_chart_sync_logic_node_v1.py` | **Dec 16 client sync module** unloaded from template (module remains in repo) |
| `tests/hlm_v2/test_p1_assign_drag_perf_regression_v1.py` (entire module) | **P1 assign/drag dedup** symbols absent from restored `preview_drag` |
| Node: `hlm_live_preview_drag_dispatch_v1.test.js` | Tests orchestrator wired to unloaded `hlm_live_chart_sync_logic_v1.js` |
| Node: `hlm_live_preview_drag_productive_path_v1.test.js` | Contract-correction WIP — not part of restoration acceptance |

## Preserved test files

No test files deleted. Skips use `@pytest.mark.skip` with reason `HLM_V2_CHART_BASELINE_RESTORE_DEC16_DEACTIVATED`.