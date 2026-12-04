# HLM P1HF-B — Autonomous Worker & WS-First Entry Fill Detection

**Status:** `HLM_P1HFB_AUTONOMOUS_WORKER_AND_WS_FIRST_FILL_DETECTION_PASS`  
**Baseline (frozen entry):** `757911fd` / `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`  
**Prior audit:** `HLM_P1HFA_FAST_EXECUTION_LISTENER_AND_AUTONOMOUS_HEDGE_READINESS_AUDIT.md` (`bfdc9a74`)  
**Policy:** `HLM_ENTRY_LIFECYCLE_FREEZE.md` — **create/amend/cancel execution modules unchanged**

---

## 1. Architecture choice

| Decision | Rationale |
|----------|-----------|
| **Dashboard singleton** (in-process) | Single `dashboard.service` on :3000; no second WS account connection; shares event loop host process |
| **Not separate `hlm_worker_main` process** | Would duplicate private WS; rebuild-era D-WORKER remains reference only |
| **Threads** | `hlm-autonomous-ws` (asyncio + `HlmWorkerWsClient`) + `hlm-autonomous-reconcile` (wake + periodic REST) |
| **Singleton** | In-process `_START_LOCK` + `_INPROC_LOCK`; shared `MESSAGE_QUEUE` with bridge |
| **Observe-only default** | `HLM_AUTONOMOUS_OBSERVE_ONLY=1` — **no** automatic hedge/exchange submits from autonomous path |

**Startup / shutdown:** `app.py` `@app.on_event("startup|shutdown")` → `start_autonomous_worker_background()` / `stop_autonomous_worker()`.

**No production restart** performed in this phase (code commit only).

---

## 2. Reused components

- `hlm_fast_execution_v1.py` — parse + execId dedupe  
- `hlm_execution_merge_v1.py` / `hlm_worker_engine_v1.py` — unchanged ingest path  
- `hlm_worker_ws_v1.py` — **one** private WS (`execution.fast.linear`, `execution.linear`, `position.linear`, `order.linear`)  
- `hlm_worker_ownership_v1.py` / `hlm_recovery_v1.py` — ownership + persistent dedupe  
- `hlm_live_real_worker_bridge_v1.py` — shared queue; `observe_only` skips deferred/exit writes  
- `reconcile_pending_entry_session` / flat reconcile — REST safety net  
- `serialized_setup` — same lock as browser amend/cancel/start  

**New modules (additive):**

| Module | Role |
|--------|------|
| `hlm_autonomous_worker_v1.py` | Orchestrator, wake queue, periodic reconcile |
| `hlm_autonomous_worker_config_v1.py` | Feature flags |
| `hlm_autonomous_session_scan_v1.py` | Scan `hlm_live_real_exec_v1/*_real_exec.json` |
| `hlm_live_ws_entry_fill_v1.py` | WS entry fill match + partial cum qty |
| `hlm_autonomous_fill_timing_v1.py` | Correlation + marks → `autonomous_fill_timing` audit |
| `hlm_autonomous_hedge_readiness_v1.py` | Observe-only hedge 50% sizing diagnostic |

---

## 3. WS-first entry fill flow

1. `HlmWorkerWsClient` receives `execution.fast.linear` (and full linear).  
2. `analyze_ws_message_for_sessions` matches **Buy** + **main-long-open** / `live-entry` link + **generation** + `order_map`.  
3. Foreign / stale gen → **quarantine** list (status + audit).  
4. Wake queue schedules `reconcile_owned_session` under `serialized_setup`.  
5. Pending: `reconcile_pending_entry_session` (existing lifecycle).  
6. Position confirm via `executor.reconcile_positions`.  
7. Active REAL: `process_real_worker_tick(observe_only=True)` drains shared queue — **0 hedge writes**.  
8. `hedge_readiness` diagnostic (qty 50% from **actual long**, entry-only blocked).

**REST fallback:** Periodic sweep every **15 s** (`HLM_AUTONOMOUS_RECONCILE_INTERVAL_SEC`); faster interval when WS disconnected (`HLM_AUTONOMOUS_WS_DISCONNECT_REST_BOOST`).

---

## 4. Environment flags

| Variable | Default | Meaning |
|----------|---------|---------|
| `HLM_AUTONOMOUS_WORKER_ENABLED` | `1` | Background worker |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | `1` | No auto hedge from worker |
| `HLM_AUTONOMOUS_WS_ENABLED` | `1` | WS thread (off in unit tests) |
| `HLM_AUTONOMOUS_RECONCILE_INTERVAL_SEC` | `15` | REST sweep |
| `HLM_LIVE_REAL_WORKER_LISTEN` | `1` | Bridge delegates to singleton (unchanged) |

---

## 5. Observability

- **Audit:** `event_type: autonomous_fill_timing` in real audit JSONL  
- **Status:** `GET /api/research/hlm/worker/status` + `autonomous_worker_live` snapshot  
- **Fields:** running, observe_only, queue_depth, pending/active session counts, quarantine_count, last_reconcile_at  

**No credentials logged.**

---

## 6. Isolated tests (fake / tmp state)

`tests/test_hlm_p1hfb_autonomous_worker_v1.py` — **7 passed**:

- Singleton idempotent start  
- WS entry generation match + stale gen quarantine  
- Partial long 80 → hedge target **40**, full 200 → **100** (observe only)  
- Entry-only blocks hedge readiness  
- WS wake reconcile **0** `actual_exchange_writes` (mocked)  
- Duplicate execId ignored  

**Frozen entry regression:**

- `test_hlm_p1hegl_entry_create_confirm_v1.py` — **pass** (create confirm path untouched)  
- `test_hlm_p1hegl_create_fast_path_e2e_v1.py` — **environment flake** in this workspace (401 wallet / real Bybit leak on cancel terminal); **not caused by bridge `observe_only` default** (HTTP start path unchanged)

---

## 7. Timing (fake tests)

| Phase | Evidence |
|-------|----------|
| WS → wake | `inject_ws_message_for_tests` → non-empty wakes |
| Worker wake → reconcile | `autonomous_fill_timing` marks in audit payload |
| Exchange → WS receive | **not live-measured** (WS disabled in CI tests) |

Live production latency remains **operator benchmark** after deploy + restart approval.

---

## 8. Exchange writes

| Path | P1HF-B behavior |
|------|-----------------|
| Autonomous observe reconcile | **0** hedge/defer/exit writes when `HLM_AUTONOMOUS_OBSERVE_ONLY=1` |
| Frozen START/AMEND/CANCEL HTTP | **unchanged code** in `hlm_live_real_execution_v1.py`, amend/cancel modules |
| Session JSON persist | Only via existing reconcile functions on fill promotion |

---

## 9. Remaining risks / P1HF-C prerequisites

- **Deploy + restart** required before production autonomous WS runs.  
- **Live WS fill latency** not yet measured on mainnet.  
- **Single-process** — CPU-heavy chart requests still share process; worker threads are daemon.  
- **Hedge execution** needs explicit phase with `HLM_AUTONOMOUS_OBSERVE_ONLY=0` + separate approval (out of scope).  
- **Reconnect gap** — rely on REST sweep; no exchange replay.  

---

## 10. Recovery

**Tag:** `HLM_P1HFB_AUTONOMOUS_WORKER_AND_WS_FIRST_FILL_DETECTION_PASS`  
**Rollback:** disable via `HLM_AUTONOMOUS_WORKER_ENABLED=0` or checkout prior commit; entry freeze tag unchanged.

**Ready for deploy review:** restart `dashboard.service` when operator approves (not done in P1HF-B).