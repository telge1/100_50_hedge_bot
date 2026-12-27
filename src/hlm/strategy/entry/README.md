# Entry calculator

## Purpose

Baseline (`599d08ef`) deterministic entry math only:

- **Qty:** `resolve_main_long_open_qty` / `resolve_main_short_open_qty` — `round_qty(planned_q0)` or Variant-B adopt/block rules.
- **Limit price:** `compute_entry_limit_price` — tick-round operator limit (not market price discovery).
- **Validation:** `validate_entry_strategy_fields` — symbol, planned qty, limit required for Limit type.

Operator-configured `planned_long_qty` is rounded to exchange step, not recomputed from market data.

## Owned state

None.

## Public interface

See `hlm.strategy.entry` exports.

## Allowed dependencies

`hlm.strategy.hedge.round_qty`.

## Forbidden dependencies

Instrument metadata fetch, session/preview/chart, execution gates, observability logging.

## Bridges

| Legacy | Role |
|--------|------|
| `hlm_live_qty_state_v1.resolve_action_qty` | main_long_open / main_short_open branches |
| `hlm_live_entry_preparation_v1.validate_entry_config` | strategy fields + preview lifecycle gates |
| `hlm_live_conditional_prepare_v1` | `_validate_trigger`, entry qty string format |

## Observability (documented; not wired)

| Event | Fields |
|-------|--------|
| `entry_qty_calculated` | planned_q0, resolved_qty, rule, variant, adopt flag |
| `entry_price_calculated` | raw_limit, tick_rounded_price |
| `entry_calculation_rejected` | rejection_reason |

`ComponentId.STRATEGY_ENTRY` at orchestration boundary.

## Tests

`tests/hlm_v2/test_entry_calculator.py`, `fixtures/entry_baseline_599d08ef.json`

## Migration status

Phase **1b.6** — qty/limit/validation authoritative; prepare/link/execution unchanged.