# HLM_V2_TG53_STARTUP_AUTHORITY_TEST_ISOLATION_FIX — QA_PENDING

- **Marker:** `HLM_V2_TG53_STARTUP_AUTHORITY_TEST_ISOLATION_FIX_QA_PENDING`
- **Mode:** CONTROLLED / DEV_ONLY / APPROVED_TEST_ISOLATION_CORRECTION
- **Protocols:** Global **V1.0.2** · HLM Master **V5**
- **Parent QA:** `11_TG53_WORKER_STARTUP_AUTHORITY_LIFETIME_INDEPENDENT_QA.md` (runtime PASS, resilience BLOCKED)
- **Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg53-worker-startup-authority-lifetime-wt-20261223` (uncommitted)
- **Runtime modules:** **unchanged** in this assignment (Plan B bridge/engine diffs preserved from prior step)

## Change (test only)

| File | Diff |
|------|------|
| `tests/hlm_v2/test_real_failure_recovery_resilience.py` | `resilience_env`: `_STARTUP_AUTHORITY_GENERATIONS.clear()` at setup + teardown (same pattern as `test_worker_startup_authority_v1.py`) |

No assertion weakening, skips, or production runtime resets.

## Plan A integrity

| Check | Value |
|-------|--------|
| File `hlm_hedge_manager_v1.js` SHA256 (working tree) | `5e30435563884d05e82ab33a6487ebdb42f91c8639d337922a26d815d8d2da97` |
| Expected @ `d2ef4c96` | `5e30435563884d05e82ab33a6487ebdb42f91c8639d337922a26d815d8d2da97` ✓ |
| Git blob id `git rev-parse d2ef4c96:…/hlm_hedge_manager_v1.js` | `d5d5c44ca3b7a5f36abf82f7af2757040a2a313f` (Git object hash — **not** file SHA256; QA `11_` used blob id label) |

## Test results (after isolation fix)

```text
pytest tests/hlm_v2/test_real_failure_recovery_resilience.py
  → 14 passed, 1 failed (vorbestehend: test_duplicate_and_out_of_order_websocket_events @ Baseline d2ef4c96)

pytest test_hlm_tg53_worker_startup_authority_lifetime_v1.py
  + test_worker_startup_authority_v1.py
  + test_hlm_central_post_fill_reconcile_v1.py
  + test_hlm_worker_startup_authority_diagnostics_jsonl_v1.py
  → all passed (combined battery)
```

The three QA-blocked resilience cases (`test_failed_session_persistence_aborts…`, `test_worker_recreation_with_stale_disk_snapshot…`, `test_protective_priority_hedge_dispatches…`) are **green** in the full-file run.

## Lifecycle safety (no runtime change)

Independent QA `11_` same-TG retirement analysis unchanged: stale owner + revision mismatch still forces REST before re-mark; lifetime tests `test_retire_clears_engine_field_and_owner_mismatch`, `test_trade_generation_change_no_seed`, `test_process_restart_clears_owner` remain green — no concealed regression from fixture-only fix.

## Gate

Await independent re-verification of resilience full-file run + combined suites before commit.

**STOP** — no commit, deploy, restart, or exchange writes.