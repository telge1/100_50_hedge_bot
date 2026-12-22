# HLM_V2_DIRECT_STATE_PUSH_CLOSURE_CLEANUP_FIX — QA pending

**Status:** Closure fix verified in Frontend Independent QA (included in `HLM_V2_DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS_DEV_VERIFIED`)  
**Mode:** CONTROLLED · DEV_ONLY · baseline `9d08fea3`  
**Worktree:** `hlm-v2-direct-state-push-entry-dev`  
**Scope:** Frontend only — no publisher/backend/trading/accounting changes.

## Root cause

On pushed inactive/closure state (`!real_session_active && !pending_entry_session_active`), `applyHlmChartsFromPushedState` stripped `*_real` overlays but left **`long_tp`** and **`short_sl`** exit-leg lines visible.

## Correction

`dashboard/static/js/research/research_charts.js` — closure filter also drops `long_tp` and `short_sl`. Prepared setup lines (e.g. `long_limit_prepared`) unchanged.

## Automated regression (2026-12-22)

| Test | Result |
|------|--------|
| `test_hlm_dashboard_state_push_client_v1.js` | PASS |
| `test_hlm_chart_p1_symbol_scoped_refresh_v1.js` | PASS |
| `test_hlm_chart_p2_real_state_trailing_v1.js` | PASS |
| `test_hlm_chart_p3_drag_end_overlay_retry_v1.js` | PASS |
| `test_hlm_chart_p4_confirmed_state_refresh_v1.js` | PASS |

**Not executed:** Browser closure sign-off, commit, deploy, REAL.

**STOP** — await independent operator re-verification of Frontend QA.