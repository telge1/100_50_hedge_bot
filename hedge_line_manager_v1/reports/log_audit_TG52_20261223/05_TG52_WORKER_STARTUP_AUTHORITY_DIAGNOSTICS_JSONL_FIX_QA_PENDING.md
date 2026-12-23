# HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS — JSONL correction QA_PENDING

**Marker:** `HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_JSONL_FIX_QA_PENDING`  
**Mode:** CONTROLLED / DEV_ONLY / APPROVED_MINIMAL_CORRECTION  
**Baseline (unchanged):** `23353e0e261bc898e3e58c7ed526f4b3d453960f`  
**Prior QA:** `04_TG52_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_QA_BLOCKED.md` (section B — tick diagnostics not in JSONL)  
**Worktree (uncommitted):** `/home/telgenbuescher/projects/hlm-v2-worker-startup-authority-diagnostics-wt-20261223`  
**No commit · no deploy · no restart · production root untouched · SHORT untouched**

---

## Correction scope (JSONL sink only)

| Change | File |
|--------|------|
| `emit_worker_tick_outcome_trace()` — `worker_tick_outcome` via existing `trace_emit` before `return tick_out` | `hlm_live_real_worker_bridge_v1.py` |
| `emit_ws_ingest_only_complete_trace()` — same two dicts on existing `ws_ingest_only_complete` (no second outcome event) | same |
| `worker_tick_outcome` added to `_STANDARD_EVENT_TYPES` (STANDARD trace mode) | `hlm_execution_trace_v1.py` |

Unchanged: guards, snapshot logic, persist/except behavior, trading, REST, session saves, post-fill reconcile diagnostics (prior candidate).

**Diff vs `23353e0e` (full candidate including prior diagnostics):** 4 modified + 2 new (test + this doc)  
Tracked diff stat: 4 files, +279 / −22 (includes first diagnostics tranche).

---

## Trace routing

| Event | Mode | Sink |
|-------|------|------|
| `worker_tick_outcome` | **STANDARD**, NORMAL, DEBUG, FULL | Per-symbol JSONL (`central_trace_path`) |
| `ws_ingest_only_complete` | **DEBUG**, FULL only (existing `DEBUG_EVENT_TYPES`) | Same JSONL; payload now includes both diagnostics dicts |

Correlation: `symbol`, `live_setup_id`, `trade_generation` on trace row; `worker_tick_id` + `startup_authority_diagnostics.trade_generation` in payload.

No duplicate tick outcome on WS-ingest path (`worker_tick_outcome` not emitted there).

---

## Example JSONL lines (generated locally, STANDARD / DEBUG)

**`worker_tick_outcome` (STANDARD, full worker tick):**

```json
{"ts_utc": "2026-12-23T10:46:16.521Z", "mono_ms": 8213752820.13, "event_id": "hlm-ev-74b1c8d286da49ad852f", "parent_event_id": null, "trace_id": "hlm-tr-b3be75b20cbb448fa61a081f21dbf380", "stage": "worker", "event_type": "worker_tick_outcome", "trace_mode": "STANDARD", "symbol": "DOGEUSDT", "live_setup_id": "hlm-doge-jsonl-sample-live", "trade_generation": 52, "correlation_id": null, "action_id": null, "payload": {"worker_tick_id": "tick-jsonl-sample", "session_persist_diagnostics": {"persist_successful": true, "persist_not_required": false, "persist_failed": false, "stale_revision_conflict": false, "error_class": null}, "startup_authority_diagnostics": {"authority_before_tick": false, "authority_after_tick": true, "startup_authority_marked": true, "startup_authority_pending_before_tick": true, "startup_authority_pending_after_tick": false, "startup_authority_skipped": false, "skip_mark_reason": null, "trade_generation": 52, "economics_blocked": false}}}
```

**`ws_ingest_only_complete` (DEBUG; no `worker_tick_outcome` on same path):**

```json
{"ts_utc": "2026-12-23T10:46:16.522Z", "mono_ms": 8213752820.798, "event_id": "hlm-ev-374d76238db5489d80e4", "parent_event_id": null, "trace_id": "hlm-tr-b3be75b20cbb448fa61a081f21dbf380", "stage": "worker", "event_type": "ws_ingest_only_complete", "trace_mode": "DEBUG", "symbol": "DOGEUSDT", "live_setup_id": "hlm-doge-jsonl-ingest-live", "trade_generation": 52, "correlation_id": null, "action_id": null, "payload": {"worker_tick_id": "tick-ingest-sample", "results_count": 0, "applied_execution_ids": [], "lifecycle_followup": false, "session_persist_diagnostics": {"persist_not_required": true, "persist_successful": false, "persist_failed": false, "stale_revision_conflict": false, "error_class": null}, "startup_authority_diagnostics": {"authority_before_tick": false, "authority_after_tick": false, "startup_authority_skipped": true, "skip_mark_reason": "session_durable_persist_not_ok", "trade_generation": 52, "economics_blocked": true}}}
```

---

## Verification

### Focused JSONL test (new)

`dashboard/research_charts/tests/test_hlm_worker_startup_authority_diagnostics_jsonl_v1.py`

- STANDARD: `worker_tick_outcome` written with diagnostics + trade_generation 52  
- FULL: persist **ok** / **stale** / **persist_failed** distinguishable in JSONL  
- DEBUG: `ws_ingest_only_complete` carries diagnostics; no `worker_tick_outcome` on same synthetic tick  

### Regression (re-run)

```bash
cd dashboard
PYTHONPATH="/home/telgenbuescher/projects/hlm-v2-worker-startup-authority-diagnostics-wt-20261223/src:$PYTHONPATH" \
  python3 -m pytest \
    research_charts/tests/test_hlm_worker_startup_authority_diagnostics_jsonl_v1.py \
    research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py \
    research_charts/tests/test_hlm_v2_ws_rest_worker_bridge_v1.py -q
```

**Result:** **18 passed**

---

## Changed files (candidate)

| Path | Notes |
|------|--------|
| `src/hlm/reconciliation/post_fill_reconcile.py` | (prior) reconcile trace diagnostics |
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | diagnostics capture + JSONL emit helpers |
| `dashboard/research_charts/hlm_execution_trace_v1.py` | `worker_tick_outcome` allowlist |
| `dashboard/research_charts/tests/test_hlm_central_post_fill_reconcile_v1.py` | skip-trace test |
| `dashboard/research_charts/tests/test_hlm_worker_startup_authority_diagnostics_jsonl_v1.py` | **new** JSONL proof |

---

## Independent QA

Pending operator QA before commit.

**HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_JSONL_FIX_QA_PENDING**

STOP.