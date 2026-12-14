# Central state snapshot contract (Trading Manager preview)

Single immutable, revision-bound read model produced by **`IntegratedCentralStateComposer`** in the isolated V2 worker harness. Production worker / `:3000` **does not** consume this yet.

## Producer (3d.2)

```
WsRestConfirmationEvidence
  → CentralPositionAuthority (isolated ingest)
  → integrate_central_reconciliation_after_evidence
  → optional accounting recovery (isolated persistence port)
  → IntegratedCentralStateComposer.compose
  → IntegratedCentralStateSnapshot
```

State derivation delegates to **`CentralStateDerivationEvaluator`** → legacy `build_central_state_snapshot` (LEG-003). No orders are placed or amended by this path.

## Scope (must align)

| Field | Source |
|-------|--------|
| `symbol` | Harness + session |
| `live_setup_id` | Harness + session |
| `trade_generation` | Harness + session + evidence scopes |
| `account_scope` | Harness |
| `primary_side` | Harness / `DirectionProfile` |
| `state_revision` | Session document (optimistic concurrency) |
| `correlation_id` | WS REST confirmation correlation |

Misaligned scope fields produce `scope_alignment_blockers` and force `lifecycle_confirmation_eligible=False` (except S0/S1 setup-only states with other blockers).

## Snapshot body

| Field | Meaning |
|-------|---------|
| `main_state` | S0–S10 (legacy semantics) |
| `order_substates` | Parallel order lifecycle facets |
| `flat_evidence` | Flat / exit evidence bundle |
| `derivation_reasons` | Legacy derivation trace |
| `position_observation_revision` | PA bundle revision when present |
| `ledger_revision` | Accounting ledger revision when present |
| `fees_paid` | Conservative 0.055% policy totals when accounting overlay present |

## Gates (not interchangeable)

| Flag | Meaning |
|------|---------|
| `lifecycle_confirmation_eligible` | May treat lifecycle as **confirmed for advancement** in a future TM. `False` = defer only; does not mean flat or complete. |
| `trading_authorization_eligible` | **Always `False`** from this composer. REAL/mock writes remain `hlm.safety` + legacy guards. |
| `evidence_blockers` | Reconciliation / PA / accounting recovery / scope alignment |

**Rule:** `lifecycle_confirmation_eligible=False` must **not** be read as trading authorization, coordinator allow, or exchange write permission.

## Future Trading Manager

- Subscribe to `IntegratedCentralStateSnapshot` after each confirmed evidence pass (isolated harness today).
- Use `main_state` + substates for orchestration **only when** `lifecycle_confirmation_eligible` is true and safety evaluation passes separately.
- Dynamic BE inputs: accounting overlay on session + `break_even_input_from_accounting` (fee policy unchanged).

## Tests

`tests/hlm_v2/test_central_state_machine_integration.py`