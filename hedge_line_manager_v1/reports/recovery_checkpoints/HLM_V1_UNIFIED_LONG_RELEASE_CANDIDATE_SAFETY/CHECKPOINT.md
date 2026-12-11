# HLM V1 — Unified LONG release candidate safety verification

**Status:** `HLM_V1_UNIFIED_LONG_RELEASE_CANDIDATE_SAFETY_PARTIAL`  
**Branch:** `feature/hlm-unified-direction-integration-v1`  
**Base:** `f3d46378` (coordinator regression closure)  
**Verified HEAD:** *(commit after push)*  

**0 REAL exchange writes.** No production deploy/restart.

---

## A. Enforcement-on configuration

- Legacy **102** reference suites: `apply_hlm_test_isolation` pins `HLM_TRADE_COORDINATOR_ENFORCEMENT=0` (unchanged).
- Production-style modules explicitly set enforcement **on** after isolation: `test_hlm_p6_ws6b_trace_driven_verification_v1.py` (`env` fixture line 88), `test_hlm_trade_coordinator_p5_enforcement_v1.py`, `test_hlm_separation_p6e_complete_trade_lifecycle_v1.py`, etc.
- Audit: `test_hlm_unified_long_release_candidate_safety_v1.py::test_legacy_isolation_pins_coordinator_enforcement_off`

## B. Coordinator-enforced LONG lifecycle

- **P6-WS-6B** full trace suite: **11 passed** with parent `HLM_TRADE_COORDINATOR_ENFORCEMENT=1` (includes entry, initial TP, native amend accept, overlay restore).
- **P6E harness** (`test_hlm_separation_p6e_complete_trade_lifecycle_v1.py`): **health timeout** in this environment (harness did not reach `/api/health` e2e=hlm_p6e_lifecycle within fixture window). Not a functional coordinator regression in mocked ws6b path.

## C. P0 REAL prepare independence

- **8/8 passed** after fixture-only fixes: `POOLS_OB_DELTA_BOT_ROOT`, private WS readiness stub **only** on `live_start` paths (prepare remains non-writing; readiness not required for prepare).

## D. S9 lifecycle

- `test_hlm_unified_long_release_candidate_s9_v1.py::test_s9_long_flat_short_hedge_exit_reconciliation_canonical` — **PASS** with enforcement on; `main_state=S9_EXIT_RECONCILIATION`; opening hedge actions not in allowed set.

## E/F. Browser

- **P6D Playwright harness:** `ERR_MODULE_NOT_FOUND` (playwright dependency unavailable in this runner). **In-process** hedge amend exchange reject: `test_i_hedge_amend_exchange_reject_restores_confirmed_price` **PASS** (valid identity, `e2e_rejected` amend log, confirmed trigger `0.04600` unchanged). Timeline: `scenario5b_hedge_amend_exchange_reject.json`.

## G. SHORT REAL START

- Unchanged (`SHORT_PRIMARY_NOT_IMPLEMENTED`); covered by existing SHORT suites on branch.

## Recovery tag

`recovery-hlm-unified-long-release-candidate-safety-20261211T1930Z` → verified commit.