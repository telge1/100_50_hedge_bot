# HLM V2 Backend Performance P7 — REST parallelization (TG44 §6)

**Status:** `HLM_V2_BACKEND_PERFORMANCE_P7_QA_PENDING`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-backend-performance-dev`  
**Branch:** `feature/hlm-v2-backend-performance`  
**Baseline:** `ec18cf2425e769ac922b5c57992284eb58c0aa4d`  
**Assignment:** `CONTROLLED` / `DEV_ONLY` / `MINIMAL_IMPLEMENTATION`  
**Plan authority:** TG44 Performance Implementation Readiness + Concurrency Final Plan §6 (Parallel-Pair positions + open orders)

## Scope implemented

| Site | Change |
|------|--------|
| `dashboard/research_charts/hlm_live_orphan_entry_recovery_v1.py` → `prefetch_exchange_snapshot` | Flat-reconcile Stage **C** bundle fetch: positions + open orders via `run_independent_read_pair` |
| `src/hlm/exchange/bybit/rest/snapshot_compose.py` → `compose_exchange_snapshot` | WS-REST / recovery Stage **G**: parallel `read_positions` + `read_open_orders` when both sections requested |
| `src/hlm/exchange/bybit/rest/independent_read_pair.py` | Shared `ThreadPoolExecutor(max_workers=2)` helper — no extra requests, no lock semantic change |

**Not changed:** writes/amends/cancels, post-fill ordering, accounting apply, executor lock, new guards, frontend, pool/orderbook, logging.

**Thread safety:** Each parallel branch uses existing read-only paths that establish their own I/O (`fetch_positions` / `fetch_open_orders` each call `_load_order_manager()`; compose reads are stateless on `FakeBybitRestTransport` / readonly transport). Matches TG44 session-per-call guidance.

## Verification matrix

| Criterion | Evidence |
|-----------|----------|
| Independent reads overlap in time | `test_compose_parallel_reads_overlap_and_same_results` asserts `max_active >= 2`; `test_prefetch_exchange_snapshot_parallel_overlap` same |
| Request count unchanged | Compose + prefetch tests assert exactly one positions + one open-orders call |
| Same results as sequential | Compose compares outcomes to sequential port reads; prefetch asserts `snap["ok"]` and qty fields |
| Error handling preserved | `test_compose_open_orders_failure_unchanged` — positions OK, open orders fail-closed |
| No order/accounting path touched | Diff limited to read composition; post-fill and WS-REST tests pass |
| Measurable wall-time reduction (identical artificial latency) | Parallel wall &lt; 85% of sequential baseline at 120 ms per mock read |

## Tests executed (local)

```text
PYTHONPATH=dashboard:src:. python3 -m pytest \
  tests/hlm_v2/test_hlm_p7_rest_parallelization_v1.py \
  tests/hlm_v2/test_hlm_p5_confirmed_state_early_delivery_v1.py \
  tests/hlm_v2/test_exchange_bybit_rest_snapshot_compose.py \
  dashboard/research_charts/tests/test_hlm_tg32_flat_reconcile_pa_propagation_v1.py \
  dashboard/research_charts/tests/test_hlm_v2_ws_rest_worker_bridge_v1.py \
  dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py -q
```

**Result:** all selected tests passed (independent QA run).

## Git

No commit / push (per assignment — QA pending).

**End status:** `HLM_V2_BACKEND_PERFORMANCE_P7_QA_PENDING`