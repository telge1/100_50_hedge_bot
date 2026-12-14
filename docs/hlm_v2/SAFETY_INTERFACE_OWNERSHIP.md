# Safety and execution authorization ownership (Phase 3a.3)

## Authoritative legacy guards (production)

| Guard | Module | Injected via |
|-------|--------|--------------|
| Exchange write block | `hlm_exchange_write_guard_v1` | `AuthorizationContext.exchange_writes_allowed` |
| Dual REAL arm | `hlm_live_p6_real_gate_v1` | `AuthorizationContext.real_execution_armed` |
| Coordinator writes | `hlm_trade_coordinator_v1.require_coordinator_write_authorization` | `CoordinatorAuthorizationSnapshot` |
| Order link ownership | `hlm_order_ownership_v1.order_belongs_to_setup` | `CentralExecutionPort` callback |
| Execution audit | `hlm_execution_trace_v1` | Legacy executor (unchanged) |

V2 **does not** replace these modules — it evaluates injected snapshots at the central boundary.

## V2 central boundary (`src/hlm/safety/`)

| Component | Role |
|-----------|------|
| `ExecutionAuthorizationCredential` | One operation, one credential — no cross-operation reuse |
| `evaluate_central_execution_safety` | Session, link + **order-id** ownership, fingerprint, stale snapshot, coordinator, evidence |
| `immutable_fingerprint` / `fingerprint.py` | Binds credential to exact request parameters |
| `InFlightOperationGuard` (execution port) | In-process duplicate / concurrent transport block |
| `CentralSafetyPolicy` | Default: session required; link ownership when link present; order-id ownership on amend/cancel without link |
| `classify_operation_risk` | Risk-increasing vs reducing (cancel, reduce-only) |
| `resubmit_rejection_for_prior_outcome` | No auto-resubmit after `ACK_AMBIGUOUS` |
| `bypass_inventory.py` | Remaining legacy bypass paths + cutover notes |

## Execution port integration

`CentralExecutionPort` calls `evaluate_central_execution_safety` before transport. Rejected → **zero transport calls**.

Default policy requires `ExecutionSessionBinding` for session-bound trading.

## SHORT REAL

`short_primary_real_permitted` default **false** — unchanged blocker.

## Bypass paths (summary)

See `src/hlm/safety/bypass_inventory.py` — executor direct, trading-stop prep, Order Lab, hedge wrappers, worker WS fill path.