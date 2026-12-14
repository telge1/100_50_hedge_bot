# Phase 3c.2 — Accounting Persistence and Restart Recovery

**Verdict:** `HLM_MODULAR_V2_PHASE3C2_ACCOUNTING_PERSISTENCE_RECOVERY_DEV_VERIFIED`

## Reused production mechanisms (not cut over)

| Legacy | V2 port mirror |
|--------|----------------|
| `hlm_worker_engine_v1` `ledger_*.json` + `replay_ledger` | `AccountingLedgerDocument.fills` + `recover_accounting_from_port` |
| `PersistedExecDedupe` (`hlm_recovery_v1`) | `seen_execution_ids` in same atomic document |
| `hlm_live_real_store_v1` `_atomic_write_json` | `persistence/atomic_io.py` |
| `execution_accounting_pending` / TG21 gate flags | Preserved on document; blockers on recovery |
| `hlm_execution_accounting_gate_convergence_v1` | Pending keys surface as recovery blockers |
| REST position completeness | `RecoveredPositionRestEvidence` gate |

## Design

Single atomic JSON (`hlm_accounting_ledger_v1`): fills, durable exec ids, `ledger_revision`, scope, `execution_accounting_pending`. No new database.

## Remaining production limitations

- Production still writes **split** ledger file + separate dedupe file until worker cutover.
- `hlm_live_real_store_v1` session fields are not migrated to V2 port.
- In-memory `ExecutionIdentityRegistry` remains reconciliation-only; restart safety uses `DurableExecutionIdStore`.
- Flat accounting recovery (`hlm_flat_accounting_recovery_v1`) not wired to V2 port in this phase.

## Tests

`tests/hlm_v2/test_accounting_persistence_recovery.py` — restart BE parity, dedupe, stale TG, interrupted write, incomplete REST, pending flags, mirrored cycles.

## Phase 3c.1 checkpoint

Preserved: tag `HLM_MODULAR_V2_PHASE3C1_CENTRAL_ACCOUNTING_FOUNDATION_DEV_VERIFIED` on `ed37e13f`.