# Partial TP (F2) calculator

## Purpose
F2 hedge partial close quantity: **25 percentage points of confirmed reference qty Q0** (not 25% of short). Uses `hlm.strategy.hedge.round_qty` for rounding (single authority).

## Owned state
None.

## Public interface
- `PartialTpQuantityInput` — `confirmed_original_qty`, optional `qty_step`
- `partial_close_25_qty`, `compute_partial_tp_qty`
- `DEFAULT_PARTIAL_TP_Q0_FRACTION` (`0.25`)

## Verified sizing example (F2)
Q0 **500** → partial close qty **125** (25pp of Q0). With F1 hedge **250** on 500 long, the first partial TP **order size** matches this F2 target; lifecycle `first_hedge_partial_tp_qty` (50% of fill) is **out of scope** for this component.

## Allowed dependencies
`hlm.strategy.hedge` (`round_qty` only), stdlib.

## Forbidden dependencies
Exchange I/O, session/preview, chart, lifecycle authorization, execution, position authority.

## Tests
- `tests/hlm_v2/test_partial_tp_calculator.py`
- Legacy: `test_hlm_partial_tp_reuse_v1.py`, `test_hlm_auto_v2_matrix_v1.py`

## Migration status
Phase 1b.3 — F2 authoritative here; `hlm_hedge_targets_v1.partial_close_25_qty` delegates via bridge.

## Legacy bridge retirement (LEG-011)

Retire F2 re-export in `hlm_hedge_targets_v1.py` when callers import `hlm.strategy.partial_tp` and packaging/`PYTHONPATH` includes `src` (see LEG-010 pattern).