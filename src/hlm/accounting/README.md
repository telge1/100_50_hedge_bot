# Accounting

## Purpose
Idempotent fill ledger: physical LONG/SHORT qty/avg, realized **gross** P&L, conservative `fees_paid`, funding, `ledger_revision`.

## Owned state
Worker in-memory accounting snapshot (`HlmAccountingState`); no V2 persistence store in 3c.1.

## Public interface
`AccountingFill`, `AccountingState`, `apply_fill`, `replay_ledger`, `resolve_fill_fee`, `fee_policy.is_accounted_fill_action`. BE mapping: `hlm.strategy.break_even.break_even_input_from_accounting`.

## Allowed dependencies
`hlm.core.fee_policy`, internal accounting modules.

## Forbidden dependencies
`hlm.reconciliation`, `hlm.execution`, preview, exchange I/O.

## Migration status
Phase 3c.1 foundation — legacy `hlm_setup_ledger_v1` bridge; persistence in 3c.2.

## Fee policy
[FEE_POLICY.md](../../../docs/hlm_v2/FEE_POLICY.md)

## Tests
`tests/hlm_v2/test_central_accounting_foundation.py`, `tests/hlm_v2/test_fee_policy.py`, TG20/TG21 legacy accounting gates.