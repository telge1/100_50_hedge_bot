# Central observability

## Purpose
Structured component logging, correlation context, and log routing for HLM V2. Complements (does not replace) canonical execution audit in `hlm_execution_trace_v1`.

## Owned state
Process-local: queue listener, dropped-event counter, contextvars. Log files under `HLM_OBSERVABILITY_LOG_ROOT` (never committed).

## Public interface
- `configure_observability()`, `shutdown_observability()`, `load_observability_config()`
- `ComponentId`, `get_component_logger()`, `emit_structured_event()`, `log_decision()`
- `bind_observability_context()`, `observability_context_scope()`
- `redact_mapping()`, `dropped_event_count()`
- Execution audit env constants in `execution_trace.py` (legacy authoritative)

## Allowed dependencies
stdlib (`logging`, `contextvars`, `queue`, `json`).

## Forbidden dependencies
`research_charts` runtime, exchange I/O, strategy calculator internals, session/preview writers.

## Tests
`tests/hlm_v2/test_observability.py`

## Migration status
Phase 1c foundation; **Phase 1e.1** lifecycle hardening (single `QueueListener`, idempotent shutdown, bounded queue drop accounting, sentinel-safe shutdown).

## Lifecycle guarantees (1e.1)
- `configure_observability(force=True)` stops the prior listener and closes file handlers before replacing.
- `shutdown_observability()` is idempotent and drains the queue briefly before stop.
- `atexit` shutdown hook registered once per process.
- Diagnostic overflow uses `dropped_event_count()`; shutdown sentinel uses bounded blocking `put` (not dropped via `put_nowait`).
- `listener_thread_count()` for tests/diagnostics only.

## Log destinations

| `ComponentId` | File (under log root) |
|---------------|----------------------|
| `GLOBAL` | `hlm_app.log` |
| `GLOBAL_ERROR` | `hlm_error.log` |
| (see `config._COMPONENT_FILES`) | per-component `.log` |

Environment:

| Variable | Role |
|----------|------|
| `HLM_OBSERVABILITY_LOG_ROOT` | Directory for generated logs (required in production; default temp) |
| `HLM_OBSERVABILITY_LEVEL` | Default level |
| `HLM_OBSERVABILITY_COMPONENT_LEVELS` | `trading_manager=DEBUG,...` |
| `HLM_OBSERVABILITY_QUEUE_MAX` | Bounded queue |
| `HLM_OBSERVABILITY_ROTATE_BYTES` / `ROTATE_BACKUPS` | Rotation |
| `HLM_EXECUTION_TRACE_MODE` | **Legacy** canonical execution JSONL (unchanged) |

## Component completion criteria

Each migrated component must document: diagnostic `event_name`s, logger `ComponentId`, rejection reasons, context fields, tests, and performance notes.