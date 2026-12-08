# HLM_HEDGE_GENERATION_FIX_DEPLOYED_TEST_READY

**Deploy time:** 2026-12-08 ~13:30 UTC+3  
**Candidate:** `a2c1f925` — hedge WS fill no longer gated by `entry_order_link_generation`  
**Previous production runtime:** `ae71cd88` (MainPID **3577283**)  
**New MainPID:** **3586339**

No REAL orders submitted during deploy. Session disk not mutated by deploy/restart.

---

## 1. Regression gate

| Run | Environment | Result |
|-----|-------------|--------|
| Canonical bundle `hlm_run_regression_bundle.sh` | `-u HLM_TRADE_COORDINATOR_ENFORCEMENT` | **423 passed**, 13 deselected (`files/regression_bundle.txt`) |

| Enforcement ON slice | Modules | Result |
|----------------------|---------|--------|
| REAL-shaped hedge gen fix | `test_hlm_worker_hedge_entry_link_generation_v1.py` | **2 passed** (TG2, entry g37, bound hedge 500/250, TP 125, re-hedge 125) |
| Delayed prior-trade hedge | `test_hlm_worker_trade_generation_reset_v1.py` | **1 passed** |

---

## 2. Exchange + session pre/post

| Check | Pre | Post |
|-------|-----|------|
| Long / short | **0 / 0** | **0 / 0** |
| Open orders | **0** | **0** |
| `real_session_active` (disk) | **false** | **false** |
| `preflight_ok` | **true** | **true** |
| Worker WS | connected + authenticated | connected + authenticated |

Snapshots: `files/exchange_readonly_snapshot_pre.json`, `files/exchange_readonly_snapshot_post.json`

---

## 3. Backup + rollback

| Artifact | Location |
|----------|----------|
| State backup | `files/state_backup/` |
| SHA256 | `files/sha/backup_sha256.json` |
| Systemd drop-ins | `files/systemd_dropins/` |
| Pre/post MainPID + env | `files/pre_deploy_*`, `files/post_deploy_*` |

**Code rollback:** `ae71cd88` or tag `HLM_PREPARE_MARKET_LIMIT_FIX_DEPLOYED_TEST_READY`.  
**Forward-fix tag:** `HLM_HEDGE_GENERATION_FIX_DEPLOYED_TEST_READY`.

---

## 4. Deployed code delta vs `ae71cd88`

- Worker `_try_apply`: `entry_order_link_generation` check scoped to `MAIN_LONG_OPEN` only.
- `HEDGE_OPEN_50`: accept bound session hedge `order_id`; reject unbound / delayed prior-trade fills on elevated trade/entry generation without changing flat reconcile.

---

## 5. Environment preserved (post MainPID)

- `HLM_EXECUTION_TRACE_MODE=FULL` (+ trace queue/retention drop-ins)
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1` / `HLM_TRADE_COORDINATOR_SHADOW=1`
- `HLM_LIVE_REAL_WRITES=1` / `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_HEDGE_EXECUTION_ENABLED=1` (+ partial TP / close-rest / re-hedge native amend)
- `POOLS_OB_DELTA_BOT_ROOT` / pool batch drop-ins unchanged

See `files/post_deploy_mainpid_environ.txt`.

---

## 6. Post-deployment verification

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| MainPID ↔ :3000 listener | **3586339** match |
| Startup exchange writes (journal since restart) | **none** (grep) |
| Worker | **online**; WS **connected** + **authenticated** |