# Execution interface ownership (Phase 3a.1)

## Production authority (unchanged)

| Responsibility | Authoritative module |
|----------------|---------------------|
| REAL submit / amend / cancel | `hlm_live_real_execution_v1.HlmLiveRealExecutor` |
| Prepare → OM ops routing | `hlm_central_order_ops_bridge_v1` |
| Lab-verified payload builders | `hlm_central_order_engine_v1` |
| OM load + capability audit | `hlm_canonical_order_manager_v1` |
| HTTP POST transport | pools `BybitOrderManager` via canonical OM |
| Dual REAL arm | `hlm_live_p6_real_gate_v1` |
| Diagnostic write block | `hlm_exchange_write_guard_v1` |
| Coordinator trading authorization | `hlm_trade_coordinator_v1` (+ autonomous paths) |
| Order link setup ownership | `hlm_order_ownership_v1` |
| Post-ack confirm / terminal wait | `hlm_live_*_confirm_v1`, `hlm_live_order_terminal_v1` |
| Execution JSONL audit | `hlm_execution_trace_v1` |

**Bypass / alternate paths (still legacy, not V2):**

- Direct `CentralOrderOperations` from Order Lab and tests (same transport as HLM).
- `dispatch_trading_stop_prep` for TP/SL native trading-stop APIs (not unified in V2 port yet).
- Hedge/entry execution wrappers (`hlm_hedge_execution_v1`, `hlm_live_rehedge_execution_v1`, close-rest execution) that call executor methods.
- Dry-run when `real_execution_armed()` is false (`central_ops_for_order_manager`).

## V2 safety boundary (Phase 3a.3)

Central authorization: `src/hlm/safety/` — see `SAFETY_INTERFACE_OWNERSHIP.md`. `CentralExecutionPort` requires `ExecutionAuthorizationCredential` and evaluates safety before `CanonicalOrderOperationsTransport`.

## V2 modular authority (foundation + adapter)

| Responsibility | Path |
|----------------|------|
| Typed requests / results | `src/hlm/execution/models.py` |
| Authorization gate | `src/hlm/execution/authorization.py` |
| Direction leg builders | `src/hlm/execution/direction_mapping.py` |
| Port | `src/hlm/execution/port.py` (`CentralExecutionPort`) |
| Transport protocol | `src/hlm/execution/transport.py` |
| Canonical OM adapter | `src/hlm/execution/canonical_ops_transport.py` → `CentralOrderOperations` |
| Legacy routing parity | `canonical_ops_routing.py` ≡ `dispatch_prepared_order` |
| Result semantics | `exchange_result_mapping.py` (ack / reject / ambiguous) |
| Session / link guards (V2 layer) | `session.py` + optional `CentralExecutionPort` hooks |
| Component diagnostics | `ComponentId.ORDER_EXECUTION`, `EXECUTION_TRACE_BRIDGE` |
| Legacy responsibility registry | `src/hlm/execution/legacy_responsibilities.py` (reference constants, no I/O) |

Production still uses legacy executor → bridge → `CentralOrderOperations`. V2 adapter is dev/test wired only (stub OM, dry-run, or fake OM).

## Idempotency and ambiguous responses

| Concern | Owner |
|---------|--------|
| Setup-scoped `orderLinkId` | `hlm_order_ownership_v1` |
| Duplicate fill / accounting rows | Worker engine + execution WS (legacy); not duplicated in V2 |
| Ack without confirmed open order | `confirm_*` + `resolve_order_terminal` in executor |
| Transport timeout / unknown ack | Executor maps to `exchange_error` / terminal poll — V2 returns `ACK_AMBIGUOUS` at port layer only |

## Direction

`DirectionProfile` from `hlm.core.direction` is mandatory on requests. **SHORT PRIMARY REAL** remains blocked unless `AuthorizationContext.short_primary_real_permitted` is explicitly true (production default false).

## Exchange Phase 2 production blockers

All nine blockers in `PHASE_2_EXCHANGE_DEVELOPMENT_ACCEPTANCE.md` remain binding for read paths; execution cutover adds executor/worker coordination separately — not cleared by 3a.1.