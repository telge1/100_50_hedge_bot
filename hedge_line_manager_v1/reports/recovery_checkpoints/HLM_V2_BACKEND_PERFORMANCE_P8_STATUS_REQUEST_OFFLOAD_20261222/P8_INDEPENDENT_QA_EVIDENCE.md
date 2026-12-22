# P8 Independent QA Evidence

**Assignment:** `HLM_V2_BACKEND_PERFORMANCE_P8_STATUS_REQUEST_OFFLOAD` / finalization  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-backend-performance-dev`  
**Pre-change baseline:** `220d425d09edc2828b1152f935fcf40559f6ae31` (P7 DEV_VERIFIED)

## Focused battery

```bash
PYTHONPATH=dashboard:src:. python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_worker_status_event_loop_offload_v1.py \
  dashboard/research_charts/tests/test_hlm_router_registered_v1.py -q
```

**Result:** **5 passed** (independent re-run before DEV_VERIFIED commit).

## Scope confirmation

- Single endpoint: `GET /api/research/hlm/worker/status` — `async def` → `def` only.
- No change to auth, response fields, other routes, pools, trading, or production config.

## Measurement class

All evidence above is **DEV / mock-slow-load** (pytest + ASGITransport). **No live REAL** or production :3000 measurement in this package.