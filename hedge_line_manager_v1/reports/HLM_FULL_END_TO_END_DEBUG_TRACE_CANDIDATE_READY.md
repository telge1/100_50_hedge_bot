# HLM_FULL_END_TO_END_DEBUG_TRACE_CANDIDATE_READY

**Functional baseline (isolated):** `8b932585`  
**Branch:** `feature/hlm-full-e2e-debug-trace`  
**Does not include:** cancel/exit-evidence candidates (`e0c61405`, `f5567997`, …)

## Configuration

| Env | Purpose |
|-----|---------|
| `HLM_EXECUTION_TRACE_MODE` | `OFF` (default), `STANDARD`, `FULL` |
| `HLM_EXECUTION_TRACE_DIR` | JSONL output root (default `user_data/hlm_execution_trace_v1`) |
| `HLM_EXECUTION_TRACE_QUEUE_MAX` | Async queue cap (default 8000) |
| `HLM_EXECUTION_TRACE_MAX_MB` | Per-file rotation threshold |
| `HLM_EXECUTION_TRACE_RETENTION_FILES` | Rotated file retention |

Existing `hlm_live_real_audit_v1` / drag audit JSONL remain independent.

## Central artifact

Per symbol + `live_setup_id`:

`{SYMBOL}_{live_setup_id}_e2e_execution_trace.jsonl`

Each line: `trace_id`, `event_id`, `parent_event_id`, `ts_utc`, `mono_ms`, `stage`, `event_type`, `symbol`, `live_setup_id`, `trade_generation`, sanitized `payload`.

Stages: `chart` → `frontend_api` → `backend_http` → `validation` / `live_preview` / `strategy` / `order_plan` / `order_engine` → `bybit_rest` → `bybit_ws_raw` → `ws_parser` → `worker` → `session_persist` → `chart_feedback`.

## Instrumentation (passive)

| Layer | Module |
|-------|--------|
| Frontend client | `static/js/research/hlm_execution_trace_client_v1.js` (drag buffer, API wrap, operator actions) |
| Trading panel | `hlm_hedge_manager_v1.js` — `sendJson` wrap, START REAL action |
| HTTP API | `api.py` — config/ingest routes; traced: `live/start`, `preview/drag`, `prepare/orders`, `real/line/submit` |
| Order engine | `hlm_live_real_execution_v1.py` — order plan emit; OM `_get`/`_post` proxy |
| WS | `hlm_fast_execution_v1.py` — raw (FULL) + parsed execution |
| Worker | `hlm_live_real_worker_bridge_v1.py` — tick marker |
| Session | `hlm_live_real_store_v1.py` — persist marker |

No extra Bybit requests for logging. Secrets redacted in trace payloads.

## Tests

`dashboard/research_charts/tests/test_hlm_execution_trace_v1.py` — mode, sanitization, ingest JSONL, API roundtrip, OM wrap.

## Performance notes

- Async writer thread; hot path only enqueues dicts (drops counted in metrics via `/execution-trace/config`).
- FULL mode logs raw WS payloads (size-capped); use STANDARD in sustained load if needed.

## Deployment

**NOT approved.** Enable temporarily via env on a non-production dashboard instance only. No restart of production trading stack required for candidate review (code-only branch).

## Remote

Push `feature/hlm-full-e2e-debug-trace` after review; do **not** merge exit-evidence branches into this line without explicit approval.