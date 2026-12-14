# Private WebSocket (Bybit)

## Purpose

Read-only private WebSocket **transport**, **lifecycle**, and **position/order event normalization** for modular V2.

**Binding subscription profile (operator):** `position.linear`, `order.linear` on one shared connection. No execution or wallet WS in V2 — individual fills, fees, and wallet/margin observations use read-only REST when required.

Legacy production (`hlm_worker_ws_v1`) may still subscribe to `execution.linear` (+ optional fast execution); that profile is **unchanged**.

Connection state and WS events are **not** exchange-complete truth. Missed details require REST reconciliation (see Phase 2a.8).

## Owned state

Per-`PrivateWebSocketLifecycle` instance only:

- `connection_generation` (distinct from HLM `trade_generation`)
- Control-plane state (`ConnectionState`)
- Subscription acknowledgement map for the active generation
- Epoch-scoped heartbeat evidence

No global singleton; no import-time connection.

## Public interface

- `V2_HLM_SUBSCRIPTION_TOPICS` — `position.linear`, `order.linear`
- `PrivateWebSocketLifecycle` — connect/auth/subscribe/heartbeat/shutdown
- `normalize_private_ws_message` — envelope + row normalization with generation gate
- `normalize_position_row` / `normalize_order_row` — typed Decimal contracts
- Injectable `PrivateWebSocketTransport` / `FakePrivateWebSocketTransport`
- Protocol helpers on `transport.py`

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
- `tests/hlm_v2/test_exchange_bybit_websocket_private_event_normalize.py`

## Reconnect and REST recovery (2b.3)

- `PrivateWsReconnectOrchestrator` — bounded backoff, resubscribe `V2_HLM_SUBSCRIPTION_TOPICS`, then `RestRecoveryPort`
- WS events: notification only (`authoritative_exchange_evidence=False`)
- Pending buffer during recovery; overflow invalidates completeness

## Continuous runtime (2b.4)

- After recovery: one receive loop + lifecycle heartbeat (20s default)
- `PrivateWsNotificationPort` — read-only delivery for future worker bridge
- Injectable `async_sleep` for tests only; production uses `asyncio.sleep`

## WS-triggered REST confirmation (2b.5)

- `PrivateWsNotification` carries `symbols` + `confirmation_scopes` from normalized rows.
- Per-event confirmation: `src/hlm/reconciliation/ws_rest_confirmation.py` (not wired into orchestrator yet).

## Migration status

Phase **2b.5** — confirmation coordinator dev-verified. Orchestrator still delivers via `PrivateWsNotificationPort` only. Production unchanged.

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