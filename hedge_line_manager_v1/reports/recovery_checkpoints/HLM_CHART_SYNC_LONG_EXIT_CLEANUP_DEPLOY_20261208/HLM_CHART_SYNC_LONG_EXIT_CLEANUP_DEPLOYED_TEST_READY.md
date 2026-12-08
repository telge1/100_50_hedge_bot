# HLM_CHART_SYNC_LONG_EXIT_CLEANUP_DEPLOYED_TEST_READY

**Deploy time:** 2026-12-08 ~09:25 CET  
**Candidate:** `95321828` — chart sync RCA (A/B/C) + long-exit order cleanup  
**Previous production:** `2c1dadaf` (MainPID **3443320**)  
**New MainPID:** **3550554**

No REAL orders submitted during deploy. Session `pending_intent` not mutated by deploy/restart.

---

## 1. Exchange + session preflight (authenticated REST)

| Check | Result |
|-------|--------|
| Long / short | **0 / 0** |
| Open orders | **0** |
| `real_session_active` (disk) | **false** |
| `entry_submit_status` | **ENTRY_POSITION_FLAT_RECONCILED** |
| Pending entry | **false** |
| UNKNOWN reconcile | **none** |
| Worker + private WS | **online / connected / authenticated** |
| `preflight_ok` | **true** (pre and post) |

Pre: `files/exchange_readonly_snapshot_pre.json`  
Post: `files/exchange_readonly_snapshot_post.json`

Stale prior-session concern: disk already matches flat exchange via existing flat-reconcile (`ENTRY_POSITION_FLAT_RECONCILED`); **no blind reset** performed for deploy.

---

## 2. Regression (candidate)

| Run | Result |
|-----|--------|
| Bundle `hlm_run_regression_bundle.sh` @ `95321828` | **416 passed**, 13 deselected |
| Log | `files/regression_bundle.txt` |

---

## 3. Backup + rollback

| Artifact | Location |
|----------|----------|
| State backup | `files/state_backup/` (`real_exec`, `status`, `hlm_symbol_setups`) |
| SHA256 | `files/sha/backup_sha256.json` |
| Systemd drop-ins | `files/systemd_dropins/` |
| Pre MainPID / env | `files/pre_deploy_mainpid.txt`, `pre_deploy_mainpid_environ.txt` |

**Code rollback:** `2c1dadaf` or tag `HLM_REAL_CHART_SYNC_FIX_READY` (pre-chart-sync deploy tree).  
**Candidate rollback tag:** `HLM_LONG_EXIT_ORDER_CLEANUP_READY`.

---

## 4. Deployed code delta vs `2c1dadaf`

- Chart sync: entry exec root + session `order_map` merge; hedge amend confirmed sync + `save_preview`; partial TP delayed bind/reconcile.
- Long exit: `process_long_exit_order_cleanup_tick`, orphan opening-hedge cancel (incl. unmapped re-hedge), `SHORT_WITHOUT_LONG` no longer blocks cancel when full exit evidenced.

---

## 5. Environment preserved

Drop-ins unchanged (`~/.config/systemd/user/dashboard.service.d/`).

Verified on MainPID **3550554** (post restart):

- `HLM_EXECUTION_TRACE_MODE=FULL`
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`
- `HLM_TRADE_COORDINATOR_SHADOW=1`
- `HLM_LIVE_REAL_WRITES=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_HEDGE_EXECUTION_ENABLED=1` (+ existing REAL / re-hedge / partial TP / close-rest flags)
- `POOLS_OB_DELTA_BOT_ROOT` / `HLM_CANONICAL_POOLS_ROOT` unchanged

---

## 6. Post-deployment verification

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| Git HEAD (runtime tree) | **`95321828`** |
| `/api/health` (:3000) | **200** healthy |
| Exchange post-restart | **0/0**, **0** orders, `preflight_ok: true` |
| Startup exchange writes | **0** (journal scan: no place/cancel/trading-stop submits in first 2 min) |
| Worker | **online**; WS **connected** + **authenticated** |
| `last_execution_fault` | **none** |

Post env: `files/post_deploy_mainpid_environ.txt`

---

## Operator

REAL manual test may proceed. Expect: locked entry line at confirmed fill; hedge label after confirmed native amend; partial TP ACTIVE after delayed bind; on confirmed full long exit, orphan opening hedges (e.g. re-hedge) cancelled without resubmitting protective logic when short exposure remains.