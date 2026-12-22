# TG44 Partial-TP retirement — DEV_VERIFIED evidence

**Baseline:** `e114849870be5adc3729759aa01d3ae4b99932ae`  
**Preflight (dev):** PASS (2026-12-22)  
**Independent QA:** Agent 3 — 47 passed (includes optional battery below)

## Staged scope (this commit only)

- `dashboard/research_charts/hlm_order_exchange_lifecycle_integration_v1.py`
- `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py`
- `dashboard/research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py`
- `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG44_PARTIAL_TP_RETIREMENT_FIX_20261222/*` (reports + `assignment_scope.v1`)

## Reproducibility (fresh git archive — partial-TP fix alone)

```bash
cd dashboard && PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py \
  research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py \
  research_charts/tests/test_hlm_partial_tp_ui_retirement_v1.py \
  research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  research_charts/tests/test_hlm_tg40_b_lifecycle_v1.py \
  -q
```

**Expected:** 42 passed — self-contained; no Phase-2 replay helpers.

## Optional extended battery (not in this commit)

These **5** tests require **uncommitted** local files and are **not** prerequisites for the partial-TP fix commit:

- `research_charts/tests/test_hlm_tg44_independent_defect_regression_v1.py`
- `research_charts/tests/hlm_tg44_independent_defect_fixtures_v1.py`

With them present: **47 passed** total (Agent 3 verification).

## Recovery tags

- Pre-change: `recovery-pre-hlm-v2-tg44-partial-tp-retirement-fix-20261222T1305Z` @ baseline
- DEV_VERIFIED: `HLM_V2_TG44_PARTIAL_TP_RETIREMENT_FIX_DEV_VERIFIED_20261222` @ candidate commit
- Post-change recovery: `recovery-post-hlm-v2-tg44-partial-tp-retirement-fix-dev-verified-20261222T1305Z` @ candidate commit