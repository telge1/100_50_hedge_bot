# TG44 amend-fill race fix — QA pending

**Status:** `TG44_AMEND_FILL_RACE_FIX_QA_PENDING`  
**Baseline (Section A remote-verified):** `5e25ce1e` · tag `HLM_V2_TG44_COMPOSITE_EXECUTION_IDENTITY_FIX_DEV_VERIFIED_20261222`  
**Operating mode:** CONTROLLED · DEV_ONLY · **not committed / not pushed**

## Defect (TG44 timeline)

Partial-TP native amend on order `75155d36…`: exchange fill during amend-confirm window was treated as confirm failure (`order_no_longer_untriggered` / timeout) although terminal fill evidence existed in the worker ledger path shortly after.

## Correction

| Layer | Change |
|-------|--------|
| `confirm_hedge_conditional_trigger_amend` | Optional `terminal_fill_evidence` probe; **proven full fill** returns `amend_superseded_by_terminal_fill` instead of confirm failure |
| `partial_tp_amend_fill_evidence_v1` | `partial_tp_amend_confirm_terminal_fill_evidence` — cumulative `HEDGE_CLOSE_25` qty vs known target only (no status-only inference) |
| `hlm_live_partial_tp_native_amend_v1` | Do not abort on `ok=False` when amend POST succeeded (`writes>0`); pass evidence into confirm; terminal branch runs verified `apply_worker_applied_fill_exchange_lifecycle` and **does not** project pending amend trigger onto `confirmed_trigger_price` |
| `real_executor.submit_hedge_conditional_trigger_amend` | Forwards evidence probe; `ok=True` when fill supersedes amend |

Out of scope: timeout changes, new REST loops, retry state machines, production deploy.

## Files changed (uncommitted vs `5e25ce1e`)

- `src/hlm/execution/order_confirm/hedge_trigger_amend.py`
- `src/hlm/execution/real_executor.py`
- `dashboard/research_charts/hlm_live_partial_tp_amend_fill_evidence_v1.py` (new)
- `dashboard/research_charts/hlm_live_partial_tp_native_amend_v1.py`
- `dashboard/research_charts/tests/test_hlm_tg44_amend_fill_race_v1.py` (new)

## Regression (2026-12-22)

```bash
cd dashboard && PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_tg44_amend_fill_race_v1.py \
  research_charts/tests/test_hlm_composite_execution_identity_v1.py \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py \
  research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py \
  research_charts/tests/test_hlm_partial_tp_ui_retirement_v1.py \
  research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  research_charts/tests/test_hlm_tg40_b_lifecycle_v1.py \
  research_charts/tests/test_hlm_partial_tp_native_amend_v1.py \
  -q
```

**Result:** **69 passed**

### Checklist

| # | Criterion | Test |
|---|-----------|------|
| 1 | RED: filled without evidence → confirm failure | `test_baseline_confirm_filled_without_evidence_is_confirm_failure` |
| 2 | GREEN: full fill + evidence → terminal supersede | `test_full_fill_evidence_supersedes_amend_confirm`, integration test |
| 3 | Partial fill stays partial | `test_partial_fill_during_amend_does_not_supersede_confirm` |
| 4 | Timeout without fill | `test_confirm_timeout_without_fill_remains_failure` |
| 5 | Deactivated without execution | `test_deactivated_without_execution_not_treated_as_fill` |
| 6 | Successful amend unchanged | `test_successful_amend_confirm_unchanged` + `test_hlm_partial_tp_native_amend_v1` |
| 7 | Repeated evidence idempotent | `test_repeated_terminal_lifecycle_apply_is_idempotent` |
| 8 | Single amend POST | integration test `len(om.amend_calls)==1` |
| 9 | Composite + partial-TP batteries | included above |

**STOP** — independent operator QA before commit/tag/push.