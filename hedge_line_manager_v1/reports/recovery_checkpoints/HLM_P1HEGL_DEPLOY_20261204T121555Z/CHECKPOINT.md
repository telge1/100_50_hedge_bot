# P1HE-GL production deploy checkpoint

**Status:** `HLM_P1HEGL_DEPLOYED_LIVE_AUDIT_READY`  
**Git:** `757911fd`  
**Tag:** `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`  
**Stable (unchanged):** `stable-hlm-real-entry-lifecycle-browser-verified-20261204`

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` |
| MainPID (post-GL) | `2502313` |
| Prior MainPID | `2495834` |
| Health | `:3000` → **200** |

## Monitor

`hedge_line_manager_v1/reports/live_audit_runtime_p1hegl/` · PIDs **2502518** / **2502519**

## Report

`hedge_line_manager_v1/reports/HLM_P1HEGL_DEPLOYED_LIVE_AUDIT_READY.md`