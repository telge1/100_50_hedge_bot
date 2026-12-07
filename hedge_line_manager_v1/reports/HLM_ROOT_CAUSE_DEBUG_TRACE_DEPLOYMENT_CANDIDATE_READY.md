# HLM_ROOT_CAUSE_DEBUG_TRACE_DEPLOYMENT_CANDIDATE_READY

**Baseline:** `8b932585` (behavior unchanged; instrumentation only)  
**Branch:** `feature/hlm-full-e2e-debug-trace`  
**Prior:** `HLM_FULL_END_TO_END_DEBUG_TRACE_COMPLETE_CANDIDATE_READY` (`9f64da70`)

## REST pipeline (Finding 1)

Instance OM wrap now includes:
- HTTP session probe (`bybit_transport`) before OM error swallowing
- `bybit_method_return` (`_get`/`_post` `None` vs body)
- `fetch_positions_return` + `positions_rest_chain`
- `reconcile_positions_outcome` in `HlmLiveRealExecutor.reconcile_positions`
- Existing `positions_normalize` (distinct from raw REST)

## Accounting / WS (Finding 2)

| Event | Module |
|-------|--------|
| RAW WS receive | `hlm_autonomous_worker_v1.enqueue_ws_message`, `hlm_worker_engine_v1.ingest_ws_message` |
| Fast entry | `hlm_live_ws_entry_fill_v1` → `ws_entry_match` |
| Merge | `hlm_execution_merge_v1` → `ws_merge_status` |
| Ownership / ledger | `hlm_worker_engine_v1` → `ws_ownership_verdict`, `accounting_apply` |
| Unbound WS | `bind_ws_trace_context` clears stale symbol/setup |

## Worker / cancel (Findings 3–4)

- `worker_position_probe` — autonomous periodic / priority probe
- `cancel_path` — P1HF-H vs rehedge coordination
- `cancel_position_assessment` — unchanged from complete candidate

## Session (Finding 5)

- FULL `session_saved` with `stale_overwrite_risk`

## Safety

- No synchronous overflow disk writes on queue full (metrics only)
- Trace hooks wrapped in `try/except`; no exchange writes added
- `HLM_EXECUTION_TRACE_MODE=OFF` — no WS session scan / no extra session reads for bind

## Tests

- `test_hlm_execution_trace_root_cause_v1.py` — REST failure chain + fast/accounting split
- Regression bundle: **260 passed** (258 + 2 root-cause tests)

## Performance

FULL mode adds transport + accounting events; use STANDARD for sustained load unless investigating.

## Deployment

**Candidate only** — enable via `HLM_EXECUTION_TRACE_MODE=FULL` on non-production dashboard. No production deploy/restart in this deliverable.