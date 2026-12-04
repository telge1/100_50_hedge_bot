# HLM P1HFL-F — consolidated REAL hedge deploy

**Status:** `HLM_P1HFLF_CONSOLIDATED_REAL_HEDGE_DEPLOYED_READY`  
**Runtime commit:** `1a220af5` (P1HFL-B `b2e3c957` + P1HFL-D `a5dfcac2` + P1HFL-E)  
**Deploy tag commit:** (cache busters + checkpoint — see git tag)  
**Regression:** 139 passed (offline, network guard)

---

## 1. Preflight (read-only) — PASS

| Check | Result |
|-------|--------|
| DOGEUSDT positions | **flat** (long 0, short 0) |
| Open orders (Order) | **0** |
| Stop/conditional (StopOrder filter) | **0** |
| `real_session_active` | **false** (both setups) |
| `pending_entry_session_active` | **false** |
| Entry inflight cancel/amend | **false** |
| `order_map` | **empty** |
| Symbol guard | **{}** |
| Drawings | **unchanged** (md5 vs backup) |
| Backups | `recovery_checkpoints/HLM_P1HFLF_DEPLOY_PREFLIGHT_20261204/` |

Exchange snapshot: `…/exchange_readonly_snapshot.json`

---

## 2. Production deployment

```bash
systemctl --user restart dashboard.service
```

| Item | Value |
|------|-------|
| `/api/health` | **200** · `healthy` |
| MainPID | **2562057** (was 2542172) |
| Uptime | reset at restart |

### Runtime (unchanged)

- `HLM_HEDGE_EXECUTION_ENABLED=1`
- `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`
- `HLM_AUTONOMOUS_OBSERVE_ONLY=0`
- `HLM_AUTONOMOUS_WORKER_ENABLED=1`
- `HLM_LIVE_USER_REAL_ARMED=1`

Close Rest · Re-Hedge · Combined BE remain **out of scope** (`initial_p1hfg`).

### JS cache busters (deploy)

- `research_charts.js` · `hlm_hedge_manager_v1.js` → `hlm-p1hflf-consolidated-hedge-v1`
- `research_trp/chart.js` → `hlm-p1hflf-consolidated-hedge-v1`

### Features loaded (1a220af5)

| Feature | Verification |
|---------|----------------|
| First-click assignment | `__researchAwaitHlmAssignReady` served on static URL |
| Preview / blocker UI sync | P1HFL-B live_drag workspace path |
| Priority fill → hedge dispatch | `HLM_AUTONOMOUS_OBSERVE_ONLY=0` + scope |
| Position normalize | `hlm_reconcile_positions_normalize_v1` in tree |
| Submit / RLock fixes | P1HFL-D |
| Partial TP amend | **BLOCKED** in `execute_hedge_line_cr` |

---

## 3. Post-deploy

| Check | Result |
|-------|--------|
| Private WS (`status.json`) | `connected` + `authenticated` |
| Pools / auxiliary ports | **3001/3002/3003** listen 127.0.0.1 |
| Autonomous worker | **running**, `observe_only: false` |
| Execution fault panel | **stale FAULT** on baee881d setup (see monitor doc) |

**No Cursor exchange writes.** Next REAL START: **operator only**.

---

## 4. Live monitor

- Runtime dir: `hedge_line_manager_v1/reports/live_audit_runtime_p1hflf/`
- Script: `hedge_line_manager_v1/tools/hlm_p1hfl_live_hedge_audit_monitor.sh`
- JSONL: `hlm_live_real_audit_v1/*_live_real_audit.jsonl`
- Prior monitors (p1hfe/p1hfd/p1hegl) **stopped**

---

## 5. Recovery

- Checkpoint: `recovery_checkpoints/HLM_P1HFLF_DEPLOY_PREFLIGHT_20261204/`
- Prior tags **preserved** (P1HFL-E, P1HFL-D, P1HFK, …)