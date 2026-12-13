# Phase 2b.4 — Private WebSocket continuous runtime verification

**Checkpoint (2b.4):** `bf121605d8d94778027bcd8f3c7d5fee8dd58135`  
**Recovery tag:** `recovery-hlm-modular-v2-phase2b4-private-ws-continuous-runtime-20261213T224512Z`  
**Prior checkpoint:** `c78f24cd0041e5e3ea727450878a2cb9da65787c` (2b.3)  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Verdict

`HLM_MODULAR_V2_PHASE2B4_PRIVATE_WS_CONTINUOUS_RUNTIME_DEV_VERIFIED`

## Task ownership

| Task | Owner |
|------|--------|
| Reconnect supervisor | `PrivateWsReconnectOrchestrator` worker (`run_reconnect_loop`) |
| Per-generation receive | Orchestrator `_receive_task` → `PrivateWebSocketLifecycle.recv_event` |
| Heartbeat scheduler | Lifecycle `_heartbeat_task` (started by orchestrator after recovery) |
| Handshake / socket | `PrivateWebSocketLifecycle` only |
| REST recovery | `RestRecoveryPort` injectable hook (fake in CI) |
| Notifications | `PrivateWsNotificationPort` (non-authoritative) |

No second connection owner. Production worker unchanged.

## Continuous runtime

After handshake + REST recovery: `RecoveryPhase.RUNNING`, heartbeat at **20s default** (`BYBIT_RECOMMENDED_HEARTBEAT_INTERVAL_SEC`), single receive loop normalizing position/order topics.

Disconnect: heartbeat deadline, recv terminal errors, lifecycle leaves `SUBSCRIBED`, orchestrator shutdown.

## Recovery buffer

Events during `HANDSHAKE` / `RECOVERY_*` buffered; on `RUNNING` drained as notifications (`was_recovery_buffered=True`). Overflow blocks runtime. Disconnect invalidates buffer. Never authoritative.

## `force_fresh` limitation

Flag documents intent only; real REST freshness enforcement remains future worker/REST integration.

## Out of scope (explicit)

Worker bridge, per-event REST confirmation, live exchange, trading authorization, Position Authority.

## REST production blockers

Carried from 2a.8 — unchanged.