# HLM V2 UI-1D + UI-1A automated tests

## Baseline

- **Pre-change:** `e3a36f6d` · tag `recovery-pre-hlm-ui-1d-rehedge-amend-20261219T1215Z`
- **Coordination:** Agent 2 may modify `hlm_live_real_worker_bridge_v1.py` (exit_legs persistence) independently — **not** in this commit scope.

## UI-1D (implemented)

- `research_charts.js`: `wsBody.real_rehedge_amend` exit-branch detection; `hlmHandleRealNativeAmendExitDrag(..., "real_rehedge_amend", "re_hedge_50", ...)`; label `REAL Re-Hedge`.
- Reuses existing `live_real_rehedge_amend` backend response — no new amend logic.

## UI-1A (implemented + tests)

- `chart.js`: exchange-owned REAL re-hedge / partial TP bindings block obsolete SIM drags regardless of stale strategy-editable flags; planned `re_hedge_50` still allowed when only hedge stop REAL is present.
- `test_hlm_ui_1a_pointer_policy_v1.py` — node harness over extracted iframe policy.

## TASK 2 — B/C plan (not implemented here)

### Preview revision (UI-1B)

| Item | Finding |
|------|---------|
| **Race source** | `preview["revision"]` incremented in `hlm_live_preview_drag_v1.py` on successful preview line drag **and** by concurrent preview mutations (`enqueuePreviewMutation` → prepare/finalize light, assign, worker sync) while an in-flight drag still posts an older `ctx.readRevision()`. |
| **Rejection** | Exact server message: `stale preview revision` (HTTP 400, wrapper `error: hlm_live_validation`). |
| **Repeated drag failure** | Stale recovery syncs watermark via `hlmLivePreviewDragRecoverStaleRevision` but **`operator_command_committed: false`**; misleading host copy *"Drag bereits übernommen — Ansicht aktualisiert"* when price was not applied (~12182–12194 `research_charts.js`). |
| **Proposal** | Replace misleading info status with explicit stale-revision copy (authority synced — release and drag again). **No** automatic retry; **no** weaker validation. |

### Initial LONG TP (UI-1C)

| Item | Finding |
|------|---------|
| **Contract gap** | Exchange hedge/partial use `drawings/event` + `real_*_amend` + `hlmHandleRealNativeAmendExitDrag`; initial LONG TP uses separate `initialTpPreviewExchangeDrag` + `preview/drag` + `cancel_replace_plan.initial_long_tp_operator` not mapped to `real_cancel_replace` in host success path. |
| **Missing binding source** | Incomplete or omitted `initial_long_tp_chart` on `live_real_state` light poll, or `applyInitialLongTpChartBindingFromRealState` clearing binding when `incoming.blue_line_exchange_draggable !== true` (includes **omitted** vs **explicit revocation**). |
| **Smallest correction (phase 1)** | (1) Server: always emit complete `initial_long_tp_chart` when draggable. (2) `live_drag`: map operator result to `real_cancel_replace`, skip `execute_hedge_line_cr` for `initial_long_tp`. (3) Host: shared presubmit gate helper — no sticky client auth, no routing bypass. |

## Regression

```bash
cd dashboard && python3 -m pytest \
  research_charts/tests/test_hlm_ui_1a_pointer_policy_v1.py \
  research_charts/tests/test_hlm_native_amend_overlay_rebound_v1.py \
  research_charts/tests/test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py \
  research_charts/tests/test_hlm_p5b_chart_panel_corrections_v1.py \
  research_charts/tests/test_chart_price_scale_order_drag_protection_v1.py -q
```