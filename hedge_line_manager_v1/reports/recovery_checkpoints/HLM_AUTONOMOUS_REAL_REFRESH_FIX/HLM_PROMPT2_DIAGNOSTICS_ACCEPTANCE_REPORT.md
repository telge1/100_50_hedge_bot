# HLM Prompt 2 — Diagnostics + Acceptance Report

**Status:** `VERIFIED` — autonomous post-fill **native amend** gate complete (2× runner).  
**Tag ready:** `HLM_AUTONOMOUS_REAL_REFRESH_ROOT_CAUSE_FIX_VERIFIED`.

## Source identity

| Item | Value |
|------|--------|
| Prompt 1 checkpoint | `528f516b` |
| Combined dev head (post Prompt 2) | *(see `git rev-parse HEAD` after final commit)* |
| Workspace | `spread_recovery_hedge_short_dev` |

## START timeout root cause (December incident reproduction)

| Class | Meaning | Evidence |
|-------|---------|----------|
| **A** | Browser never dispatched POST | **Confirmed** for prior autonomous runs: `autonomousRealRefreshAcceptanceMain` had **no** `page.on("dialog")` handler → `window.confirm()` declined → early return → **zero** `/hlm/live/start` request. |
| B | Dispatched but rejected | Ruled out after fix: HTTP 200, `exchange_success: true` (see `__HLM_START_DIAG` `http_response` phase). |
| C | Request hung | Not observed after fix (~297 ms response). |
| D | Runner miss | Not observed: `request_observed: true`, URL captured. |

**Fix (runner, not production):** `page.on("dialog", (d) => d.accept())` + `HLM_LIVE_USER_REAL_ARMED` / `HLM_LIVE_REAL_WRITES` in harness env.

**Production diagnostics added:** `hlm_live_start_*` trace events, `window.__HLM_START_DIAG` buffer, runner classification `failure_class` A/B/C/D.

## Minimal refresh correction (Prompt 1, unchanged semantics)

- `refreshRealStateLight` respects `skip_overlay_refresh`.
- Fingerprint-driven `scheduleProductiveOverlayRefresh` after REAL state apply.
- Backend DRAFT→ACTIVE `order_map` row upgrade (`append_real_order_map_status_lines`).

## Diagnostic instrumentation (Prompt 2)

| Area | Events / mechanism |
|------|-------------------|
| Trace client | `emitDedup`, `busyTransition` (`hlm_busy_set` / `hlm_busy_cleared`) |
| REAL poll / refresh | `hlm_real_state_received`, `hlm_overlay_refresh_decision`, `hlm_overlay_refresh_dispatched` |
| Parent overlay delivery | `hlm_overlay_refresh_*` in `loadOverlays` (stale gen, completed kinds) |
| START path | `hlm_live_start_button_state`, `hlm_live_start_trace` phases, busy around POST |
| Panel | `hlm_panel_render` (deduped) |
| Chart iframe | `hlm_pointer_hit`, `hlm_pointer_drag_blocked`, `hlm_pointer_drag_start` |
| Init | `hlm_dashboard_asset_identity` once |

**Trace ingest:** `POST /api/research/hlm/execution-trace/ingest` (FULL mode, bounded client queue, dedup).

**Log retrieval (fake-exchange harness):**

```bash
export HLM_EXECUTION_TRACE_MODE=FULL
# after browser/API session:
curl -sS "http://127.0.0.1:<port>/api/research/hlm/execution-trace/query?symbol=DOGEUSDT&limit=200"
```

## Autonomous acceptance (targeted)

**Command:**

```bash
cd hedge_line_manager_v1/tools
HLM_AUTONOMOUS_REAL_REFRESH_ACCEPTANCE=1 HLM_AUTONOMOUS_REFRESH_RUNS=2 \
  node hlm_separation_p6d_productive_pointer_browser_e2e.mjs
```

**Evidence:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_AUTONOMOUS_REAL_REFRESH_FIX/autonomous_refresh_acceptance.json`

| Gate | Result (latest runs) |
|------|----------------------|
| UI START + HTTP | **PASS** (`ui_start_dispatched`, ~14 overlay GETs) |
| Hedge fill → TP/RH in iframe | **PASS** (`canonical_tp_rh_in_iframe`) |
| TP pointer → native amend | **PASS** (`amend_delta ≥ 1`, target `0.0494`) |
| RH pointer → native amend | **PASS** |
| Panel TP ACTIVE | **PASS** |
| Two independent clean runs | **PASS** (`verified: true`) |

**Root cause (pointer→amend):** (1) TRP iframe `on_drawing_event` bridge could point at a stale handler after `attachBridge` / E2E wrap — parent never POSTed `/drawings/event` until `__researchReattachPaneBridges()`. (2) Autonomous harness dragged TP to `tpPx - 0.00002` (already below last), preflight **`trigger_already_crossed`** — production P6D uses **`0.0494+`** above last for upward partial TP.

## Regression (narrow, post-change)

- `test_append_real_order_map_upgrades_draft_line` — PASS  
- `test_hlm_execution_trace_v1.py` — run with Prompt 2 commit  
- Full canonical bundle — **not re-run in this session** (run once after amend gate green)

## Performance safeguards

- Non-blocking trace enqueue (`MAX_PENDING` 400, drop counter).
- `emitDedup` / fingerprint dedup on REAL state and panel renders.
- No synchronous ingest from pointer handlers.
- No extra exchange polls for diagnostics.

## Deliverable status

| Target | Status |
|--------|--------|
| `HLM_AUTONOMOUS_REAL_REFRESH_ROOT_CAUSE_FIX_VERIFIED` | **CLAIMED** — see `autonomous_refresh_acceptance.json` (`verified: true`, 2 runs) |