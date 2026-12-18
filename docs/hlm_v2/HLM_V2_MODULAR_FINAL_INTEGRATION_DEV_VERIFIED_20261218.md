# HLM V2 — Modular final integration (dev verified)

**Status:** `HLM_V2_MODULAR_FINAL_INTEGRATION_DEV_VERIFIED`  
**Branch:** `feature/hlm-v2-combined-worker-p3-integration-v1`  
**Base:** `33837b73` + targeted flat-release archive uptake from `139c6245` (P3 cancel block retained)

## Productive delta (this verification)

| File | Change |
|------|--------|
| `src/hlm/reconciliation/flat_position_lifecycle.py` | `_archive_obsolete_preview_lines_after_confirmed_flat` + call after flat session release (orphan `close_rest_auto_v1` without chart binding) |
| `dashboard/research_charts/tests/test_hlm_flat_release_orphan_close_rest_v1.py` | Archive helper regression |
| `dashboard/research_charts/tests/test_hlm_combined_worker_ws_rest_market_price_v1.py` | Second REAL START pre-start lines after archive |

No new guards, flags default unchanged (`HLM_V2_ISOLATED_PRIVATE_WS_WORKER` OFF in production shape).

## Regression (mock)

```bash
cd <worktree>
export PYTHONPATH="src:$PWD/dashboard:$PWD"
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_PRIVATE_READ_ENABLED=1
python3 -m pytest -q \
  tests/hlm_v2/test_isolated_ws_rest_pa_sm_handoff_v1.py \
  tests/hlm_v2/test_reconciliation_isolated_private_ws_worker_integration.py \
  tests/hlm_v2/test_reconciliation_ws_rest_confirmation.py \
  tests/hlm_v2/test_position_authority_ws_rest_integration.py \
  tests/hlm_v2/test_central_reconciliation_ws_rest_integration.py \
  dashboard/research_charts/tests/test_hlm_v2_ws_rest_worker_bridge_v1.py \
  dashboard/research_charts/tests/test_hlm_combined_worker_ws_rest_market_price_v1.py \
  dashboard/research_charts/tests/test_hlm_flat_release_orphan_close_rest_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p1_baseline_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p2_automatic_strategy_v1.py \
  dashboard/research_charts/tests/test_hlm_market_price_independence_p3_manual_paths_v1.py \
  dashboard/research_charts/tests/test_hlm_p1a_cr_safety_v1.py \
  dashboard/research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py \
  dashboard/research_charts/tests/test_hlm_automatic_close_rest_v1.py \
  dashboard/research_charts/tests/test_hlm_partial_tp_native_amend_v1.py \
  tests/hlm_v2/test_real_start_session_revision_conflict.py \
  tests/hlm_v2/test_execute_start_clean_start_orchestration_v1.py
```

**Result:** **115 passed** (assignment run 2026-12-18).

Combined worker path: `test_hlm_combined_worker_ws_rest_market_price_v1` with `HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1` — WS/REST bridge tick without public ticker; worker hedge submit `_strategy_automatic_tick=True`.

Second REAL START: flat orphan close_rest archive + `test_real_start_session_revision_conflict` / `test_execute_start_clean_start_orchestration_v1` (production-shaped `execute_start`).

## `HlmSessionRevisionStaleError`

Expected in revision unit tests (`test_real_session_store`, P3 state integrity). **Not** observed in the 115-test combined regression bundle failures.

## `test_hlm_native_amend_latency_p3_audit_v1.py` (13 failures)

**9 passed / 13 failed** — unchanged failure profile vs pre-integration `c233cf90` (thread/yield timing and incidental Bybit network guard on unpatched paths). **Out of scope** for combined WS/REST worker + P2/P3 automatic execution path; no repair per assignment.

## Excluded / not run as gate

- `test_long_primary_complete_trading_chain_integration_v1.py`: **collection error** (`TERMINAL_PENDING_INTENT_STATUSES` import missing on this branch) — pre-existing; not introduced by flat archive uptake.
- No production merge, deploy, or `hlm-v2` branch change.