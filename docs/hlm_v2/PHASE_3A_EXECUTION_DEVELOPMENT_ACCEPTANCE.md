# Phase 3a — Central Execution development acceptance

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Functional baseline:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Exchange prior acceptance:** `HLM_MODULAR_V2_EXCHANGE_DEV_ACCEPTED_FOR_CENTRAL_EXECUTION_MIGRATION`

## Scope

Closes **Phase 3a Central Execution** (3a.1–3a.4) for **development acceptance** ahead of **Position Authority migration**. No production cutover or REAL arming.

## Phase evidence

| Phase | Deliverable | Verdict |
|-------|-------------|---------|
| 3a.1 | Typed `CentralExecutionPort`, fake transport | `HLM_MODULAR_V2_PHASE3A1_CENTRAL_EXECUTION_FOUNDATION_DEV_VERIFIED` |
| 3a.2 | `CanonicalOrderOperationsTransport` | `HLM_MODULAR_V2_PHASE3A2_CANONICAL_ORDER_MANAGER_INTEGRATION_DEV_VERIFIED` |
| 3a.3 | `src/hlm/safety/` central authorization | `HLM_MODULAR_V2_PHASE3A3_CENTRAL_SAFETY_AUTHORIZATION_DEV_VERIFIED` |
| 3a.4 | Fingerprints, dedup guard, order-id ownership | (this acceptance) |

References: `EXECUTION_INTERFACE_OWNERSHIP.md`, `SAFETY_INTERFACE_OWNERSHIP.md`, `PHASE_3A1`–`PHASE_3A3` verification docs.

## Architecture (confirmed)

```
CentralExecutionPort
  → evaluate_central_execution_safety (credential + fingerprint + session + ownership)
  → InFlightOperationGuard (single-flight / no duplicate transport per operation_id)
  → CanonicalOrderOperationsTransport → CentralOrderOperations → canonical OM (fake/stub in CI)
```

- **No second Order Manager** — `hlm_canonical_order_manager_v1` / `order_engine` remain authoritative.
- **No competing authorization engine** — legacy guard outcomes injected via `AuthorizationContext` and coordinator snapshot.
- **No persistent V2 execution ledger** — `InFlightOperationGuard` is in-process only; legacy order_map, coordinator pending actions, and REST confirm paths remain authoritative.

## Credential binding (3a.4)

`ExecutionAuthorizationCredential.immutable_fingerprint` must match `ExecutionSafetyRequest` (symbol, side/qty/trigger/price/order_id per operation). Parameter drift → `authorization_credential_mismatch` with **zero transport**.

`AuthorizationContext.authorized_trade_generation` vs active request generation → `stale_authorization_snapshot`.

## Duplicate protection

| Scenario | Behavior |
|----------|----------|
| Same credential / operation_id resubmit | `duplicate_operation_submission`, no second transport |
| Concurrent same operation_id | One transport; peer rejected |
| Changed qty/price/target with same credential | Fingerprint mismatch before transport |
| After ambiguous/first transport completion | Guard blocks repeat; REST reconciliation via legacy (no auto-resubmit) |

## Amend / cancel ownership

When `orderLinkId` absent, amend/cancel require injectable `order_id_belongs_to_setup` — missing registry → `ownership_check_required` (no bypass).

## LONG / SHORT

Mirrored flows in integration tests; **SHORT REAL** remains blocked (`short_primary_real_permitted=False`). Risk-reducing ops (cancel, reduce-only create) do not require exchange-evidence flag; risk-increasing creates still require `exchange_evidence_confirmed` under default policy.

## Remaining runtime bypass paths (production)

| Path | Migration requirement |
|------|------------------------|
| `HlmLiveRealExecutor` direct | Wire `ExecutionAuthorizationCredential` + safety evaluate + submission guard before bridge |
| `dispatch_trading_stop_prep` | Extend safety request + coordinator action mapping |
| Order Lab direct `CentralOrderOperations` | Lab-only; production HLM must not bypass |
| Hedge/rehedge/close-rest wrappers | Coordinator snapshot + credential per op |
| Worker `execution.linear` fill wake | Exchange blocker P4; unchanged |
| Legacy executor without V2 port | **Still production authority** until cutover |

## Production integration blockers (not cleared)

- Exchange slice blockers P1–P9 (`PHASE_2_EXCHANGE_DEVELOPMENT_ACCEPTANCE.md`)
- Live guard readers not yet wired to V2 port on :3000
- No personal REAL re-verify on V2 execution path
- `order_id_belongs_to_setup` production adapter (open-order / order_map lookup) not armed
- Production `InFlightOperationGuard` must align with coordinator pending-action lifecycle at cutover

## Regression gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **374 passed** |
| Legacy 62 + 49 | **111 passed** |
| Legacy 62 no `src` | **62 passed** |

## Verdict

### `HLM_MODULAR_V2_EXECUTION_DEV_ACCEPTED_FOR_POSITION_AUTHORITY_MIGRATION`

**Development acceptance** for Central Execution is complete. **Not production ready.**

**STOP** — do not begin Position Authority implementation in this checkpoint unless separately authorized.