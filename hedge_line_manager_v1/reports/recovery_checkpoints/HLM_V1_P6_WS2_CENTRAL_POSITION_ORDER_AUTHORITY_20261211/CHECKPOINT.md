# HLM V1 P6-WS-2 — Central position and order authority

**Pre-change tag:** `recovery-pre-hlm-p6-ws2-position-order-authority-20261211T1405Z`  
**Parent:** P6-WS-1 `0b78c900` / `recovery-hlm-p6-ws1-central-private-ws-verified-20261211T1359Z`  
**Branch:** `hlm-p6/latency-development-10c46061`

## Scope

- WS `position.linear` → canonical position authority (per physical idx 1/2)
- WS `order.linear` → central order observations + session `order_authority` / `order_map` patches
- Lifecycle evidence module (no ledger fabrication, no coordinator bypass)
- Pre-submit private WS gate at final `submit_prepared_order` boundary
- Execution topics unchanged; `execution.fast.linear` not removed

## SHORT integration contract (for independent SHORT worktree)

- Consume shared modules: `hlm_ws_position_normalize_v1`, `hlm_order_authority_integration_v1`, `hlm_exchange_lifecycle_evidence_v1`
- Pass `primary_position_idx` from S2 `DirectionProfile` into `assess_primary_entry_lifecycle_evidence` only (strategy layer)
- No separate WebSocket client; no SHORT-only authority stores
- REAL SHORT remains blocked until SHORT strategy verified

## Rollback

```bash
git checkout recovery-pre-hlm-p6-ws2-position-order-authority-20261211T1405Z
```