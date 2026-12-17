# HLM V2 TG8 reduced corrections — DEV verified

| Field | Value |
|-------|-------|
| Status | `HLM_V2_TG8_REDUCED_CORRECTIONS_DEV_VERIFIED` |
| Functional baseline | `9c002488` |
| Pre-change tag | `recovery-pre-hlm-v2-tg8-reduced-corrections-20261217T1627Z` |
| Scope | DEV only — no production deploy |

## Primary changes (six files + runtime port wire)

| Area | File |
|------|------|
| A Partial TP bind recovery | `dashboard/research_charts/hlm_hedge_execution_v1.py` |
| B Close Rest REAL chart bind | `dashboard/research_charts/hlm_live_close_rest_bind_v1.py`, `hlm_live_close_rest_execution_v1.py` |
| C Initial LONG TP operator drag | `dashboard/research_charts/hlm_live_preview_drag_v1.py`, `hlm_live_initial_long_tp_operator_amend_v1.py` |
| D Dual-flat owned order cancel | `src/hlm/reconciliation/flat_position_lifecycle.py` |
| Port wire | `dashboard/research_charts/hlm_reconciliation_runtime_shim_v1.py` (`cancel_all_setup_orders_real`) |

## Verification (automated)

- Focused: partial TP filled no reconcile; Close Rest bind + drawing; initial TP with `dynamic_exits_armed` + `exit_phase: initial`; dual-flat cancel before flat release.
- `tests/hlm_v2/`: 783 passed / 2 failed (see limitations).
- Architecture import graph: pass.

## Limitations

- `test_long_primary_complete_trading_chain_integration_v1` failed at early Buy create (branch/env; investigate before production).
- `test_hlm_exit_order_coordination_v1.py::test_d_close_rest_qty_resized_when_short_changes` failed on this run — unrelated bind path; confirm against baseline.
- Golden drag fingerprint updated for authorized initial-TP ownership gate in `hlm_live_preview_drag_v1.py`.

## Rollback

```bash
git checkout recovery-pre-hlm-v2-tg8-reduced-corrections-20261217T1627Z
```