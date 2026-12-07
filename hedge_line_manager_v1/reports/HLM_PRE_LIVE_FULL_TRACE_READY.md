# HLM_PRE_LIVE_FULL_TRACE_READY

**Target:** `HLM_PRE_LIVE_FULL_TRACE_READY`  
**Branch:** `feature/hlm-state-machine-p6`  
**Basis:** `6d9a3b0c2aeeb2bbbebbea3ad84db583a2f8ff68` (E2E recovery checkpoint unchanged)  
**Scope:** Passive `hlm_execution_trace_v1` logging only — no trading logic, state machine, or exchange behavior changes.

## Summary

Minimal pre-live trace completion adds enforcement **coordinator write gate**, **pending intent** session snapshots + lifecycle transitions, and **order confirmation** result events. `action_id` is propagated on trace rows and bound into `TraceContext` on authorized writes for correlation across coordinator, session persist, order engine, and existing REST/WS trace hooks.

## New / extended JSONL `event_type` values

| Event | Stage | Meaning |
|-------|-------|---------|
| `coordinator_write_gate` | `validation` | Actual enforcement decision (authorized/denied) immediately before exchange action path; includes `main_state`, `state_revision`, `trade_generation`, `action_id`, `order_identity`, `reason`. |
| `pending_intent_transition` | `session_persist` | `transition`: `reserved`, `finalized`, `intent_conflict`, persist success/failure, status moves (`pending` → `acked` / `completed` / `discarded` / `unknown`). |
| `order_create_confirmed` / `order_create_confirm_failed` | `order_engine` | Entry / conditional create confirmation (existing confirm modules). |
| `order_amend_confirmed` / `order_amend_confirm_failed` | `order_engine` | Amend confirmation paths. |
| `order_cancel_terminal_confirmed` / `order_cancel_terminal_confirm_failed` | `order_engine` | Cancel terminal confirmation (`cancel_setup_order` + confirm wrappers). |

`session_saved` FULL snapshots now include `pending_intent` and `state_revision` via `_session_trace_snapshot`.

Top-level trace rows include **`action_id`** when bound (authorized coordinator path).

## Log location, rotation, queue

| Setting | Default |
|---------|---------|
| Directory | `dashboard/research_charts/user_data/hlm_execution_trace_v1/` (`HLM_EXECUTION_TRACE_DIR` overrides) |
| File pattern | `{SYMBOL}_{live_setup_id}_e2e_execution_trace.jsonl` |
| Mode | `HLM_EXECUTION_TRACE_MODE=FULL` (required for new events) |
| Max file size | `HLM_EXECUTION_TRACE_MAX_MB=256` → rotate |
| Retention | `HLM_EXECUTION_TRACE_RETENTION_FILES=12` rotated siblings |
| Async queue | `HLM_EXECUTION_TRACE_QUEUE_MAX=8000`; background writer; **no synchronous disk flush on trading hot paths** |
| Metrics | `trace_metrics_snapshot()` → `enqueued`, `written`, `dropped`, `queue_depth`, `mode`, `max_queue` |

Credential redaction unchanged (`sanitize_for_trace`).

## Recommended live acceptance env (unchanged)

```bash
HLM_EXECUTION_TRACE_MODE=FULL
HLM_TRADE_COORDINATOR_ENFORCEMENT=1
HLM_TRADE_COORDINATOR_SHADOW=1
# optional: HLM_EXECUTION_TRACE_DIR, HLM_EXECUTION_TRACE_MAX_MB, HLM_EXECUTION_TRACE_RETENTION_FILES, HLM_EXECUTION_TRACE_QUEUE_MAX
```

## Verification

| Check | Result |
|-------|--------|
| Regression bundle | **394 passed**, 13 deselected — `HLM_PRE_LIVE_FULL_TRACE_READY_regression_bundle.txt` (+2 tests: `test_hlm_pre_live_trace_completion_v1.py`) |
| Final E2E steps 1–13 | **PASS** — `test_hlm_final_e2e_functional_acceptance_enforcement_on` |
| JSONL evidence | E2E `trace_full`: `coordinator_write_gate` + order confirmation event present |
| Isolated trace tests | Gate, `pending_intent` on `session_saved.after`, `order_create_confirmed` |

```bash
cd dashboard && PYTHONPATH=research_charts:.. python -m pytest \
  research_charts/tests/test_hlm_pre_live_trace_completion_v1.py \
  research_charts/tests/test_hlm_final_e2e_functional_acceptance_v1.py -q

bash hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh <ROOT> pre-live-trace \
  hedge_line_manager_v1/reports/HLM_PRE_LIVE_FULL_TRACE_READY_regression_bundle.txt
```

## Files touched

- `dashboard/research_charts/hlm_execution_trace_v1.py` — emitters, snapshots, `action_id`
- `dashboard/research_charts/hlm_trade_coordinator_v1.py` — gate + pending intent hooks
- `hlm_live_*_confirm_v1.py`, `hlm_live_real_execution_v1.py` — passive confirmation trace wrappers
- `tests/test_hlm_pre_live_trace_completion_v1.py`, E2E trace assertions, regression bundle module list

## Limitations (unchanged from audit)

- Shadow coordinator decisions are **not** logged as enforcement; only `require_coordinator_write_authorization` outcomes.
- No new REST routes for confirmation; reuses in-memory confirm results only.
- Some rare inner early-return confirmation branches may still omit trace if not wired through `_trace_confirm_ret` (happy-path + failure reasons covered for main returns).

## Deployment

**None.** No restart, no production exchange writes for this milestone.