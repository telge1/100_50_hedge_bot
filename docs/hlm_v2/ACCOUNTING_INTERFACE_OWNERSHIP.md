# Central accounting interface ownership (Phase 3c.1)

## Production authority (unchanged)

| Responsibility | Authoritative module |
|----------------|---------------------|
| Worker fill replay | `hlm_worker_engine_v1` → `hlm_setup_ledger_v1` bridge |
| Execution accounting recovery | `hlm_worker_execution_accounting_recovery_v1` |
| Accounting recovery gate | `hlm_execution_accounting_gate_convergence_v1` |
| Session / setup persistence | Worker state + dashboard session stores |
| Combined BE (runtime) | `hlm_combined_be_v1` bridge → `hlm.strategy.break_even` |

No new persistent ledger in V2 foundation.

## V2 modular authority (foundation)

| Responsibility | Path |
|----------------|------|
| Conservative fee rate | `core/fee_policy.py` |
| Fill / state models | `accounting/models.py` |
| Idempotent replay | `accounting/ledger.py` |
| BE input mapping | `strategy/break_even/accounting_input.py` |
| Execution action fee eligibility | `accounting/fee_policy.py` |
| Legacy bridge | `research_charts/hlm_setup_ledger_v1.py` |

## Competing writers (inventory)

| Writer | Role |
|--------|------|
| `apply_fill` / `replay_ledger` | Sole math for worker accounting state |
| Reconciliation `ExecutionIdentityRegistry` | Dedup evidence only — does not mutate `fees_paid` |
| Position authority | Qty hints — not accounting ledger |

## Phase 3c.2 persistence (isolated port)

| Role | Path |
|------|------|
| Atomic ledger + dedupe document | `persistence/document.py` |
| Restart recovery | `persistence/recovery.py` |
| Durable exec ids | `persistence/durable_dedupe.py` |
| Ownership | [PERSISTENCE_INTERFACE_OWNERSHIP.md](PERSISTENCE_INTERFACE_OWNERSHIP.md) |

Production worker/session stores remain authoritative until operator cutover.

## Fee semantics

See [FEE_POLICY.md](FEE_POLICY.md).