# HLM V2 — central observability and component logging

## Role

Permanent structured logging for modular components. **Does not** replace canonical execution audit (`dashboard/research_charts/hlm_execution_trace_v1.py`, `HLM_EXECUTION_TRACE_MODE`).

## Package

`src/hlm/observability/`

## Reused legacy systems (read-only integration policy)

| System | Role |
|--------|------|
| `hlm_execution_trace_v1` | Authoritative async JSONL execution audit |
| `HLM_EXECUTION_TRACE_*` env | Trace mode, queue, retention, directory |
| Correlation fields | `trace_id`, `trade_generation`, `live_setup_id`, `symbol` — aligned in `execution_trace.py` constants |

V2 component loggers emit **diagnostic** structured JSON to rotating files under `HLM_OBSERVABILITY_LOG_ROOT`. Migration phases may forward select events to execution trace; no duplicate audit pipeline in Phase 1c.

## Structured event schema

`StructuredLogEvent` JSON fields:

- `timestamp_utc`, `component`, `level`, `event_name`, `message`
- `context`: `correlation_id`, `event_id`, `symbol`, `live_setup_id`, `trade_generation`, lifecycle prev/next, exchange order / execution ids (only when provided)
- `inputs`, `result`, `decision`, `rejection_reason`, `duration_ms`, `extra`

Missing identifiers are omitted — never fabricated.

## Log destinations

See `src/hlm/observability/README.md` (`ComponentId` → filename). Generated files are **gitignored** (`*.log`); default root is system temp unless `HLM_OBSERVABILITY_LOG_ROOT` is set.

## Performance

- `QueueHandler` + background `QueueListener`
- Bounded queue with `dropped_event_count()`
- Rotating files per component
- Emit failures logged to `GLOBAL_ERROR` without raising into trading paths

Phase **1e.1** (2026-12-13): lifecycle hardening — one active listener, no `atexit` accumulation, handler/FD cleanup on reconfigure, queue drain before stop, shutdown sentinel admitted under load (bounded). See `tests/hlm_v2/test_observability_lifecycle.py`. Rough enqueue reference (isolated run): median ~12µs @ 500 events; ~86k events/s @ 10k burst (producer-side, files on).

## Component integration checklist (binding)

On each migration phase:

1. Define diagnostic `event_name`s and rejection reasons.
2. Select `ComponentId` logger.
3. Bind `ObservabilityContext` at component boundary (not inside pure calculators).
4. Add logging tests + note overhead.
5. Update component README.

Pure strategy calculators remain **without** observability imports until optional boundary wrappers in later phases.

## Related

- [KNOWN_LEGACY_REGRESSION_BASELINE.md](KNOWN_LEGACY_REGRESSION_BASELINE.md)
- [CODE_HYGIENE.md](CODE_HYGIENE.md)