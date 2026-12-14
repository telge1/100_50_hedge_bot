# Reconciliation

## Purpose

Central **evidence-only** reconciliation: correlate REST positions, open orders, order history, and executions with session scope and direction roles. Production flat/post-fill/terminal loops remain legacy until cutover.

## Owned state

None (no ledger). `ExecutionIdentityRegistry` is in-process dedup for evaluation passes only.

## Public interface

| API | Role |
|-----|------|
| `CentralReconciliationEvaluator` | Typed evidence from V2 REST read results |
| `WsRestConfirmationCoordinator` | WS-triggered REST confirmation |
| `ingest_ws_rest_confirmation_evidence` | Isolated PA bridge (3b.2) |
| `OrderLifecycleState` / `OrderCorrelationKey` | Contracts |

## Allowed dependencies

`positions`, `exchange.bybit.rest` models, `core.direction`, `observability`.

## Forbidden dependencies

`execution` port, accounting mutations, state machine transitions, trading manager authorization.

## Tests
flat reconcile + retirement tests.

## Migration status

Phase **2b.6** — isolated worker harness (`IsolatedPrivateWsRestWorkerHarness`, default OFF) wired to compose-backed `RestRecoveryPort`.

Phase **3b.2** — optional `CentralPositionAuthority` on harness; `position_authority_bridge` ingests CONFIRMED evidence via `compose_snapshots` correlation (fake exchange only).

Phase **3b.3** — `evaluate.py` central order/execution/position evidence foundation (fake REST tests only).
