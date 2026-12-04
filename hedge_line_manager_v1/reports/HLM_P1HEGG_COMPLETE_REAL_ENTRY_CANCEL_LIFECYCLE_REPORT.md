# HLM P1HE-GG — Complete REAL Entry Cancel & Chart Lifecycle

**Status:** `HLM_P1HEGG_COMPLETE_REAL_ENTRY_CANCEL_LIFECYCLE_PASS`  
**Basis:** P1HE-GF audit (`1c69e0d3` / `HLM_P1HEGF_ENTRY_CANCEL_LIFECYCLE_AUDIT_COMPLETE`)  
**Prior prod baseline:** P1HE-GE `be0b637e`

---

## Summary

REAL and PREPARED entry cancels are integrated in chart context menus and Hedge Manager. Cancel reconciliation is **terminal-gated**: `order_map` and ownership are preserved on UNKNOWN/timeout. Confirmed cancels run `atomic_release_mapped_entry`, bump coordination revision/generation, and trigger targeted overlay refresh without pool/full-state churn.

---

## Delivered UX

| Surface | Behavior |
|---------|----------|
| **Chart** `long_limit_real` | Order info + **REAL Limit Order stornieren** (system overlay, no `drawing_id`) |
| **Chart** `long_limit_prepared` | **Vorbereitete Limit Order löschen** → `sim_entry_cancel` |
| **Hedge Manager** | **REAL Entry stornieren** when REAL pending; **Cancel Pending…** while in flight |
| **Guards** | Duplicate cancel blocked; amend blocked during cancel; START disabled during cancel |

Canonical API only: `POST /api/research/hlm/live/real/line/cancel` → `CentralOrderOperations.cancel_order` (single order).

---

## Backend reconciliation (P1HE-GG)

- New: `hlm_live_entry_cancel_v1.apply_entry_cancel_terminal_outcome`
- `cancel_line_order`: sets `entry_cancel_inflight`, waits for **terminal_confirmed**, then applies outcome
- **UNKNOWN**: keeps `order_map`, sets `entry_cancel_reconcile_required`, returns `blocked` (no success toast path)
- **cancelled_no_fill**: `atomic_release_mapped_entry` + symbol guard release
- **Partial / fill during cancel**: position retained; ownership follows exposure
- Timing: `hlm_entry_cancel_timing_v1` + HTTP wall time on cancel route
- PREPARED cancel: preview revision bump, `entry_coordination` in response, `overlay_refresh`

Cache busters: `research-hlm-p1hegg-cancel-v1`, `hlm-p1hegg-cancel-v1`

---

## Tests (isolated fake exchange)

| Suite | Result |
|-------|--------|
| `test_hlm_p1hegf_entry_cancel_lifecycle_v1.py` (A–G + regression) | **PASS** |
| `test_hlm_p1hegg_browser_e2e_v1.py` (3× prepare/start/drag/cancel/restart) | **PASS** |
| `test_hlm_p1hege_entry_coordination_v1.py` | **PASS** |

UNKNOWN test asserts **`order_map` retained** (not a false safety PASS).

---

## Production deployment

**No production restart** performed from Cursor. Deploy when approved: pull branch, restart dashboard worker, hard-refresh charts (cache busters above).

---

## Recovery

**Tag:** `HLM_P1HEGG_COMPLETE_REAL_ENTRY_CANCEL_LIFECYCLE_PASS`