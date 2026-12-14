# Phase 3a.2 — Canonical Order Manager integration verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Prior:** `HLM_MODULAR_V2_PHASE3A1_CENTRAL_EXECUTION_FOUNDATION_DEV_VERIFIED`

## Integrated call path (dev / fake only)

```
CentralExecutionPort
  → AuthorizationContext + optional ExecutionSessionBinding / order_link ownership
  → CanonicalOrderOperationsTransport
  → canonical_ops_routing.dispatch_*_via_canonical_ops
  → order_engine.CentralOrderOperations
  → load_canonical_order_manager_stub() | tests.FakeBybitOrderManager
```

Legacy production path unchanged: `HlmLiveRealExecutor` → `dispatch_prepared_order` → same `CentralOrderOperations` class.

## Payload equivalence

Dry-run `request_body` from adapter vs `hlm_central_order_ops_bridge_v1.dispatch_prepared_order` — exact match for:

- Primary market open (LONG / SHORT)
- Hedge stop open (LONG / SHORT)
- Partial hedge close (conditional reduce on hedge leg)

## Mirrored scenarios (tests)

| Scenario | Evidence |
|----------|----------|
| Primary open | Parametrized equivalence + integrated dry-run |
| Hedge open | Parametrized equivalence |
| Partial hedge close | Equivalence |
| Re-hedge trigger amend | Dry-run amend; live fake asserts `/v5/order/amend` + stable `orderId` |
| Cancel | Dry-run cancel |
| SHORT REAL | V2 auth still blocked without `short_primary_real_permitted` |

## Outcome semantics

| Class | V2 phase | Notes |
|-------|----------|--------|
| Auth / session / foreign link | `AUTHORIZATION_REJECTED` | No transport call |
| Missing amend/cancel order id | `TRANSPORT_REJECTED` | Before submission |
| Transport exception | `TRANSPORT_REJECTED` | Before or without confirmed exchange body |
| `retCode != 0` with body | `EXCHANGE_REJECTED` | Confirmed exchange rejection |
| `retCode == 0` live | `ACK_ACCEPTED` | `exchange_acknowledged=True` |
| dry_run | `ACK_ACCEPTED` | `exchange_acknowledged=False`, payload in `extra` |
| `exchange_post_failed` / null raw after post | `ACK_AMBIGUOUS` | REST confirm via legacy modules; no duplicate submit in V2 |

## Remaining bypass paths

Legacy executor, `dispatch_trading_stop_prep`, hedge/rehedge execution modules, Order Lab direct ops, production `execution.linear` fill wake. Exchange production blockers P1–P9 unchanged.

## Regression gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **359 passed** |
| Legacy 62 + 49 (`src` on `PYTHONPATH`) | **111 passed** |
| Legacy 62 (no `src`) | **62 passed** |

## Verdict

### `HLM_MODULAR_V2_PHASE3A2_CANONICAL_ORDER_MANAGER_INTEGRATION_DEV_VERIFIED`

Fake/stub exchange only. No production cutover.

**STOP** — no runtime migration.