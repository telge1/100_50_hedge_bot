# HLM V2 Backend Performance P8 — `/worker/status` event-loop offload

**Status:** superseded by `P8_DEV_VERIFIED_FINALIZATION.md` / `HLM_V2_BACKEND_PERFORMANCE_IMPLEMENTATION_COMPLETE`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-backend-performance-dev`  
**Branch:** `feature/hlm-v2-backend-performance`  
**Base commit:** `220d425d09edc2828b1152f935fcf40559f6ae31` (P7 DEV_VERIFIED)  
**RCA:** `HLM_V2_DASHBOARD_SHARED_RESOURCE_CONTENTION_RCA_COMPLETE` — sync `load_worker_status()` on event loop under `async def`

## Minimal change

| File | Change |
|------|--------|
| `dashboard/research_charts/api.py` | `api_hlm_worker_status`: `async def` → `def` (FastAPI default threadpool; no new pool infra) |

**Unchanged:** auth `Depends(require_auth)`, response assembly, other endpoints, caching, locks, workers.

## DEV verification matrix

| Criterion | Evidence |
|-----------|----------|
| Response body identical | `test_worker_status_response_body_unchanged` |
| Auth unchanged | `test_worker_status_requires_auth` → 401 without auth |
| Event loop not blocked during status I/O | `test_worker_status_slow_load_does_not_block_event_loop` — ≥3 asyncio heartbeat ticks during 220ms blocking `load_worker_status` |
| Sync route uses threadpool (not coroutine on loop) | `test_worker_status_route_is_sync_for_threadpool` |
| Route still registered | `test_hlm_router_registered_v1` pass |
| No extra infrastructure | Single-line handler signature change only |

**Before (RCA + design):** `async def` ran synchronous `load_worker_status()` on the event loop → concurrent asyncio tasks stall for the full read duration (TG44 START window starvation mechanism).

**After (candidate):** `def` handler — Starlette/FastAPI executes sync route in existing threadpool; heartbeat ticks continue during mocked slow read.

## Tests executed

```bash
PYTHONPATH=dashboard:src:. python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_worker_status_event_loop_offload_v1.py \
  dashboard/research_charts/tests/test_hlm_router_registered_v1.py -q
```

**Result:** 5 passed.

## Git

Committed under P8 DEV_VERIFIED finalization (see `P8_DEV_VERIFIED_FINALIZATION.md`).

**Measurement class:** DEV / mock only — live REAL not measured in this package.