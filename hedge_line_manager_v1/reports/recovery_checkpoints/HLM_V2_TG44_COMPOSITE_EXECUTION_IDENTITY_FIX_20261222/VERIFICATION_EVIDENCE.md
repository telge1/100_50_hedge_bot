# TG44 composite execution identity — verification evidence

**Pre-change baseline:** `df45b740` · partial-TP tag `HLM_V2_TG44_PARTIAL_TP_RETIREMENT_FIX_DEV_VERIFIED_20261222`  
**Pre-change recovery tag:** `recovery-pre-hlm-v2-tg44-composite-execution-identity-fix-20261222T1335Z` → `df45b740`

## Reproducible regression (committed scope only)

From repository root:

```bash
cd dashboard && PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_composite_execution_identity_v1.py \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py \
  research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py \
  research_charts/tests/test_hlm_partial_tp_ui_retirement_v1.py \
  research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  research_charts/tests/test_hlm_tg40_b_lifecycle_v1.py \
  -q
```

```bash
PYTHONPATH=src:. python3 -m pytest tests/hlm_v2/test_central_accounting_foundation.py -q
```

**Expected:** 51 passed (dashboard battery) + 9 passed (central accounting).

## Extended battery (requires uncommitted harness — not in this commit)

The operator-verified **56 passed** run additionally included:

`research_charts/tests/test_hlm_tg44_independent_defect_regression_v1.py` (+5)

That module depends on **uncommitted** fixture helpers (replay / independent-defect Phase-2 work). These paths are intentionally **excluded** from the DEV_VERIFIED commit scope; keep them in the working tree for amend-race and replay assignments.

| Uncommitted dependency | Role |
|------------------------|------|
| `dashboard/research_charts/tests/hlm_tg44_independent_defect_fixtures_v1.py` | Independent defect harness |
| `dashboard/research_charts/tests/hlm_tg44_replay_fixtures_phase2_v1.py` | Phase-2 replay fixtures |
| `dashboard/research_charts/tests/test_hlm_tg44_independent_defect_regression_v1.py` | Extended regression (+ defect-01 composite slot) |

Tracked fixture already on `hlm-v2`: `hlm_tg44_replay_fixtures_v1.py`.

## Functional summary

- Ledger `execution_id` = exchange `execId`; `order_id` separate; composite key internal only.
- Merge book / dedupe / recovery reconcile use `(execId, orderId)` semantics.
- Bridge passes `applied_fill_orders` for lifecycle pairing on shared `execId`.
- Historical plain fills without `orderId`: fail-closed (`ignored` + quarantine).