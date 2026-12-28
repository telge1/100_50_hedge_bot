# Hedge calculator (F1 + G1)

## Purpose

- **F1** `initial_hedge_qty` — 50% of Q0, `round_qty` (ROUND_DOWN).
- **G1** `emergency_hedge_gap_qty` — `max(0, primary − hedge)` toward balanced legs, same rounding.
- **G1 bridge** `emergency_hedge_qty(long, short)` — LONG-primary alias (`primary=long`, `hedge=short`).

Calculation does **not** arm or execute emergency orders.

## Owned state

None.

## Allowed dependencies

stdlib (`decimal`, `dataclasses`).

## Forbidden dependencies

Exchange I/O, session/preview files, lifecycle authorization, emergency execution, observability logging inside calculators.

## Public interface

- `HedgeOpenQuantityInput`, `EmergencyHedgeQtyInput`
- `initial_hedge_qty`, `compute_hedge_open_qty`
- `emergency_hedge_qty`, `compute_emergency_hedge_qty`
- `round_qty`, fraction/quantize constants

## Observability (documented; not wired)

| Event | Fields |
|-------|--------|
| `emergency_hedge_qty_calculated` | long_qty, short_qty, gap_qty, qty_step, rule `g1_long_minus_short` |
| `emergency_hedge_calculation_rejected` | rejection_reason (non-positive gap) |

`ComponentId.STRATEGY_HEDGE` at orchestration boundary.

## Tests

`tests/hlm_v2/test_hedge_calculator.py`, `fixtures/emergency_hedge_g1_baseline_599d08ef.json`, `test_hlm_auto_v2_matrix_v1.py`

## Migration status

Phase **1b.7** — G1 authoritative here; F1 since 1b.2.

## Remaining `hlm_hedge_targets_v1.py` (bridge only)

| Symbol | Role | Callers (sample) |
|--------|------|------------------|
| `hedge_ratio_pct` | Short vs Q0 % | `targets_snapshot`, SIM lab |
| `is_hedge_locked_100` | 100:100 lock check | `targets_snapshot`, `hlm_emergency_v1` |
| `targets_snapshot` | Formatted target bundle | Preview/readiness, manual sim |
| Re-exports | F1/F2/F4/G1/`round_qty` | Widespread legacy imports |

**Retirement:** direct `hlm.strategy.*` imports + move snapshot/ratio helpers to a future preview/accounting phase; then delete calculation bodies and keep thin re-exports until zero callers.