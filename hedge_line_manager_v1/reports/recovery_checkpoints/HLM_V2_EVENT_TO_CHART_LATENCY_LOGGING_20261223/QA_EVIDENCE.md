# HLM_V2_EVENT_TO_CHART_LATENCY_LOGGING — Independent QA evidence

**Verdict (operator):** `HLM_V2_EVENT_TO_CHART_LATENCY_LOGGING_DEV_VERIFIED`  
**Functional neighbor baseline:** `26bb87c939ebe431cf106c0f9f8d94696b144319` (TG48 DEV_VERIFIED)  
**Pre-finalization tip:** `0cea6a94` (TG48 remote verification docs)  
**Plan:** `hedge_line_manager_v1/reports/log_audit_TG48_20261222/02_TG48_EVENT_TO_CHART_LATENCY_RCA.md`

## Candidate identity (logging-only)

| File | Role |
|------|------|
| `hlm_dashboard_state_events_v1.py` | `sse_build` / `sse_publish` trace around fingerprint-gated publish |
| `hlm_execution_trace_obs_v1.py` | Allowlist `sse_build`, `sse_publish` |
| `hlm_hedge_manager_v1.js` | Receipt/apply timing + correlation fields |
| `research_charts.js` | Overlay merge/sync durations + push meta on diag emits |
| `test_hlm_dashboard_state_events_v1.py` | +2 trace timing tests |

**No changes** to trading logic, worker, SSE wire format, polling, chart merge rules, locks, exchange I/O.

## Automated verification (finalization run 2026-12-23)

| Check | Result |
|-------|--------|
| `pytest` dashboard SSE + TG48 (13 tests) | **13 PASS** |
| `test_hlm_dashboard_state_push_client_v1.js` | **PASS** |
| Extra HTTP / exchange | **None** |

## Preserved measurement limits (RCA)

| Limit | Status |
|-------|--------|
| Read→submit / SSE non-atomic gaps | **Unchanged** — no new locks |
| Browser paint vs chart library calls | `render_boundary` marks library calls only |
| Server↔client clock skew | `server_skew_note`; use `receipt_perf_ms` intra-browser |
| Trace ingest batching (~0.5–1s) | Unchanged — do not equate `ts_utc` with instant receipt |
| Overlay diag gate (`hlmHlinePriceTraceRows`) | Unchanged — hedge hline / drawing-id paths only |
| `hlm_real_state_apply_complete` volume | Only when `fingerprint_changed` |
| SSE server log volume | Only on actual publish (fingerprint gate) |

## Correlation field reference (for live evaluation)

1. Server: filter `event_type` ∈ `{sse_build, sse_publish}` — join on `seq`, `pushed_at`, `trade_generation`, `state_revision`, `publish_reason`.
2. Browser: `hlm_real_state_received` — `state_push_seq`, `pushed_at`, `client_received_at_ms`, `receipt_perf_ms`, `delivery`.
3. Apply end: `hlm_real_state_apply_complete` — `apply_duration_ms`, `trading_box_apply_ms` (same ids).
4. Chart (when diag gate active): `hlm_overlay_push_merge_timing`, `hlm_overlay_sync_timing` — `sync_overlays_duration_ms`, `overlay_push_merge_duration_ms`.

## Production / deploy

No production changes in this assignment. Combined byte-deploy manifest prepared separately (READ_ONLY prep vs production ref `512996cc`).