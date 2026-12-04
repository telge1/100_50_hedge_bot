# HLM P1HFL-F1 — stale regression test fault cleanup

**Status:** `HLM_P1HLFF1_STALE_TEST_FAULT_CLEAN_READY`  
**Production deploy base:** P1HFL-F (`a9c7e3ca` / code `1a220af5`)

---

## 1. Proof — `RuntimeError: boom` is pytest-only

| Field | Production `status.json` (before) | P1HFL-D test |
|-------|-----------------------------------|--------------|
| `stage` | `process_p1hfg_tick` | `record_worker_execution_fault(..., stage="process_p1hfg_tick")` via `process_real_worker_tick` |
| `error_type` | `RuntimeError` | `raise RuntimeError("boom")` monkeypatched on `process_p1hfg_tick` |
| `message` | `boom` | literal in `test_execution_fault_recorded_on_p1hfg_crash` |

**Source:** `dashboard/research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py` (`test_execution_fault_recorded_on_p1hfg_crash`).

No other production code path emits this exact triple. Leak cause: `save_worker_status` did not call `assert_hlm_state_write_allowed` (unlike other HLM stores); pytest run wrote production `hlm_worker/status.json` before the guard existed.

---

## 2. Impact — display vs execution gates

| Surface | Blocked by stale fault? |
|---------|-------------------------|
| `GET /api/research/hlm/worker/status` / monitor script | Shows `setup_state.*.hlm_execution_status: FAULT` |
| REAL START (`live_start` / entry arming) | **No** code gate on worker `execution_fault` |
| Hedge dispatch (`process_p1hfg_tick` / autonomous reconcile) | **No** gate on persisted `FAULT` flag |
| Session files / audit JSONL | Unchanged; no `execution_fault` audit at `14:59:31Z` in JSONL |

**Conclusion:** Operator visibility only; exchange/session state was already idle. Stale fault could mislead before REAL START.

---

## 3. Preflight before cleanup (read-only)

- Positions **flat**, orders **0**, sessions inactive, `order_map` empty, symbol guard `{}`
- Snapshot: `recovery_checkpoints/HLM_P1HFLF1_STALE_TEST_FAULT_20261204/`

---

## 4. Surgical cleanup (no restart)

- Backup: `status_before.json` → `clear_stale_p1hfld_regression_test_fault` → `status_after.json`
- Cleared **only** matching test signature on `hlm-dogeusdt-baee881d-live`
- `last_execution_fault` removed when same signature; terminal histories / session JSON **not** touched

Post-cleanup monitor: **no** `execution_fault` section in `hlm_p1hfl_live_hedge_audit_monitor.sh`

---

## 5. Test hardening

- `save_worker_status` → `assert_hlm_state_write_allowed` (pytest cannot write prod `status.json`)
- `is_p1hfld_regression_test_fault` / `clear_stale_p1hfld_regression_test_fault` for safe operator cleanup
- `test_hlm_p1hflf1_stale_test_fault_v1.py` + stricter P1HFL-D execution_fault isolation asserts

---

## 6. Regression

```bash
cd dashboard && PYTHONPATH=research_charts:.. HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  python3 -m pytest research_charts/tests/test_hlm_p1hflf1_stale_test_fault_v1.py \
  research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py -q
```