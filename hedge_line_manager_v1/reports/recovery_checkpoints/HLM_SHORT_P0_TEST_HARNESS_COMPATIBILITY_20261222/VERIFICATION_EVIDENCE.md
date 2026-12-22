# SHORT_P0_TEST_HARNESS_COMPATIBILITY — Verification Evidence (QA_PENDING)

| Field | Value |
|---|---|
| Classification | QA_PENDING — awaiting independent verification by SHORT analysis agent. NOT DEV_VERIFIED. |
| Worktree / branch | `/home/telgenbuescher/git_worktrees/hlm-v2-short-primary-dev` / `feature/hlm-v2-short-primary-dev` |
| Baseline | `1ad594282a0a242207260e17973415da3e9e4255` |
| Preflight | BLOCKED without override; PASS (Exit 0) with operator-approved inline override `SHORT_P0_TEST_HARNESS_COMPATIBILITY_OPERATOR_APPROVED` (SHORT worktree only, this assignment only; not persisted) |
| Pre-change recovery tag | `recovery-pre-short-p0-test-harness-compat-1ad59428-20261222T0909Z` pushed, peeled target verified = baseline |
| Scope file | `assignment_scope.v1` (baseline 1ad59428; permit: the two SHORT test files + this evidence dir) |

## Baseline failures (before fix)
- Lifecycle suite: 3 failed / 10 passed — `AttributeError: hlm_live_conditional_prepare_v1 has no attribute fetch_live_price_snapshot` (interface removed by commit 84ab75a0).
- Parity suite: collection ImportError `CONFIRMED_ACTIVE` from `hlm_central_state_snapshot_v1` (canonical: `hlm.positions.constants`).
- One further parity test (`test_short_full_hedge_restored_cancels_obsolete_partial_tp`) was masked by the collection error and failed after the import fix: fixture lacked exchange-confirmed re-hedge evidence required by the current productive contract (`_hedge_cycle_established` + `rehedge_exchange_fill_confirmed` in `src/hlm/core/state_machine/snapshot_derive.py`; plan returned `pending_count=0`).

## Candidate changes (test files only, no production code)
1. Parity suite: `CONFIRMED_ACTIVE` import → `hlm.positions.constants`.
2. Removed 4 dead `fetch_live_price_snapshot` patches on `hlm_live_conditional_prepare_v1` (3 lifecycle tests + `test_e2e_short_tp_then_rehedge_accounting` in parity suite; the latter operator-approved separately). Removed production function NOT reintroduced. No assertions changed.
3. Operator-approved fixture amendment in `test_short_full_hedge_restored_cancels_obsolete_partial_tp` only: `hedge_cum_filled_qty="200"` and order_map re_hedge_50 entry with `exchange_status="Filled"` — matching the productive lifecycle/accounting evidence contract. Assertion `pt_calls == ["pt-1"]` unchanged.

## Final results (candidate, `PYTHONPATH=src:dashboard pytest -q -p no:cacheprovider`)
- All 6 SHORT suites: **55 passed, 0 failed** (Exit 0).
- V2 Direction Foundation + Strategy Parity (`tests/hlm_v2/test_direction_foundation.py`, `test_strategy_direction_parity.py`): **37 passed**.
- LONG chain (`tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py`): 1 failed — pre-existing by construction (candidate diff touches no production or LONG code; failure in close-rest amend qty-confirm path). No new LONG regression introduced by this candidate. Numeric P0 LONG baseline not present in repo — limitation recorded.
- SHORT-REAL block tests (`test_short_real_start_still_blocked*`, `test_scenario_h_short_real_start_blocked`) passed within the 55. No REAL activation, no exchange writes, no deployment.

## Handover
QA_PENDING candidate on branch `feature/hlm-v2-short-primary-dev` for independent verification by the SHORT analysis agent. DEV_VERIFIED only after that independent verification. No merge, no `hlm-v2` change.
