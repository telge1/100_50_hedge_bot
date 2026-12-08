# HLM_PRE_ENTRY_ACCOUNTING_FIX_DEPLOYED_TEST_READY

**Deploy time:** 2026-12-08 ~12:40 CET  
**Candidate:** `2e5fdf54` — pre-entry stale ledger retire + canonical session identity handoff  
**Previous production runtime:** `51191015` (MainPID **3560111**)  
**New MainPID:** see `files/post_deploy_mainpid.txt`

No REAL orders submitted during deploy. Session `pending_intent` not mutated by deploy/restart.

---

## 1. Regression + E2E (enforcement preserved in production)

| Run | Environment | Result |
|-----|-------------|--------|
| Canonical bundle `hlm_run_regression_bundle.sh` | `-u HLM_TRADE_COORDINATOR_ENFORCEMENT` | **420 passed**, 13 deselected (`files/regression_bundle.txt`) |
| E2E acceptance slice | `HLM_TRADE_COORDINATOR_ENFORCEMENT=1` | **11 passed** (`test_hlm_final_e2e_functional_acceptance_v1`, `test_hlm_p6_integrated_state_machine_e2e_v1`, pre-entry + trade-gen modules) |
| Stale ledger 1000/250 → 500/0 + hedge | enforce **ON** (isolated) | **PASS** (pre-deploy verification) |

### 18 pre-existing enforce-ON unit failures (baseline `51191015` = candidate `2e5fdf54`)

**Classification: outdated test fixtures / coordinator harness gaps — not production safety regressions.**

Evidence: identical **18 failed / 4 passed** on the 22-test enforce-ON slice at both commits; failures are mock-path tests where `process_p1hfg_tick` / worker dispatch returns `hedge_events: []` or `coordinator_denied` because **session `accounting` / central state is not seeded** like production `execute_start` + WS fill paths. Production enforcement remains **ON** (`HLM_TRADE_COORDINATOR_ENFORCEMENT=1`); functional E2E and P6 state-machine suites **pass with enforcement ON**.

| # | Test | Typical failure mode |
|---|------|----------------------|
| 1 | `test_hlm_p1hfg_initial_hedge_partial_tp_v1::test_full_lifecycle_hedge_then_tp` | Hedge submit mock not invoked under enforce-ON coordinator gate |
| 2 | `test_hlm_p1hegf_entry_cancel_lifecycle_v1::test_g_three_entry_cancel_cycles_without_manual_cleanup` | Lifecycle coordinator/session fixture drift |
| 3 | `test_hlm_p1hegl_create_fast_path_e2e_v1::test_three_cycle_start_fast_path` | Fast-path start assertions vs enforce-ON gate |
| 4–8 | `test_hlm_p1hfld_real_hedge_dispatch_v1` (5 tests) | `hedge_events` empty / `actual_exchange_writes: 0` — WS priority path not authorized in minimal session doc |
| 9–10 | `test_hlm_verified_hedge_create_path_restored_v1` (2) | Same dispatch/coordinator fixture gap |
| 11 | `test_hlm_partial_tp_native_amend_v1::test_native_partial_tp_amend_confirms` | TP amend mock path under enforcement |
| 12 | `test_hlm_automatic_close_rest_v1::test_partial_tp_fill_creates_one_close_rest` | Close-rest gate + partial TP fixture |
| 13–14 | `test_hlm_close_rest_offset_v1` (2) | Close-rest offset mocks |
| 15 | `test_hlm_hedge_cancel_position_confirmation_v1::test_native_amend_path_unchanged_submit_still_called` | Cancel/amend coordinator interaction |
| 16–18 | `test_hlm_dynamic_rehedge_v1` (3) | Re-hedge / qty amend expectations vs coordinator state |

**Not classified as safety-critical blockers** for this deploy (no change vs `51191015`, production E2E green with enforcement ON).

---

## 2. Exchange + session preflight

| Check | Pre | Post |
|-------|-----|------|
| Long / short | **0 / 0** | **0 / 0** |
| Open orders | **0** | **0** |
| `real_session_active` (disk) | **false** | **false** |
| `entry_submit_status` | **ENTRY_POSITION_FLAT_RECONCILED** | **ENTRY_POSITION_FLAT_RECONCILED** |
| `trade_generation` | **2** | **2** |
| Worker ledger | **0 / 0** | **0 / 0** |
| `preflight_ok` | **true** | **true** |

Snapshots: `files/exchange_readonly_snapshot_pre.json`, `files/exchange_readonly_snapshot_post.json`

---

## 3. Backup + rollback

| Artifact | Location |
|----------|----------|
| State backup | `files/state_backup/` |
| SHA256 | `files/sha/backup_sha256.json` |
| Systemd drop-ins | `files/systemd_dropins/` |
| Pre/post MainPID + env | `files/pre_deploy_*`, `files/post_deploy_*` |

**Code rollback:** `51191015` or tag `HLM_WORKER_TRADE_GENERATION_RESET_FIX_DEPLOYED_TEST_READY`.  
**Forward-fix tag:** `HLM_PRE_ENTRY_ACCOUNTING_FIX_DEPLOYED_TEST_READY`.

---

## 4. Deployed code delta vs `51191015`

- `reconcile_stale_worker_accounting_before_new_entry` before first entry write on flat book.
- `_merge_pre_entry_session_identity` — canonical `symbol` / `live_setup_id` from `HlmLiveRealSession`; `session_identity_mismatch` if disk disagrees.

---

## 5. Environment preserved (post MainPID)

- `HLM_EXECUTION_TRACE_MODE=FULL`
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`
- `HLM_TRADE_COORDINATOR_SHADOW=1`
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
| MainPID ↔ :3000 listener | **match** |
| Startup exchange writes (journal since restart) | **0** matching lines |
| Worker WS | **connected** + **authenticated** |
| `last_execution_fault` | **none** |

---

## Operator

REAL manual test: after flat session, worker ledger must be **0/0** **before** new `live/start` entry submit; market fill **500** → **500/0**; automatic hedge stop **250** with coordinator enforcement **ON** (not `hedge_target_satisfied` from stale ledger).