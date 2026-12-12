# HLM V1 — private WebSocket disarmed connection independence

**Date (UTC):** 2026-12-12  
**Base:** `e985c39fcf968e0141d116d8c80b13cddd4a2fa2` (unified branch)

## Root cause

`hlm_autonomous_worker_v1._run_ws_loop` and `_immediate_private_ws_recovery_required` gated the central private WebSocket on `real_execution_armed()`. Panel-first `ensure_private_ws` could therefore complete REST sync while **no live WS** started under disarm. Legacy `ws.*` fields without matching `connection_epoch` were merged into readiness and presented as current-process connection evidence.

## Correction (narrow)

| Module | Change |
|--------|--------|
| `hlm_autonomous_worker_v1.py` | `_private_ws_connect_permitted()` uses `HLM_PRIVATE_READ_ENABLED`; WS loop no longer requires REAL arming; session recovery WS unchanged semantically |
| `hlm_private_ws_readiness_v1.py` | Epoch-aligned legacy `ws` merge only; `detach_stale_legacy_ws_connection_evidence()` |
| `hlm_private_ws_service_v1.py` | Detach stale evidence on ensure; wait for `readiness_public_snapshot()` READY / heartbeat |

Exchange-write gates (`assert_p6_exchange_writes_forbidden`, hedge gates, coordinator, observe-only) unchanged.

## Focused test

`research_charts/tests/test_hlm_private_ws_disarmed_connection_independence_v1.py` — **1 passed**

## Runtime deploy delta (production — not applied in this task)

Copy from candidate worktree after commit:

- `dashboard/research_charts/hlm_autonomous_worker_v1.py`
- `dashboard/research_charts/hlm_private_ws_readiness_v1.py`
- `dashboard/research_charts/hlm_private_ws_service_v1.py`

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-private-ws-disarmed-independence-20261212T0800Z` | Pre-fix → `e985c39f` |
| `recovery-hlm-private-ws-disarmed-independence-20261212T0805Z` | Post-fix (after commit) |

Production remains disarmed; **no** production restart in this task.