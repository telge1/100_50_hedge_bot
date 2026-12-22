# TG44 Partial-TP retirement — final correction (R1–R3)

**Status:** `TG44_PARTIAL_TP_RETIREMENT_FINAL_CORRECTION_QA_PENDING`  
**Operating mode:** CONTROLLED · APPROVED MINIMAL FUNCTIONAL_CORRECTION · DEV_ONLY  
**Baseline:** `e114849870be5adc3729759aa01d3ae4b99932ae`  
**Preflight (dev):** PASS · **Commit / push / deploy:** not performed

## Residual defects corrected

### R1 — Premature `hedge_close_25_fill_confirmed` (p1hfg gate)

**Cause:** `close_25 = any(HEDGE_CLOSE_25 in st.fills)` treated any partial ledger fill as full TP confirmation (bridge :716, :932–950, `partial_tp_fill_confirmed` into `process_p1hfg_tick`).

**Fix:** `hedge_close_25_full_fill_proven(session_doc, fills)` reuses `ledger_cum_exec_qty_for_order` + `partial_tp_target_qty`; unknown/missing target → not full. Bridge uses this for `close_25` and p1hfg `partial_tp_fill_confirmed` input.

### R2 — Lifecycle writer failure after ledger apply

**Cause:** Helper raised; next tick `applied_exec_ids` empty (dedupe) → lifecycle never retried; pending lived only in aborted in-memory doc.

**Fix (existing keys only):** Per-action try/except in `apply_worker_applied_fill_exchange_lifecycle` → `execution_accounting_pending[<key>]` + `execution_accounting_recovery_recommended`. Recovery exec ids from ledger fills for pending keys merged into effective apply set (no re-ledger). Bridge invokes helper when `applied_exec_ids` **or** pending lifecycle; outer try/except records fault and preserves recovery flag.

### R3 — HEDGE_OPEN_50 always `Filled`

**Fix:** `hedge_open_target_qty` (lifecycle `hedge_target_qty` + order_map); cumulative qty → `PartiallyFilled` vs `Filled`. `record_execution_ws_fill_exchange_confirmation` order_map uses actual status (not forced `Filled`).

## Files touched (this correction)

| File | Functions |
|------|-----------|
| `dashboard/research_charts/hlm_order_exchange_lifecycle_integration_v1.py` | `hedge_open_target_qty`, `hedge_close_25_full_fill_proven`, `_mark_lifecycle_write_pending`, `_ledger_recovery_exec_ids_for_pending`; extended `apply_worker_applied_fill_exchange_lifecycle`; order_map status in `record_execution_ws_fill_exchange_confirmation` |
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | `close_25` gate; pending-triggered lifecycle + fault recording |
| `dashboard/research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py` | R1/R2/R3 regression cases |

## Regression evidence

```bash
cd dashboard && PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py \
  research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py \
  research_charts/tests/test_hlm_partial_tp_ui_retirement_v1.py \
  research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  research_charts/tests/test_hlm_tg40_b_lifecycle_v1.py \
  research_charts/tests/test_hlm_tg44_independent_defect_regression_v1.py \
  -q --tb=short
```

**Result (2026-12-22):** **43 passed** (prior 41 + 2 new: p1hfg 40/100 gate, hedge-open partial).

New/updated scenarios in partial-TP module: 40/100 no full-fill predicate; lifecycle fail → pending persist → recovery with `applied=[]`; hedge partial `HEDGE_PARTIALLY_FILLED`.

## Limitations

- No REAL/browser reverification; no recovery tag until commit authorization.
- No replay infrastructure added.