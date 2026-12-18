# HLM V2 P2 — Event-driven strategy integration (dev verified)

**Status:** `HLM_V2_P2_EVENT_DRIVEN_STRATEGY_INTEGRATION_DEV_VERIFIED`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Pre-change recovery tag:** `HLM_V2_P2_EVENT_DRIVEN_PRECHANGE_RECOVERY_20261218` → `ea5a47685b1c77cc74dafa002d7cddd734bee613`

## Scope

Automatic strategy paths only (`process_p1hfg_tick` / worker bridge): hedge open prepare, rehedge, close rest. No production deploy.

## Productive changes

| File | Change |
|------|--------|
| `hlm_live_conditional_prepare_v1.py` | Skip LastPrice trigger guard when `strategy_automatic_tick=True` |
| `hlm_live_order_prepare_v1.py` | Thread `strategy_automatic_tick` into `prepare_line_order` |
| `hlm_live_real_session_v1.py` | Internal `_strategy_automatic_tick`; strip untrusted body flag |
| `hlm_live_real_worker_bridge_v1.py` | Worker hedge submit sets `_strategy_automatic_tick=True` |
| `hlm_hedge_execution_v1.py` | Remove orchestrator crossed guard before hedge submit |
| `hlm_live_rehedge_execution_v1.py` | Remove public ticker + crossed defer |
| `hlm_live_close_rest_execution_v1.py` | Remove public ticker + crossed defer |

Unchanged per approval: WS private, REST confirm, coordinator/SM, partial TP, dynamic BE math, CR/drag, preflight, chart feed.

## Verification (mock only)

```bash
cd <repo>
python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p1_baseline_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p2_automatic_strategy_v1.py \
  dashboard/research_charts/tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py \
  dashboard/research_charts/tests/test_hlm_p1hfh_hedge_execution_safety_v1.py \
  dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py \
  dashboard/research_charts/tests/test_hlm_dynamic_rehedge_v1.py \
  dashboard/research_charts/tests/test_hlm_close_rest_offset_v1.py \
  dashboard/research_charts/tests/test_hlm_tg20_close_rest_deferred_activation_v1.py \
  tests/hlm_v2/test_chart_line_execution_synchronization.py \
  tests/hlm_v2/test_chart_line_automatic_lifecycle_sync.py \
  -q
```

**Result:** 101 passed (2026-12-18).

P2 file includes ticker-fail spies on automatic hedge prepare, rehedge, close rest; conditional accept/reject exchange outcomes on rehedge submit.

## Known open (not P2 scope)

| Item | Note |
|------|------|
| `test_long_primary_complete_trading_chain_integration_v1` | Fails early `no create side=Buy posts=[]` — LONG PRIMARY mock chain / post-fill reconcile; predates P2; not automatic ticker decoupling |
| `test_double_worker_lock` (P1.2) | Worker self-deadlock on status save; deferred |
| Full `tests/hlm_v2/` | Not re-run as Gate E for this assignment |

## Rollback

```bash
git checkout HLM_V2_P2_EVENT_DRIVEN_PRECHANGE_RECOVERY_20261218
```