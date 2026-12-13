# Hedge Open calculator

## Purpose
F1 initial hedge open quantity: 50% of confirmed primary reference qty (Q0), with instrument `round_qty` (ROUND_DOWN).

## Owned state
None.

## Public interface
- `HedgeOpenQuantityInput` — `confirmed_original_qty`, optional `qty_step`
- `initial_hedge_qty`, `compute_hedge_open_qty`, `round_qty`
- `DEFAULT_HEDGE_OPEN_FRACTION` (`0.5`), `DEFAULT_QTY_QUANTIZE`

## Allowed dependencies
stdlib (`decimal`, `dataclasses`).

## Forbidden dependencies
Exchange I/O, session/preview files, lifecycle authorization, position authority, execution, chart modules.

## Tests
- `tests/hlm_v2/test_hedge_calculator.py`
- Legacy: `test_hlm_live_p3_v1.py`, `test_hlm_verified_hedge_create_path_restored_v1.py`, `test_hlm_p1hfg_initial_hedge_partial_tp_v1.py`

## Migration status
Phase 1b.2 — F1 + `round_qty` authoritative here; other `hlm_hedge_targets_v1` formulas remain in legacy bridge file until later phases.

## Legacy bridge retirement (LEG-010)

Retire `initial_hedge_qty` / `round_qty` re-exports in `hlm_hedge_targets_v1.py` when:

1. All callers import `hlm.strategy.hedge` directly.
2. Production `PYTHONPATH` or packaging includes `src`.
3. Listed hedge preparation and priority-create regressions pass.
4. F2/F4/G1 functions moved or bridged in their own phases (this file may remain for non-F1 targets only).