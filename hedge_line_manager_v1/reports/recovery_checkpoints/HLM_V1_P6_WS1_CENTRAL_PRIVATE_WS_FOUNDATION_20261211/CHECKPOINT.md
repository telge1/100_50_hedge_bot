# HLM V1 P6-WS-1 — Central private WebSocket foundation

**Date:** 2026-12-11  
**Pre-change tag:** `recovery-pre-hlm-p6-ws1-central-private-ws-20261211T1351Z`  
**Branch:** `hlm-p6/latency-development-10c46061`  
**Scope:** P6-WS-1 only (readiness, heartbeat, panel ensure, entry gate). No order/position authority redesign.

## Operator approvals embodied

- Alternative B subscriptions unchanged (`position.linear`, `order.linear`, `execution.linear`, `execution.fast.linear`).
- Panel-first WS start with active-session recovery on dashboard worker startup.
- Direction-neutral central service (physical idx 1/2; S2 `DirectionProfile` reference via `hlm_direction_ws_contract_v1.py`).

## Rollback

```bash
git checkout recovery-pre-hlm-p6-ws1-central-private-ws-20261211T1351Z
```

Production `05cb76dc` unchanged until explicit deploy approval.