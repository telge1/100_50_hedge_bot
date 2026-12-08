# HLM_WORKER_TRADE_GENERATION_RESET_FIX_DEPLOYED_TEST_READY

**Deploy time:** 2026-12-08 ~12:00 CET  
**Candidate:** `51191015` — worker ledger retire on flat reconcile + `trade_generation` bump  
**Previous production runtime:** `95321828` (MainPID **3550554**)  
**New MainPID:** **3560111**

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

Disk already flat before deploy; **no blind ledger reset** on restart.

---

## 2. Fix safeguards (code + regression)

| Safeguard | Evidence |
|-----------|----------|
| Retire only when flat / inactive | `worker_accounting_safe_to_retire()` + `retire_worker_trade_for_completed_session()` skip when not safe; flat path calls retire only after `ENTRY_POSITION_FLAT_RECONCILED` release |
| `trade_generation` bump on flat | `_apply_flat_session_release` increments generation and discards stale `pending_intent` |
| Delayed prior-generation WS | Worker `_try_apply`: `stale_entry_link_generation` / `stale_trade_generation`; bridge tick runs `ensure_worker_accounting_matches_session` |
| Two-trade regression | `test_hlm_worker_trade_generation_reset_v1.py` |

| Run | Result |
|-----|--------|
| Bundle `hlm_run_regression_bundle.sh` @ `51191015` | **417 passed**, 13 deselected |
| Log | `files/regression_bundle.txt` |

---

## 3. Backup + rollback

| Artifact | Location |
|----------|----------|
| State backup | `files/state_backup/` (`real_exec`, `status`, `hlm_symbol_setups`) |
| SHA256 | `files/sha/backup_sha256.json` |
| Systemd drop-ins | `files/systemd_dropins/` |
| Pre MainPID / env | `files/pre_deploy_mainpid.txt`, `pre_deploy_mainpid_environ.txt` |

**Code rollback:** `95321828` or tag `HLM_CHART_SYNC_LONG_EXIT_CLEANUP_DEPLOYED_TEST_READY` (immediate prior production).  
**Forward-fix tag:** `HLM_WORKER_TRADE_GENERATION_RESET_FIX_READY`.  
**Prior checkpoint preserved:** `HLM_CHART_SYNC_LONG_EXIT_CLEANUP_DEPLOY_20261208/`.

---

## 4. Deployed code delta vs `95321828`

- Flat reconcile: bump `trade_generation`, discard pending intent, `retire_worker_trade_for_completed_session`.
- Worker: persist `trade_generation` on ledger, `retire_setup_trade_state`, stale WS guards, phantom-short correction, tick-level accounting match.

---

## 5. Environment preserved

Drop-ins unchanged (`~/.config/systemd/user/dashboard.service.d/`).

Verified on MainPID **3560111** (post restart):

- `HLM_EXECUTION_TRACE_MODE=FULL`
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`
- `HLM_TRADE_COORDINATOR_SHADOW=1`
- `HLM_LIVE_REAL_WRITES=1` / `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_HEDGE_EXECUTION_ENABLED=1` (+ partial TP / close-rest / re-hedge native amend flags)
- `POOLS_OB_DELTA_BOT_ROOT` / `HLM_CANONICAL_POOLS_ROOT` unchanged
- Pool batch / pane gzip drop-ins unchanged

Post env: `files/post_deploy_mainpid_environ.txt`

---

## 6. Post-deployment verification

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| Git HEAD (runtime tree) | **`51191015`** |
| `/api/health` (:3000) | **200** |
| MainPID ↔ :3000 listener | **match** |
| Exchange post-restart | **0/0**, **0** orders, `preflight_ok: true` |
| Startup exchange writes | **0** (journal: no order submit / trading-stop lines since restart) |
| Worker | **online**; WS **connected** + **authenticated** |
| `last_execution_fault` | **none** |

---

## Operator

REAL manual test may proceed. After a full trade cycle and authoritative flat reconcile, start a **second** trade on the **same** worker process: worker accounting must read **0/0** before the new entry fill; automatic hedge stop **250** must submit (not `hedge_target_satisfied` from stale short).