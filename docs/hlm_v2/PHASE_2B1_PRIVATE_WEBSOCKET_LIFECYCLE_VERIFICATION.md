# Phase 2b.1 — Private WebSocket lifecycle verification

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Pre-change checkpoint:** `7a469c48b891f93632ec330f71acc9e2f3dcbbe3`  
**REST acceptance:** `0f797c8ab1f043f5b14c59c6fc7ec6867e8e2508`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Original connection ownership

| Piece | Owner |
|-------|--------|
| Live private socket + reconnect | `HlmWorkerWsClient` (`hlm_worker_ws_v1.py`) |
| Ensure / overflow / REST resync | `hlm_private_ws_service_v1.py` |
| Readiness gating | `hlm_private_ws_readiness_v1.py` |
| Autonomous worker thread | `hlm_autonomous_worker_v1.py` |

No changes to production modules in 2b.1.

## V2 transport boundary

- `PrivateWebSocketTransport` / `FakePrivateWebSocketTransport`
- `PrivateWsAuthSigner` — auth payload only; no credential load in `src/hlm`
- Control ops: connect, authenticate (send), subscribe (send), recv, ping, close
- **No** order create/amend/cancel

## Lifecycle states

`DISCONNECTED → CONNECTING → CONNECTED → AUTHENTICATING → AUTHENTICATED → SUBSCRIBING → SUBSCRIBED`

Failure paths: `DEGRADED → CLOSING → CLOSED`. Failed auth/sub never reaches `SUBSCRIBED`.

`connection_generation` increments per handshake attempt; distinct from HLM `trade_generation`.

## Authentication / subscription semantics

- Verified: auth success, auth rejection, auth timeout, subscribe rejection, partial topic ack (fail-closed)
- Late control ack for stale generation: rejected via `accept_late_control_message` + epoch guards
- Subscription ack does not assert exchange position state

## Connection generation isolation

- Recv/control handlers compare `epoch == connection_generation`
- Stale `recv_event` epochs return `None` without dispatch

## Heartbeat / disconnect

- Explicit `send_heartbeat_ping` + `check_heartbeat_timeout` (injectable monotonic clock)
- Optional `start_heartbeat_loop` — cancelled on `shutdown`; not started on import
- No reconnect/backoff loop in V2 component

## Resource ownership

- One `PrivateWebSocketLifecycle` instance per scope
- Idempotent `shutdown`; closes fake/live connection handle; cancels heartbeat task

## Observability

- `ws_private_*` events on `ComponentId.WEBSOCKET_PRIVATE`
- Logs: instance id, generation, states, topics (names only), heartbeat RTT, disconnect reason
- No API keys, signatures, or raw account payloads

## Equivalence evidence

- `is_auth_success` / `is_subscribe_success` / `is_pong_message` matched against `hlm_worker_ws_v1` in tests
- Full `HlmWorkerWsClient.run` loop **not** ported — documented limitation

## Legacy dependencies

None in `src/hlm` production code. Tests import legacy module for predicate equivalence only.

## Future slices

1. Reconnect/backoff/resubscribe orchestration bridge (worker-aligned)
2. Private event normalization (position/order/execution/wallet topics)
3. Readiness bridge without duplicate connection owner

## REST blockers (carried forward)

Shared `build_readiness`, REST transport pagination, wallet `or "0"`, no `:3000` REST/WS flags, no personal REAL verify.

## Verdict

`HLM_MODULAR_V2_PHASE2B1_PRIVATE_WEBSOCKET_LIFECYCLE_DEV_VERIFIED` when gates pass and tag pushed.