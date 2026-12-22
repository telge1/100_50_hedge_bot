# INITIAL_TP worker race — minimal persist-order correction evidence

**Status:** `INITIAL_TP_PRICE_AUTHORITY_FIX_WORKER_RACE_CORRECTION_QA_PENDING`  
**Recovery tag (unchanged):** `recovery-pre-initial-tp-price-authority-fix-1ad59428-20261222T0905Z`  
**BASE HEAD:** `1ad594282a0a242207260e17973415da3e9e4255`  
**Agent:** Composer (implementation) — Agent 3 reverification pending  
**No commit / no DEV_VERIFIED tag** per assignment.

## Approved functional delta (only)

| File | Change |
|------|--------|
| `hlm_live_preview_sync_v1.py` | `apply_initial_long_tp_drag_to_preview(..., persist_exit_state: bool = True)`; `persist_initial_long_tp` only when True |
| `hlm_live_preview_drag_v1.py` | Load REAL session before first apply; `persist_exit_state=False` for active REAL on both apply calls; PREPARE/non-REAL unchanged |

**Not modified:** worker authorization, worker tick bridge, authority module (preserved uncommitted).

## Pre-change reproduction

Shell (exchange-free):

```text
persist exit 0.04732 → apply_initial_long_tp_drag_to_preview(..., default persist) → exit became 0.04760
```

This is the worker-race root coupling: worker `_initial_tp_price_ready` prefers exit-state over preview.

## Post-change invariant checks (automated)

`test_hlm_initial_tp_worker_window_authority_v1.py` — scenarios: REAL drag skip pre-confirm persist, PREPARE still persists, reject/lock-reject exit unchanged, success via operator amend, preview-drag integration, worker price authority.

## Regression gates (isolated env)

Standard env: `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`, `PYTHONPATH=src:dashboard:.`

## Regression results (2026-12-22)

| Gate | Result | Notes |
|------|--------|-------|
| Authority 13 tests | **13/13 PASS** | ~0.3s |
| Worker window 8 tests | **8/8 PASS** | includes repro of legacy `persist_exit_state=True` behavior |
| TG20 | **PASS** | all tests |
| TG22 | **8/8 PASS** | |
| TG28B | **5/5 PASS** | |
| Lifecycle | **10/10 PASS** | `test_hlm_real_initial_long_tp_lifecycle_v1.py` |
| TG24B | **3 PASS, 1 FAIL** | `test_server_editable_flag_and_frontend_drag_routes_operator_amend` — **same FAIL on clean `1ad59428` without worker-race diff** (preview `chart_line_unified.hedge_action=re_hedge_50`) |
| TG32 autonomous + live service | **3/3 PASS** | |
| Worker realtime + P5B1 priority | **PASS** | |
| LONG section-1 battery | **127 PASS, 2 FAIL** | unchanged BE overlay pair (`HLM_FORBID_LIVE_EXCHANGE_WRITES`) |

**No new failures** attributable to worker-race diff vs documented baseline.

## Baseline failures (unchanged expectation)

Same as `BASELINE_REGRESSION_NOTES.md` — BE overlay pair under exchange-write guard; TG24B editable fixture (pre-existing).