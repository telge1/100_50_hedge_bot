# COLS V1 Live Audit Monitor — Close Rest native amend deployed

**Status:** `HLM_AUTOMATIC_CLOSE_REST_NATIVE_AMEND_DEPLOYED_READY`  
**HEAD (code):** `d4b0de37`  
**MainPID:** see latest `monitor_post_close_rest_native_amend_deploy_*.log`  
**Native hedge amend:** `HLM_HEDGE_STOP_NATIVE_AMEND=1`  
**Native partial TP amend:** `HLM_PARTIAL_TP_NATIVE_AMEND=1` (preserved)  
**Close Rest:** `HLM_CLOSE_REST_EXECUTION_ENABLED=1`, `HLM_CLOSE_REST_NATIVE_AMEND=1`

**UI freeze:** unchanged — no UI code in this deploy.

**Monitor script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh` (read-only)

**Next REAL cycle worksheet:** `REAL_EXECUTION_VERIFICATION_CYCLE_WORKSHEET.md` — partial TP amend (orange) then **Close Rest** auto-create + optional turquoise native amend.

**Close Rest watch list:** partial TP fill → Close Rest create (qty/trigger/orderId) → optional amend → fill → flat reconcile.

**Baseline logs:**

| Log | When |
|-----|------|
| `monitor_post_verified_hedge_create_path_deploy_20261205T1109Z.log` | hedge create restore |
| `monitor_post_partial_tp_native_amend_activated_20261205T1258Z.log` | partial TP flag ON |
| `monitor_post_drawing_ownership_persistence_lifecycle_20261205T1228Z.log` | **ownership persist deploy** |
| `monitor_post_close_rest_native_amend_deploy_20261205T1312Z.log` | **Close Rest flags ON** |

**Watch:** full lifecycle through partial TP fill, automatic Close Rest, optional turquoise amend, Close Rest fill, flat reconcile.