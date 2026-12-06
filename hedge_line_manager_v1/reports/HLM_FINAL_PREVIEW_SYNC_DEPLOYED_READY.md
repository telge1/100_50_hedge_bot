# HLM_FINAL_PREVIEW_SYNC_DEPLOYED_READY

**Status:** `HLM_FINAL_PREVIEW_SYNC_DEPLOYED_READY`  
**Date:** 2026-12-06 (UTC)  
**Code:** `5bdf0512` (`HLM_FINAL_PREVIEW_SYNC_BLOCKER_FIXED`)  
**Tag:** `stable-hlm-final-preview-sync-deployed-ready-20261206`

## Regression — PASS

**220 passed**, 8 deselected — `recovery_checkpoints/HLM_FINAL_PREVIEW_SYNC_DEPLOY_20261206T1018Z/files/regression_full_bundle.txt`

## Deployed behaviour (no new flags)

- SIM fingerprint aligned with LIVE `action_lines` (`initial_long_tp` excluded from sync count)
- Close Rest trigger on hedge drag via `close_rest_offset` in preview/drag response + UI drift refresh
- Prior acceptance retained: entry qty sync, Re-Hedge box/violet, Close Rest offset (`d8ab3c6f` / `9741ee45`)

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — DOGE **0/0**, **0** orders, no REAL/pending entry, WS authenticated, no worker fault.

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` |
| MainPID | **3041937 → 3046598** |
| Health | **200** |
| Gates | Unchanged — Partial TP, Close Rest (+ native), Re-Hedge (+ native), `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg` |
| Cache busters | `research_charts.js?v=hlm-final-preview-sync-v1`, `hlm_hedge_manager_v1.js?v=hlm-final-preview-sync-v1` |

State + drawings: checkpoint `files/state_backup/` + SHA256.

Monitor: `files/monitor_post_final_preview_sync_deploy.txt`

## Operator acceptance (hard refresh)

- Sync **Synchronisiert** (no `PREVIEW_SIM_SYNC_STALE` with Initial TP on chart)
- Close Rest trigger tracks hedge open (e.g. 0.04532 → **0.04518** @ 0.3%)
- START only when real validations pass