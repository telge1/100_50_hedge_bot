# HLM — fast hedge dispatch + immediate order binding (production)

**Status:** `HLM_FAST_HEDGE_DISPATCH_IMMEDIATE_ORDER_BINDING_DEPLOYED_READY`  
**Deploy commit:** `abf2f238` (accepted pass report)  
**Prior tag:** `stable-hlm-real-hedge-create-amend-partial-tp-create-verified-20261205`  
**Prior MainPID:** `2756339`  
**Post-restart MainPID:** `2775728`  
**Branch:** `feature/ema-touch-structure-v2`

## 1. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_FAST_HEDGE_DISPATCH_DEPLOY_20261205T1020Z/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short (exchange) | **0 / 0** |
| Open orders | **0** |
| `real_session_active` / pending entry | **false / false** |
| `entry_submit_status` | **ENTRY_POSITION_FLAT_RECONCILED** |
| Inflight entry/amend | **none** |
| Worker / Private WS | **online**, connected + authenticated |
| `last_execution_fault` | **null** |
| State + drawings backup | `state_backup/`, `sha/backup_sha256.json` |

**Exchange writes during preflight/deploy:** **0**

## 2. Regression (mandatory)

Full H1 hedge lifecycle bundle + prepared-line sync + COLS simple verification + simple trading panel + hedge overlay exclusivity + real drawing ownership lifecycle:

**Result:** **165 passed**, 5 deselected (2026-12-05 UTC).  
Env: `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_HEDGE_EXECUTION_ENABLED` unset for pytest.

Log: `recovery_checkpoints/HLM_FAST_HEDGE_DISPATCH_DEPLOY_20261205T1020Z/files/regression_summary.txt`

## 3. Deployment

| Step | Result |
|------|--------|
| Code on disk | `abf2f238` (no further code edits) |
| systemd drop-ins | **Unchanged** |
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |

## 4. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| MainPID / :3000 | **2775728** (was **2756339**) |
| Private WS / worker | connected/authenticated, fault **null** |
| `hlm_hedge_manager_v1.js` | HTTP **200**, query `?v=hlm-realtime-drag-price-display-v1`, contains `_lastKnownHedgeOrderId` bind refresh |
| `research_charts.js` | HTTP **200**, `?v=hlm-prepared-line-price-sync-v1` |
| Extra `app.py` on :3000 | **none** (listener PID = MainPID) |

### Runtime ENV / execution gates (preserved)

Production drop-ins unchanged. Pre- and post-restart `HLM_*` tuple match (REAL armed stack retained): including `HLM_HEDGE_EXECUTION_ENABLED=1`, `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`, `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`, `HLM_AUTONOMOUS_WORKER_ENABLED=1`, `HLM_HEDGE_STOP_NATIVE_AMEND=1`.  
`HLM_DEV_MODE` / `HLM_LIVE_MOCK_EXECUTION` remain unset.

## 5. Live monitor (continued baseline)

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Log:** `reports/live_audit_runtime_cols_v1/monitor_post_fast_hedge_dispatch_deploy_20261205T1020Z.log`  
**Status:** `reports/live_audit_runtime_cols_v1/LIVE_AUDIT_MONITOR_STATUS.md`

On the **next personal REAL cycle**, capture timing worksheet sections **B + E** including:

- `autonomous_fill_timing` — fill → hedge create (compare to **6948 ms** baseline)
- `hedge_line_timing.intervals_ms` — setup lock, freshness, position read/skipped, payload, HTTP create, confirm, overlay binding, persist
- Confirmation → binding → overlay refresh → first native amend → trigger price parity (chart / box / payload / Bybit)

Worksheet: `REAL_EXECUTION_VERIFICATION_CYCLE_WORKSHEET.md`

**Audit paths:** `autonomous_fill_timing`, `line_submit` / `hedge_line_timing`, `hedge_binding`, native amend rows in `*_live_real_audit.jsonl`

## 6. Boundaries (unchanged)

- UI freeze maintained (trading box, realtime drag, auto sync)
- Pools / indicators unchanged
- Partial TP **create** unchanged; partial TP **amend** **BLOCKED**
- Close Rest / Re-Hedge / Combined BE off
- No exchange writes during deploy verification

## 7. Tags

- Code pass: `stable-hlm-real-hedge-create-amend-partial-tp-create-verified-20261205` (prior)
- Production: **`stable-hlm-fast-hedge-dispatch-immediate-order-binding-deployed-20261205`**