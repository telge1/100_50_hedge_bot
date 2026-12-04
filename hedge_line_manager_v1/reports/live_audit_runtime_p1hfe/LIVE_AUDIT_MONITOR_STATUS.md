# P1HF-E Live Audit Monitor — ACTIVE

**Status:** `HLM_P1HFE_MONITOR_ACTIVE`  
**Production:** `b1b99fd1` · MainPID **`2529005`**  
**Prior deploy:** `cf5374fb` / MainPID `2521671`  
**Recovery tags (preserved):**  
- `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`  
- `stable-hlm-autonomous-ws-first-live-fill-verified-20261204`  
**Candidate:** `HLM_P1HFE_PRIORITY_FILL_PROCESSING_PASS`  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`

## Baseline JSONL (post-deploy, UTC ~2026-12-04T13:33:22Z)

| File | Lines |
|------|------:|
| `…/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl` | **139** |
| `…/DOGEUSDT_hlm-dogeusdt-baee881d-live_entry_drag_audit.jsonl` | **22** |
| `…/DOGEUSDT_unknown_entry_drag_frontend_audit.jsonl` | **22** |

`autonomous_fill_timing` rows (cumulative): **25** (includes g15 WS-first promotion).

## Monitors

| Process | PID | Role |
|---------|-----|------|
| Audit JSONL tail + awk | **2529153** | `autonomous_fill_timing`, `execution_timing`, entry events |
| journalctl filter | **2529107** | autonomous / WS / observe-only |
| status.json poll (60s) | **2529108** | worker + WS connectivity |

**Log:** see `current_monitor.log.path`

**Stop:** `kill $(cat tail.pid) $(cat journal.pid) $(cat status_poll.pid)`

Prior P1HF-D tails (**2521814–2521816**) stopped at deploy.

## Fill latency matrix (P1HF-E instrumentation)

Measure from **new** `autonomous_fill_timing` rows after baseline:

| Phase | Field |
|-------|--------|
| Exchange execution | `meta.exchange_exec_time_ms` / external execTime |
| WS receive | `meta.ws_recv_ms` (monotonic anchor) |
| Queue enqueue | `wall_utc.queue_enqueued` |
| Worker dequeue | `marks_ms.queue_dequeued`, `meta.queue_wait_ms` |
| Lock | `wall_utc.lock_acquired` |
| REST confirmation | `wall_utc.rest_confirmation_start` → `rest_confirmation_end` |
| Promotion | `wall_utc.session_promotion` |
| Hedge readiness | `wall_utc.hedge_readiness` |
| Persistence / lock release | `wall_utc.state_persistence`, `wall_utc.lock_released` |
| Audit end | JSONL `ts` + `audit_ts_marks_end_of_reconcile` |

**Do not double-count:** wall exchange→audit `ts` ≈ queue wait + `meta.setup_lock_hold_ms`.

## g15 comparison baseline

| Metric | g15 (pre–P1HF-E code) |
|--------|------------------------|
| Exchange → audit end | ~**4.6 s** |
| `setup_lock_hold_ms` | **4573** |
| WS promotion | `meta.ws_hint: true` |
| Autonomous writes | **0** |

Live improvement target: post-WS processing **~1–2 s** when position REST confirms (not guaranteed until observed fill).