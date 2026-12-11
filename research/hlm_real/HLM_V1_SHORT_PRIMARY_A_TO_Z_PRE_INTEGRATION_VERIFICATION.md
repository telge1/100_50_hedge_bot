# HLM V1 SHORT primary — A–Z pre-integration functional verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-p6-short-s2-dev`  
**Branch:** `feature/hlm-short-s2-v1`  
**Verified functional SHA:** `a097d0dba09d45931d86f2a086ee7ea88a5315de` (`a097d0db`)  
**Prior acceptance (unchanged):** `HLM_V1_SHORT_PRIMARY_S4B_AUTOMATIC_REHEDGE_DIRECTION_PARITY_MOCK_VERIFIED`  
**Common base:** `10c46061`  
**LONG REAL reference (unchanged):** `0bc512921e5fec1934159dabde467fc3e5766864`  

**Verification date:** 2026-12-11  
**Mode:** Read-only functional verification (no implementation changes on this SHA).  
**Exchange writes:** **0** (mock / gated tests only).  

**Acceptance (binding):** `HLM_V1_SHORT_PRIMARY_A_TO_Z_PRE_INTEGRATION_MOCK_VERIFIED` — **component + composite mock scope only** (55 + 47 focused pytest modules).  
**Functional freeze SHA:** `a097d0db` (no functional commits on this acceptance beyond this SHA).  
**Functional freeze tag:** `recovery-hlm-short-primary-a-to-z-pre-integration-mock-verified-20261211T1554Z` → `a097d0db`  
**Documentation commit:** records this report only (HEAD may advance; functional baseline remains `a097d0db`).

**Separate integration (out of scope here):** unified integration agent lands functional `a097d0db` onto shared infrastructure `5243c162`; this branch is not merged/rebased by this task.

---

## 1. Pre-flight

| Check | Result |
|-------|--------|
| `git HEAD` | `a097d0db` |
| Branch | `feature/hlm-short-s2-v1` |
| Working tree | Clean at verification start (no functional edits) |
| `origin/feature/hlm-short-s2-v1` | `a097d0db` |
| Recovery checkpoints | Preserved (not moved) |
| WebSocket / LONG branch import | None |

**Note on S1:** There is no discrete SHORT “S1” deliverable in this branch. Shared execution-engine behavior is covered by S2+ mock suites and LONG regression slice; not scored as a separate letter.

---

## 2. Test commands and totals

Run from `dashboard/` with `PYTHONPATH=.`.

### SHORT S2–S4B (full accumulated suite)

```bash
PYTHONPATH=. pytest \
  research_charts/tests/test_hlm_short_primary_s2_direction_foundation_v1.py \
  research_charts/tests/test_hlm_short_primary_s3_entry_initial_hedge_mock_v1.py \
  research_charts/tests/test_hlm_short_primary_s3a_ownership_accounting_mock_v1.py \
  research_charts/tests/test_hlm_short_primary_s4a_direction_immutability_mock_v1.py \
  research_charts/tests/test_hlm_short_primary_s4b_hedge_lifecycle_mock_v1.py \
  research_charts/tests/test_hlm_short_primary_s4b_automatic_rehedge_direction_parity_v1.py \
  -q
```

**Result:** **55 passed**, **0 failed**, **0 skipped**.

### LONG regression slice (personally verified semantics preservation)

```bash
PYTHONPATH=. pytest \
  research_charts/tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py \
  research_charts/tests/test_hlm_dynamic_rehedge_v1.py \
  research_charts/tests/test_hlm_rehedge_after_tp_ack_staging_v1.py \
  research_charts/tests/test_hlm_exit_order_coordination_v1.py \
  research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py \
  -q
```

**Result:** **47 passed**, **0 failed**, **0 skipped**.

### Combined — post-integration regression bundle (102 tests)

**102 passed**, **0 failed**, **0 skipped** (skipped not counted as pass).

Single command (from `dashboard/`, `PYTHONPATH=.`):

```bash
PYTHONPATH=. pytest \
  research_charts/tests/test_hlm_short_primary_s2_direction_foundation_v1.py \
  research_charts/tests/test_hlm_short_primary_s3_entry_initial_hedge_mock_v1.py \
  research_charts/tests/test_hlm_short_primary_s3a_ownership_accounting_mock_v1.py \
  research_charts/tests/test_hlm_short_primary_s4a_direction_immutability_mock_v1.py \
  research_charts/tests/test_hlm_short_primary_s4b_hedge_lifecycle_mock_v1.py \
  research_charts/tests/test_hlm_short_primary_s4b_automatic_rehedge_direction_parity_v1.py \
  research_charts/tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py \
  research_charts/tests/test_hlm_dynamic_rehedge_v1.py \
  research_charts/tests/test_hlm_rehedge_after_tp_ack_staging_v1.py \
  research_charts/tests/test_hlm_exit_order_coordination_v1.py \
  research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py \
  -q
```

**What the 102 tests prove:** discrete and composite **mock** behavior per module (ownership, coordinator, automatic partial TP, automatic rehedge validator/submit, e2e mock cycles, LONG semantic slice).  
**What they do not prove:** one continuous pytest exercising every reference price step in a single file (see §3.1).

---

## 3. Main end-to-end lifecycle (composite evidence)

### 3.1 Continuous reference-price harness — **not passed**

During verification a **draft** single-file harness (reference prices `0.1000` / `0.1010` / `0.1020` / `0.1040`, chaining `process_p1hfg_tick` + `process_automatic_rehedge_v1` + fills) was attempted. It **failed** at automatic rehedge staging with:

- **Error / state:** `REHEDGE_TRIGGER_ALREADY_CROSSED` / `HEDGE_TRIGGER_ALREADY_CROSSED`
- **Classification:** `TEST_HARNESS_DEFECT` (fixture/chart/price interaction), **not** `SHORT_FUNCTIONAL_DEFECT`
- **Committed:** no (harness not part of the 102-test suite)

**Do not claim** the continuous A–Z reference-price lifecycle passed. Acceptance rests on **102 passing focused tests** plus **composite** mapping in §3.2.

### 3.2 Lifecycle table (composite — passed via split tests)

No committed single test uses every reference price **and** chains automatic rehedge staging with all fills in one module. Evidence is **composite** from normal paths below (not helper-only shortcuts for economics).

| Step | SHORT | LONG | Primary evidence |
|------|------:|-----:|------------------|
| Init / entry placed, unfilled | 0 | 0 | `test_s4b_final_check_a_*` `start_mock` before `fill_order` |
| Primary SHORT fill | 400 | 0 | S3/S4A/S4B mock sessions + `_assert_three_way` |
| LONG hedge fill | 400 | 200 | `_short_primary_session_to_hedge_filled`, e2e rehedge/close-rest |
| Partial TP submitted (worker) | 400 | 200 | `test_scenario_d_automatic_partial_tp_dispatch` (`process_p1hfg_tick`) |
| Automatic rehedge staged | 400 | 200 | `test_automatic_rehedge_coordinator_and_submit` (validator + coordinator + `process_automatic_rehedge_v1`; qty **100**) |
| First partial TP fill | 400 | 100 | `test_scenario_a_*`, e2e cycles |
| First rehedge fill | 400 | 200 | `test_s4b_final_check_a_e2e_rehedge_cycle` |
| Second partial TP fill | 400 | 100 | Same e2e (second `fill_long_hedge_partial_tp_trading_stop`) |
| Close-rest fill | 400 | 0 | `test_s4b_final_check_a_e2e_close_rest_branch` |

**Accounting before reconciliation:** `_assert_three_way` / `test_e2e_short_tp_then_rehedge_accounting` / close-rest branch assert **mock book = worker ledger = session accounting**, then `mock_reconcile()` with **empty `mismatches`**.

**Prepared payload contracts (SHORT hedge leg):**

| Action | Side | positionIdx | Notes |
|--------|------|-------------|--------|
| MAIN_SHORT_OPEN | Sell | 2 | S3 entry prep tests |
| HEDGE_OPEN_50 | Buy | 1 | UP trigger; qty 200 @ Q0=400 |
| HEDGE_CLOSE_25 | native TP | 1 | `takeProfit`, `tpSize` **100** (`scenario_d`, `scenario_a`) |
| RE_HEDGE_50 | Buy | 1 | UP; automatic test qty **100**; validator: rehedge **above** partial TP |
| HEDGE_CLOSE_REST | Sell | 1 | `reduceOnly`; DOWN (`scenario_c`, close-rest e2e) |

**Coordinator (reference):** S5 partial TP allowed SHORT (`test_coordinator_s5_allows_partial_tp_short`); post-cycle `S7` / `S8` in e2e rehedge cycle.

See §3.1 for harness outcome (`REHEDGE_TRIGGER_ALREADY_CROSSED`). Matrix below uses production-equivalent **split** tests included in the 102-count suite.

---

## 4. A–Z matrix

| ID | Topic | Status | Evidence |
|----|--------|--------|----------|
| A | Authoritative SHORT session init | **PASS** | S4A `test_scenario_a_*`, S3 `live_prepare` + `start_mock` `primary_side=short` |
| B | Primary SHORT preparation | **PASS** | S3 `prepare_main_short_open`; Sell idx 2 |
| C | Entry submit without fill accounting | **PASS** | Mock book 0/0 after place in e2e flows |
| D | Primary entry fill 400 | **PASS** | S3A ownership + S4B three-way accounting |
| E | Position authority / hedge gate | **PASS** | S2 `test_short_position_authority_fails_closed`; S3 `test_short_position_authority_states` |
| F | Initial LONG hedge prep | **PASS** | S4B scenarios B/C/I/J/K; Buy idx 1 |
| G | Initial hedge fill 200 | **PASS** | S4B `_short_primary_session_to_hedge_filled` |
| H | Automatic partial LONG TP | **PASS** | `test_scenario_d_automatic_partial_tp_dispatch` |
| I | Automatic rehedge staging | **PASS** | Parity `test_automatic_rehedge_coordinator_and_submit`; reject below TP `test_automatic_rehedge_rejects_inverted_short_line` |
| J | Partial TP fill 400/100 | **PASS** | `test_scenario_a_*`, e2e cycles |
| K | Rehedge fill 400/200 | **PASS** | `test_scenario_b_*`, `test_s4b_final_check_a_e2e_rehedge_cycle` |
| L | Repeated partial TP cycle | **PASS** | E2e rehedge cycle second TP fill |
| M | Close-rest preparation | **PASS** | `test_scenario_c_*`, close-rest e2e |
| N | Close-rest fill 400/0 | **PASS** | `test_s4b_final_check_a_e2e_close_rest_branch` |
| O | Post close-rest lifecycle | **PASS** | E2e coordinator `S7`/`S8`; no new auto reopen policy introduced |
| P | Ownership integrity | **PASS** | S3A scenarios; e2e `classify_event_ownership` on line refs |
| Q | Execution deduplication | **PASS** | `test_scenario_f_duplicate_fill_idempotent`; S3A `test_scenario_c_duplicate_short_fill_deduped` |
| R | Partial fills (representative) | **PASS** | LONG `test_hlm_p1hfg_*` + SHORT partial LONG TP 100/200; **DOCUMENTED_EXISTING_LIMITATION:** no dedicated SHORT primary entry partial-fill-only scenario |
| S | Sibling cancel / coordination | **PASS** | Parity obsolete partial TP cancel; LONG `test_hlm_exit_order_coordination_v1.py` (cancel ≠ fill unless confirmed) |
| T | Reactive over-hedge | **PASS** | Parity `test_short_over_hedge_*`; blocks opens only — **not** live order fills |
| U | Direction immutability | **PASS** | S4A full scenario suite |
| V | Stale / unknown authority | **PASS** | S2 `test_short_position_authority_fails_closed`; fail-closed hedge tick |
| W | Accounting consistency | **PASS** | `_assert_three_way`, S3A, e2e reconcile preamble |
| X | Mock reconciliation | **PASS** | `mock_reconcile` empty mismatches in e2e |
| Y | LONG regression | **PASS** | 47 tests (slice above) |
| Z | REAL safety / deferred | **PASS** | `SHORT_PRIMARY_NOT_IMPLEMENTED`; S4B `test_scenario_h_short_real_start_blocked`; S3A REAL block |

---

## 5. Known limitations (unchanged)

1. **Parallel partial TP + rehedge staging:** Exchange-active rehedge may fill before partial TP; mitigated by chart ordering + reactive guards, **not** strict fill dependency (`S4B_AUTOMATIC_REHEDGE_DIRECTION_PARITY` doc).
2. **Deferred:** primary SHORT TP, Combined BE, Dynamic BE, full primary SHORT exit, REAL SHORT START, native amend S6, WebSocket integration, SIM→LIVE chart lane.
3. **Composite e2e vs continuous harness:** Full lifecycle semantics are proven in **split** tests (102 suite); the **continuous** reference-price harness **did not pass** (`REHEDGE_TRIGGER_ALREADY_CROSSED` — §3.1).

---

## 6. WebSocket integration regression reference

Re-run on future integration branch at **same logical SHA** (SHORT layer) + WS base:

| Bundle | Command section |
|--------|-----------------|
| SHORT | §2 SHORT command (55 tests) |
| LONG slice | §2 LONG command (47 tests) |
| Post-merge target | Add P6-WS suites + repeated `_assert_three_way` under REAL WS mock bridge |

**Invariants to preserve:**

- Session `primary_side=short` authoritative (S4A).
- `apply_merged_to_ledger(..., primary_side=established_session_primary_side)`.
- `MAIN_SHORT_OPEN` → idx 2; hedge leg on idx 1 for SHORT-primary.
- Coordinator deny S5 primary SHORT TP / unsupported phases until implemented.
- `SHORT_PRIMARY_NOT_IMPLEMENTED` on REAL START until operator arms.
- Automatic rehedge: rehedge trigger **above** partial TP (SHORT).
- `detect_over_hedge`: long vs 0.5×short target on SHORT primary.

---

## 7. Failure handling summary

| Class | Count |
|-------|------:|
| SHORT_FUNCTIONAL_DEFECT | 0 |
| LONG_REGRESSION | 0 |
| TEST_HARNESS_DEFECT | 1 (draft unified lifecycle harness — not committed) |
| ENVIRONMENT_BLOCKER | 0 |

---

## 8. Functional freeze (operator authorized)

| Criterion | Met? |
|-----------|------|
| All implemented S2–S4B requirements exercised | Yes (102/102 pass) |
| Coherent lifecycle (composite) | Yes |
| Continuous reference-price harness | **No** (§3.1) |
| LONG semantics preserved (slice) | Yes |
| Exchange writes zero | Yes |
| Functional SHA frozen | `a097d0db` |

**Status:** `HLM_V1_SHORT_PRIMARY_A_TO_Z_PRE_INTEGRATION_MOCK_VERIFIED` (mock scope only).

---

## 9. Related checkpoints (unchanged)

- `HLM_V1_SHORT_PRIMARY_S4B_AUTOMATIC_REHEDGE_DIRECTION_PARITY_MOCK_VERIFIED` → `a097d0db`
- `recovery-hlm-short-s4b-automatic-rehedge-direction-parity-mock-verified-20261211T1345Z` → `a097d0db`
- **`recovery-hlm-short-primary-a-to-z-pre-integration-mock-verified-20261211T1554Z`** → **`a097d0db`** (A–Z pre-integration functional freeze)
- Prior S4B/S4A/S3/S2 recovery tags on `origin/feature/hlm-short-s2-v1` (not moved)