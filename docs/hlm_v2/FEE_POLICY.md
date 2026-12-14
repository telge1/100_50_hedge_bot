# HLM V2 conservative taker fee policy (binding)

## Rate

| Constant | Location | Value |
|----------|----------|-------|
| `CONSERVATIVE_TAKER_FEE_RATE` | `src/hlm/core/fee_policy.py` | `Decimal("0.00055")` (0.055%) |

`DEFAULT_FEE_CLOSE` in `hlm.strategy.break_even` re-exports the same rate.

## Executed fills (accounting ledger)

- Fee per fill: **`qty × execution_price × CONSERVATIVE_TAKER_FEE_RATE`**
- Applies equally to LONG and SHORT; all accounted actions (primary open, hedge open, partial TP, re-hedge, close-rest, final exit).
- **No** fees for amendments, cancellations, or unfilled quantity (those are not `AccountingFill` / ledger actions).

## Exchange-reported `execFee`

- Stored on `AccountingFill.fee` / `exchange_reported_fee` for reconciliation and reporting.
- **Not** added to `AccountingState.fees_paid` (avoids double-count with conservative estimates).

### Intentional difference from frozen baseline `599d08ef`

Legacy `hlm_setup_ledger_v1` used exchange `fee` when present, else the same `0.00055` notional estimate. V2 modular accounting **always** uses the conservative calculated fee for `fees_paid` while preserving exchange fees on the fill record. Sim fixtures with `fee=None` remain byte-identical; fills with explicit exchange fees diverge by design.

## Dynamic Break-even

- `fees_paid` on the ledger feeds `BreakEvenAccountingInput.fees_paid` (conservative sum).
- Future close fees at price / BE: `fee_rate × (long_qty + short_qty) × price` — **not** merged into `fees_paid`.
- Implemented in `hlm.strategy.break_even.calculator` (`DEFAULT_FEE_CLOSE`); helper `estimated_future_close_fees_at_price` in `hlm.core.fee_policy`.

## Tests

- `tests/hlm_v2/test_fee_policy.py`
- `tests/hlm_v2/test_central_accounting_foundation.py`
- `tests/hlm_v2/test_break_even_calculator.py` (legacy equivalence)