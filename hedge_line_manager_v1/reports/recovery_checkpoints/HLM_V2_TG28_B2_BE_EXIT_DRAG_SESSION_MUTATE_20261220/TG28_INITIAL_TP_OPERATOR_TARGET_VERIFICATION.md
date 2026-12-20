# TG28 Initial LONG TP operator target correction — verification (2026-12-20)

**Protocol:** Global V1.0.2 · HLM V5 · CONTROLLED · **no production deploy**

## Change

Operator initial TP planning uses rounded `operator_target_price` in `plan_real_initial_long_tp_sync` (BE `manual_drag_price` pattern) before skip/revision evaluation; worker calls unchanged.

## Pytest

`dashboard/research_charts/tests/test_hlm_tg28_b_initial_long_tp_operator_session_mutate_v1.py` — **5 passed** (includes stale exit state vs operator target).

## Browser (ColsFakeOM, `parent-handle-drawing-event`)

Script: `hedge_line_manager_v1/tools/tg28_initial_tp_amend_capture_fac2d8ab.mjs`  
Evidence (git): `TG28_INITIAL_TP_AMEND_CAPTURE_fac2d8ab_20261220_SUMMARY.json` — **verdict PASS**  
Full capture (local, hygiene): `TG28_INITIAL_TP_AMEND_CAPTURE_fac2d8ab_20261220.json`

| Step | Requested | Confirmed | trading_stop Δ | Notes |
|------|-----------|-----------|----------------|-------|
| 1 | 0.05024 | 0.05024 | +1 | `applied_exit_revision` → `initial_long_tp:0.05024:…` |
| 2 | 0.05029 | 0.05029 | +1 | revision → `…0.05029:…` |
| 3 | 0.05034 | 0.05034 | +1 | revision → `…0.05034:…` |
| 4 | 0.05034 | 0.05034 | 0 | **`trigger_unchanged`** duplicate skip |

`distinct_amendment_steps`: **3** · `trading_stop_total_delta`: **3**

**STOP**