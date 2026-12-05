# HLM_CLOSE_REST_OFFSET_INPUT_DEPLOYED_READY

**Status:** `HLM_CLOSE_REST_OFFSET_INPUT_DEPLOYED_READY`  
**Date:** 2026-12-05 (UTC)  
**Code:** `27380847`  
**Tag:** `stable-hlm-close-rest-offset-deployed-ready-20261205`

## Regression — PASS

| Suite | Result |
|-------|--------|
| HLM lifecycle bundle | **201 passed**, 8 deselected |
| `test_hlm_close_rest_offset_v1.py` | **11 passed** |
| **Combined** | **212 passed** |

Env: `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, execution flags unset in test shell.

Artifact: `recovery_checkpoints/HLM_CLOSE_REST_OFFSET_DEPLOY_20261205T1710Z/files/regression_*.txt`

## Offset acceptance (test-backed)

| Requirement | Evidence |
|-------------|----------|
| `0.3` unter Hedge Entry | `test_calc_below_hedge_open`, default factor tests |
| `+0.3` über Hedge Entry | `test_calc_above_hedge_open`, `test_create_uses_preview_offset_above` |
| `0` exakt Entry | `test_parse_zero_exact_open` |
| Plus nach Sync/Reload | `test_parse_with_plus_above`, `test_preview_persist_offset` (+ display in strategy) |
| Default leer → 0.3 | `parse_close_rest_offset_percent(None)` |
| Preview = geplanter Hedge Open | `close_rest_offset_status_for_preview` + `hedge_open_50` line |
| REAL Create = bestätigter Entry | `confirmed_hedge_entry_price` / `short_avg` in execution |
| Manueller Native Amend Vorrang | `test_manual_amend_not_overwritten_by_offset` |
| Kein Re-Trigger aktiver Order via % | Nur Initial-Create path; `close_rest_already_handled` / manual flag |

## Preflight — PASS

DOGE **0/0**, **0** orders, no active REAL session, no active close-rest leg, WS authenticated.

Checkpoint: `recovery_checkpoints/HLM_CLOSE_REST_OFFSET_DEPLOY_20261205T1710Z/`

## Production runtime (unchanged gates)

| Flag | Value |
|------|--------|
| `HLM_PARTIAL_TP_NATIVE_AMEND` | **1** |
| `HLM_CLOSE_REST_EXECUTION_ENABLED` | **1** |
| `HLM_CLOSE_REST_NATIVE_AMEND` | **1** |
| `HLM_REHEDGE_EXECUTION_ENABLED` | **1** |
| `HLM_REHEDGE_NATIVE_AMEND` | **1** |
| `HLM_HEDGE_EXECUTION_SCOPE` | **initial_p1hfg** |

Restart: canonical `dashboard.service` — MainPID **2855404 → 2869139**, `/api/health` **200**.

## Live monitor

Unchanged script `hlm_cols_v1_live_monitor.sh`; log in checkpoint `monitor_post_close_rest_offset_deploy.txt`.

## Browser / Preview-Sync (operator Abnahme)

Vor Deploy beobachtet: `sim_drawing_id_replaced_or_added`, `action_line_count_mismatch`, `trigger_price_mismatch:hedge_open_50`. Deploy ändert daran nichts pauschal — bei Abnahme Sync-Status und „Close Rest %“ / Trigger-Preview prüfen; **keine** Resets oder manuellen Drawing-Edits als Deploy-Schritt.

## UI (post-restart)

Trading Box: **Close Rest %** unter Limit-Preis; Trigger-Preview read-only; Sync über `live/preview/prepare` + `sync`.