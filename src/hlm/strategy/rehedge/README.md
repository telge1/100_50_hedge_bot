# Re-hedge calculator

## Purpose

Pure Re-Hedge quantity math:

- **F4** `re_hedge_target_qty(Q0, short)` — snapshot open qty: `max(0, 0.5*Q0 - short)`, rounded.
- **Dynamic open** `compute_initial_rehedge_qty` — `max(0, 0.5*primary - (hedge_leg - pending_partial_tp))`.
- **Qty amend** `compute_required_rehedge_qty` — `max(0, 0.5*primary - hedge_leg - pending_other_open)`.

Rounding uses `hlm.strategy.hedge.round_qty` only.

## Owned state

None.

## Public interface

- `re_hedge_target_qty`, `compute_re_hedge_target_qty`
- `compute_initial_rehedge_qty`, `compute_required_rehedge_qty`
- `RehedgeTargetInput`, `InitialRehedgeQtyInput`, `RequiredRehedgeQtyInput`

## Allowed dependencies

`hlm.strategy.hedge` (F1 target + `round_qty`).

## Forbidden dependencies

Exchange I/O, session/preview/chart modules, lifecycle mutation, observability/logging imports, duplicate rounding.

## Bridges (retire when callers import modular directly)

| Bridge | Retirement criteria |
|--------|---------------------|
| `hlm_hedge_targets_v1.re_hedge_target_qty` | F4 callers use `hlm.strategy.rehedge` |
| `hlm_live_rehedge_qty_v1.initial_rehedge_qty` / `required_rehedge_qty` | Live path passes typed inputs at boundary; pending TP / open-order aggregation stays in legacy until orchestration migration |

## Observability (integration status)

**Calculator:** no logging (deterministic, I/O-free).

**Orchestration boundary (future / legacy today):** diagnostic events documented for migration:

| Event | Fields |
|-------|--------|
| `rehedge_qty_calculated` | symbol, trade_generation, correlation_id, long_qty, short_qty, pending_partial_tp, target, projected_leg, calculated_qty, rule |
| `rehedge_qty_rejected` | rejection_reason (`no_confirmed_long`, `rehedge_target_satisfied`, `below_qty_step`, …) |

Use `ComponentId.STRATEGY_REHEDGE` at invocation in approved phases — not inside this package.

## Tests

`tests/hlm_v2/test_rehedge_calculator.py`, `tests/hlm_v2/test_independent_baseline_equivalence.py`, fixtures `rehedge_f4_baseline_599d08ef.json` / `rehedge_dynamic_baseline_599d08ef.json` (see `tests/hlm_v2/fixtures/BASELINE_FIXTURES.md`), `dashboard/research_charts/tests/test_hlm_dynamic_rehedge_v1.py`

## Migration status

Phase **1b.4** — F4 + dynamic qty math authoritative in this package; legacy thin wrappers remain.