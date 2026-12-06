# HLM_ENTRY_QTY_PREVIEW_SYNC_DEPLOYED_READY

**Status:** `HLM_ENTRY_QTY_PREVIEW_SYNC_DEPLOYED_READY`  
**Date:** 2026-12-06 (UTC)  
**Code:** `d8ab3c6f` (includes `9741ee45` Close Rest trigger + `d8ab3c6f` entry qty sync)  
**Tag:** `stable-hlm-entry-qty-preview-sync-deployed-ready-20261206`

## Delivered fixes (in deploy code)

| Capability | Commit / artifact |
|------------|-------------------|
| Entry qty canonical sync (400→500) | `d8ab3c6f` — strategy patch, `order_plan` refresh |
| LIGHT-refresh overwrite guard | `entryFieldSyncPending()` in `hlm_hedge_manager_v1.js` |
| No full SIM transfer on box edits | `force_refresh: false` + `live_prepare` patch path |
| Close Rest trigger preview | `9741ee45` — chart fallback + `/close_rest/trigger_preview` |
| Re-Hedge trading box | `hlmReHedgePx` / `hlmReHedgeQty` |
| Violet Re-Hedge line | `#9c27b0` in panel + `research_charts.js` + `chart.js` |
| Drawing-ID / action-line rebind | existing `rebind_preview_action_lines_from_chart` in prepare/sync |

### `PREVIEW_SIM_SYNC_STALE` (honest scope)

**Not removed** — validation remains. Stale clears when chart hlines and `preview.action_lines` match after **canonical prepare+sync** (rebind + full finalize). Deploy does **not** reset drawings or weaken gates.

## Regression — PASS

**219 passed**, 8 deselected — `recovery_checkpoints/HLM_ENTRY_QTY_PREVIEW_SYNC_DEPLOY_20261206T1001Z/files/regression_full_bundle.txt`

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — DOGE **0/0**, **0** orders, no REAL/pending entry session, WS authenticated, no worker execution fault.

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |
| MainPID | **2869139 →** see checkpoint `post_restart_mainpid.txt` (second restart after chart cache buster) |
| Health | **200** |
| Gates (unchanged) | Partial TP, Close Rest (+ native), Re-Hedge (+ native), `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg` |
| Cache busters (template) | `hlm_hedge_manager_v1.js?v=hlm-entry-qty-sync-v1`, `research_charts.js?v=hlm-entry-qty-preview-sync-v1` |

State backup: checkpoint `files/state_backup/` + SHA256.

## Operator acceptance (hard refresh required)

Reference setup (prices from last session):

| Field | Expected |
|-------|----------|
| Long qty | **500** |
| Hedge Open | **0.04525** / qty **250** |
| Partial TP | **0.04475** / qty **125** |
| Re-Hedge | **0.04407** / qty **125** (notional **5.50875** USDT) |
| Close Rest % | **0.3** |
| Close Rest trigger | **0.04511** (tick-rounded from hedge open) |

Behaviours: qty change auto-sync (no extra Prepare Long); Close Rest trigger follows hedge drag + %; Re-Hedge in box and violet on chart; START only if real validations pass (no forced enable).

Monitor: `files/monitor_post_entry_qty_preview_deploy.txt`