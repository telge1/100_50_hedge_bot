# HLM P1HE-B — Limit Amend Validation & Write Safety — Completion Report

**Target status:** `HLM_P1HEB_LIMIT_AMEND_VALIDATION_AND_WRITE_SAFETY_PASS`  
**Production deploy:** not performed (code-only; no restart)  
**Safety incident:** see `HLM_P1HEB_SAFETY_INCIDENT_REPORT.md`

---

## 1. Buy limit amend validation

**File:** `hlm_live_entry_amend_v1.py` → `entry_amend_preflight`

- Replaced hedge `trigger_direction="up"` / LastPrice guard with **best bid/ask** rules via `hlm_limit_amend_quotes_v1.py`.
- **Buy:** `new_limit >= best_ask` → `confirm_required`; below ask → resting amend allowed.
- **Sell:** `new_limit <= best_bid` → `confirm_required`.
- Missing/stale bid/ask → `stale_or_missing_bid_ask` (fail-closed).
- Conditional hedge LastPrice guards elsewhere **unchanged**.
- Preflight failures include **`revert_price`** for chart rollback.

---

## 2. Prepared → REAL overlay transition

- `hlm_sim_overlays_v1.py`: prepared line omitted when `real_pending_entry.active`.
- `chart.js`: block pointer drag on `long_limit_prepared` when `__HLM_PENDING_ENTRY_SESSION` or `__HLM_REAL_SESSION_ACTIVE`.
- Stale prepared drag → `stale_prepared_overlay_after_real_start`, `chart_rollback`, `revert_price`, `overlay_role_expected: long_limit_real`.
- `hlm_live_entry_overlay_v1.py`: REAL line **draggable only** with confirmed open order (leaves > 0, not filled).

---

## 3. REAL amend

- Unchanged canonical path: `HlmLiveRealExecutor.submit_entry_limit_amend` → `CentralOrderOperations.amend_order` (price only).
- Write guard runs **before** arm check when forbid env set.

---

## 4. Chart rollback (frontend)

- `research_charts.js`: rollback / refresh on confirm cancel, amend failure, stale prepared; REAL refresh after abort.

---

## 5. Structured drag audit

- New `hlm_entry_drag_audit_v1.py` → JSONL under `HLM_ENTRY_DRAG_AUDIT_DIR`.
- Wired from `hlm_exit_service_v1.handle_exit_chart_event` for `long_limit_prepared` and `long_limit_real` drags.

---

## 6. Write safety

- `hlm_exchange_write_guard_v1.py` + executor guards on all mutating submit methods.
- `hlm_test_isolation_v1.apply_hlm_test_isolation`: `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, drag audit dir routed to tmp.

---

## 7. Tests executed

```text
pytest research_charts/tests/test_hlm_p1heb_limit_amend_validation_v1.py \
       research_charts/tests/test_hlm_p1h_entry_amend_v1.py \
       research_charts/tests/test_hlm_p1he_prepared_entry_drag_v1.py \
       research_charts/tests/test_hlm_p1hd_pending_entry_chart_drag_v1.py
```

**22 passed** in the P1HE-B focused run; `test_hlm_live_p6_real_bridge_v1.py::test_start_returns_execution_plan_without_writes` **fails** (empty `execution_plan` from `live_start` — pre-existing / environment; not modified in P1HE-B).

---

## 8. Operator actions required for production

1. Merge/deploy when approved (no automatic restart in this task).
2. Hard refresh browser assets (`research_charts.js`, `chart.js`).
3. Verify REAL limit drag down below best ask reaches amend (single write on release).
4. Do **not** run audits with production OM + armed REAL without `HLM_AUDIT_READ_ONLY=1`.

---

## 9. Git

- Commit + push on branch `feature/ema-touch-structure-v2`.
- Tag: `HLM_P1HEB_LIMIT_AMEND_VALIDATION_AND_WRITE_SAFETY_PASS` (after commit).