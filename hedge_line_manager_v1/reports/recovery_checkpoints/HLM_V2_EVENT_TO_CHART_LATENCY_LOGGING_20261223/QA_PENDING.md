# HLM_V2_EVENT_TO_CHART_LATENCY_LOGGING — QA_PENDING

**Status:** `HLM_V2_EVENT_TO_CHART_LATENCY_LOGGING_QA_PENDING`  
**Protocol:** Global V1.0.2 · HLM V5 · CONTROLLED · DEV_ONLY · MINIMAL_LOGGING_IMPLEMENTATION  
**Functional baseline:** `26bb87c939ebe431cf106c0f9f8d94696b144319` (TG48 DEV_VERIFIED)  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-tg46-corrections-integration-dev`  
**Branch tip (pre-change):** `0cea6a94` + uncommitted logging delta  
**Plan:** `hedge_line_manager_v1/reports/log_audit_TG48_20261222/02_TG48_EVENT_TO_CHART_LATENCY_RCA.md`

## Scope (logging only)

| Area | File | Change |
|------|------|--------|
| SSE publisher | `dashboard/research_charts/hlm_dashboard_state_events_v1.py` | `sse_build` / `sse_publish` via existing `trace_emit` (build ms, fingerprint prefix, seq, reason, pushed_at, enqueue ms, client counts) |
| Trace allowlist | `dashboard/research_charts/hlm_execution_trace_obs_v1.py` | `sse_build`, `sse_publish` in `NORMAL_EVENT_TYPES` |
| Dashboard receipt/apply | `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `pushed_at`, `client_received_at_ms`, `receipt_perf_ms`, `trading_box_apply_ms` on `hlm_real_state_received`; `hlm_real_state_apply_complete` when `fingerprint_changed` |
| Chart overlay path | `dashboard/static/js/research/research_charts.js` | Push meta through `applyHlmChartsFromPushedState` → `syncOverlays`; merge/sync durations; seq/revision on diag emits; `render_boundary` notes (not browser paint) |

**Explicitly unchanged:** trading logic, worker, SSE transport, polling semantics, chart merge rules, locks/queues, exchange I/O.

## Correlation fields (end-to-end)

| Segment | Correlation keys |
|---------|------------------|
| Server build/publish | `symbol`, `live_setup_id`, `trade_generation`, `state_revision`, `seq`, `pushed_at`, `publish_reason` |
| Browser receipt | `state_push_seq`, `state_revision`, `pushed_at`, `client_received_at_ms`, `receipt_perf_ms`, `delivery` (sse/poll) |
| Apply complete | same + `apply_duration_ms`, `trading_box_apply_ms` (fpChanged only) |
| Overlay | `state_push_seq`, `state_revision`, `pushed_at`, `overlay_push_merge_duration_ms`, `sync_overlays_duration_ms` |

**Skew / batching:** `server_skew_note` on UI events; trace ingest batching unchanged — use `receipt_perf_ms` / `performance.now` deltas for intra-browser timing.

## Race / limits (unchanged architecture)

- Non-atomic gaps remain between server `pushed_at`, SSE delivery, and browser receipt (no new sync).
- Overlay diag still gated by `hlmHlinePriceTraceRows` (hedge hline actions / drawing ids) — long_tp-only pushes may correlate via UI receipt events only.
- `hlm_real_state_apply_complete` emitted only when `fingerprint_changed` to limit volume.

## Automated verification

```bash
PYTHONPATH=$ROOT/src:$ROOT:$ROOT/dashboard pytest -q \
  dashboard/research_charts/tests/test_hlm_dashboard_state_events_v1.py \
  dashboard/research_charts/tests/test_hlm_tg48_native_exit_stale_be_overwrite_v1.py
```

**Result (2026-12-23):** **13 passed** (8 dashboard SSE tests incl. 2 new latency trace tests; 5 TG48 regression)  
**Client smoke:** `dashboard/tests/test_hlm_dashboard_state_push_client_v1.js` OK

No new HTTP or exchange calls. Publish path still fingerprint-gated (no extra SSE flood).

## Operator QA still required

- Independent review vs approved minimal plan (RCA §5)
- Trace capture under `HLM_EXECUTION_TRACE_MODE=NORMAL` with REAL/disarmed session (no production deploy in this assignment)
- Confirm correlated timeline on one confirmed order event (server `sse_*` + UI receipt + optional overlay diag)

## Exclusions (honored)

No commit · no deploy · no restart · no REAL orders · no performance optimization · no new lock/sync architecture.