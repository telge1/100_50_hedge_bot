# HLM_V2_TG46_CORRECTIONS_INTEGRATION — DEV_VERIFIED finalization

**Verdict:** `HLM_V2_TG46_CORRECTIONS_INTEGRATION_DEV_VERIFIED`  
**Tag:** `HLM_V2_TG46_CORRECTIONS_INTEGRATION_DEV_VERIFIED_20261222`  
**Mode:** CONTROLLED · DEV_ONLY (no production activation)  
**Protocols:** Global V1.0.2 · HLM Master V5  

| Field | Value |
|-------|--------|
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-v2-tg46-corrections-integration-dev` |
| Branch | `feature/hlm-v2-tg46-corrections-integration` |
| Shared integration baseline | `8daafd485111e55d1edff2ce0b0400827e99d69f` |
| Cherry-pick integration HEAD | `79ac89bc01215c5a3575fdaddb244795a072e190` |
| Pre-finalization branch tip | `c1ac39aa8a87e9bda8419801073237bbb3613aae` |
| Pre-finalization recovery tag | `recovery-pre-hlm-v2-tg46-corrections-integration-dev-verified-finalization-20261222T1800Z` → `c1ac39aa` |
| Pre-integration recovery tag | `recovery-pre-hlm-v2-tg46-corrections-integration-20261222T1732Z` → `8daafd48` |
| Functional finalization commit | `9c34a47242d681b72769c6eb8f14c9ca8db4dab6` |
| DEV_VERIFIED tag target | `HLM_V2_TG46_CORRECTIONS_INTEGRATION_DEV_VERIFIED_20261222` → `9c34a47242d681b72769c6eb8f14c9ca8db4dab6` |

## Verified integrated scope

1. Hedge open order quantity display (`4b973e07` lineage)
2. Symbol-based flat position release (`08734878`)
3. Direct state push entry (`9d08fea3`)
4. Direct state push all confirmed events (`2f44c9dc` / `79ac89bc`)
5. Terminal flat release SSE publish (worker + `live_real_state` paths)
6. Canonical overlay ID on direct SSE chart create (`hlm-exit:<sid>:<kind>`)
7. Stale trade generation rejected in `shouldApplyIncomingRealState`

## Independent QA (operator-confirmed)

| Gate | Result |
|------|--------|
| Independent Backend QA | **PASSED** |
| Independent Frontend QA | **PASSED** |
| Reconnect / resync QA | **PASSED** |

Integration follow-up fixes (items 5–7) are included in the finalization commit functional delta on top of `79ac89bc`.

## Regression evidence (finalization run 2026-12-22)

| Suite | Result |
|-------|--------|
| `test_hlm_dashboard_state_events_v1.py` + `test_hlm_trading_box_v2_authority_v1.py` + `test_hlm_tg46_terminal_flat_release_push_v1.py` + TG32/TG46 flat | **32 passed** |
| TG30/TG32/TG46 flat reconcile | **15 passed** |
| `test_hlm_real_clean_start_three_trades_v1.py` + TG44 amend/race/retirement/replay/composite | **59 passed, 5 skipped** |
| Node: push-client, canonical overlay, stale TG, P1–P4, hedge-open qty | **all PASS** |
| `test_lld_research_kernel.py::test_pool_known_at_equality_boundaries` | **PASS** |
| `tests/test_pool_signals_research_charts.py` | **8 passed, 1 failed** (baseline-identical) |

### Known skips (not integration regressions)

- **5 skips** in `test_hlm_composite_execution_identity_v1.py` — TG44 terminal exchange evidence absent in worktree (unchanged from source packages).

### Known baseline failure (not integration regression)

- **`test_aps_load_clears_stoch_overlays`** — `HlmTestProductionWriteForbidden` for `drawings.json` when `HLM_TEST_ISOLATION_ROOT` unset. Reproduces on shared baseline `8daafd48`.

### Known harness failure (not integration regression)

- **`test_hlm_worker_trade_generation_reset_v1.py::test_two_trades_same_worker_process_resets_ledger_and_hedges`** — `HlmTestBybitNetworkLeakBlocked` (live Bybit GET). Identical failure class on baseline `8daafd48`; no correction in this integration scope.

## Explicit pending (not blocking DEV_VERIFIED)

- Browser **live performance** acceptance
- Merge to `hlm-v2`, production deploy, TG46 recovery, dashboard restart, exchange writes

## Exclusions confirmed

No trading strategy, accounting rotation, pool runtime, merge to `hlm-v2`, or production changes in this finalization.