# Persistence

## Purpose
Isolated atomic accounting ledger I/O and restart recovery (fills + durable exec ids in one document).

## Owned state
Test/harness files under configured ``root`` only — **not** production ``hlm_live_real_exec_v1`` or worker ``user_data`` until operator cutover.

## Public interface
``AccountingPersistenceScope``, ``IsolatedAccountingPersistencePort``, ``recover_accounting_from_port``, ``DurableExecutionIdStore``.

## Allowed dependencies
``hlm.accounting``, ``hlm.observability``, stdlib I/O.

## Forbidden dependencies
``hlm.reconciliation`` (REST gate uses typed evidence only), production session stores, exchange writes.

## Tests
``tests/hlm_v2/test_accounting_persistence_recovery.py``

## Migration status
Phase 3c.2 — mirrors worker ``ledger_*.json`` + ``PersistedExecDedupe`` intent in one atomic artifact for recovery; production still uses legacy split files.