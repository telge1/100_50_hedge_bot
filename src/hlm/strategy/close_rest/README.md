# Close Rest calculator

## Purpose

Pure Close Rest math (baseline `599d08ef`):

- Signed **offset** parse and legacy unsigned migration.
- **Trigger** from hedge open: `hedge_open * (1 + signed%/100)`, tick-rounded.
- **Order qty**: remaining hedge leg after partial TP (`round_qty` of short leg long-primary; long leg short-primary).
- **Eligibility**: requires hedge below 50% of primary (`close_rest_requires_partial_tp_first`).

## Owned state

None.

## Public interface

- Offset: `parse_close_rest_offset_percent`, `migrate_close_rest_offset_legacy`, `parse_close_rest_offset_from_strategy`, constants.
- Trigger: `compute_close_rest_trigger(CloseRestTriggerInput)` — caller supplies `tick_size` + `price_decimal_places`.
- Qty: `assess_close_rest_qty_eligibility`, `compute_close_rest_order_qty(CloseRestQtyInput)`.

## Allowed dependencies

`hlm.strategy.hedge` (`initial_hedge_qty`, `round_qty`).

## Forbidden dependencies

Exchange/session/chart/preview I/O, observability imports, Re-Hedge formulas.

## Bridges

| Legacy | Role |
|--------|------|
| `hlm_live_close_rest_offset_v1.py` | Instrument meta → tick/places; preview/chart hedge-open resolution |
| `hlm_live_close_rest_execution_v1.py` | Lifecycle gates; delegates qty eligibility + qty |

Retire bridges when orchestration imports modular types directly.

## Observability (documented; not wired in 1b.5)

| Event | Fields |
|-------|--------|
| `close_rest_qty_calculated` | symbol, trade_generation, correlation_id, long_qty, short_qty, calculated_qty, rejection_reason |
| `close_rest_trigger_calculated` | hedge_open_price, signed_offset, trigger_price |
| `close_rest_calculation_rejected` | rejection_reason |

`ComponentId.STRATEGY_CLOSE_REST` at orchestration boundary only.

## Tests

`tests/hlm_v2/test_close_rest_calculator.py`, `tests/hlm_v2/fixtures/close_rest_baseline_599d08ef.json`, `test_hlm_close_rest_offset_v1.py`

## Migration status

Phase **1b.5** — baseline calculation authoritative; execution/preview wiring unchanged.