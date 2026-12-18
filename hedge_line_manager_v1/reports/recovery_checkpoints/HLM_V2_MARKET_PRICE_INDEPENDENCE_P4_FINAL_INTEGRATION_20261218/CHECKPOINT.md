# HLM V2 P4 — Final integration verification (market price independence)

**Status:** `BLOCKED` — not `HLM_V2_MARKET_PRICE_INDEPENDENCE_FINAL_INTEGRATION_DEV_VERIFIED`  
**Basis:** `92b11911` (P3 DEV VERIFIED)  
**Branch:** `feature/hlm-modular-v2-v1`  
**Date:** 2026-12-18  
**Protocol:** Global V1.0.2 · HLM V5 · CONTROLLED · verification only (no productive code).

## Objective

End-to-end mock-exchange strategy chain without live public ticker dependency on **actually used** productive paths.

## Regression gates (PASS)

| Gate | Result |
|------|--------|
| P1 + P2 + P3 market-price suite + CR/chart sync (118 tests) | **118 passed** |
| `test_hlm_final_e2e_functional_acceptance_v1` | **1 passed** (hedge → partial TP → rehedge → close-rest mock chain) |
| `test_hlm_tg21_lifecycle_accounting_gate_v1` (dynamic BE phase B/C) | **2 passed** |
| `tests/hlm_v2/test_chart_line_execution_synchronization` + `test_chart_line_automatic_lifecycle_sync` | **in 118 gate** |

## Canonical nine-step chain (FAIL — blocks FINAL)

| Test | Result | Evidence |
|------|--------|----------|
| `tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py` | **FAIL** step `1_real_start` | `AssertionError: no create side=Buy posts=[]` — REAL START / entry submit did not produce expected limit Buy on mock OM (`entry_creates` empty). Documented pre-P2/P3 legacy; **not** attributable to public-ticker guards (P3 removed). Blocks operator-defined **nine-step LONG PRIMARY** integration acceptance. |

**Conclusion:** The binding full-chain integration test for LONG PRIMARY does not run green; FINAL integration **DEV VERIFIED** cannot be claimed.

## Supplementary (non-blocking / legacy)

| Test | Result | Note |
|------|--------|------|
| `test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1` (3 scenarios) | FAIL | Worker `trade_generation` / lifecycle chronology — legacy, outside market-price scope |
| `test_hlm_p11d_deferred_lifecycle_v1::test_e_partial_entry_hedge_sizing` | FAIL | Partial entry hedge sizing — legacy |
| Public ticker in strategy | Not re-audited in this run | P1–P3 characterization + ticker-fail spies remain authoritative for decoupled paths |

## Test harness note (non-productive)

`build_final_e2e_env` monkeypatch updated: `fetch_linear_last_price_public` target moved from removed `hlm_live_preflight_v1` export to `hlm_instrument_precision_v1` (required to execute integration fixtures post-P3).

## Commands (evidence)

```bash
# P1–P3 gate
python3 -m pytest dashboard/research_charts/tests/test_hlm_market_price_independence_p1_baseline_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p2_automatic_strategy_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p3_manual_paths_v1.py \
  ... # full list in P3 CHECKPOINT
  -q

# Integration
python3 -m pytest tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py -q
python3 -m pytest dashboard/research_charts/tests/test_hlm_final_e2e_functional_acceptance_v1.py -q
```

## Next operator action

Resolve or waive nine-step `test_long_primary_complete_trading_chain_integration_v1` failure (entry Buy create on REAL START) before assigning `HLM_V2_MARKET_PRICE_INDEPENDENCE_FINAL_INTEGRATION_DEV_VERIFIED`. No production deploy from this checkpoint.

## Rollback

```bash
git checkout 92b11911
```