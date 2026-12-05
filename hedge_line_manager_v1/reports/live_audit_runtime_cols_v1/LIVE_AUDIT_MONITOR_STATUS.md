# COLS V1 Live Audit Monitor — drawing ownership persistence lifecycle deployed

**Status:** `HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_DEPLOYED_READY`  
**HEAD (reports):** `1929e31f` (ownership persist + light repair hook)  
**MainPID:** `2813828` (since 2026-12-05 deploy + drawings reload UTC ~12:31Z)  
**Native hedge amend:** `HLM_HEDGE_STOP_NATIVE_AMEND=1`  
**Native partial TP amend:** `HLM_PARTIAL_TP_NATIVE_AMEND=1` (preserved)

**UI freeze:** unchanged — no UI code in this deploy.

**Monitor script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh` (read-only)

**Next REAL cycle worksheet:** `REAL_EXECUTION_VERIFICATION_CYCLE_WORKSHEET.md` — add **partial TP native amend** section (orange drag, one `/v5/order/amend`).

**Baseline logs:**

| Log | When |
|-----|------|
| `monitor_post_verified_hedge_create_path_deploy_20261205T1109Z.log` | hedge create restore |
| `monitor_post_partial_tp_native_amend_activated_20261205T1258Z.log` | partial TP flag ON |
| `monitor_post_drawing_ownership_persistence_lifecycle_20261205T1228Z.log` | **ownership persist deploy** |

**Watch:** full lifecycle including partial TP **create** then **native trigger amend** (same order id, qty unchanged, confirmed trigger on exchange).