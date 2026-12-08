# HLM Separation P6A — Canonical Worker Lifecycle (Isolated Fake Exchange)

**Status:** P6A **VERIFIED** (isolated harness lifecycle only; not full productive browser A–R)  
**Baseline checkpoint:** `fd710bac` / `HLM_SEPARATION_P5_CANONICAL_DUAL_PRICE_STATUS_REGRESSION_VERIFIED`  
**Scope:** P6A worker lifecycle root-cause and correction in `P5IncidentFakeOM` harness; no P6B–P6E work.

---

## 1. P6 recovery checkpoint (P6A-A)

| Item | Location |
|------|----------|
| Recovery bundle (pre-fix tree) | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6A_RECOVERY_20261208T2018Z/` |
| Git diff at recovery | `.../git_diff.patch` |
| P6 harness/sources copy | `.../p6_sources/` |
| P6 browser evidence | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6_BROWSER_E2E/` |
| Incomplete P6 report | `HLM_SEPARATION_P6_PRODUCTIVE_BROWSER_FAKE_EXCHANGE_LIFECYCLE_INCOMPLETE.md` |

No production credentials, DBs, or reset/clean of working tree. F24 defensive `live_get` fix retained in `hlm_live_service_v1.py`.

---

## 2. Original timeout reproduction (P6A-B)

**Symptom:** Playwright `worker_wait_timeout` after `live/start` + synthetic long fill; worker ticks reported `no_real_session`; zero confirmed fake-exchange hedge orders.

**Isolated reproduction (pre-fix):**

1. `live/preview/prepare` → `preparation_mode: entry_only`, `action_lines: []`, `hedge_valid: false`.
2. `live/start` → `blocked: true`, `reason: entry_only_hedge_confirm_required`.
3. No `real_session_active` → autonomous bridge tick → `reason: no_real_session`.
4. Hedge dispatch never reached; `order_map` hedge row absent; exchange hedge `posts` unchanged.

The timeout is a **downstream symptom** of blocked REAL start, not a worker hang.

---

## 3. First divergent transition

| Stage | Expected (canonical) | Actual (failed P6 / pre-fix probe) |
|-------|----------------------|-------------------------------------|
| Hedge assign metadata | LIVE-lane drawings visible to `collect_sim_hlines` for active `*-live` setup | `drawing_lane` dropped at harness route → defaults **sim** in `assign_hedge_action` |
| Tag `hedge_setup_id` | `hlm-…-live` for productive REAL lines | Often base setup id without `-live` |
| Preview prepare | `full_hedge`, 3 `action_lines` | `entry_only`, 0 lines |
| `live/start` | REAL session armed | Blocked `entry_only_hedge_confirm_required` |
| Worker tick | Hedge eligibility + dispatch | `no_real_session` |

**Classification:** **B — incorrect test harness / API setup** (not category E production worker defect).

Supporting modules:

- `assign_hedge_action` — `hlm_hedge_service_v1.py` (`drawing_lane` default `"sim"`).
- `prepare_live_preview` / `collect_sim_hlines` — exclude SIM-lane lines from LIVE collect (`hlm_setup_lane_v1.py`).
- Harness `POST /api/research/hlm/hedge/assign` — omitted `drawing_lane` forwarding.

`P5IncidentFakeOM` was **not** exercised for hedge create in the failure case; no evidence of missing OM capability (category A unproven).

---

## 4. Canonical lifecycle (production source of truth)

1. REAL session preparation — `live_prepare` / preview bundle.  
2. `live/start` — entry + REAL session persistence (`hlm_live_service_v1.live_start`).  
3. Worker registration — autonomous worker + coordinator eligibility.  
4. Long fill — WS / reconcile (`inject_ws_message_for_tests`, `reconcile_owned_session`).  
5. Position reconciliation — executor snapshot + session accounting.  
6. Hedge eligibility — `process_real_worker_tick` / `process_p1hfg_tick`.  
7. Hedge dispatch — `HlmLiveRealSession.submit_line_order` → canonical OM.  
8. Fake exchange accept — `P5IncidentFakeOM` conditional create.  
9. Session `order_map` bind — `live_line_ref` + `hedge_action`.  
10. Overlay — `build_real_hedge_open_overlay` (`hlm_live_hedge_overlay_v1.py`).

---

## 5. Corrections (harness / fixtures only)

| File | Change |
|------|--------|
| `hlm_p5_production_chart_failure_harness_v1.py` | Forward `drawing_lane` on `hedge/assign`; LIVE-aware `e2e/tag-hedge-setup`; `e2e/place-hline`; session snapshot exposes `canonical_hedge_open_real_overlay` |
| `hlm_p6a_lifecycle_probe.py` | LIVE assign flow; `place-hline`; probe fix |
| `test_hlm_p6a_canonical_worker_fake_exchange_lifecycle_v1.py` | 3× independent lifecycle + sim-lane regression |

No production strategy, order semantics, or safety gate changes.

---

## 6. Lifecycle after correction (P6A-C–K)

Mandatory path (isolated harness, API — no browser):

`prepare (full_hedge)` → `start (real_session_active)` → `ws-long-fill` → `worker-tick` → hedge conditional on fake OM → `order_map` `hedge_open_50` → `canonical_hedge_open_real_overlay`.

**Three independent runs:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6A_LIFECYCLE_RUNS/run_{0,1,2}_*.json`

Example (`run_0`):

- `prep_action_lines`: 3, `preparation_mode`: `full_hedge`
- `lifecycle.hedge_order_id`: `p5-oid-7002`
- `order_map[ll-…].hedge_action`: `hedge_open_50`, `chart_kind`: `hedge_open_real`
- `exchange_posts`: 2 (entry + hedge)
- Isolation: `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, temp root only

---

## 7. Acceptance matrix (P6A-A–N)

| ID | Requirement | Result |
|----|-------------|--------|
| P6A-A | Incomplete P6 work preserved | **PASS** — recovery dir + reports |
| P6A-B | Original timeout reproduced | **PASS** — documented chain + sim-lane regression test |
| P6A-C | Root cause demonstrated | **PASS** — harness dropped `drawing_lane` → entry_only |
| P6A-D | Fake exchange sufficient for lifecycle | **PASS** — OM accepted hedge without extension |
| P6A-E | Canonical worker running | **PASS** — `process_real_worker_tick` / p1hfg path |
| P6A-F | Synthetic long fill observed | **PASS** — `ws-long-fill` + reconcile |
| P6A-G | Hedge eligibility reached | **PASS** |
| P6A-H | Hedge order dispatched | **PASS** |
| P6A-I | Fake-exchange order confirmed | **PASS** — `p5-oid-7002` |
| P6A-J | Correct `order_map` binding | **PASS** |
| P6A-K | Canonical `hedge_open_real` overlay | **PASS** — `canonical_hedge_open_real_overlay` on session snapshot |
| P6A-L | No duplicate / unauthorized mutations | **PASS** — 2 posts/run in evidence |
| P6A-M | Regression gates preserved | **PASS** — see §8 |
| P6A-N | Zero real exchange writes | **PASS** — isolation-proof + fake OM only |

---

## 8. Regression results

| Gate | Result |
|------|--------|
| Canonical bundle (`hlm_run_regression_bundle.sh`) | **424 passed**, 13 deselected (`/tmp/hlm_reg_p6a.txt`) |
| P0–P5 separation + P6A + coordinator/P5 | **75 passed** (subset incl. new P6A module) |
| F24 `live_get` | Unchanged fix; bundle green |

Full P6 **browser** acceptance (`test_p6_productive_browser_fake_exchange_e2e`) **not** claimed PASS — remains P6B+.

---

## 9. Safety confirmations

- Zero production exchange writes (`HLM_FORBID_LIVE_EXCHANGE_WRITES=1`).
- No production restart or deployment.
- No strategy / quantity / trigger / TP / Re-Hedge rule changes.
- Safety gates not disabled; no seeded confirmed hedge for acceptance.

---

## 10. Remaining blockers (P6B–P6E)

| Phase | Blocker |
|-------|---------|
| P6B | Full `research_charts.html` productive integration |
| P6C | F15-B dual-price **UI** list failure |
| P6D | REAL drag lifecycle / pointer parity |
| P6E | Full A–R productive browser acceptance |
| — | F40, F31/F10 polish (out of scope) |

P6 productive browser may still need re-run after harness fix; worker lifecycle blocker for API harness is **closed**.

---

## 11. Commit / tag

Local commit: `fix(hlm): P6A canonical worker lifecycle in isolated fake exchange`  
Tag: `HLM_SEPARATION_P6A_CANONICAL_WORKER_FAKE_EXCHANGE_LIFECYCLE_VERIFIED`  
No push.