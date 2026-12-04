# HLM P1HE-GL — REAL Limit Entry Create Fast Path

**Status:** `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`  
**Recovery tag:** `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`  
**Depends on:** P1HE-GK audit (`db4e0e29`) · stable browser baseline `stable-hlm-real-entry-lifecycle-browser-verified-20261204`  
**Production deploy:** not performed (code-only pass)

---

## Summary

GTC **limit** entry create no longer blocks on `_wait_for_order_terminal(..., timeout=8.0)` after a successful `POST /v5/order/create`. A new **`confirm_entry_limit_create`** path (mirror of amend confirm) validates open-order **New** / partial / filled / terminal outcomes with a **≤1.25 s** bounded poll. **Market**, **conditional**, **cancel**, and **amend** paths are unchanged.

---

## Root cause (GK recap)

| Item | Before GL |
|------|-----------|
| REAL START HTTP (gen 8) | **11.84 s** |
| Post-ACK wait | **~8 s** `resolve_order_terminal` on **New** limit |
| `entry_submit_status` | Often `UNKNOWN_RECONCILIATION_REQUIRED` despite valid open order |

---

## Implementation

| Component | Path |
|-----------|------|
| Create confirm | `dashboard/research_charts/hlm_live_entry_create_confirm_v1.py` |
| Limit create routing | `hlm_live_real_execution_v1.py` — `_is_gtc_limit_entry_body` + `confirm_entry_limit_create` |
| Submit classification | `hlm_live_entry_submit_v1.py` — filled / cancelled / `EXCHANGE_ACCEPTED` |
| START timing | `hlm_live_start_timing_v1.py` + `live_start_timing` in `execution_timing` audit |
| Service marks | `hlm_live_service_v1.py`, `hlm_live_real_session_v1.py` |
| Frontend START audit | `hlm_hedge_manager_v1.js` + `hlm_entry_drag_frontend_audit_v1.py` (`entry_start_frontend`) |
| Cache buster | `hlm-hedge_manager_v1.js?v=hlm-p1hegl-create-fast-path-v1` |

**Unchanged:** `submit_entry_limit_amend`, `confirm_entry_limit_amend`, `live_real_line_cancel` terminal gating, light `live/real/state`, `CentralOrderOperations` transport.

---

## Fake-exchange timing (not live claims)

| Metric | Pre-GL (code behaviour) | Post-GL (isolated E2E) |
|--------|-------------------------|-------------------------|
| Limit create handler wall | up to **~8 s** terminal poll | **&lt; 4 s** (3 cycles, transport delay 50 ms) |
| Terminal poll on New limit | **yes** | **no** (`resolve_order_terminal` not called) |
| `entry_submit_status` | often **UNKNOWN** | **EXCHANGE_ACCEPTED** when row matches |

In-process E2E: `test_hlm_p1hegl_create_fast_path_e2e_v1.py` — **3×** prepare → LIVE → START → cancel → next cycle.

Unit matrix: `test_hlm_p1hegl_entry_create_confirm_v1.py` — New, delayed open book, unknown, filled, market terminal regression, wrong price.

**Regression:** `test_hlm_p1heg_real_entry_amend_fast_path_v1.py`, `test_hlm_p1hegf_entry_cancel_lifecycle_v1.py` — **PASS**.

---

## Expected production effect (after deploy)

Under normal exchange RTT, START HTTP target **~2–4 s** (GK estimate): create transport + one dedup open-order read + bounded create confirm + session persist — **not guaranteed**.

Personal re-verification required after deploy (no live orders from Cursor).

---

## Rollback

```bash
git checkout stable-hlm-real-entry-lifecycle-browser-verified-20261204
# or parent commit before GL merge
systemctl --user restart dashboard.service   # only when operator approves
```

---

## Commits / tags

- GK report: `db4e0e29`
- GL pass: (this commit) · tag `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`

**Target:** `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`