# HLM_FULL_END_TO_END_DEBUG_TRACE_COMPLETE_CANDIDATE_READY

**Functional baseline (isolated):** `8b932585`  
**Branch:** `feature/hlm-full-e2e-debug-trace`  
**Supersedes:** `HLM_FULL_END_TO_END_DEBUG_TRACE_CANDIDATE_READY` (`5348b89c` initial slice)

Does **not** include cancel/exit-evidence candidates from other branches.

## Completed vs reviewer findings

| Area | Completion |
|------|------------|
| Chart drag | `research_charts.js` — start/move/release, drawing id, hedge action, payload/response, confirmed price, rollback + cause; live preview + REAL native amend branches |
| Raw WS | `order` / `execution` / `position` private topics; `ws_order_raw` / `ws_position_raw`; parser rejections → `ws_parser_rejected` |
| REST transport | Instance `_get`/`_post` patch (no `__getattr__` proxy bypass); canonical GET/POST paths covered in tests |
| Positions / session (FULL) | Session before/after, long/short hints, order map, lifecycle, long→flat transition; separate `positions_normalize` from raw bundle; cancel assessment inputs |
| Correlation | Shared `trace_id`; WS bind via `bind_ws_trace_context` (unambiguous owned session only; ambiguous logged as unbound) |
| Logging safety | JSON-string redaction, trace dir `0700`, queue overflow `hlm_execution_trace_overflow.jsonl`, trace failures swallowed on hot paths |

## Configuration

| Env | Purpose |
|-----|---------|
| `HLM_EXECUTION_TRACE_MODE` | `OFF` (default), `STANDARD`, `FULL` |
| `HLM_EXECUTION_TRACE_DIR` | JSONL root |
| `HLM_EXECUTION_TRACE_QUEUE_MAX` | Async queue cap |
| `HLM_EXECUTION_TRACE_MAX_MB` | Rotation |
| `HLM_EXECUTION_TRACE_RETENTION_FILES` | Rotated retention |

## Tests

- `test_hlm_execution_trace_v1.py` — mode, sanitization, ingest, API roundtrip, OM instance patch + canonical REST paths
- `test_hlm_execution_trace_e2e_v1.py` — isolated chain: chart ingest → API → REST → normalize → cancel assess → WS → session

Regression bundle: **258 passed** (was 254; +3 unit REST/JSON trace tests, +1 e2e timeline test).

## Performance

- Hot path: enqueue only; writer thread batches flush (~0.5s / 40 events).
- FULL: raw WS + session snapshots size-capped via `HLM_EXECUTION_TRACE_MAX_EVENT_CHARS`; prefer STANDARD for sustained load.

## Deployment

**NOT approved.** Code-only candidate; no production deploy/restart/exchange writes.