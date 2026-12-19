# HLM V2 UI-1C — Initial LONG TP chart binding (2026-12-19)

## Baseline

- Recovery parent: `recovery-hlm-ui-1d-rehedge-amend-20261219T1525Z` → `54c4af66`
- Implementation HEAD includes Agent 2 `dc4b4e6c` (exit_legs persistence); UI-1C scoped separately.

## Root cause (UI-1C)

1. `project_initial_long_tp_chart_for_real_state` ignored `preview` and only resolved `authoritative_sim_drawing_id` via workspace chart scan. Light/full polls and `enrich_real_exit_status_fields` often run without workspace → client cleared `__HLM_INITIAL_LONG_TP_CHART` binding (`initialTpDrawingOk` false).
2. `live_drag` always invoked `execute_hedge_line_cr` when REAL active, after `preview_drag` already ran `execute_initial_long_tp_operator_amend` for `initial_long_tp` — wrong execution path and missing host `real_cancel_replace` mapping.

## Correction

| File | Change |
|------|--------|
| `hlm_live_real_exit_status_v1.py` | Preview `chart_line_unified` fallback for drawing id; `enrich_*` loads preview; `map_initial_long_tp_cancel_replace_plan` |
| `hlm_live_service_v1.py` | Skip hedge CR for initial LONG TP; attach `real_cancel_replace` from operator plan |

No sticky authorization, no routing bypass, no hedge-specific execution for initial TP.

## UI-1B READ_ONLY (revision conflicts — not fixed in this commit)

| Writer | Increments `preview.revision`? | Relevant to drag race |
|--------|-------------------------------|------------------------|
| `hlm_live_preview_drag_v1` successful drag | Yes (~270) | Primary drag commit |
| `hlm_live_preview_sync_v1` (multiple sync/rebind paths) | Yes | Concurrent poll/sync during drag |
| `hlm_live_finalize_v1` **FINALIZE_LIGHT** | **No** (returns same rev ~70–77) | Poll/light finalize alone does not cause stale revision |
| `enqueuePreviewMutation` (`hlm_hedge_manager_v1.js` ~1373) | Indirect via `run(ctx)` | Serializes mutations per symbol; stale revision when `ctx.readRevision()` lags concurrent server bump |
| `hlm_live_order_prepare_v1`, `hlm_prepared_entry_drag_v1`, `hlm_live_cr_safety_v1`, partial_tp_bind, mock_session, etc. | Yes | Background paths if not serialized with drag |

**Conclusion:** Partial TP / pre-submit stale revision is a race between drag `expected_rev` and concurrent preview writers (including successful `preview/drag` and sync finalize), not `FINALIZE_LIGHT` alone. Status copy *"Drag bereits übernommen"* when `authority_recovered && !operator_command_committed` is misleading semantics — **not** approved as the fix here (no weaker validation, no auto-retry).

## Tests

`dashboard/research_charts/tests/test_hlm_ui_1c_initial_long_tp_chart_binding_v1.py`

## Rollback

Revert UI-1C commit; tag `recovery-pre-hlm-ui-1c-initial-long-tp-chart-*` on prior HEAD.