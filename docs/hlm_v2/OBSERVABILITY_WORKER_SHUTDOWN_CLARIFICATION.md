# Observability shutdown vs autonomous worker threads (read-only review)

**Review date:** 2026-12-15  
**Scope:** `37adb8cb` bootstrap wiring — no code change in this note.

## Findings

| Topic | Evidence |
|-------|----------|
| **Worker stop** | `stop_autonomous_worker()` sets `_STOP` and updates status; **does not** `join()` `_WS_THREAD` / `_RECONCILE_THREAD` (daemon threads). |
| **Observability shutdown** | `shutdown_dashboard_observability()` runs at end of `stop_autonomous_worker()` after `save_worker_status()`. |
| **Startup test failure (root cause)** | **Test isolation**, not missing production hook: without isolated worker status paths, `save_worker_status()` raised `HlmTestProductionWriteForbidden` during `@app.on_event("shutdown")`, aborting before observability shutdown. Production `:3000` writes status successfully. |
| **Worker threads in disabled-worker test** | `HLM_AUTONOMOUS_WORKER_ENABLED=0` → no WS/reconcile threads; not a join/timing issue for that test. |
| **Router / env order** | `api.build_router()` runs at `app.include_router` import time, **after** systemd env is applied and **before** uvicorn startup handlers. |

## Implemented (post-`89cbde68` targeted correction)

1. `stop_autonomous_worker()` — status persist in `try`; bounded joins (`HLM_WORKER_SHUTDOWN_JOIN_SEC`); observability `shutdown` in `finally`.
2. Regression: `tests/hlm_v2/test_dashboard_observability_worker_shutdown_v1.py`.