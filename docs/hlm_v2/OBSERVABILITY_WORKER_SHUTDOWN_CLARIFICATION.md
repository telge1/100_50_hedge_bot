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

## Recommendation (separate minimal plan if operator requires)

1. **Optional robustness:** move `shutdown_dashboard_observability()` into `finally` inside `stop_autonomous_worker()` so observability still flushes if status persist fails (not required for pytest once isolation is wired).
2. **Optional:** `join(timeout=…)` worker threads before observability shutdown when worker was started — separate from clean-start concurrency scope.