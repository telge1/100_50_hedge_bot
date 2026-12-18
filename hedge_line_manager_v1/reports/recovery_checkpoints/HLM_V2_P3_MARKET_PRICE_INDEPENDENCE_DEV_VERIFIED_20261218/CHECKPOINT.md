# HLM V2 P3 — Market price independence (manual paths, dev verified)

**Status:** `HLM_V2_P3_MARKET_PRICE_INDEPENDENCE_DEV_VERIFIED`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Pre-change tag:** `HLM_V2_P3_MARKET_PRICE_PRECHANGE_RECOVERY_20261218` → `9127dc0f`  
**Base:** P2 `9127dc0f` — automatic strategy paths already ticker-independent.

## Scope

REAL START preflight, conditional prepare (manual), preview drag, native amend preflights, Cancel/Replace. Chart feed unchanged. P2 automatic paths unchanged.

## Productive changes

| Area | Files |
|------|--------|
| P3.1 Preflight | `hlm_live_preflight_v1.py`, `hlm_live_readiness_v1.py`, `hlm_live_exchange_bundle_v1.py` |
| P3.2 Prepare | `hlm_live_conditional_prepare_v1.py` |
| P3.3 Drag | `hlm_live_preview_drag_v1.py`, `hlm_prepared_entry_drag_v1.py` |
| P3.4 Amend | `hlm_live_partial_tp_amend_preflight_v1.py`, `hlm_live_rehedge_amend_preflight_v1.py`, `hlm_live_close_rest_amend_preflight_v1.py`, `hlm_live_hedge_stop_amend_v1.py` |
| P3.5 CR | `hlm_live_cr_safety_v1.py` — no LastPrice pre/mid block; replace after terminal cancel |

Notional reference: preview/chart `trigger_price_exchange` / limit price (`notional_reference_price_from_preview`). No public ticker fallback for START blocking.

## Verification

```bash
python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p1_baseline_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p2_automatic_strategy_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p3_manual_paths_v1.py \
  dashboard/research_charts/tests/test_hlm_p1a_cr_safety_v1.py \
  dashboard/research_charts/tests/test_hlm_p1b_lastprice_freshness_v1.py \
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

**Result:** 118 passed (2026-12-18).

## Known open

| Item | Note |
|------|------|
| `validate_trigger_for_write` | Retained for characterization (`test_hlm_p1b`); not used in CR write path |
| `test_long_primary_complete_trading_chain_integration_v1` | Historical; not P3 scope |
| Full `tests/hlm_v2/` | Not run as Gate E |

## Rollback

```bash
git checkout HLM_V2_P3_MARKET_PRICE_PRECHANGE_RECOVERY_20261218
```