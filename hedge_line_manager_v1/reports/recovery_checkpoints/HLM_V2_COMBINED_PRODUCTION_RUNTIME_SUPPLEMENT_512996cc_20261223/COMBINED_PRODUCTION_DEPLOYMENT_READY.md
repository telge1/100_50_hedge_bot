# COMBINED_PRODUCTION_DEPLOYMENT_READY_FOR_APPROVAL

**Status:** `COMBINED_PRODUCTION_DEPLOYMENT_READY_FOR_APPROVAL` (READ_ONLY preparation — **not** production authorization)  
**Protocol:** Global V1.0.2 · HLM V5 · CONTROLLED  
**Production Git reference (operator):** `512996cc03a6bc8eed89db1e5f942ceed102d7d6`  
**Integration branch:** `feature/hlm-v2-tg46-corrections-integration`  
**Date:** 2026-12-23  

## Components

| Component | DEV_VERIFIED | Runtime paths |
|-----------|--------------|---------------|
| **A. TG48 stale BE overwrite guard** | `26bb87c939ebe431cf106c0f9f8d94696b144319` | `hlm_live_real_exit_sync_v1.py` |
| **B. Event-to-chart latency logging** | `f35a099db510774a292ea005adab1f8a8f0f998c` (tag `HLM_V2_EVENT_TO_CHART_LATENCY_LOGGING_DEV_VERIFIED_20261223`) | `hlm_dashboard_state_events_v1.py`, `hlm_execution_trace_obs_v1.py`, `hlm_hedge_manager_v1.js`, `research_charts.js` |

**Combined branch tip for joint byte-deploy:** `f35a099db510774a292ea005adab1f8a8f0f998c` (includes A via ancestry `26bb87c9`).

Prior single-file TG48 manifest (`HLM_V2_TG48_NATIVE_EXIT_STALE_BE_OVERWRITE_20261222/deploy_disarmed_runtime_supplement.sha256`) is **superseded for joint deploy** by `deploy_combined_runtime.sha256` in this directory (same `exit_sync` SHA, plus four logging files).

## Runtime diff verification vs `512996cc`

Verified in integration worktree (candidate tree before/after latency finalization commit):

**Exactly five** production-runtime paths differ from `512996cc` among functional code:

1. `dashboard/research_charts/hlm_live_real_exit_sync_v1.py`
2. `dashboard/research_charts/hlm_dashboard_state_events_v1.py`
3. `dashboard/research_charts/hlm_execution_trace_obs_v1.py`
4. `dashboard/static/js/research/hlm_hedge_manager_v1.js`
5. `dashboard/static/js/research/research_charts.js`

No other `dashboard/research_charts/hlm_*` or HLM JS runtime files change relative to `512996cc` in this lineage (tests and checkpoint docs excluded from byte-deploy).

**Production live note:** Production `:3000` may carry **additional** byte overlays (e.g. TG46 accounting-pending flat-release supplement on `hlm_flat_accounting_recovery_v1.py` / `hlm_live_real_worker_bridge_v1.py`) not in Git `512996cc`. Operator must reconcile live disk SHA256 before applying this combined manifest; this document is Git-reference-only.

## Byte-deploy manifest

File: `deploy_combined_runtime.sha256` (SHA256 per path at candidate bytes).

After deploy: bump browser cache query params on `research_charts.js` / `hlm_hedge_manager_v1.js` per existing dashboard asset policy (separate operator step).

## Trace activation for live latency test (existing infra only)

| Setting | Recommendation |
|---------|----------------|
| `HLM_EXECUTION_TRACE_MODE` | **`NORMAL`** (captures `sse_build` / `sse_publish` via `NORMAL_EVENT_TYPES`) or existing production **`FULL`** |
| `HLM_EXECUTION_TRACE_DIR` | Optional override; default under HLM research trace dir via `resolve_trace_dir()` |
| Frontend | `window.HlmExecutionTrace` active (existing execution-trace ingest UI path) |

No new services. Do **not** arm REAL writes unless separately authorized.

## Relevant log outputs

| Sink | Content |
|------|---------|
| Server JSONL | `central_trace_path(symbol, live_setup_id)` → per-setup `hlm_e2e_execution_trace.jsonl` (or central fallback) |
| Events | `sse_build`, `sse_publish` (`stage=backend_http`); existing worker/accounting events unchanged |
| Browser → ingest | `hlm_ui`: `hlm_real_state_received`, `hlm_real_state_apply_complete` |
| Browser → ingest | `hlm_chart_price`: overlay merge/sync timing when `hlmHlinePriceTraceRows` gate active |

## Evaluating new correlation fields

1. Pick one confirmed state change (fill or amend) with known `trade_generation`.
2. Server: locate matching `sse_publish` (`seq`, `pushed_at`, `publish_reason`).
3. UI: same `state_push_seq` / `seq` in `hlm_real_state_received` — compare `pushed_at` vs `client_received_at_ms` (skew-aware).
4. Intra-browser: `receipt_perf_ms` → `apply_duration_ms` → optional `overlay_push_merge_duration_ms` / `sync_overlays_duration_ms` via `performance.now` deltas.
5. Do **not** treat trace writer flush delay as event latency.

## Storage and recovery backup

| Parameter | Default (existing) |
|-----------|---------------------|
| `HLM_EXECUTION_TRACE_MAX_MB` | 256 MB per file before rotation |
| `HLM_EXECUTION_TRACE_RETENTION_FILES` | 12 rotated files |
| Queue cap | `HLM_EXECUTION_TRACE_QUEUE_MAX` (8000) |

**Disk planning:** one active JSONL per symbol/setup path; rotation renames with UTC timestamp suffix. Before live test, operator may copy current trace files and manifest SHA256 list to a dated recovery folder (no new backup service).

## Explicit exclusions (this assignment)

No production deploy · no disarm/rearm · no `systemctl` restart · no exchange writes · no automatic trades · no new monitoring stack.

## Approval gate

Separate operator authorization required for DISARMED byte-deploy, cache bump, optional trace mode confirmation, and post-deploy REAL/live acceptance.