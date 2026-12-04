# HLM P1HE-B — Safety Incident Report (Cursor diagnostic write)

**Status:** documented · **no corrective exchange action by Cursor**  
**Related audit:** P1HE-A (`HLM_P1HEA_REAL_ENTRY_DRAG_ROOT_CAUSE_VERIFIED`)  
**Production baseline:** `082c8a2e` (pre P1HE-B code deploy)

---

## Summary

During a **read-only** P1HE-A root-cause audit, an in-process reproduction called `handle_exit_chart_event` with a live REAL session and armed transport. That path executed **`POST /v5/order/amend`** (not the operator’s browser drag at ~08:20:27Z).

| Item | Value |
|------|--------|
| Time (UTC) | `2026-12-04T08:24:20Z` (audit `entry_limit_amend_begin` / `entry_limit_amend_ok`) |
| Symbol | DOGEUSDT |
| orderId | `c9512de8-5823-47bf-b6e5-9e9e553167eb` |
| Amend price | **0.055** |
| Outcome | Order **Filled**; long **200** DOGE |
| Attribution | **Cursor diagnostic only** — excluded from operator drag RCA |

---

## Operator constraints (unchanged)

- Cursor **must not** place, amend, cancel, or close production orders/positions for this incident follow-up.
- **No** production restart as part of P1HE-B unless explicitly approved.
- Existing filled long position is **not** managed or flattened by automation in this change set.

---

## P1HE-B mitigations (code)

| Control | Mechanism |
|---------|-----------|
| Audit / diagnostic read-only | `HLM_AUDIT_READ_ONLY=1`, `HLM_DIAGNOSTIC_READ_ONLY=1`, `HLM_IN_PROCESS_DIAGNOSTIC=1` → `hlm_exchange_write_guard_v1` blocks all REAL submit/amend paths |
| Pytest isolation | `apply_hlm_test_isolation` sets `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`; mock transport tests set `HLM_TEST_ALLOW_EXCHANGE_MOCK=1` |
| Mutating executor entry points | Guard on `submit_prepared_order`, `submit_entry_limit_amend`, `submit_trading_stop_prep`, `submit_dl007_remainder_close` |
| No in-process mainnet repro in audits | Policy: audits use fake `_AmendCaptureOM` / isolation only |

---

## Verification

- `test_hlm_p1heb_limit_amend_validation_v1.py::test_write_guard_blocks_audit_read_only`
- `test_write_guard_blocks_isolation_without_mock` / `test_write_guard_allows_mock_under_forbid`
- Operator browser drag (08:20:27Z): **no** `entry_limit_amend_*` in audit (P1HE-A).

---

## Follow-up

- Deploy P1HE-B when approved; **do not** rely on env guards alone in production (dual REAL arm remains required).
- Consider journal logging of `overlay_id` on `drawings/event` for future RCA (out of P1HE-B scope).