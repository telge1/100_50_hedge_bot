# HLM V1 P6-WS OBS-A — Correlation, modes, connection, queue

**Base:** `aaf5786a` (P6-WS-5 chart/panel projection)  
**Branch:** `feature/hlm-p6-ws-observability-v1`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-p6-ws-observability-dev`  
**Pre-change tag:** `recovery-pre-hlm-p6-ws-obs-a-20261211T1440Z`

## Scope

Reuse `hlm_execution_trace_v1` only. No extra worker, WS, ledger, or dashboard.

- Correlation envelope `_hlm_obs` with local `message_correlation_id` and separate `exchange_message_id`.
- Modes: keep `OFF`/`STANDARD`/`FULL`; add `NORMAL` (STANDARD-compatible) and `DEBUG`.
- Private WS connection/readiness/heartbeat/idle-timeout events.
- Bounded deque overflow identifies **evicted** vs **incoming**.
- Raw private trading payload emitted once at the receiver; wallet/auth excluded.

## Functional blockers (not fixed here)

- `MESSAGE_QUEUE` maxlen 4000 can drop older position/order/execution frames and desynchronize accounting. Do not raise the limit as a substitute. Coordinate readiness/resync with P6-WS-5A (Agent 2).
- Wake queue maxlen 500 can drop older wakes; policy unchanged (`appendleft` for exec-id hints).
