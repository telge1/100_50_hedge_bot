# HLM — Production Native Amend Independence Report

**Checkpoint tag (on success):** `HLM_PRODUCTION_NATIVE_AMEND_INDEPENDENCE_VERIFIED`  
**Prior checkpoint (preserved):** `HLM_AUTONOMOUS_REAL_REFRESH_ROOT_CAUSE_FIX_VERIFIED`  
**Acceptance artifact:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_AUTONOMOUS_REAL_REFRESH_FIX/autonomous_refresh_acceptance.json`  
**Environment:** isolated P5 fake-exchange harness only (`HLM_FORBID_LIVE_EXCHANGE_WRITES=1`) — **no live Bybit writes**

---

## 1. Objective outcome

The canonical original dashboard maintains iframe → parent drawing-event delivery and native TP/RH amends **without** harness bridge repair (`__researchReattachPaneBridges`, `attachBridge` injection, handler wrap, or forced overlay refresh). Two independent autonomous browser runs passed all mandatory gates with production bridge independence enabled (`HLM_PRODUCTION_BRIDGE_INDEPENDENCE=1`).

---

## 2. Production bridge lifecycle audit

| Question | Finding |
|----------|---------|
| When is `attachBridge()` called? | Once per pane iframe `load` (`research_charts.js` ~7139). |
| What owns the drawing handler? | `win.bridge.on_drawing_event` delegates to stable `win.__HLM_PANE_DRAWING_DISPATCH` (generation tracked on `pane._hlmBridgeGeneration`). |
| Does autonomous REAL overlay refresh replace the iframe? | **No** — `syncOverlays` / overlay GETs update drawings; iframe and bridge generation stay stable (acceptance: gen `1` before/mid/after, `bridge_wrapped_e2e: false`). |
| Was stale POST behavior production or test-only? | **Primarily E2E wrap** (`__p6dWrapTrpBridge`) replacing `on_drawing_event` without updating dispatch. Production path with dispatch-on-`win` does not require harness reattach. `researchReattachPaneBridges()` remains a diagnostic/repair hook, not required in independence acceptance. |

---

## 3. Root causes fixed in this pass

### 3.1 Partial TP drag hook failures (`partial_tp_amend_hook_failed`)

1. **Preview line resolution:** overlay metadata can carry a `live_line_ref` not present in preview `action_lines`. Handler now resolves via `drawing_id` / `drag_request_sim_drawing_id`, with fallback to `find_partial_tp_preview_line()` (same pattern as Re-Hedge).
2. **Session revision race:** concurrent autonomous worker ticks bump `state_revision` while drag persist used stale in-memory `save_real_session(doc)`. Exchange amend succeeded but persist raised `HlmSessionRevisionStaleError`, API returned `hook_failed`, and chart rolled back. **Fix:** `mutate_real_session()` for confirmed partial-TP price after native amend (`hlm_live_partial_tp_native_amend_v1.py`).

### 3.2 Harness independence

- Passive instrumentation only (`hlm_separation_p6d_passive_instrumentation.js`).
- `prepareAutonomousPointer` limited to `#hlmTabBtnReal` click (no reattach/wrap/refresh repair).
- Gates require `api_amend.ok === true` and reject `trigger_already_crossed`.

---

## 4. Files changed (justification)

| File | Change |
|------|--------|
| `dashboard/static/js/research/research_charts.js` | Stable `__HLM_PANE_DRAWING_DISPATCH`, bridge generation metadata, async error logging on `handleDrawingEvent`. |
| `dashboard/research_charts/hlm_exit_service_v1.py` | Partial TP preview resolution + audit split (unchanged from 3a3a69a follow-up); stale revision no longer surfaced as hook failure after native amend fix. |
| `dashboard/research_charts/hlm_live_partial_tp_native_amend_v1.py` | Persist post-amend via `mutate_real_session` (worker-drag race safe). |
| `hedge_line_manager_v1/tools/hlm_separation_p6d_passive_instrumentation.js` | **New** — read-only bridge/registry probes. |
| `hedge_line_manager_v1/tools/hlm_separation_p6d_productive_pointer_browser_e2e.mjs` | Independence mode, convergence wait, tightened gates, passive init. |
| `hedge_line_manager_v1/tools/hlm_separation_p6d_original_dashboard_pointer_instrumentation.js` | Dispatch fallback when E2E wrap disabled. |

---

## 5. Mandatory acceptance gates (2 runs)

| Gate | Result | Evidence |
|------|--------|----------|
| `PRODUCTION_BRIDGE_LIFECYCLE_PASS` | **PASS** | `bridge_lifecycle.before/mid/after`: `has_dispatch: true`, `bridge_generation` stable. |
| `NO_HARNESS_BRIDGE_REPAIR_PASS` | **PASS** | Independence mode; no `__researchReattachPaneBridges` in runner. |
| `AUTONOMOUS_REAL_REFRESH_PASS` | **PASS** | Overlay GET traffic during REAL poll. |
| `PHYSICAL_TP_NATIVE_AMEND_PASS` | **PASS** | `api_amend.ok: true`, `amend_delta: 1` per TP drag. |
| `PHYSICAL_RH_NATIVE_AMEND_PASS` | **PASS** | Same for RH. |
| `REPEATED_REFRESH_AMEND_PASS` | **PASS** | Round-2 TP/RH drags after worker ticks. |
| `NO_DUPLICATE_DRAWING_EVENTS_PASS` | **PASS** | Exactly 4 drag POSTs (TP/RH ×2). |
| `NO_DUPLICATE_EXCHANGE_AMENDS_PASS` | **PASS** | Exactly 4 fake-exchange amends. |
| `ORDER_OVERLAY_CONVERGENCE_PASS` | **PASS** | `waitTpOrderOverlayConvergence` — overlay + backend match amended price. |
| `ZERO_REAL_EXCHANGE_WRITES_PASS` | **PASS** | Harness isolated fake exchange (`HLM_FORBID_LIVE_EXCHANGE_WRITES=1`). |
| `CANONICAL_REGRESSION_PASS` | **PASS** | `424 passed`, 13 deselected (`/tmp/hlm_reg_prod_indep.txt`). |

**Chain demonstrated per drag:** physical pointer → iframe release → parent `__HLM_LAST_EXIT_DRAG_*` → single POST `/api/research/drawings/event` → `real_partial_tp_amend` / `real_rehedge_amend` `ok: true` → fake `amend_log` → overlay/backend convergence.

---

## 6. Regression

```
env -u HLM_TRADE_COORDINATOR_ENFORCEMENT \
  hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh \
  <repo> hlm_prod_indep /tmp/hlm_reg_prod_indep.txt
→ 424 passed, 13 deselected
```

Targeted: `test_hlm_partial_tp_native_amend_v1.py` → **7 passed**.

---

## 7. Remaining / out of scope

- **Prepare Long** button: not modified (separate investigation).
- **Price drift / persistent sync busy:** not investigated in this task.
- **Live Bybit verification:** not claimed; evidence is fake-exchange browser acceptance only.

---

## 8. Commit

*Populated after scoped commit — see git tag `HLM_PRODUCTION_NATIVE_AMEND_INDEPENDENCE_VERIFIED`.*