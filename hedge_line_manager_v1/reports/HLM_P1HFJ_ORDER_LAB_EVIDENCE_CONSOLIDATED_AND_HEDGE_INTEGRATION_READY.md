# HLM P1HF-J — Order Lab Evidence Consolidated & Hedge Integration Ready

**Status:** `HLM_P1HFJ_ORDER_LAB_EVIDENCE_CONSOLIDATED_AND_HEDGE_INTEGRATION_READY`  
**Constraints honored:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` · `HLM_HEDGE_EXECUTION_ENABLED=0` · `HLM_AUTONOMOUS_OBSERVE_ONLY=1` — **no production restart, no pool edits, no Cursor mainnet orders**

---

## 1. Documentation

| Deliverable | Location |
|-------------|----------|
| Historical recovery report | `hedge_line_manager_v1/reports/HLM_ORDER_LAB_REAL_VERIFICATION_RECOVERY.md` |
| Tiered verification matrix | `bybit_order_execution_lab/docs/REAL_ORDER_VERIFICATION_MATRIX.md` |
| U-M placement | **PERSONAL_REAL_ATTESTED** — P1E **2026-12-03 21:33**, 50 DOGE; legacy column augmented **YES (P1HF-J)** without erasing P7C pending history |

**Fill gaps (documented, not blocking mock/integration):** U-M and most partial legs remain **UNARCHIVED** for fill tier — capture on next authorized live cycle.

---

## 2. Canonical engine (unchanged code path)

Single stack: **Lab actions → `CentralOrderOperations` → canonical `BybitOrderManager`**. HLM adds orchestration only via `hlm_central_order_ops_bridge_v1.py`.

**No new development** in P1HF-J for hedge open, U-M payload, OM transport, or payload builders (P1HF-G/H retained).

---

## 3. Worker integration (P1HF-J code delta)

**Problem:** `process_p1hfg_tick` accepted `open_orders` but `process_real_worker_tick` did not pass a fresh snapshot; cancel-on-long-flat could run with empty book.

**Fix:**

- `hlm_hedge_worker_snapshot_v1.py` — `fetch_worker_open_orders`, `should_run_p1hfg_worker_tick` (includes **cancel_on_long_flat** when dependent gate off but mapped hedge opens remain)
- `hlm_live_real_worker_bridge_v1.py` — passes `open_orders` into `process_p1hfg_tick`; defers submit only when `allow_dependent`
- `hlm_live_service_v1.py` — full state reuses fetched `open_rows` for worker tick
- `hlm_autonomous_worker_v1.py` — prefetch open orders before worker tick

**Safety preserved:** ownership checks in `plan_open_hedge_cancels` / `execute_open_hedge_cancel_batch`; UNKNOWN → fail-closed, no blind retry.

---

## 4. Hedge readiness review (P1HF-G/H)

| Capability | Module | Regression |
|------------|--------|------------|
| Gate off default | `hlm_hedge_execution_gate_v1.py` | existing P1HF-H tests |
| Hedge 50% open qty | `hlm_hedge_lifecycle_v1.net_initial_hedge_open_qty` | `test_hlm_p1hfg_*` |
| Partial TP 25% (U-M shape) | `hlm_hedge_execution_v1.process_p1hfg_tick` | `test_hlm_p1hfg_*` |
| Cancel on long flat | `hlm_hedge_open_cancel_v1.py` | `test_hlm_p1hfh_*`, **new** `test_hlm_p1hfj_*` |
| Panel labels | `hlm_hedge_panel_status_v1.py` | `test_hlm_p1hfh_*` |

**Not enabled on mainnet:** `HLM_HEDGE_EXECUTION_ENABLED=0` — integration ready, not production-armed.

---

## 5. Regression results

```text
cd dashboard/research_charts && python3 -m pytest \
  tests/test_hlm_p1hfj_worker_open_orders_v1.py \
  tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py \
  tests/test_hlm_p1hfh_hedge_execution_safety_v1.py -q
# 26 passed in 0.13s
```

---

## 6. Remaining **security / readiness blockers** (real mainnet hedge)

| Blocker | Notes |
|---------|--------|
| `HLM_HEDGE_EXECUTION_ENABLED=0` | Intentional — no autonomous hedge writes |
| Partial TP **fill** tier UNARCHIVED | U-M/S/T/V — no archived fill proof |
| Q, R full short exits | NOT_TESTED in Lab matrix |
| Trading-stop response archive | No repo JSONL for Lab partial/fill audit export |
| Entry + hedge race | Mitigated by long_qty gate + cancel path; requires live cycle to prove timing |

---

## 7. Tags

- HLM: `HLM_P1HFJ_ORDER_LAB_EVIDENCE_CONSOLIDATED_AND_HEDGE_INTEGRATION_READY`
- Lab matrix: commit in `bybit_order_execution_lab` (tier columns + U-M attestation)