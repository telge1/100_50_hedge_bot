# TG44 Partial TP retirement — functional fix report

**Status:** `TG44_PARTIAL_TP_RETIREMENT_FIX_QA_PENDING`  
**Operating mode:** CONTROLLED · APPROVED MINIMAL FUNCTIONAL_IMPLEMENTATION · DEV_ONLY  
**Canonical branch / root:** `hlm-v2` @ `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`  
**Recovery baseline (uncommitted diff base):** `e114849870be5adc3729759aa01d3ae4b99932ae`  
**Preflight (dev):** PASS (2026-12-22)  
**Commit / push / deploy / production restart:** not performed (per assignment)

## Confirmed root cause

On the LIVE worker path after WS fill ledger apply (`applied_exec_ids` non-empty):

1. Ledger and position accounting for `HEDGE_CLOSE_25` succeeded (TG44 evidence).
2. **`record_execution_ws_fill_exchange_confirmation` was not invoked** for partial-TP (`HEDGE_CLOSE_25`) or hedge-open fills in that path (only the prior inline `RE_HEDGE_50` mirror existed).
3. Without exchange lifecycle confirmation rows, partial-TP substate `fill_confirmed` / `TP_FILLED` and existing retirement predicates in `snapshot_derive.py` did not retire the chart line (`partial_tp_order_display_active` stayed true; `disabled_line_refs` empty).

**Causal chain:** missing lifecycle writer call → empty `exchange_lifecycle_confirmations.hedge_close_25` → predicates not satisfied → ACTIVE partial-TP line persisted despite full fill.

## Implementation (reuse only; no new retirement logic)

| File | Change |
|------|--------|
| `dashboard/research_charts/hlm_order_exchange_lifecycle_integration_v1.py` | `record_execution_ws_fill_exchange_confirmation`: optional `order_status`; `exchange_fill_confirmed` only when status is `Filled`. Helpers: `ledger_cum_exec_qty_for_order`, `partial_tp_target_qty`, `_live_line_ref_for_hedge_order`. New **`apply_worker_applied_fill_exchange_lifecycle`**: dedupe `(action, order_id)`; cumulative qty vs partial-TP target; `PartiallyFilled` vs `Filled`; `hedge_close_25_fill_confirmed` only on full fill; then `mark_hedge_close_25_execution_accounting_complete` / `mark_action_execution_accounting_complete` / `mark_re_hedge_50_execution_accounting_complete`. |
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | After `reconcile_after_worker_fills`, call `apply_worker_applied_fill_exchange_lifecycle` for `applied_exec_ids` (replaces RE_HEDGE-only inline loop). |
| `dashboard/research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py` | Productive-path tests (session + fills + lifecycle helper; no new replay driver). |

**Not changed:** `snapshot_derive.py`, ownership, composite dedupe, pools, replay Phase-2 driver/M02, production services.

## RED / GREEN evidence

| Phase | Evidence |
|-------|----------|
| **RED (defect replay)** | `test_missing_ws_lifecycle_writer_leaves_partial_tp_display_active`: accounting flags set without WS lifecycle → no `exchange_lifecycle_confirmations.hedge_close_25`, overlay still built, `partial_tp_order_display_active` true. |
| **RED (pre-fix productive path)** | Same module’s full-fill / partial-fill tests **failed** with `NameError: sess_doc` until fix completed (documented run 2026-12-22). |
| **GREEN** | All tests in `test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py` pass after fix (6 tests). |

## Regression commands (isolated pytest; `dashboard/` cwd)

```bash
PYTHONPATH=../src:. ../.venv/bin/python -m pytest \
  research_charts/tests/test_hlm_tg44_partial_tp_retirement_worker_ws_v1.py \
  research_charts/tests/test_hlm_tg26_b_rehedge_accounting_completion_v1.py \
  research_charts/tests/test_hlm_partial_tp_ui_retirement_v1.py \
  research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
  research_charts/tests/test_hlm_tg40_b_lifecycle_v1.py \
  research_charts/tests/test_hlm_tg44_independent_defect_regression_v1.py \
  -q --tb=line
```

**Result (2026-12-22):** **41 passed**, 0 failed.

### Scenario coverage (new module)

- Full partial-TP fill → lifecycle + retired display / no overlay.
- Two partial fills → line visible until cumulative target → full fill retires.
- Duplicate applied exec id → single lifecycle write.
- Hedge open fill → exchange lifecycle + accounting complete.
- Injected lifecycle writer failure → raises; `hedge_close_25_fill_confirmed` not set.

## Known limitations / follow-ups for QA

- **p1hfg tick path** (`hlm_live_real_worker_bridge_v1.py` ~943–950): may still set `hedge_close_25_fill_confirmed` without `record_execution` on some ticks; worker WS path is now authoritative for applied fills. QA should confirm ordering does not double-retire or skip lifecycle on full worker ticks.
- **REAL / browser acceptance** not run (assignment: no exchange, no deploy).
- **Recovery tag** not created/pushed (await commit authorization).
- Prior TG44 replay suite (Phase-2 xfailed SOLL) not re-run in full; independent defect + hedge/partial regression batch passed.
- Foreign working-tree artifacts remain untouched (no reset/clean).

## Replay infrastructure

No additional replay architecture, drivers, or Milestone M02 work was added for this fix.

## Assignment scope

See `assignment_scope.v1` in this directory.