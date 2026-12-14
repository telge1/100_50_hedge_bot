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

Phase **2b.7:** HLM trading public **prices** use `src/hlm/exchange/bybit/websocket/public/` (`PublicMarketPricePort`) backed by existing REST ticker transport — no duplicate public WS. Pool/chart streams unchanged.

## V2 modular authority (Phase 2b.2 — dev only)

| Responsibility | Path |
|----------------|------|
| **Subscription profile** | `V2_HLM_SUBSCRIPTION_TOPICS` → `position.linear`, `order.linear` only |
| Transport + lifecycle | `transport.py`, `lifecycle.py`, `models.py` |
| Position/order normalization | `position_events.py`, `order_events.py`, `event_normalize.py` |
| Reconnect + REST recovery + continuous runtime | `reconnect_orchestrator.py`, `recovery_boundary.py`, `notification_boundary.py` |
| Structured logs | `ComponentId.WEBSOCKET_PRIVATE` → `websocket_private.log` |

**WS notifications ≠ authoritative exchange state.** REST recovery hook confirms positions/open orders after subscribe (fake port in CI).

Phase **2b.5:** `WsRestConfirmationCoordinator` performs targeted per-notification REST confirmation via injectable `RestRecoveryPort` — evidence only.

Phase **2b.6:** `IsolatedPrivateWsRestWorkerHarness` + `SnapshotComposeRestRecoveryPort` (real `compose_exchange_snapshot`, fake transport only). Opt-in `HLM_V2_ISOLATED_PRIVATE_WS_WORKER`. Production worker unchanged.

Legacy production profile (`hlm_worker_ws_v1`) still includes `execution.linear` (+ optional fast). **Not modified.**

No worker bridge. Execution-fill wake remains on legacy execution WS until REST-backed migration.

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