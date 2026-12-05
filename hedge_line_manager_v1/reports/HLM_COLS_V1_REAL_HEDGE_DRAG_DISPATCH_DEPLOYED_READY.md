# COLS V1 — REAL hedge drag dispatch deployed

**Status:** `HLM_COLS_V1_REAL_HEDGE_DRAG_DISPATCH_DEPLOYED_READY`  
**Deploy commit:** `ab1ceb51` (fix accepted)  
**Prior production MainPID:** `2613343` (COLS native-amend deploy)  
**Branch:** `feature/ema-touch-structure-v2`

## 1. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_COLS_V1_REAL_HEDGE_DRAG_DISPATCH_DEPLOY_20261205/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short (exchange) | **0 / 0** |
| Open limit + conditional orders | **0 / 0** |
| `real_session_active` (all sessions) | **false** |
| Entry amend / cancel / submit inflight | **none** |
| Worker execution fault | **none** |
| Private WS | **connected** + **authenticated** |
| UNKNOWN hedge / entry status | **none** |
| State + drawings backup | `state_backup/`, `sha/backup_sha256.json` |

Snapshot: `files/exchange_readonly_snapshot.json`

## 2. Deployment actions

| Step | Result |
|------|--------|
| Code on disk | `ab1ceb51` (no further code edits) |
| Drop-ins | **Unchanged** — `hlm-cols-v1-native-hedge-amend.conf` (`HLM_HEDGE_STOP_NATIVE_AMEND=1`) + existing pool/HLM production drop-ins |
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |

## 3. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** · `healthy` |
| MainPID / :3000 | **2718112** (listener PID = MainPID; changed from **2613343**) |
| Private WS / worker | `worker_online: true`, WS **connected/authenticated**, `last_execution_fault: null` |
| `HLM_HEDGE_STOP_NATIVE_AMEND` | **1** in MainPID environ |
| `HLM_DEV_MODE` | **unset** |
| JS cache buster | `hlm-cols-v1-real-hedge-drag-dispatch-v1` — `research_charts.html`, `hlm_hedge_manager_v1.js`, `pane.html` |
| Runtime tuple | Pool + Phase-5S + HLM LIVE preview ENV **preserved** (same drop-in stack as prior COLS deploy) |
| Long Limit / Pools code | No changes in `ab1ceb51` beyond hedge drag dispatch + exclusivity |

## 4. Live monitor (new baseline)

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Post-restart capture:** `reports/live_audit_runtime_cols_v1/monitor_post_real_hedge_drag_dispatch_20261205T0718Z.log`

Watch for operator REAL cycle: `hedge_open_real` drag release · `live_real_hedge_stop_amend` · native `triggerPrice` amend · `entry_drag_audit` `overlay_role: hedge_open_real`.

**No Cursor exchange writes.**

## 5. Boundaries (unchanged)

- Partial TP amend **BLOCKED**
- Close Rest / Re-Hedge / Combined BE **disabled**
- No architecture changes beyond accepted `ab1ceb51`

## 6. Operator next step

Personal browser REAL test: drag **REAL HEDGE STOP** order line (`hlm-exit:…:hedge_open_real`), confirm Bybit `triggerPrice` updates (not the underlying SIM assign hline).