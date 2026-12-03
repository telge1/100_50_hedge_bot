# HLM Central Engine P1E — Fast Assign & Preview Optimization

## Summary

P1E decouples **visual SIM assign** from **exchange-heavy LIVE finalize**, deduplicates Bybit reads within FULL validation, and adds structured timing spans.

### Frontend (`hlm_hedge_manager_v1.js` + `research_charts.js`)

- Optimistic line color/label via `applyOptimisticHlmAssign` (PENDING until persist OK).
- `handleAssign` / `handleClear`: no blocking overlay or preview refresh; chart assign + LIGHT preview async.
- Debounced `POST /api/research/hlm/live/preview/sync` with explicit error reporting.
- Single in-flight LIGHT preview GET per symbol; revision guard against stale overwrites.
- Perf console steps: `dropdown_selected`, `visual_applied`, `assign_confirmed`, `preview_synced`.

### Backend

| Mode | Exchange reads | Use |
|------|----------------|-----|
| `light` | **0** | Default `GET /hlm/live/preview` |
| `sync` | **0** | Chart assign, sim preview drag |
| `full` | **1 bundle** | Validate, START, background sync |

- `hlm_live_exchange_bundle_v1` + coalesced reads (`hlm_bybit_read_coalesce_v1`, 2s preview TTL).
- `rebuild_order_preparation(..., reuse_readiness=True)` — no duplicate `build_readiness` per finalize.
- `hlm_live_sync_coordinator_v1` — debounced FULL validate; START blocked on `running` / `error`.
- `hlm_perf_v1` spans: `hlm.assign.*`, `hlm.finalize`, `hlm.readiness`, `hlm.preflight`, `hlm.reprepare`, `hlm.bybit.read`.

### SIM assign

- `assign_hedge_action` remains **0 Bybit REST** (instrumented).

## Tests

```bash
cd dashboard
python -m pytest research_charts/tests/test_hlm_p1e_performance_v1.py \
  research_charts/tests/test_hlm_p1d_unified_line_lifecycle_v1.py \
  research_charts/tests/test_hlm_p1c_preview_sync_v1.py -q
```

**Result:** 11 passed (incl. 3 new P1E tests).

## Mock timing (200× finalize, `HLM_LIVE_READINESS_MOCK=1`)

Run in dashboard venv (full `order_engine` on PYTHONPATH):

`python research_charts/scripts/hlm_p1e_endpoint_timing_v1.py`

Expected order of magnitude from unit path: **LIGHT ≪ FULL** (LIGHT no exchange branch; FULL still runs re-prepare under mock).

## Production

- **Not restarted** — browser verification pending operator deploy.
- Status: `HLM_CENTRAL_ENGINE_P1E_FAST_ASSIGN_PREVIEW_OPTIMIZATION_READY_BROWSER_PENDING`