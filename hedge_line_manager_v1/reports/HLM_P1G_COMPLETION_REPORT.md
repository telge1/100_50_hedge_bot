# HLM P1G — Completion Report

## Summary

Canonical REAL execution integration restores Order Lab P6 behavior: HLM loads `fixed_cycle_hedge_bot.order_manager.BybitOrderManager` via `hlm_canonical_order_manager_v1` instead of the legacy vendor OM from `build_order_manager()`.

## Deliverables

| Item | Location |
|------|----------|
| Canonical factory | `dashboard/research_charts/hlm_canonical_order_manager_v1.py` |
| Preflight blockers | `hlm_canonical_execution_preflight_v1.py` + `hlm_live_readiness_v1.py` |
| Executor fix | `hlm_live_real_execution_v1.py` |
| Guard path on START | `hlm_live_real_session_v1.py` (`HLM_LIVE_REAL_EXEC_DATA_DIR`) |
| UI confirm + errors | `dashboard/static/js/research/hlm_hedge_manager_v1.js` |
| API exchange_success | `dashboard/research_charts/api.py` (`/hlm/live/start`) |
| Tests | `tests/test_hlm_p1g_canonical_real_execution_v1.py` |
| Execution matrix | `hedge_line_manager_v1/reports/HLM_P1G_EXECUTION_MATRIX.md` |
| P1F checkpoint | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1G_PRE_DEPLOY_20261203/` |

## Status tag

`HLM_CENTRAL_ENGINE_P1G_CANONICAL_REAL_EXECUTION_READY_BROWSER_PENDING`

## Browser pending (operator)

1. Deploy commit + **user-approved** `systemctl --user restart dashboard.service` (not done by Cursor).
2. Personal START REAL with Limit 400 @ 0.05419 — confirm dialog → verify Bybit open order + audit `actual_exchange_writes: 1`.
3. Tag post-deploy: `HLM_CENTRAL_ENGINE_P1G_POST`.

## Boundaries respected

- No live exchange writes from Cursor.
- No production restart without approval.
- Legacy vendor OM unchanged for unrelated dashboard bots.