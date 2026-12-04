# HLM P1HFL-I — REAL hedge chart lifecycle deployed

**Status:** `HLM_P1HFLI_REAL_HEDGE_CHART_LIFECYCLE_DEPLOYED_READY`  
**Deploy commit:** `66e6f552` (includes P1HFL-H/H1 `d952bd58` + P1HFL-I ambiguous-ACK safety gate)  
**Tag:** `HLM_P1HFLI_REAL_HEDGE_CHART_LIFECYCLE_DEPLOYED_READY`

## 1. Safety gate (pre-deploy)

| Rule | Verification |
|------|----------------|
| Ambiguous conditional ACK → no emergency market hedge | **`_hedge_conditional_ambiguous_exchange_ack`** short-circuits `real_submit_prepared_with_fallback` before DL-008 / `execute_emergency_hedge_real`; test `test_ambiguous_conditional_ack_skips_emergency_fallback` |
| UNKNOWN → reconcile, no blind retry | `process_p1hfg_tick` sets `HEDGE_UNKNOWN`; `hedge_open_cancel` `no_blind_retry`; binding stores `hedge_submit_pending_identity` on unconfirmed ACK |
| No duplicate conditional + emergency | Emergency only when create failed (`exchange_success` false); ambiguous ACK path keeps single create write, no second market open |
| Scope `initial_p1hfg` only | `hlm_hedge_execution_scope_v1` blocks re_hedge / close_rest / legacy dependent writes |

**Note:** H1 exposed fallback gap on confirm-UNKNOWN after successful create; **fixed in `66e6f552`** before production restart.

## 2. Read-only preflight — PASS

Snapshot: `recovery_checkpoints/HLM_P1HFLI_DEPLOY_20261204/exchange_readonly_snapshot.json`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short | **0 / 0** |
| Open orders (Order + StopOrder) | **0** |
| `real_session_active` / pending entry | **false** on all setups |
| `order_map` | **{}** (both setups) |
| Symbol guard | **{}** |
| Worker execution faults | **none** |
| State backup | `…/state_backup/*.json` + `sha/backup_sha256.txt` |

**Operator note:** `baee881d` retains **stale** `hedge_lifecycle_p1hfg.hedge_order_id` while exchange is flat and no stop orders — inactive session metadata only; cleared on next flat reconcile or REAL cycle.

## 3. Production deployment

```bash
systemctl --user restart dashboard.service
```

| Item | Value |
|------|-------|
| `/api/health` | **200** · `healthy` |
| MainPID | **2577655** (was 2562057) |
| Code tree | `66e6f552` @ `feature/ema-touch-structure-v2` |

### Runtime ENV (verified `/proc/MainPID/environ`)

- `HLM_HEDGE_EXECUTION_ENABLED=1`
- `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`
- `HLM_AUTONOMOUS_OBSERVE_ONLY=0`
- `HLM_AUTONOMOUS_WORKER_ENABLED=1`
- `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_LIVE_REAL_WRITES=1`

Pools auxiliary: **3001 / 3002 / 3003** unchanged (prior PIDs). Production **:3000** listener PID = MainPID.

## 4. Post-deploy feature checks

| Feature | Check |
|---------|--------|
| Cache buster | `hlm-p1hflh-real-hedge-lifecycle-v1` on `research_charts.html`, `hlm_hedge_manager_v1.js`, `chart.js` / `pane.html` |
| First-click assign | `_pendingHlinePersist`, `awaitHlmAssignReady` in served `research_charts.js` |
| Conditional confirmation | `confirm_hedge_stop_market_create` wired in `hlm_live_real_execution_v1.py` |
| Order mapping / REAL SSOT | `bind_chart_line_to_exchange` + worker `order_map` merge (H1) |
| `hedge_open_real` overlay / drag | `chart.js` + `live_real_hedge_stop_amend` path in tree |
| Private WS | `connected` + `authenticated` in `hlm_worker/status.json` |
| Autonomous worker | `worker_online: true` |
| Execution faults | `last_execution_fault: null` post-restart |

## 5. Live monitor

**Runtime dir:** `hedge_line_manager_v1/reports/live_audit_runtime_p1hfli/`  
**Baseline UTC:** 2026-12-04T15:55:28Z  
**PIDs:** `tail.pid`, `journal.pid`, `status_poll.pid`  
**Script:** `hedge_line_manager_v1/tools/hlm_p1hfl_live_hedge_audit_monitor.sh` (operator snapshot)

Prior P1HFL-F monitor tails stopped at this deploy.

### Watch list

Drawing persistence · first-click assignment · long create/fill · WS priority wake · hedge dispatch · HTTP create begin/ACK · conditional confirmation · order mapping · REAL overlay · hedge drag release · cancel/replace · terminal cancel · replacement confirm · execution faults.

## 6. Boundaries (unchanged)

- No Cursor exchange writes · no mainnet test orders from automation
- Partial TP amend **BLOCKED**
- Close Rest / Re-Hedge / Combined BE **out of scope**
- REAL Long Limit entry path **not refactored**
- Next REAL START: **operator only** (personal browser)

## 7. Regression reference

P1HFL-H1 bundle **145 passed** + P1HFL-H safety test (6 tests in `test_hlm_p1hflh_v1.py`). See `HLM_P1HLFH1_FULL_HEDGE_LIFECYCLE_REGRESSION_PASS.md`.