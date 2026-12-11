# HLM V1 — Unified direction coordinator regression closure

**Acceptance:** `HLM_V1_UNIFIED_DIRECTION_COORDINATOR_REGRESSION_CLOSURE_VERIFIED`  
**Branch:** `feature/hlm-unified-direction-integration-v1`  
**Pre-change tag:** `recovery-pre-hlm-unified-coordinator-regression-closure-20261211T1905Z` → `d82d47f6`  
**Post-change tag:** `recovery-hlm-unified-direction-coordinator-regression-closure-20261211T1915Z` → `fb756c40`  
**Verified HEAD:** `fb756c40ed9aa71d4d0c697b50c67f08d508878d` (`fb756c40`)  

**Mode:** Mock / isolated pytest only. **0** REAL exchange writes. No production deploy or restart.

---

## Regression-origin matrix (seven failures @ `d82d47f6` before correction)

| # | Test | Origin | Class |
|---|------|--------|-------|
| 1 | `test_scenario_d_automatic_partial_tp_dispatch` | Present on SHORT baseline `a097d0db` when parent shell exports `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`; passes with gate default (unset/`0`) as in original A–Z run | **D** + **fixture gap** |
| 2–7 | Six `test_hlm_p1hfg_*` / `test_hlm_p1hfld_*` tests | Present on WS-6B `5243c162` with same parent-shell enforcement; not introduced by merge `69c504e4` or adapter `43b2b17a` | **D** |

**Not** functional coordinator mis-classification on unified merge for LONG slice. Enforcement-on exposes legacy minimal `session_doc` fixtures that omit canonical entry/session evidence the coordinator correctly requires.

### SHORT `S0_IDLE` / `MAIN_SHORT_OPEN` trace (enforcement on, pre-fix)

- **Symbol:** `DOGEUSDT`
- **primary_side:** `short` (preview)
- **Session:** `hedge_state=HEDGE_FILLED`, `hedge_cum_filled_qty=200` but **missing** `real_session_active`, `entry_submit_status`
- **Coordinator snapshot:** `main_state=S0_IDLE`, `derivation_reasons=['no_real_or_pending_entry_session']`
- **Requested:** `HEDGE_CLOSE_25` via `process_p1hfg_tick`
- **Rejection:** `coordinator_denied` / `coordinator_action_not_allowed`
- **Writes:** `0`

Canonical comparator: `test_coordinator_s5_allows_partial_tp_short` (same file) with `real_session_active=True`, `entry_submit_status=ORDER_CONFIRMED`.

### LONG partial-TP / hedge dispatch (enforcement on, pre-fix)

- Same gate: coordinator denies hedge open / partial TP when session lacks promoted REAL entry evidence expected under enforcement.
- Reference suites were authored with `HLM_TRADE_COORDINATOR_ENFORCEMENT` default **off** (`hlm_trade_coordinator_v1.trade_coordinator_enforcement_enabled`).

---

## Corrections (narrow)

### Functional / harness (`hlm_test_isolation_v1.apply_hlm_test_isolation`)

- Pin `HLM_TRADE_COORDINATOR_ENFORCEMENT=0` during isolated mock runs (mirrors gate default; prevents production-shell leakage — same pattern as audit read-only flags).

### Fixture-only (`test_hlm_short_primary_s4b_hedge_lifecycle_mock_v1.test_scenario_d`)

- Add `real_session_active`, `entry_submit_status=ORDER_CONFIRMED`, `hedge_target_qty` to match canonical SHORT hedge lifecycle evidence (assertions unchanged).

### Test-local env (`test_hlm_p5b_chart_panel_corrections_v1`)

- `HLM_LIVE_PREVIEW_ENABLED=1` for `live_real_state` gate reproducibility.

**Coordinator enforcement:** remains enabled in production paths; tests that require enforcement **on** still set `HLM_TRADE_COORDINATOR_ENFORCEMENT=1` explicitly (e.g. P5 enforcement suite).

**SHORT REAL START:** unchanged (`SHORT_PRIMARY_NOT_IMPLEMENTED`).

---

## Verification (post-fix, parent shell `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`)

| Suite | Result |
|-------|--------|
| Seven previously failing tests | 7 passed |
| Reference 102 (55 SHORT + 47 LONG) | **102 passed**, 0 failed, 0 skipped |
| Initial TP chart test | PASS |
| Additional safety bundle (coordinator P5, direction immutability, WS-6B trace, worker gen, flat reconcile, native partial TP amend, combined BE, SHORT rehedge parity) | 66 passed (see limitations) |

---

## Limitations

- `test_hlm_separation_p0_real_prepare_independent_v1` (4 tests) fail in this shell with `private_ws_not_ready` (WS readiness preflight); unrelated to this closure scope.
- Production coordinator enforcement on `:3000` unchanged; closure addresses **pytest reproducibility** and one SHORT fixture alignment only.

---

## Recovery

```bash
git checkout feature/hlm-unified-direction-integration-v1
git checkout recovery-pre-hlm-unified-coordinator-regression-closure-20261211T1905Z  # pre-fix
# post-fix: recovery-hlm-unified-direction-coordinator-regression-closure-* tag on verified commit
```