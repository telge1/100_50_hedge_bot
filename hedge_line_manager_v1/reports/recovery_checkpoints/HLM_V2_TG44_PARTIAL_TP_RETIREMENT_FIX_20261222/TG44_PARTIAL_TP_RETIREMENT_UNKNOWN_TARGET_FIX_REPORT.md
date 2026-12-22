# TG44 Partial-TP retirement — unknown target fix

**Status:** `TG44_PARTIAL_TP_RETIREMENT_UNKNOWN_TARGET_FIX_QA_PENDING`  
**Operating mode:** CONTROLLED · APPROVED MINIMAL FUNCTIONAL_CORRECTION · DEV_ONLY  
**Baseline:** `e114849870be5adc3729759aa01d3ae4b99932ae`

## Defect

In `apply_worker_applied_fill_exchange_lifecycle`, `HEDGE_CLOSE_25` and `HEDGE_OPEN_50` defaulted `order_status` to `Filled` and only downgraded when target was known **and** `cum < target`. Missing/invalid target therefore implied full fill → premature `TP_FILLED` / `HEDGE_FILLED` / `exchange_fill_confirmed` despite correct p1hfg gate (`hedge_close_25_full_fill_proven`).

## Fix (no new helpers)

Invert existing branch condition: default `PartiallyFilled`; set `Filled` only when `target is not None`, `target > 0`, and `cum >= target`.

**File:** `dashboard/research_charts/hlm_order_exchange_lifecycle_integration_v1.py` (both branches in `apply_worker_applied_fill_exchange_lifecycle`).

## Tests

`dashboard/research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py`:

- Unknown partial-TP target → line active, no full-fill flag, `TP_PARTIALLY_FILLED`
- Zero target → no full-fill confirmation
- Target added later → full fill retires on re-apply
- Unknown hedge-open target → `HEDGE_PARTIALLY_FILLED`, not `HEDGE_FILLED`
- Hedge-open full-fill test seeded with known `hedge_target_qty`

## Regression (2026-12-22)

**47 passed** (43 prior battery + 4 new unknown-target cases).

No commit, push, deploy, or replay infrastructure changes.