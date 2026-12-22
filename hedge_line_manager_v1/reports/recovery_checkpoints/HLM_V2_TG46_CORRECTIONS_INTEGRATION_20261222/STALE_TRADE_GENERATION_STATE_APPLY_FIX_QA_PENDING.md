# HLM_V2_STALE_TRADE_GENERATION_STATE_APPLY_FIX — QA pending

**Mode:** CONTROLLED · DEV_ONLY  
**Worktree:** `hlm-v2-tg46-corrections-integration-dev`  
**Status:** `HLM_V2_STALE_TRADE_GENERATION_STATE_APPLY_FIX_QA_PENDING`

## Root cause

`shouldApplyIncomingRealState` compared poll `state_revision` against last SSE metadata only. Equal revision allowed an older `trade_generation` body to apply after a newer-generation push.

## Correction (frontend only)

`dashboard/static/js/research/hlm_hedge_manager_v1.js`:

- `tradeGenerationFromRealBody` helper.
- When last and incoming trade generations are both numeric: reject `incoming < last`; on poll accept `incoming > last` before revision compare (new generation); preserve SSE seq and poll revision guards.

## Automated regression

| Command | Result |
|---------|--------|
| `node dashboard/tests/test_hlm_stale_trade_generation_state_apply_v1.js` | PASS |
| `node dashboard/tests/test_hlm_dashboard_state_push_client_v1.js` | PASS |
| `node dashboard/tests/test_hlm_direct_state_push_canonical_overlay_id_v1.js` | PASS |
| `node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js` | PASS |
| `node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js` | PASS |
| `node dashboard/tests/test_hlm_chart_p3_drag_end_overlay_retry_v1.js` | PASS |
| `node dashboard/tests/test_hlm_chart_p4_confirmed_state_refresh_v1.js` | PASS |

## Pending

- Independent browser: after flat/new trade, stale light poll must not rewind trading box / `__HLM_REAL_SESSION_IDENTITY`.
- No commit / deploy authorized.