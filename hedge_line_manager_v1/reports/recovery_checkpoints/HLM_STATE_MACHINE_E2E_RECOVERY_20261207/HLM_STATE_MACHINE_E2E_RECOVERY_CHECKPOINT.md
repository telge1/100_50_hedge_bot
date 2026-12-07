# HLM State Machine E2E — Recovery Checkpoint

**Target:** `HLM_STATE_MACHINE_E2E_RECOVERY_CHECKPOINT_SECURED`  
**Branch:** `feature/hlm-state-machine-p6`  
**Parent commit (pre-change):** see `pre_commit_parent.txt` (`826c2b84` — Blocker Fix 05)  
**Recovery tag:** `stable-hlm-state-machine-e2e-verified-20261207` → final commit SHA (recorded in `post_commit_head.txt` after push)

## Scope of this checkpoint

| Area | Changed? |
|------|----------|
| Production `research_charts/*.py` (non-test) | **No** |
| Final E2E test harness | **Yes** — steps 11–13 |
| Acceptance / recovery reports | **Yes** |

## Verification recorded in this folder

| Artifact | Result |
|----------|--------|
| `regression_bundle.txt` | **392 passed**, 13 deselected |
| `final_e2e.txt` | **1 passed** — `test_hlm_final_e2e_functional_acceptance_enforcement_on` (steps 1–13) |
| `commit_scope.txt` | Test + reports only |

Bundle command:

```bash
hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh <ROOT> <label> regression_bundle.txt
```

Final E2E:

```bash
cd dashboard && PYTHONPATH=research_charts:.. python -m pytest research_charts/tests/test_hlm_final_e2e_functional_acceptance_v1.py -q
```

## E2E functional acceptance

**Status:** `HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_PASS`  
**Detail:** `hedge_line_manager_v1/reports/HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_PASS.md`

Steps 1–13 PASS under `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`, fake OM, mock execution — **not** live Bybit.

## Transparent test limitations (do not treat as REAL verification)

1. **Worker ledger seeded for long entry** — Step 3 uses reconcile-only WS inject; step 11 enqueues the same entry fill on the productive worker queue so ledger-backed long close can run without altering step 3 PASS criteria.

2. **Scenario B ledger / OM discrepancy** — Scenario B mutates the shared worker ledger; scenario A restores session + OM but not ledger. Final short close quantity follows worker `accounting.short_qty` after scenario A, which may differ from `om._short_qty`.

3. **Temporary flat-reconcile gating** — Global test fixture disables `needs_flat_position_lifecycle_reconcile` for steps 1–10; step 12 explicitly restores the real function via `unittest.mock.patch` for the flat lifecycle call only.

4. **13 deselected tests** — Regression bundle excludes `test_selected_pytest_modules` and `browser_e2e` via pytest `-k` filter (405 collected → 392 run).

5. **S10 after flat release** — Flat reconcile terminalizes hedge lifecycle; harness sets `setup_completed` to exercise retained `S10_COMPLETED` central rules. This is state-machine acceptance in test isolation, not deployed runtime proof.

## Recovery procedure

```bash
git fetch origin feature/hlm-state-machine-p6
git checkout stable-hlm-state-machine-e2e-verified-20261207
# or: git checkout <final_sha>
bash hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh . recovery-verify regression_bundle.txt
cd dashboard && PYTHONPATH=research_charts:.. python -m pytest research_charts/tests/test_hlm_final_e2e_functional_acceptance_v1.py -q
```

No deployment, restart, or exchange writes required for recovery verification.