# Central execution (Phase 3a.1 foundation)

## Purpose

Single typed write interface for **LONG Primary** and **SHORT Primary** using `DirectionProfile` leg mapping. Transport is injectable; production continues to use the legacy chain until a later cutover adapter.

## Public interface

| Type | Role |
|------|------|
| `CreateOrderRequest` / `AmendOrderRequest` / `CancelOrderRequest` | Bybit fields: symbol, side, `positionIdx`, qty, price, trigger, reduce-only, order / link IDs |
| `AuthorizationContext` | Coordinator allow, exchange-write allow, dual REAL arm, short-primary REAL permit |
| `OperationIdentity` | `operation_id`, `correlation_id`, setup / generation / link |
| `ExecutionOperationResult` | Ack vs fill separated — `exchange_acknowledged` ≠ `fill_confirmed` |
| `CentralExecutionPort` | Authorization gate → `ExecutionTransportPort` |
| `direction_mapping` builders | Primary open, hedge stop, reduce-only hedge close |

## Owned state

None at the V2 port layer; order identity and session ownership remain legacy until cutover.

## Allowed dependencies

`hlm.core.direction`, `hlm.observability` (component logs + trace bridge note). No legacy `research_charts` imports in this package.

## Forbidden dependencies

Strategy calculators, duplicate Order Manager, live HTTP in foundation tests only via fakes.

## Legacy authority (unchanged in production)

See `legacy_responsibilities.py` and `docs/hlm_v2/EXECUTION_INTERFACE_OWNERSHIP.md`.

- OM: `hlm_canonical_order_manager_v1` → pools `BybitOrderManager`
- Dispatch: `hlm_central_order_ops_bridge_v1` → `order_engine.CentralOrderOperations`
- Executor: `hlm_live_real_execution_v1`
- Audit: `hlm_execution_trace_v1` when `HLM_EXECUTION_TRACE_MODE` enabled

## Canonical OM adapter (Phase 3a.2)

`CanonicalOrderOperationsTransport` → `order_engine.CentralOrderOperations` (stub or fake `BybitOrderManager`). Routing parity: `canonical_ops_routing.py` / legacy `dispatch_prepared_order`. No second OM.

Optional `ExecutionSessionBinding` + `order_link_belongs_to_setup` on `CentralExecutionPort` (does not replace legacy guards at cutover).

## Submission guard (Phase 3a.4)

`InFlightOperationGuard` on `CentralExecutionPort` — blocks duplicate/concurrent transport per `operation_id` (in-process; complements legacy idempotency).

## Migration status

Phase 3a execution development accepted — see `PHASE_3A_EXECUTION_DEVELOPMENT_ACCEPTANCE.md`. No runtime cutover.

## Tests

`test_execution_central_foundation.py`, `test_execution_canonical_ops_integration.py`, `test_execution_safety_finalization.py`