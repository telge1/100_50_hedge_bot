# HLM V2 — Phase M2_9: Architecture interface specification (read-only)

**Date:** 2026-12-18  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **READ_ONLY_ANALYSIS** only.  
**Canonical DEV:** `feature/hlm-modular-v2-v1` @ `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`.  
**Production byte authority:** `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`  
**Immutable recovery reference:** `b624027770272e868d131dd722fd29a9e4d2ddb8` (tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` where applicable)  
**Architecture audit anchor:** `524a489cb034c14bdcb0e59af897ddc4ee8613f0`

**Functional status (unchanged):** `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — this document is **interface analysis only**; not functional verification, not production acceptance, not M3 implementation approval.

**Preservation:** Extracted from operator-reviewed M2 interface analysis session (Cursor agent transcript `1f9db94e-b7f2-49ac-b37f-7cde2ad9d03f`). Wording preserved; do not treat as DEV_VERIFIED.

**STOP** — await joint architecture review before M3.

---

# M2.9 — Logging, Tracing, and Observability Interface Specification

## A. Productive logging and tracing architecture

Production HLM uses **three parallel observability planes** that must not be conflated:

```mermaid
flowchart TB
  subgraph plane1["1 — Canonical execution audit (authoritative for E2E trade)"]
    ET["hlm_execution_trace_v1.py\nasync JSONL queue + writer thread"]
    OBS["hlm_execution_trace_obs_v1.py\nP6-WS emitters on same JSONL"]
    FE["hlm_execution_trace_client_v1.js\nbatch → trace_ingest"]
  end
  subgraph plane2["2 — V2 component diagnostics"]
    OCFG["hlm.observability.*\nQueueListener + StructuredJsonFormatter"]
    BOOT["hlm_observability_runtime_bootstrap_v1.py\n(dashboard + worker on start)"]
  end
  subgraph plane3["3 — Legacy / adjunct append-only audits"]
    AUD["hlm_live_real_audit_v1.py"]
    DRG["hlm_entry_drag_audit_v1.py"]
    TIM["hlm_execution_timing_audit_v1.py → audit"]
  end
  subgraph plane4["4 — Dashboard process text logs"]
    APP["dashboard/app.py → logs/dashboard.log, master.log, stderr→journald"]
  end
  RUNTIME["Trading / chart / worker runtime"] --> ET
  RUNTIME --> OCFG
  RUNTIME --> AUD
  MOD["src/hlm/* modular paths"] --> OCFG
  MOD --> ET
  FE --> ET
  BOOT --> OCFG
```

**Binding policy (confirmed):** `src/hlm/observability/execution_trace.py` documents that **`hlm_execution_trace_v1` remains the sole execution-audit JSONL writer** when `HLM_EXECUTION_TRACE_MODE` is enabled; the observability package aligns field names but does not duplicate trace emission.

**Async vs sync:** Execution trace and V2 component logs use **bounded queues** with background writers (`hlm_execution_trace_v1` thread; `logging.handlers.QueueListener` in `src/hlm/observability/bootstrap.py`). Adjunct audits and some timing append paths write **synchronously** to JSONL under `user_data/`.

---

## B. Complete logging component inventory (Task 1)

| Source path | Function / module | Owner | Event types (representative) | Input | Output | Storage | Activation | Consumers |
|-------------|-------------------|-------|------------------------------|-------|--------|---------|------------|-----------|
| `dashboard/research_charts/hlm_execution_trace_v1.py` | `trace_emit`, `trace_*`, `trace_api_roundtrip` | Execution audit | `_STANDARD_EVENT_TYPES` + FULL extras: `operator_action`, `order_plan`, `bybit_*`, `session_saved`, `coordinator_write_gate`, `drag_release`, … | Runtime payloads (sanitized) | Per-setup JSONL | `user_data/hlm_execution_trace_v1/{SYM}_{SID}_e2e_execution_trace.jsonl` | `HLM_EXECUTION_TRACE_MODE` ≠ OFF | RCA, Agent1/2 timelines, tests |
| `dashboard/research_charts/hlm_execution_trace_obs_v1.py` | `emit_*`, `NORMAL_EVENT_TYPES`, `DEBUG_EVENT_TYPES` | P6-WS layer on trace | `ws_*`, `message_processing_outcome`, `coordinator_write_gate`, `exchange_write_audit`, `overlay_delivery`, `native_amend_price`, … | WS envelopes, worker outcomes | Same JSONL via `trace_emit` | Same dir | Mode STANDARD+ for NORMAL; DEBUG/FULL for debug set | WS/worker RCA |
| `dashboard/static/js/research/hlm_execution_trace_client_v1.js` | `dragStart/Release`, `operatorAction`, flush batch | Frontend passive | Client `drag_release`, busy transitions, panel render | DOM/sessionStorage trace id | POST ingest | Server JSONL | Server mode exposed to page | Correlates gestures with backend |
| `api.py` | `trace_api_roundtrip`, `http_request_timing_scope` | HTTP boundary | `api_request` / `api_response` + `http_request_timing` on snapshots | Request bodies | Response + timing dict | JSONL + inline HTTP JSON | Trace mode; timing on selected routes | Latency studies |
| `src/hlm/observability/*` | `log_decision`, `emit_structured_event` | V2 diagnostics | Per-component `event_name` (e.g. `rest_read_positions`) | `StructuredLogEvent` | JSON lines in component `.log` | `HLM_OBSERVABILITY_LOG_ROOT` | Bootstrap on worker/dashboard | Modular SM/TM/persistence analysis |
| `hlm_observability_runtime_bootstrap_v1.py` | `ensure_dashboard_observability_configured` | Process lifecycle | (enables plane 2) | env | component log files | log root | Worker start / dashboard import path | Ops |
| `hlm_worker_ws_v1.py` | WS connection + `emit_raw_private_message_once` | Private WS | `ws_connection_*`, raw once in FULL | Bybit private stream | trace + obs | JSONL | Worker + trace mode | Fill vs REST correlation |
| `hlm_worker_engine_v1.py` | tick processing emitters | Worker | `message_processing_outcome`, dedupe, accounting trace hooks | Queue messages | JSONL + component logs | JSONL / worker path | ACTIVE worker | Worker RCA |
| `hlm_trade_coordinator_v1.py` | `trace_coordinator_write_gate`, obs `emit_coordinator_evaluation` | Coordinator | `coordinator_write_gate`, shadow traces | gate decisions | JSONL | JSONL | Trace | M2.5 orchestration |
| `hlm_position_authority_v1.py` | `trace_position_authority_decision`, obs legs | Position authority (dashboard) | `position_authority_decision`, DEBUG legs | REST/WS observations | JSONL + `position_authority.log` | Both | Trace + obs configured | SM/PA RCA |
| `src/hlm/positions/confirmed_runtime.py` | `log_decision` | Modular PA | position confirm events | reads | `position_authority.log` | component log | Bootstrap | Modular path |
| `src/hlm/exchange/bybit/rest/port.py` | `log_decision` per read | REST adapter / EDA reads | `rest_read_*` | symbol, auth | `rest_adapter.log` | component log | Bootstrap | Preview compose, reconcile |
| `src/hlm/exchange/bybit/rest/snapshot_compose.py` | `log_decision` | Exchange bundle compose | `rest_compose_exchange_snapshot` | compose plan | `rest_adapter.log` | component log | FULL finalize / bundle cutover | Agent1 ~1.8–2.3 s compose |
| `src/hlm/core/state_machine/derive.py` | `log_decision` | State machine | derivation decisions | trading view | `state_machine.log` | component log | Bootstrap | SM audits |
| `src/hlm/core/trading_manager/decide.py` | `log_decision` | Trading manager | TM decisions | inputs | `trading_manager.log` | component log | Bootstrap | TM path |
| `src/hlm/persistence/real_session_store.py` | `log_decision` | Persistence | save/mutate outcomes | session patches | `persistence.log` | component log | Bootstrap | M2.7 |
| `src/hlm/reconciliation/*.py` | `log_decision` | Reconciliation / post-fill | mismatch, evidence | REST vs ledger | `reconciliation.log` | component log | Bootstrap | tg11 flat mismatch |
| `src/hlm/execution/real_executor.py` | `trace_optional(...)` | Order execution | pipeline stages, confirm results | orders | JSONL via ports | JSONL | Trace + wired ports | M2.6 |
| `src/hlm/execution/order_confirm/*` | `_trace_confirm_ret` etc. | Confirmation | `order_confirmation` family | exchange payloads | JSONL | JSONL | Trace | Fill ACK path |
| `hlm_live_real_audit_v1.py` | `append_audit_event` | REAL adjunct audit | arbitrary `event_type` | operator protocol fields | `{sym}_{sid}_real_audit.jsonl` | `HLM_LIVE_REAL_AUDIT_DIR` or default | REAL flows | Verification harness |
| `hlm_entry_drag_audit_v1.py` | `audit_drag_release` | Chart drag audit | drag releases | overlay role, prices | entry_drag JSONL | default under `user_data/hlm_entry_drag_audit_v1` | Entry/hedge drags in `hlm_exit_service_v1` | Drag RCA |
| `hlm_execution_timing_audit_v1.py` | `append_execution_timing_audit` | Timing bundle | merges HTTP/start/amend timing | active contextvars | real_audit JSONL | with audit dir | amend/drag/start ops | When persisted |
| `hlm_http_request_timing_v1.py` | `HttpRequestTiming` | HTTP spans | marks/spans | monotonic | embedded in HTTP JSON + timing audit | inline | `drawings/event`, etc. | Lock wait notes |
| `hlm_live_start_timing_v1.py` | `LiveStartTiming` | REAL START | monotonic marks | start correlation | returned in API / audit if collected | contextual | `live_start` scope | ~826 ms segment |
| `hlm_hedge_execution_timing_v1.py` | `HedgeExecutionTiming` | Hedge submit | `setup_lock_acquired`, `position_read_*`, … | submit path | **`hedge_line_timing` in API response** | **not in tg11 slice** | `submit_line_order` | 2926 ms gap analysis |
| `hlm_live_chart_sync_obs_v1.py` | `log_decision(ComponentId.CHART)` | Chart sync | chart↔preview sync | sync assessments | `chart.log` | component log | Bootstrap | M2.8 sync |
| `hlm_live_real_clean_start_obs_v1.py` | `log_decision` | Clean start | preflight decisions | flat checks | `safety.log` / global | component log | REAL START preflight | tg11 flat confirm |
| `dashboard/app.py` | root logging | Dashboard service | unstructured text | all loggers | `dashboard/logs/dashboard.log`, `master.log`, console | always on process start | Ops, third-party libs |
| **systemd user `dashboard.service`** | journal capture | Infrastructure | unit stdout/stderr | process logs | **journald** | service running | `journalctl --user -u dashboard.service` |

**Compatibility bridges / duplication (confirmed):**

| Bridge | Behavior |
|--------|----------|
| `src/hlm/execution/execution_runtime_ports.py` | Injects `trace_*` into modular executor without importing `research_charts` at module load |
| `hlm_execution_runtime_shim_v1.py` | Wires dashboard trace into runtime |
| Coordinator | `trace_coordinator_write_gate` (trace) **and** `emit_coordinator_evaluation` (obs) — same decision, two emitters |
| Position authority | Dashboard `trace_position_authority_decision` + modular `log_decision` on migration path |
| Session persist | `trace_session_persist` (JSONL) + `real_session_store.log_decision` (component log) |

---

## C. Log destinations and configuration matrix (Task 2)

| Destination | Format | Default path (if env unset) | Rotation / retention | Sync/async |
|-------------|--------|----------------------------|----------------------|------------|
| Execution trace JSONL | JSON lines, `ts_utc`, `mono_ms`, `event_id` | `dashboard/research_charts/user_data/hlm_execution_trace_v1/` | `HLM_EXECUTION_TRACE_MAX_MB`, `RETENTION_FILES` (12 default) | Async queue (max 8000) |
| V2 component logs | Structured JSON via formatter | `tempdir/hlm_v2_observability/` | 20MB×5 main, 10MB×3 component; 14-day retention scheduler | Async QueueListener |
| REAL audit JSONL | JSON | `user_data/hlm_live_real_audit_v1/` | Not rotated in-module | Sync append |
| Entry drag audit JSONL | JSON | `user_data/hlm_entry_drag_audit_v1/` | Not rotated in-module | Sync append |
| Dashboard text logs | `%(asctime)s` text | `dashboard/logs/dashboard.log` (DEBUG), `master.log` (INFO) | 100MB×5 each | Sync RotatingFileHandler |
| systemd journal | text | N/A | journald policy | OS |

**Environment variables (productive; from code + preserved deploy drop-ins):**

| Variable | Role | Default in code |
|----------|------|-----------------|
| `HLM_EXECUTION_TRACE_MODE` | OFF / STANDARD / NORMAL / DEBUG / FULL | **OFF** |
| `HLM_EXECUTION_TRACE_DIR` | Trace directory | `…/user_data/hlm_execution_trace_v1` |
| `HLM_EXECUTION_TRACE_QUEUE_MAX` | 8000 | 8000 |
| `HLM_EXECUTION_TRACE_MAX_EVENT_CHARS` | Payload cap | 120000 |
| `HLM_OBSERVABILITY_LOG_ROOT` | Component log root | temp dir |
| `HLM_OBSERVABILITY_ENABLE_FILES` | File sinks | `1` |
| `HLM_OBSERVABILITY_LEVEL` | Default level | INFO (in drop-ins) |
| `HLM_OBSERVABILITY_COMPONENT_LEVELS` | Per-component overrides | empty |
| `HLM_OBSERVABILITY_RETENTION_DAYS` | 14 in drop-ins | 14 |
| `HLM_LIVE_REAL_AUDIT_DIR` | REAL audit override | default under user_data |
| `HLM_ENTRY_DRAG_AUDIT_DIR` | Drag audit override | default |

**Effective preserved production configuration (evidence, not live read):** deploy checkpoint docs under `backups/hlm_v2_*` record **`HLM_EXECUTION_TRACE_MODE=FULL`**, **`HLM_OBSERVABILITY_LOG_ROOT=…/user_data/hlm_observability_v1`**, retention enabled — treated as **operator-intended production posture** at time of V2 deploys; current live systemd drop-ins on disk were not mutated in this assignment.

**Redaction (confirmed):** `sanitize_for_trace` / `_REDACT_KEYS` in `hlm_execution_trace_v1.py`; `redact_mapping` in `src/hlm/observability/redaction.py`; timing audit `_scrub` strips key-like fields; no secrets in assignment output.

---

## D. Component-level observability matrix (Task 3)

Legend: **Y** = exposed in existing productive logs/traces; **P** = partial; **N** = not routinely exposed; **—** = not applicable.

| Component (M2.1–M2.8) | Invoke | Input | Input authority | Decision + reason | Output | Mutation | State transition | Downstream call | Success | Reject | Unknown | Exception | Duration |
|------------------------|--------|-------|-----------------|-------------------|--------|----------|------------------|-----------------|---------|--------|---------|-----------|----------|
| Chart / drag (M2.8) | Y | P (price, overlay id) | N | P (`chart_rollback`, `reason`) | Y | Y (preview) | N | Y (API) | Y | Y | N | P | Y client `duration_ms`; HTTP `wall_ms` |
| HTTP API (M2.8) | Y | P | N | N | Y | N | N | Y | Y | Y | N | P | Y `http_request_timing` |
| Preview / order prep | Y | P | N | Y validation_result | Y | Y | N | Y | Y | Y | N | P | N |
| Trade coordinator | Y | P | P | Y `coordinator_write_gate` | P | Y (gates) | Y action_id | Y | Y | Y | P | P | N |
| Trading manager (modular) | Y | P | P | Y `log_decision` | P | P | P | P | Y | Y | N | P | Y `duration_ms` |
| State machine derive | Y | P | P (observed_rest) | Y | P | N | Y lifecycle fields | N | Y | Y | N | P | N |
| Order execution | Y | P | Y | Y pipeline stages | Y | Y | P | Y | Y | Y | Y reconcile | P | Y `bybit_method_return` spans |
| Order confirm | Y | P | Y | Y confirm result | Y | Y | Y | Y | Y | Y | Y | P | P |
| Position authority | Y | P | Y source tags | Y | Y qtys | Y | Y | Y | Y | Y | Y | P | P |
| Exchange bundle (EDA) | Y | P | Y REST | Y `rest_compose_exchange_snapshot` | Y snapshot | N | N | Y sequential reads | Y | Y | P | P | Y compose duration |
| Accounting | Y | P | Y | Y `accounting_apply` / obs | Y | Y | Y | Y | Y | Y | P | P | N |
| Persistence | Y | P | Y revision | Y / stale reason | Y | Y | Y | N | Y | Y (`session_revision_stale`) | N | Y `persist_failed` | N |
| Worker WS | Y | Y (meta) | Y | Y reason codes | Y | Y | Y | Y | Y | Y | Y ownership | Y `worker_exception` | P queue delay |
| Worker engine | Y | P | Y | Y `message_processing_outcome` | Y | Y | Y | Y | Y | Y | Y | Y | P |
| REAL START | Y | P | Y | Y gates + `operator_action` | Y | Y | Y | Y | Y | Y | P | P | Y ~826 ms measured |
| RESET | Y | P | Y | Y safe_reset blockers | Y | Y | Y | N | Y | Y | N | P | N |
| Trading Box UI | Y | N | N | N | P (client only) | N | N | Y API | P | P | N | P | Y paint not traced |

**Missing observability (no new logging proposed):** internal **2926 ms** segment inside `submit_line_order` (marks exist in `HedgeExecutionTiming` but **absent from tg11 JSONL, component logs, and session archive** per `LATENCY_CORRELATION_20261218.md`); complete **click→first-byte** for all operator actions; **single schema** across plane-1 vs plane-2; routine **pending_intent** identity in all coordinator denials.

---

## E. Correlation identifier matrix (Task 4)

| Identifier | Where set | Propagation | Reliable correlation |
|------------|-----------|-------------|----------------------|
| `trace_id` | `new_trace_id`, client sessionStorage | `TraceContext`, JSONL rows, frontend batch | Across single browser session + server handlers that call `bind_trace_context` |
| `event_id` / `parent_event_id` | `trace_emit` | JSONL tree | Parent/child within one trace file |
| `correlation_id` | START payload, HTTP timing, drag ids | START → trace; HTTP responses; some drags | **REAL START** and paired `api_request`/`api_response` when present (tg11: `hlm-start:DOGEUSDT:mxsx6x6g:uiud7u`) |
| `symbol`, `live_setup_id`, `trade_generation` | Context bind / session | Most JSONL + structured logs | Per-trade files (`DOGEUSDT_*_e2e_execution_trace.jsonl`) |
| `worker_tick_id` | Worker engine | WS + worker events | Worker message chains in FULL |
| `action_id` | Coordinator | `coordinator_write_gate` rows | Coordinator pass sequences (many INITIAL_LONG_TP_SYNC in tg11) |
| `live_line_ref` | Preview sync | Drag audits, amend payloads, `order_map` | Line-level amend vs chart |
| `order_id`, `order_link_id`, `exec_id` | Exchange + confirm | Trace extras, confirm traces | Order create → fill when IDs logged |
| `message_correlation_id` / `exchange_message_id` | WS obs envelope | WS processing | WS row ↔ worker outcome |
| `connection_instance_id`, `connection_epoch` | WS runtime | WS events | Reconnect disambiguation |
| `preview.revision` | Preview store | Drag stale checks; client watermark | Preview-only; not always in trace |
| Session **revision** (REAL) | `hlm.persistence.session_revision` | persist errors, trace `trace_session_persist` | Failed writes; not every UI poll |
| `observation_seq` / `confirmation_seq` | Position authority | clean-start preflight strings | P flat confirm paths |
| Pending intent identity | Coordinator (M2.5) | Partial in denials (`pending_intent_in_flight`) | **Incomplete** across all reject paths |

**Weak correlation:** light `real/state` HTTP samples to in-handler work without overlapping-request capture; hedge drag client `duration_ms` to server lock wait (fields **not** in preserved `drag_release` payload); modular component log `correlation_id` to JSONL unless both set from same context bind.

---

## F. Complete trading lifecycle trace coverage (Task 5)

Evidence anchor: **DOGEUSDT tg11**, `research/hlm_real/HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_REAL_TRACE_ANALYSIS_20261218.md` + slice `…/tg11_condensed_timeline.txt`.

| # | Phase | Trace / log coverage | Gaps |
|---|--------|----------------------|------|
| 1 | REAL START | `coordinator_write_gate` MAIN_LONG_OPEN; `bybit_method_return` ~826 ms; clean-start flat in safety/app log | Full `live_start_timing` dict not in slice |
| 2 | Primary entry prep | Preview assign logs in `preview.log`/`chart.log` 11:43:00–14 | Prepare HTTP compose tail >2 s not in slice |
| 3 | Entry submit + confirm | REST return; `order_confirmation` / pipeline stages (M2.6) | — |
| 4 | Entry fill | `ws_execution_parsed` cum_exec_qty 500 | WS→ledger apply micro-steps partial in STANDARD |
| 5 | Hedge open eligibility | `HEDGE_OPEN_50` gate `S3_LONG_CONFIRMED` 11:43:59.713 | — |
| 6 | Hedge open prep + submit | **2926 ms no events** then `order_plan`, `bybit_*`, `order_create_confirmed` | **Internal submit timing not persisted** |
| 7 | Hedge open confirm + fill | Create confirmed `8235bbce…`; later fill via worker/position path | Fill event pairing not fully expanded in summary table |
| 8 | Partial TP | Gate `HEDGE_CLOSE_25` 11:44:54; `overlay_delivery` partial_tp; native amends | Create/submit micro-trace not isolated in table |
| 9 | Re-hedge | Gate 11:44:55.747; REST 850 ms + create 638 ms; order `c7375a10…` | — |
| 10 | Close rest | **Not observed** in coordinator gates tg11 | Coverage **missing** for this trade |
| 11 | Initial TP retirement | Many `INITIAL_LONG_TP_SYNC` evaluations; operator amend 11:44:21 | Retirement moment vs dynamic arm not single event |
| 12 | Dynamic BE | Coordinator plans/denials (duplicate in-flight) | Full BE order lifecycle thin in condensed timeline |
| 13 | Normal completion | Persistence to 11:50:22 `real_exec.json` timestamp | “Completed” vs operator flat ambiguous after 11:46 |
| 14 | Session retirement | **Excluded** post manual-flat loop (assignment scope) | — |
| 15 | RESET | Not in tg11 window | Spec from code: `safe_reset_setup` + client trace; no runtime slice here |
| 16 | Next trade prep | DRAFT panel 11:42:38 | — |

---

## G. Timing instrumentation and measured evidence (Task 6)

| Domain | Instrument | Clock | Evidence type |
|--------|------------|-------|---------------|
| Execution trace | `ts_utc`, `mono_ms` per event | UTC wall + `time.monotonic()` | Measured event timestamps |
| HTTP | `hlm_http_request_timing_v1` | Server monotonic | Measured spans in response JSON |
| REAL START | `LiveStartTiming` | monotonic | **~826 ms** gate→`bybit_method_return` (tg11) |
| Hedge submit | `HedgeExecutionTiming` | monotonic | Returned as `hedge_line_timing` — **missing from slice** |
| Hedge create | trace `bybit_method_return` | mono in row | **783 ms** create; **3709 ms** gate→create total |
| Re-hedge | same | trace | **~1490 ms** (850 + 638) |
| Unresolved gap | none in window | inferred gap only | **~2926 ms** — **not attributed** to REST, lock, or compose without transport line |
| Client drag | `performance.now()` | client | **4845 ms** includes gesture + HTTP; not exchange |
| REST compose | `log_decision` duration on `rest_compose_exchange_snapshot` | monotonic | **~1840–2308 ms** (Agent1, not in condensed slice) |
| Preview prepare HTTP | `api_request`/`api_response` pairing | trace | p50 **~1922 ms**, max **~16046 ms** |
| Light real/state | same | trace | p50 **~308 ms**, max **~10643 ms** |
| WS processing | queue delay obs | monotonic | Reason codes; seldom tied to operator actions |
| Persistence | burst `session_saved` | trace | **~7 ms** cluster after hedge create (measured) |
| Locks | `serialized_setup_lock_wait_ms` on HTTP timing | monotonic | Documented for drags; **not** in preserved hedge drag JSONL |
| Frontend sync | overlay refresh decisions | trace | `live_drag_ui_lock` skip 22×; `stale_fetch_generation` 8× |

**Inferred only:** asyncio queue delay behind long `live_prepare`; worker holding `RLock` during untraced 2926 ms (structural, not timed).

---

## H. Error and rejection observability (Task 7)

| Condition | Reporting path | Business vs failure |
|-----------|----------------|---------------------|
| Missing confirmed position | PA trace + `log_decision`; coordinator gate block | Often **business** (not flat) |
| Order prep failure | `validation_result`, API 400, preview validation | Business / recoverable |
| Coordinator rejection | `coordinator_write_gate` + obs; `pending_intent_in_flight` | Often **normal** deferral |
| Exchange rejection | `bybit_response`, confirm modules, `exchange_error` in START API | **Failure** |
| ACK without confirmation | confirm state machines (M2.6); `unknown` in reconcile | **Unknown outcome** logged in reconcile/trace when hit |
| PA persist failure | `REASON_PERSIST_FAILED` worker obs | **Failure** |
| Session persist failure | `RealSessionPersistError`, `session_revision_stale` in API/session | **Failure** / concurrency |
| Trade generation mismatch | validation errors; worker stale handling | **Failure** |
| Stale preview revision | `HlmHedgeValidationError` + drag detail | **Recoverable** (client rollback) |
| Chart amend failure | `chart_rollback`, `revert_price`, `native_amend` blocked events | Mix: **trigger_unchanged** = business skip |
| Eligibility rejection | coordinator / preflight objects in drag audits | **Business** |

**Duplication:** same coordinator decision in trace + obs + sometimes component TM log; session save in trace + persistence log.

**Root-cause correlation gap:** post-fill **`post_fill_rest_ledger_mismatch`** in `reconciliation.log` (tg11) not always linked via shared `event_id` to the WS fill that caused ledger state.

---

## I. Main-log and component-log boundaries (Task 8)

| Capability | Exists? | Owner |
|------------|---------|-------|
| Central execution trace | **Yes** — per `(symbol, live_setup_id)` JSONL | `hlm_execution_trace_v1` |
| Central main event flow | **Partial** — stage ordering `_STAGE_ORDER` in trace rows; no separate “main.log” semantic | trace writer |
| Component-specific logs | **Yes** — `hlm.obs.*` → `*.log` under log root | `src/hlm/observability` |
| Shared event schema | **No** — trace row schema ≠ `StructuredLogEvent` |
| Consistent correlation | **Partial** — aligned field names in `execution_trace.py`; not always populated |
| Decision-reason reporting | **Yes** in trace (`payload.reason`), obs `REASON_*`, `log_decision.rejection_reason` |
| Component timing | **Partial** — REST/modular yes; dashboard legacy paths often no `duration_ms` |
| Historical replay | **Yes** — JSONL + tests `test_hlm_execution_trace_e2e_v1`, `test_hlm_p6_ws6b_trace_driven_verification_v1` | offline |

**`hlm_app.log` (GLOBAL):** aggregate structured lines via component filter; not a duplicate of JSONL but may reference same incidents.

---

## J. Confirmed redundancy and structural risks (Task 9)

| Finding | Assessment |
|---------|------------|
| Multiple `session_saved` within milliseconds after create | **Required audit** (idempotent persists), not proof of harmful duplicate |
| Repeated `INITIAL_LONG_TP_SYNC` gates | **Confirmed duplicate evaluation**; coordinator pass logging; not measured as multi-second delay |
| Coordinator trace + obs emit | **Duplicate information** for RCA convenience |
| Post-fill REST reconcile loop | **Confirmed repeated logs** after flat mismatch; business + performance concern |
| High-frequency worker status / WS heartbeat | DEBUG/FULL only; **not classified as latency cause** without measurement |
| Trace queue drop metrics | `_METRICS.dropped_queue_full` — risk under overload; tests in `test_hlm_p6_ws6a_queue_overflow_safety_v1` |
| Logging under `personal_amend_lock` / `serialized_setup` | **Present**; lock hold includes work + logging; **not proven** as measurable latency |
| Dual preview save (V2 flag structural, M2.7) | Second write noted; **no timestamp tie** to slow paths |

---

## K. Verification coverage (Task 10)

**Production tree tests (representative):**

- Core trace: `test_hlm_execution_trace_v1.py`, `test_hlm_execution_trace_e2e_v1.py`, `test_hlm_execution_trace_root_cause_v1.py`, `test_hlm_pre_live_trace_completion_v1.py`
- WS obs: `test_hlm_p6_ws_obs_a/b/c_v1.py`, `test_hlm_p6_ws6a_diagnostic_coverage_v1.py`, `test_hlm_p6_ws6a_logging_performance_v1.py`, `test_hlm_p6_ws6a_queue_overflow_safety_v1.py`, `test_hlm_p6_ws6b_trace_driven_verification_v1.py`, `test_hlm_p6_ws6_integration_v1.py`
- Position authority trace: `test_hlm_position_authority_p2a_v1.py`
- E2E acceptance: `test_hlm_final_e2e_functional_acceptance_v1.py`

**DEV worktree (cited in observability README):** `tests/hlm_v2/test_observability.py` — not asserted on production tree @ `b6240277`.

**Preserved runtime artifacts:** Agent1 trace analysis, condensed timeline, `LATENCY_CORRELATION_20261218.md`.

**Independently testable:** `trace_emit`/`sanitize_for_trace`, `execution_trace_mode`, `log_decision` + redaction, `HttpRequestTiming.to_dict`, frontend `trace_ingest_frontend_batch`, `append_audit_event` (with test isolation).

**Missing scenarios:** cross-plane correlation test (JSONL ↔ component log); hedge_line_timing persistence to trace; production systemd env drift vs backup drop-ins; full RESET trace fixture.

---

## L. Interfaces that should remain unchanged

- `HLM_EXECUTION_TRACE_MODE` semantics and OFF default in code.
- Sole JSONL writer: `hlm_execution_trace_v1` (documented in `src/hlm/observability/execution_trace.py`).
- Trace file naming: `{SYM}_{SID}_e2e_execution_trace.jsonl`.
- Redaction key sets in trace and observability packages.
- Frontend batch ingest endpoint and client `trace_id` sessionStorage behavior.
- Adjunct audit paths (`hlm_live_real_audit_v1`, `hlm_entry_drag_audit_v1`) for harness compatibility.
- Fail-soft observability emit (must not raise into trading paths).
- Dashboard `logs/dashboard.log` / `master.log` rotation sizes.

---

## M. Missing observability and insufficient evidence

1. **2926 ms** hedge-open internal interval — no preserved spans (marks exist in code only).  
2. **Close Rest** lifecycle absent in tg11 trace window.  
3. **Click-to-first-byte** end-to-end for all Trading Box actions.  
4. **Cross-plane** single correlation id for modular `log_decision` ↔ JSONL.  
5. **Live systemd env** at read time vs backup drop-ins (not read in this assignment).  
6. **Logging-induced latency** — no evidence; assignment prohibits assuming it.  
7. **Primary entry 826 ms** — measured; breakdown inside executor optional fields may exist but not required in slice.

---

## N. Unresolved decisions for M3 (operator approval)

1. **Authority hierarchy for RCA:** Is JSONL execution trace the sole operator-facing audit, with component logs diagnostic-only?  
2. **Mandatory persistence of `hedge_line_timing` / `live_start_timing` into JSONL** on every REAL submit (product decision, not implementation here).  
3. **STANDARD vs FULL** production default given volume, retention, and queue-drop risk.  
4. **Unification vs documented duality** of coordinator trace + obs emit.  
5. **Whether adjunct audits** (`real_audit`, `entry_drag_audit`) remain required alongside JSONL for compliance.  
6. **M3 scope for exchange bundle compose logging** when preview prepare exceeds SLA — investigation only vs acceptance criteria.

---

**STOP — M2.9 complete; ready for joint interface review before M3.** No implementation plan. All findings are read-only against frozen productive source and cited preserved runtime evidence where stated.
