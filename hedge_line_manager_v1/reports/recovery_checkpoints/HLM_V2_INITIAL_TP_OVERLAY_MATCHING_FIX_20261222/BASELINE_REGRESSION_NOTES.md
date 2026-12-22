# Known baseline failures (de1ffd5f) — separate from INITIAL_TP fix

Recorded during Agent 1 regression run **2026-12-22**. These failures reproduce on **`de1ffd5f`** without relying on the overlay-matching fix; **not** attributed to the one-line `hlmDragRoleToExitKinds` change.

## 1. `test_hlm_realtime_drag_price_display_v1.py::test_browser_realtime_drag_price_display_e2e`

- **Symptom:** Playwright/node e2e `pass: false`
- **Error:** `reject_message_missing` / `"hedge setup mismatch on drawing"`
- **Class:** Harness / fixture / isolated port environment — not `hlmDragRoleToExitKinds`

## 2. `test_hlm_persistent_sync_busy_lifecycle_v1.py::test_research_charts_finishes_exit_drag_sync_after_native_amend`

- **Symptom:** `ValueError: substring not found`
- **Missing anchor:** `if (isHlmExitDrag && wsBody && wsBody.real_partial_tp_amend)` in `research_charts.js` at baseline `de1ffd5f` (code structure drift vs test expectation)

## 3. `test_hlm_persistent_sync_busy_lifecycle_v1.py::test_browser_persistent_sync_busy_e2e`

- **Symptom:** `Error: health_timeout` in `hlm_persistent_sync_busy_browser_e2e.mjs`
- **Class:** Browser e2e / ephemeral server health — environmental

## Passing related suite (same run)

- `test_hlm_native_amend_overlay_rebound_v1.py` — **all passed**
- `test_hlm_trading_drag_role_price_isolation_v1.py` — **all passed**
- `test_hlm_ui_1b_preview_revision_consistency_v1.py` — **passed**
- `test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py` — **passed**