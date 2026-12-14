# Dynamic break-even

## Purpose
Combined BE price math (Decimal, P5A accounting convention). Single authoritative calculator for net P&L at a price, combined break-even price, and full status payload.

## Owned state
None.

## Public interface
- `BreakEvenAccountingInput` — fill-driven accounting snapshot (status, quantities, avgs, realized gross, fees, funding, ledger revision).
- `CombinedBreakEvenResult` / `HlmCombinedBeResult` — price, statuses, revision, fee breakout, net P&L at BE and mark.
- `combined_be_price`, `net_pnl_at_price`, `compute_combined_break_even`, `calculation_revision`.
- `DEFAULT_FEE_CLOSE` — same as `hlm.core.fee_policy.CONSERVATIVE_TAKER_FEE_RATE` (`0.00055`).

## Allowed dependencies
stdlib only (`decimal`, `dataclasses`, `hashlib`).

## Forbidden dependencies
Bybit/REST/WebSocket, session or preview I/O, dashboard/`research_charts` runtime (except legacy bridge importing this package).

## Tests
- `tests/hlm_v2/test_break_even_calculator.py`
- Legacy: `dashboard/research_charts/tests/test_hlm_p5a_combined_be_v1.py`

## Migration status
Phase 1b.1 complete — logic lives here; `dashboard/research_charts/hlm_combined_be_v1.py` is a thin legacy bridge.

## Legacy bridge retirement (LEG-001)

Retire `hlm_combined_be_v1.py` only when **all** of:

1. No remaining `from research_charts.hlm_combined_be_v1` / relative imports (including tests).
2. Production and regression `PYTHONPATH` includes `src` **or** an equivalent installed `hlm` package (no `sys.path` bootstrap).
3. `hlm_expected_exit_pnl_v1` no longer depends on private `_FC` / `_ZERO` from the bridge (use `DEFAULT_FEE_CLOSE` or local constants from this module).
4. `test_hlm_p5a_combined_be_v1.py` and `tests/hlm_v2/test_break_even_calculator.py` pass; Phase 1b.1 checkpoint regressions green.

Until then the bridge delegates only—**no formulas** in the legacy file.