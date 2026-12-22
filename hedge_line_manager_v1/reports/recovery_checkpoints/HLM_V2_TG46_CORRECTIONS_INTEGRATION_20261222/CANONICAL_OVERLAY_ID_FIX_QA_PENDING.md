# HLM_V2_DIRECT_STATE_PUSH_CANONICAL_OVERLAY_ID_FIX — QA pending

**Mode:** CONTROLLED · DEV_ONLY  
**Worktree:** `hlm-v2-tg46-corrections-integration-dev`  
**Basis:** `79ac89bc` + terminal flat push (uncommitted)  
**Status:** `HLM_V2_DIRECT_STATE_PUSH_CANONICAL_OVERLAY_ID_FIX_QA_PENDING`

## Root cause

`applyHlmChartsFromPushedState` created `*_real` order_map overlays with `id: hlm-exit:<sid>:<kind>:line`. Productive `mergeHlmHedgeOverlayExclusivity` / `mergeHlmPartialTpOverlayExclusivity` require `id === hlm-exit:<sid>:<kind>` and drop non-matching `hedge_open_real` / `hedge_close_25_real` rows.

## Correction (frontend only)

`dashboard/static/js/research/research_charts.js` — push-create block: `id: overlayId` (canonical server id), no `:line` suffix.

## Automated regression

| Command | Result |
|---------|--------|
| `node dashboard/tests/test_hlm_direct_state_push_canonical_overlay_id_v1.js` | PASS |
| `node dashboard/tests/test_hlm_dashboard_state_push_client_v1.js` | PASS |
| `node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js` | PASS |
| `node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js` | PASS |
| `node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js` | PASS |
| `node dashboard/tests/test_hlm_chart_p4_confirmed_state_refresh_v1.js` | PASS |

## Pending

- Independent browser: hedge-open and partial-TP lines appear on SSE push and remain after merge.
- No commit / deploy / restart authorized.