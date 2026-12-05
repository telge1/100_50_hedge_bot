# HLM — REAL hedge line routing, price sync & fill priority deployed

**Status:** `HLM_REAL_HEDGE_LINE_ROUTING_PRICE_SYNC_AND_FILL_PRIORITY_DEPLOYED_READY`  
**Deploy commit:** `38ddf64d` (fix accepted)  
**Prior production MainPID:** `2718112` (COLS REAL hedge drag dispatch)  
**Post-restart MainPID:** `2726355`  
**Branch:** `feature/ema-touch-structure-v2`

## 1. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_REAL_HEDGE_LINE_ROUTING_PRICE_SYNC_FILL_PRIORITY_DEPLOY_20261205/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short (exchange) | **0 / 0** |
| Open orders | **0** |
| `real_session_active` (all sessions) | **false** |
| Entry / hedge inflight flags | **none** |
| Worker execution fault | **none** |
| Private WS | **connected** + **authenticated** |
| UNKNOWN / blockers | **[]** |
| State + drawings backup | `state_backup/`, `sha/backup_sha256.json` |

Snapshot: `files/exchange_readonly_snapshot.json`  
**Actual exchange writes during preflight/deploy:** **0**

## 2. Deployment actions

| Step | Result |
|------|--------|
| Code on disk | `38ddf64d` (no further code edits) |
| Drop-ins | **Unchanged** — `hlm-cols-v1-native-hedge-amend.conf` (`HLM_HEDGE_STOP_NATIVE_AMEND=1`) + existing pool/HLM production stack |
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |

## 3. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** · `healthy` |
| MainPID / :3000 | **2726355** (listener PID = MainPID; was **2718112**) |
| Private WS / worker | `worker_online: true`, WS **connected/authenticated**, `last_execution_fault: null` |
| `HLM_HEDGE_STOP_NATIVE_AMEND` | **1** in MainPID environ |
| Pool / batch ENV | `HISTORICAL_LMV2_BATCH_READER`, `PHASE5S_*`, `RESEARCH_PANE_GZIP_ENABLED`, `OB_V3_ON_DEMAND_ENABLE`, `HLM_CANONICAL_POOLS_ROOT` **present** |
| `HLM_DEV_MODE` / `HLM_LIVE_MOCK_EXECUTION` | **unset** |
| JS cache buster | `hlm-real-hedge-line-routing-price-sync-fill-priority-v1` — `research_charts.html`, `hlm_hedge_manager_v1.js`, `pane.html` (served on `/research`) |
| Long Limit / Pools | No code changes beyond accepted `38ddf64d` HLM routing/sync/fill-priority fix |

Production REAL tuple (`HLM_LIVE_USER_REAL_ARMED`, `HLM_LIVE_REAL_WRITES`) unchanged from prior COLS deploy — required for personal REAL cycles.

## 4. Live monitor (new baseline)

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Post-restart capture:** `reports/live_audit_runtime_cols_v1/monitor_post_real_hedge_line_routing_price_sync_20261205T0745Z.log`

### Operator — next personal REAL cycle (capture)

1. **Long fill → hedge create** — delta ms from WS fill / audit `hedge_dispatch` vs JSONL timestamps.  
2. **Chart trigger vs Bybit** — compare confirmed session `trigger_price_exchange` / overlay vs open conditional `triggerPrice`.  
3. **Hedge drag** — `overlay_role: hedge_open_real`, handler `live_real_hedge_stop_amend`, native `triggerPrice` amend, exchange confirmation.  
4. **Order identity** — same hedge `order_id` and qty; no cancel/create on drag.

**No Cursor exchange writes.**

## 5. Boundaries (unchanged)

- Partial TP amend **BLOCKED**
- Close Rest / Re-Hedge / Combined BE **disabled**
- No pool / indicator changes

## 6. References

- Fix PASS report: `HLM_REAL_HEDGE_LINE_ROUTING_PRICE_SYNC_AND_FILL_PRIORITY_PASS.md`
- Incident audit: `HLM_COLS_V1_REAL_HEDGE_TIMING_TRIGGER_AND_AMEND_ROOT_CAUSE_VERIFIED.md`
- Tag: `HLM_REAL_HEDGE_LINE_ROUTING_PRICE_SYNC_AND_FILL_PRIORITY_PASS` (code) · `HLM_REAL_HEDGE_LINE_ROUTING_PRICE_SYNC_AND_FILL_PRIORITY_DEPLOYED_READY` (production)