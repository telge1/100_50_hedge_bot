# COLS V1 Live Audit Monitor — Dynamic Re-Hedge deployed

**Status:** `HLM_DYNAMIC_REHEDGE_NATIVE_QTY_PRICE_AMEND_DEPLOYED_READY`  
**HEAD (verified):** `be024f42`  
**MainPID:** **2855404** (see `monitor_post_dynamic_rehedge_deploy_20261205T1616Z.log`)  
**Native hedge amend:** `HLM_HEDGE_STOP_NATIVE_AMEND=1`  
**Native partial TP amend:** `HLM_PARTIAL_TP_NATIVE_AMEND=1`  
**Close Rest:** `HLM_CLOSE_REST_EXECUTION_ENABLED=1`, `HLM_CLOSE_REST_NATIVE_AMEND=1`  
**Re-Hedge:** `HLM_REHEDGE_EXECUTION_ENABLED=1`, `HLM_REHEDGE_NATIVE_AMEND=1`

**UI freeze:** unchanged — no UI code in this deploy.

**Monitor script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh` (read-only)

**Next REAL cycle worksheet:** `REAL_EXECUTION_VERIFICATION_CYCLE_WORKSHEET.md` — partial TP → **Re-Hedge** auto-create (violet) → Close Rest path → **Re-Hedge qty amend** after Close Rest fill (same order id, trigger unchanged).

**Re-Hedge watch list:** partial TP fill → Re-Hedge create → Close Rest fill → **qty amend latency** in audit `execution_timing` + `rehedge_qty_amend` payload → optional violet price amend → Re-Hedge fill / flat reconcile.

**Baseline logs:**

| Log | When |
|-----|------|
| `monitor_post_verified_hedge_create_path_deploy_20261205T1109Z.log` | hedge create restore |
| `monitor_post_partial_tp_native_amend_activated_20261205T1258Z.log` | partial TP flag ON |
| `monitor_post_drawing_ownership_persistence_lifecycle_20261205T1228Z.log` | **ownership persist deploy** |
| `monitor_post_close_rest_native_amend_deploy_20261205T1312Z.log` | Close Rest flags ON |
| `monitor_post_dynamic_rehedge_deploy_20261205T1616Z.log` | **Re-Hedge flags ON** |

**Watch:** full P1HFG cycle including automatic Re-Hedge, Close Rest qty path, Re-Hedge qty amend timing, optional native amends, flat reconcile.