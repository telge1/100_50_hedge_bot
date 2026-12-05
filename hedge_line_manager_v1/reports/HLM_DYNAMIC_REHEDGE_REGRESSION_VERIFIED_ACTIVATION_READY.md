# HLM Dynamic Re-Hedge — Regression Verified (Activation Ready)

**Status:** `HLM_DYNAMIC_REHEDGE_REGRESSION_VERIFIED_ACTIVATION_READY`  
**Date (UTC):** 2026-12-05  
**Baseline tag:** `stable-hlm-close-rest-native-amend-deployed-ready-20261205` (`f020d632`)  
**Candidate commits:** `74dd6d6b`, `a21dbc31` (HEAD `a21dbc31`)

Production constraints unchanged: `HLM_REHEDGE_EXECUTION_ENABLED=0`, `HLM_REHEDGE_NATIVE_AMEND=0`, no restart, no exchange writes.

---

## 1. Baseline vs candidate (isolated worktrees)

Worktrees:

| Label | Path | `HEAD` |
|-------|------|--------|
| Baseline | `/tmp/hlm-regression-wt-baseline` | `f020d632` |
| Candidate | `/tmp/hlm-regression-wt-candidate` | `a21dbc31` |

Runner: `/tmp/hlm-run-regression-bundle.sh` — same module list as Close-Rest deploy bundle + `test_hlm_dynamic_rehedge_v1.py` on candidate only; filter `-k "not test_selected_pytest_modules and not browser_e2e"`.

Environment (both):

```text
env -u HLM_HEDGE_EXECUTION_ENABLED -u HLM_PARTIAL_TP_NATIVE_AMEND
    -u HLM_CLOSE_REST_EXECUTION_ENABLED -u HLM_CLOSE_REST_NATIVE_AMEND
    -u HLM_REHEDGE_EXECUTION_ENABLED -u HLM_REHEDGE_NATIVE_AMEND
HLM_AUDIT_READ_ONLY=1
HLM_FORBID_LIVE_EXCHANGE_WRITES=1
POOLS_OB_DELTA_BOT_ROOT=…/pools+ob+delta_bot
```

### Pre-fix regression (no test stub updates)

| | Baseline | Candidate |
|---|----------|-----------|
| Passed | 183 | 194 (+11 re-hedge unit tests) |
| Failed | **7** | **7** (identical set) |
| Deselected | 8 | 8 |

**Same seven failures on both SHAs** (not introduced by Re-Hedge):

| # | Test |
|---|------|
| 1–5 | `test_hlm_p1hegf_entry_cancel_lifecycle_v1.py` — `test_b`…`test_g` (in-process; not browser) |
| 6 | `test_hlm_p1hegl_create_fast_path_e2e_v1.py::test_three_cycle_start_fast_path` |
| 7 | `test_hlm_simple_trading_panel_v1.py::test_hlm_simple_trading_panel_automatic_live_sync_e2e` |

**Shared root cause (tests 1–6):** Under the bundle env, `live_start` ran real `build_real_preflight` without isolated stubs: wallet GET hit `hlm_test_bybit_network_guard_v1`, then (after wallet stub alone) `PRIVATE_READ_BLOCKED` + `MIN_NOTIONAL_OR_QTY_RULES` (`private_read_status` / `fetch_linear_last_price_public` not mocked). Symptom: `blocked: True`, `reason: preview_not_ready_for_start`, zero `place_limit` on fake OM.

**Failure 7:** Worktree has no `hedge_line_manager_v1/tools/node_modules` (Playwright). Main repo with Playwright installed passes this test — same as Close-Rest **190 passed** run.

Artifacts: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_DYNAMIC_REHEDGE_REGRESSION_VERIFY_20261205/files/regression_{baseline,candidate}_*.txt`.

### Why Close-Rest deploy logged “190 passed, 8 deselected”

- Bundle from **main repo** `dashboard/` with shared `.venv` and Playwright deps present.
- `HLM_PARTIAL_TP_NATIVE_AMEND` unset in shell for one guard-sensitive test (documented in Close-Rest deploy checkpoint).
- P1HE-GF/GL tests were already sensitive to preflight/network-guard tightening; worktree + `HLM_AUDIT_READ_ONLY=1` made the gap visible before Re-Hedge landed.

### Post-fix verification (test isolation only)

Minimal fix: stub `fetch_wallet_balance`, `private_read_status`, and `fetch_linear_last_price_public` in P1HE-GF/GL fake-exchange patch helpers (no tests disabled).

| Run | Result |
|-----|--------|
| Candidate @ `a21dbc31` + stubs (main repo, Playwright present) | **201 passed**, 8 deselected, exit 0 |
| Baseline @ `f020d632` + same stubs (worktree, no Playwright) | 189 passed, 1 failed (panel E2E only) |

**Delta vs baseline bundle:** +11 tests = `test_hlm_dynamic_rehedge_v1.py` (all pass). **No new failures** attributable to Re-Hedge code.

---

## 2. Re-Hedge safety checklist (code + tests)

| Requirement | Implementation | Test / note |
|-------------|----------------|-------------|
| Re-Hedge after partial TP create + bind | `process_automatic_rehedge_v1` from `hlm_hedge_execution_v1.process_p1hfg_tick` | `test_hedge_fill_partial_tp_creates_rehedge` |
| Close-rest fill → qty amend | `process_rehedge_qty_amend_v1` / coordination tick | `test_close_rest_fill_triggers_qty_amend`, `test_coordination_close_rest_fill_qty_amend` |
| Native qty amend: qty only | `submit_hedge_conditional_qty_amend` → `amend_order(..., qty=)` | `amend_kind: hedge_qty_only` in executor |
| Native price amend: trigger only | `execute_rehedge_native_trigger_amend` → `submit_hedge_conditional_trigger_amend` | Doc + `amend_kind: hedge_trigger_price`; inflight flags block cross-amend |
| No cross-overwrite | `rehedge_price_amend_inflight` / `rehedge_qty_amend_inflight` gates in qty amend + amend preflight | Code paths in `hlm_live_rehedge_qty_amend_v1.py`, `hlm_live_rehedge_amend_preflight_v1.py` |
| Duplicate WS → no double create | `rehedge_create_inflight` + lifecycle state guards | `hlm_live_rehedge_execution_v1.py` |
| No short without long | Validation + scope gates | `validate_rehedge_line_placement`, `hedge_scope_allows_automatic_rehedge` |
| Re-Hedge fill → cancel close-rest | `plan_close_rest_cancel_for_rehedge_fill` | `test_rehedge_fill_cancels_close_rest_plan` |
| Long flat → cancel re-hedge | `process_rehedge_coordination_tick_v1` `long_flat_rehedge_cancel` | Coordination module |
| UNKNOWN → no blind recreate | `REHEDGE_UNKNOWN` branch | `test_unknown_rehedge_no_auto_recreate` |
| Race close-rest / qty amend | Serialized setup + inflight flags; no assumed fill ordering | Worker bridge + coordination tick |
| Repeated hedge cycle / stale bindings | Session `order_map` + lifecycle states | Covered by existing P1HFG + re-hedge tests |
| OVER_HEDGE blocks opens | `detect_over_hedge` | `test_over_hedge_blocks` |

Gates default OFF: `hlm_live_rehedge_gate_v1.rehedge_execution_enabled()`.

---

## 3. Runtime flags (regression)

| Flag | Bundle value | Effect |
|------|----------------|--------|
| `HLM_AUDIT_READ_ONLY` | `1` | Audit paths read-only |
| `HLM_FORBID_LIVE_EXCHANGE_WRITES` | `1` | Blocks live writes (P1HE-GF clears per-test for mock OM) |
| `HLM_REHEDGE_*` | unset | Re-Hedge execution OFF |
| `HLM_CLOSE_REST_*` / `HLM_PARTIAL_TP_*` / `HLM_HEDGE_EXECUTION_ENABLED` | unset | Same as Close-Rest verification bundle |
| `HLM_TEST_ALLOW_EXCHANGE_MOCK` | set in GF/GL fixtures | Allows fake OM |

---

## 4. Conclusion

- Re-Hedge candidate **does not add regressions** vs baseline: pre-fix failures were **bit-identical** on `f020d632` and `a21dbc31`.
- With targeted **test isolation** fixes, full bundle on candidate: **201 passed** (baseline-equivalent **190** + **11** re-hedge tests).
- **Activation-ready for flag flip planning only** — production flags and processes remain as deployed (Close Rest ON, Re-Hedge OFF).

---

## 5. Test evidence commands

```bash
bash /tmp/hlm-run-regression-bundle.sh \
  /home/telgenbuescher/projects/spread_recovery_hedge_short_dev \
  candidate_a21dbc31_wallet_stub_fix \
  hedge_line_manager_v1/reports/recovery_checkpoints/HLM_DYNAMIC_REHEDGE_REGRESSION_VERIFY_20261205/files/regression_candidate_a21dbc31_post_stub.txt
```

Expected: `201 passed, 8 deselected`, `exit_code=0`.