# Phase 2b.3 — Private WebSocket reconnect, resubscribe and REST recovery verification

**Checkpoint (2b.3):** `c78f24cd0041e5e3ea727450878a2cb9da65787c`  
**Recovery tag:** `recovery-hlm-modular-v2-phase2b3-private-ws-reconnect-recovery-20261213T222244Z`  
**Prior checkpoint:** `9d1b05f6cc516af482ce3f7e827832ddbf69e536` (2b.2)  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Verdict

`HLM_MODULAR_V2_PHASE2B3_PRIVATE_WS_RECONNECT_RECOVERY_DEV_VERIFIED`

## Operator principle (binding)

- WebSocket events are **notification triggers** only.
- Fresh, complete REST evidence confirms exchange state for dependent trading decisions.
- A WS event alone must **not** authorize dependent trading actions.
- REST confirmation must not reuse stale cached exchange evidence.
- Repeated REST confirmation of already-processed state must not produce duplicate trading actions (**future** idempotency — not implemented in 2b.3).

## Bybit protocol (documented, not live-tested here)

Per [V5 WebSocket connect](https://bybit-exchange.github.io/docs/v5/ws/connect):

- Private streams on dedicated URL (separate from WebSocket order entry `/v5/trade`).
- Authenticate; wait for auth acknowledgement before subscribe.
- Subscribe; wait for subscribe acknowledgement.
- Ping heartbeat **~20s** (`BYBIT_RECOMMENDED_HEARTBEAT_INTERVAL_SEC = 20.0` in `models.py`).
- Reconnect after disconnect; avoid rapid connect/disconnect (e.g. 500 connections / 5 min per domain).

## Legacy ownership (unchanged in production)

| Concern | Authority |
|---------|-----------|
| Reconnect loop | `dashboard/research_charts/hlm_worker_ws_v1.py` — `HlmWorkerWsClient.run`, backoff `min(5 * reconnect_count, 60)` |
| REST resync after subscribe | `hlm_private_ws_service_v1.on_private_ws_subscribed_sync` / `_run_rest_exchange_sync` |
| Readiness / epoch | `hlm_private_ws_readiness_v1` |
| Ensure private WS | `hlm_private_ws_service_v1.ensure_private_ws` |
| Worker integration | `hlm_autonomous_worker_v1` |

Production still subscribes to `execution.linear` (and optional fast execution). **Not modified.**

## V2 components (isolated)

| Module | Role |
|--------|------|
| `reconnect_orchestrator.py` | `PrivateWsReconnectOrchestrator`: single worker task, backoff, session cycle, shutdown |
| `recovery_boundary.py` | `RestRecoveryRequest/Result`, `RestRecoveryPort`, `FakeRestRecoveryPort`, `RecoveryPendingBuffer`, `WsNotificationEnvelope` |
| `lifecycle.py` | Handshake, generation isolation, heartbeat helpers (2b.1) |
| `event_normalize.py` | Position/order normalization (2b.2) |

### Reconnect backoff defaults (`ReconnectBackoffConfig`)

| Field | Default | Rationale |
|-------|---------|-----------|
| `initial_delay_sec` | 1.0 | Avoid immediate tight reconnect loops |
| `max_delay_sec` | 60.0 | Aligns with legacy cap (`min(5*n, 60)`) |
| `multiplier` | 2.0 | Bounded exponential |
| `min_delay_sec` | 0.5 | Floor under jitter |
| `jitter_fraction` | 0.0 (off) | Set >0 for production jitter; injectable in tests |
| `handshake_timeout_sec` | 15.0 | Auth + subscribe bounded wait |
| `max_attempts` | `None` | Unbounded until shutdown (tests set finite) |

### Resubscription contract

1. Open transport  
2. Authenticate → auth ack (generation-scoped in lifecycle)  
3. Subscribe `position.linear`, `order.linear` only (`V2_HLM_SUBSCRIPTION_TOPICS`)  
4. Subscribe ack → phase `RECOVERY_REQUIRED`  
5. `RestRecoveryPort.run_recovery` with `force_fresh=True`, default scopes positions + open_orders  
6. `RECOVERY_COMPLETE` only when `ok`, `complete`, `evidence_fresh`, and `trading_authorized` is **false**

Subscribe success does **not** mean stream recovered or exchange state known.

### Connection-generation isolation

- Lifecycle bumps `connection_generation` per handshake; stale auth/sub/heartbeat acks rejected in 2b.1 tests (lifecycle path).
- Orchestrator ties REST recovery to handshake generation; mismatched/stale recovery results fail phase.
- Disconnect sets non-healthy stream phases immediately via lifecycle shutdown.

HLM **trade generation** is not touched by reconnect orchestrator.

### REST recovery boundary

- Injectable `RestRecoveryPort` — production will use existing REST component (future slice).
- Optional scopes: `order_history`, `execution_history` for accounting slices later.
- `FakeRestRecoveryPort` rejects `force_fresh=False` with `stale_cache_rejected`.

### Fresh REST confirmation (future contract, documented)

- WS notification → targeted `RestRecoveryRequest` with correlation ID (`pv2-rest-*`).
- `force_fresh=True` signals cache owners must not satisfy confirmation from pre-notification snapshots.
- Incomplete/conflicting sections → `RECOVERY_FAILED`; no assumed success.
- Interface does not create a second cache owner; integrates with REST package read APIs in later phases.

### Events during recovery

- `ingest_normalized_payload` wraps normalized messages in `WsNotificationEnvelope` with `authoritative_exchange_evidence=False`.
- During `HANDSHAKE`, `RECOVERY_REQUIRED`, `RECOVERY_IN_PROGRESS`: bounded `RecoveryPendingBuffer`.
- Buffer overflow sets overflow flag and discards — completeness invalidated; requires recovery handling.
- Does not invent atomic REST/WS ordering; snapshot/event ordering deferred to future reconciliation.

### Resource lifecycle (test evidence)

- `test_repeated_cycles_no_duplicate_worker_tasks`: multiple healthy sessions without duplicate worker tasks.
- `test_shutdown_during_backoff`: shutdown cancels backoff wait.
- Orchestrator `shutdown` cancels worker, receive, backoff tasks; lifecycle shutdown.

### Observability

`ComponentId.WEBSOCKET_PRIVATE` → `websocket_private.log`:

- `ws_private_stream_phase`, `ws_private_reconnect_backoff`, recovery transitions, orchestrator shutdown.
- Correlation IDs preserved on recovery requests.
- No credentials, signatures, or raw private payloads in logs.

### Remaining execution-topic dependencies

| Legacy consumer | Future replacement |
|-----------------|-------------------|
| `execution.linear` fill wake / fast path | `order.linear` notification + REST execution list confirmation |
| Execution accounting from WS fills | REST execution history scope when required |
| Private WS readiness tied to execution topics | Readiness after REST recovery complete + worker bridge |

### REST production blockers (carried from 2a.8)

Shared readiness builders, transport pagination edge cases, wallet semantics — unchanged; no production REST cache changes in 2b.3.

## Regression gates (this phase)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | 268 passed |
| Legacy 62-test bundle (with/without `src` on PYTHONPATH) | 62 + 62 passed |
| Combined 49-case legacy gate | 49 passed |
| New: `test_exchange_bybit_websocket_private_reconnect_recovery.py` | 9 passed |

All tests use fake transport and `FakeRestRecoveryPort` only.

## Out of scope (explicit)

Worker integration, trading authorization, Position Authority, accounting ledger, state machine, chart/pool changes, live exchange, production deploy.