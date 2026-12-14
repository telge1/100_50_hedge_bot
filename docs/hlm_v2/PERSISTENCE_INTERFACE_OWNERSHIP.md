# Persistence interface ownership (Phase 3c.2)

## Production authority (unchanged)

| Writer | Path |
|--------|------|
| REAL session | `hlm_live_real_store_v1` |
| Worker fills ledger | `hlm_worker_engine_v1` `_persist_fills` |
| Exec dedupe markers | `hlm_recovery_v1.PersistedExecDedupe` |

## V2 modular (isolated)

| Role | Module |
|------|--------|
| Scope / document | `persistence/scope.py`, `document.py` |
| Atomic I/O | `persistence/atomic_io.py` |
| Isolated port | `persistence/store.py` |
| Durable dedupe | `persistence/durable_dedupe.py` |
| Recovery + apply | `persistence/recovery.py` |
| REST gate | `persistence/rest_gate.py` |

Default **no** writes to production `user_data` — harness/test roots only.

## Accounting integration

Recovery replays via `hlm.accounting.replay_ledger` (conservative fee policy unchanged). Dynamic BE via `break_even_input_from_accounting` after recovery.