# Private WebSocket (Bybit)

## Purpose

Read-only private WebSocket **transport boundary** and **connection lifecycle** for modular V2. Establishes connect → authenticate → subscribe → heartbeat control semantics without trading actions or Position Authority ownership.

Connection state is **not** exchange position truth. Missed events require explicit REST reconciliation (see Phase 2a.8 REST acceptance).

## Owned state

Per-`PrivateWebSocketLifecycle` instance only:

- `connection_generation` (distinct from HLM `trade_generation`)
- Control-plane state (`ConnectionState`)
- Subscription acknowledgement map for the active generation
- Epoch-scoped heartbeat evidence

No global singleton; no import-time connection.

## Public interface

- `PrivateWebSocketLifecycle` — `connect_and_handshake`, `send_heartbeat_ping`, `check_heartbeat_timeout`, `recv_event`, `shutdown`
- `PrivateWebSocketTransport` / `FakePrivateWebSocketTransport` — injectable socket
- `PrivateWsAuthSigner` — auth payload builder (signing external)
- Protocol helpers: `is_auth_success`, `is_subscribe_success`, `is_pong_message`, `subscribe_message`, `ping_message`
- Topic constants aligned with `hlm_private_ws_readiness_v1`

## Allowed dependencies

- `hlm.observability` (`ComponentId.WEBSOCKET_PRIVATE`)
- stdlib (`asyncio`, `json`, `dataclasses`, `enum`)

## Forbidden dependencies

- State machine, trading manager, accounting, execution writes
- Strategy calculators, chart/preview modules
- Dashboard / `research_charts` imports
- Live credentials or `websockets` network connect in unit tests

## Tests

- `tests/hlm_v2/test_exchange_bybit_websocket_private_lifecycle.py`
- Legacy equivalence helpers tested against `hlm_worker_ws_v1` in tests only

## Migration status

Phase **2b.1** — dev-verified lifecycle slice. Production owner remains `dashboard/research_charts/hlm_worker_ws_v1.py` + `hlm_private_ws_service_v1.py`. Reconnect/resubscribe orchestration and event normalization are **future** slices.

## REST relationship

- REST component unchanged (Phase 2a.8 dev accepted).
- WS disconnect does not imply confirmed-flat positions.
- Carry forward REST production blockers from `PHASE_2A8_REST_FINAL_ACCEPTANCE.md`.

## State transitions (summary)

| From | To | Trigger |
|------|-----|---------|
| DISCONNECTED | CONNECTING | `connect_and_handshake` |
| CONNECTING | CONNECTED | transport `connect` OK |
| CONNECTED | AUTHENTICATING | auth send |
| AUTHENTICATING | AUTHENTICATED | auth success |
| AUTHENTICATED | SUBSCRIBING | subscribe send |
| SUBSCRIBING | SUBSCRIBED | full required topic ack |
| * | DEGRADED → CLOSED | auth/sub/heartbeat/transport failure |
| * | CLOSING → CLOSED | `shutdown` |

Failed auth/subscription never reaches `SUBSCRIBED`.