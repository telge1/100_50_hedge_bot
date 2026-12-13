# WebSocket interface ownership (HLM Modular V2)

## Production authority (unchanged in Phase 2b.1)

| Responsibility | Authoritative module | Notes |
|----------------|---------------------|--------|
| Private WS connection + reconnect loop | `dashboard/research_charts/hlm_worker_ws_v1.HlmWorkerWsClient` | Async task owner in autonomous worker |
| WS ensure / REST post-subscribe sync | `hlm_private_ws_service_v1` | `ensure_private_ws`, overflow recovery |
| Epoch-scoped readiness | `hlm_private_ws_readiness_v1` | `connection_epoch`, heartbeat evidence |
| Credentials + HMAC auth payload | `hlm_worker_ws_v1.auth_message` + `manual_box` settings | Not duplicated in V2 |
| Worker status persistence | `hlm_worker_status_v1` | Legacy `ws.*` + `private_ws_readiness` |
| Trace / debug WS events | `hlm_execution_trace_obs_v1` | Production observability |

**Not HLM trading WS:** chart pool publishers, orderbook collectors, public market WS.

## V2 modular authority (Phase 2b.1 — dev only)

| Responsibility | Path |
|----------------|------|
| Injectable transport boundary | `src/hlm/exchange/bybit/websocket/private/transport.py` |
| Connection lifecycle + generation | `src/hlm/exchange/bybit/websocket/private/lifecycle.py` |
| Typed contracts | `src/hlm/exchange/bybit/websocket/private/models.py` |
| Structured logs | `ComponentId.WEBSOCKET_PRIVATE` → `websocket_private.log` |

No production cutover flag in this phase. Legacy worker remains the permanent connection owner until a later isolated bridge phase.

## REST coupling (read-only)

- WS `SUBSCRIBED` ≠ complete exchange state.
- Disconnect does not imply confirmed-flat positions.
- Missed events require REST reconciliation (`hlm_private_ws_service_v1` pattern).
- REST production blockers from Phase 2a.8 remain binding.

## Retirement targets

| Legacy | V2 replacement | Status |
|--------|----------------|--------|
| `hlm_worker_ws_v1` control-plane helpers | `transport.py` protocol predicates | Equivalence tested; worker not retired |
| Readiness integration | Future bridge to `hlm_private_ws_readiness_v1` | Planned 2b.x |
| Event normalization | Future slice | Not started |