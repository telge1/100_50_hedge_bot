# HLM LIVE P5C — Final V1 Technical Acceptance Report

**Status:** `HLM_LIVE_P5C_PARTIAL_PENDING_BROWSER_OR_OWNERSHIP`  
**Worktree:** `/home/telgenbuescher/projects/spread_hlm_live_dev`  
**Branch:** `feature/hlm-live-execution-v1`  
**Date:** 2026-12-01  
**Principle:** KEEP IT SIMPLE — no new trading strategy, no new user decisions.

---

## 1. P5B recovery commit and remote tag

| Item | Value |
|------|--------|
| Commit | `813f4817` — *HLM LIVE P5B: V1 user decisions and emergency mock implementation* |
| Tag | `candidate-hlm-live-p5b-v1-policy-locked-20261201` → `813f4817` |
| Remote | Pushed to `origin/feature/hlm-live-execution-v1` |
| P5C changes | **Uncommitted** (per spec) |

Prior anchor: `995847fe` / `candidate-hlm-live-p5a-exit-lifecycle-locked-20261201`.

---

## 2. Twenty-two scenario test matrix

| # | Scenario | Result | Test / evidence |
|---|----------|--------|-----------------|
| 1 | START → Long fill → initial hedge | **PASS** | `test_scenario_01_start_long_initial_hedge` |
| 2 | Short 50 → Close 25 down → Short 25 | **PASS** | `test_scenario_02_close_25_to_short_25` |
| 3 | Short 25 → Close rest up → Short 0 | **PASS** | `test_scenario_03_close_rest_to_zero` |
| 4 | Re-hedge 0 → 50 | **PASS** | `test_scenario_04_rehedge_from_zero` |
| 5 | Re-hedge 25 → 50 | **PASS** | `test_scenario_05_rehedge_from_25` |
| — | Close rest without proven Close-25 fill | **PASS** | `test_scenario_close_rest_requires_confirmed_fill_not_only_short_lt_half` |
| 6 | Add action line → placeable order | **PASS** | `test_scenario_06_add_line_placeable` |
| 7 | Move active line → C&R | **PASS** | `test_scenario_07_drag_cancel_replace` |
| 8 | Delete line → cancel order | **PASS** | `test_scenario_08_delete_line_cancels_order` |
| 9 | Deleted line persists after reload | **PASS** | `test_scenario_09_deleted_line_persists_reload` |
| 10 | Plain hline without HLM assign → no hedge preview | **PASS** | `test_scenario_10_plain_hline_no_hlm_order` (no hedge hlines → prepare blocked) |
| 11 | Fill → dynamic BE / TP / SL sync | **PASS** | `test_hlm_live_p5a_v1.py::test_dynamic_exit_mock_book_placement` |
| 12 | Manual Long TP drag | **PASS** | `test_hlm_live_p5a_v1.py::test_exit_drag_long_tp_and_short_sl` |
| 13 | Manual Short SL drag | **PASS** | same as #12 |
| 14 | Next fill → exit auto recalc | **PASS** | `test_hlm_live_p5a_v1.py::test_manual_exit_cleared_after_fill` |
| 15 | Order replace reject → DL-008 path | **PASS** | `test_scenario_15_fallback_on_replace_reject` |
| 16 | Emergency hedge — gap short only | **PASS** | `test_scenario_16_emergency_hedge_gap_only` |
| 17 | Emergency lock 100:100 → cancel setup + stops | **PASS** | `test_scenario_17_emergency_lock_cancels_setup_orders` |
| 18 | Emergency lock after reload | **PASS** | `test_scenario_18_emergency_lock_persists` |
| 19 | Emergency close both legs | **PASS** | `test_scenario_19_emergency_close_zeros_both` |
| 20 | Unknown exchange / reconcile | **PASS** | `test_hlm_live_p5a_v1.py::test_worker_pause_resume_recovery` |
| 21 | Foreign order not cancelled by HLM scope | **PASS** | `test_scenario_21_foreign_cancel_blocked` |
| 22 | HLM / foreign orderLinkId quarantine | **PASS** | `test_scenario_22_hlm_foreign_order_blocked` + `test_hlm_worker_realtime_v1.py` |

Cancel-fill race (#14 adjacency): **PASS** — `test_hlm_live_p5a_v1.py::test_hedge_cancel_fill_race_blocks_replace`.

---

## 3. Technical gaps closed (P5C, local, uncommitted)

1. **`hedge_close_25_fill_confirmed`** on mock book + exchange snapshot — close rest blocked unless a real Close-25 mock fill occurred (not only `short < 50%`).
2. **Mock state API** — `/mock/state` returns confirmed mock orders (status, qty, price, `order_link_id`) and active trading stops.
3. **Line lifecycle API** — `/mock/line-add`, `/mock/line-delete`.
4. **Browser mock panel** — `HLM_LIVE_MOCK_EXECUTION_ENABLED` → MOCK START, status refresh, next fill; list shows **confirmed** mock orders (not prepare-only rows).
5. **P5C acceptance tests** — `test_hlm_live_p5c_v1.py` (matrix scenarios + API state).

---

## 4. Browser and UI

| Item | State |
|------|--------|
| Template flag | `window.__RESEARCH_HLM_MOCK_EXECUTION_ENABLED` from `hlm_live_mock_execution_enabled` |
| Panel | `#hlmLiveMockPanel` under existing LIVE preview section |
| START REAL | Still disabled / server-blocked |
| MOCK START | `POST /api/research/hlm/live/mock/start` |
| Confirmed orders | `POST /api/research/hlm/live/mock/state` → `#hlmMockConfirmedOrders` |

**Manual browser sign-off:** not performed in this automated run. Operator must run isolated dashboard with:

```bash
export HLM_LIVE_PREVIEW_ENABLED=1
export HLM_LIVE_MOCK_EXECUTION=1
# no production API keys
```

Then: SIM setup → LIVE preview prepare → MOCK START → fills / line ops per user workflow §8.

---

## 5. Personal browser workflow (intended)

1. Open research charts (single or multi) with mock flags.  
2. Configure hedge in SIM; **LIVE-Setup übernehmen**.  
3. **MOCK START** (not START REAL).  
4. Use chart + panel; refresh mock status; **Nächster Mock-Fill** for open mock orders.  
5. Verify Combined BE / TP / SL in mock state list after fills.  
6. Drag exits via existing mock exit-drag API if testing manual TP/SL moves.

---

## 6. Fast execution listener audit

| Component | Role |
|-----------|------|
| `hlm_fast_execution_v1.py` | Parse `execution.fast(.linear)` / `execution.linear`; dedupe by `execId` |
| `hlm_execution_merge_v1.py` | Merge fast + full for worker |
| `hlm_worker_engine_v1.py` | Serial ingest → ledger / accounting |
| `hlm_worker_ownership_v1.py` | `orderLinkId` → setup; unknown → **quarantine** |
| `hlm_worker_ws_v1.py` | WS topic connect; status `fast_execution` online/offline |

**Production / other bots (same monorepo, not modified in P5C):**

- `live_bots/*/watchdog/safety_order_watchdog.py` → `order_manager.cancel_all_orders(symbol=…)` on events  
- `fixed_cycle_hedge_bot/fixed_cycle_strategy.py` → `_cancel_all_pending_orders` / `cancel_all_orders_after_exit`  
- `dashboard/vendor/core/bybit_order_manager.py` → `cancel_all_orders_complete`, `cancel_all_limit_orders`, etc.

**Finding:** HLM worker **does not** call account-wide cancel; mock emergency uses **setup-scoped** `cancel_all_setup_orders` (`order_belongs_to_setup`). Cross-bot isolation on a **live shared Bybit account** still requires coordinated `orderLinkId` rules in MLB/MSB/hedge bots — **not implemented in this phase** (separate change plan; no production edits).

---

## 7. Ownership isolation

| Gate | Result |
|------|--------|
| HLM worker foreign `orderLinkId` | **PASS** (quarantine) |
| Mock cancel-all scope | **PASS** (foreign link left `New`) |
| `assert_foreign_order_blocked` | **PASS** |
| Live MLB/MSB cancel-all vs HLM orders | **PENDING** (production bots unchanged) |

---

## 8. Golden worker accounting

| Suite | Count | Result |
|-------|-------|--------|
| Worker replay `fixture_doge_cycle_b` | **6 fills** | **PASS** (`test_hlm_live_p5b_v1.py`, `test_hlm_live_p5a_v1.py`) |
| Simulator golden `test_hlm_p5a_combined_be_v1.py` | **11 test cases** | **11/11 PASS** |

Counts remain **separate** (not conflated).

---

## 9. Full regression

```text
pytest research_charts/tests/test_hlm_*.py
→ 255 passed, 2 failed (known dev-only)
```

Known dev-only failures (unchanged):

- `test_hlm_dev_public_access_v1.py::test_nginx_snippet_exists`
- `test_hlm_dev_template_assets_v1.py::test_dash_path_shim_covers_fetch_xhr_websocket`

Effective HLM regression: **255/257** (baseline **235/237** + P5B/P5C tests).

P5B: **8/8**. P5C new file: **19** tests. P5A live: **10/10**.

---

## 10. Exchange writes

| Metric | Value |
|--------|-------|
| Actual exchange writes | **0** |
| Mock exchange writes | via `mock_write_count` in session/API only |
| START REAL | **blocked** (`live_start` / UI lock) |

---

## 11. Production unchanged

| Check | OK |
|-------|-----|
| `MASTER_PLAN.md` SHA | `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` |
| Ports 3000–3002 / Apache | Not touched |
| Frozen production simulator | Not touched |
| P5C commit/push | **Not done** |

---

## 12. Remaining blockers (Demo/Testnet)

1. **Operator browser UAT** on loopback with mock flags (§4).  
2. **Cross-bot ownership** on real account: Fast-execution / watchdog `cancel_all_orders` paths in `live_bots/*` and vendor order manager — requires isolated follow-up (documented above).  
3. **START REAL** remains execution-locked by design until explicit user release beyond V1 technical acceptance.

---

## End status

`HLM_LIVE_P5C_PARTIAL_PENDING_BROWSER_OR_OWNERSHIP`

STOP — no further implementation without user approval.