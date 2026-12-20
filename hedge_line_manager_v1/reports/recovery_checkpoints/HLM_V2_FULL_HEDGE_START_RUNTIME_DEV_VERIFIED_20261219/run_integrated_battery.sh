#!/usr/bin/env bash
# One-shot integrated battery (Trading Box layout + TG20 baseline module in 9b). No deselection.
set -uo pipefail
ROOT="/home/telgenbuescher/projects/spread_recovery_hedge_short_dev"
cd "$ROOT" || exit 1
EVID="hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_FULL_HEDGE_START_RUNTIME_DEV_VERIFIED_20261219/VERIFICATION_EVIDENCE.txt"
mkdir -p "$(dirname "$EVID")"
PY="${ROOT}/dashboard/.venv_test/bin/python3"
export PYTHONPATH="src:$ROOT/dashboard:$ROOT"
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_PRIVATE_READ_ENABLED=1 HLM_LIVE_PREVIEW_ENABLED=1
unset HLM_V2_ISOLATED_PRIVATE_WS_WORKER HLM_AUDIT_READ_ONLY HLM_DIAGNOSTIC_READ_ONLY

run_pytest() {
  local label="$1"
  shift
  echo "=== $label ==="
  "$PY" -m pytest -q "$@" 2>&1
  local ec=$?
  echo "exit=$ec"
  echo ""
  return $ec
}

{
  echo "HLM V2 full_hedge START-only validation + test harness (integrated battery)"
  echo "UTC: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "HEAD: $(git rev-parse HEAD)"
  echo "Branch: $(git branch --show-current)"
  echo "Python: $PY"
  echo "Env: HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1 HLM_PRIVATE_READ_ENABLED=1 HLM_LIVE_PREVIEW_ENABLED=1"
  echo "Nine-step: HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1 (runs 2 only)"
  echo ""

  FAIL=0
  run_pytest "1 Mandatory 115-test regression (V2 worker OFF)" \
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
    tests/hlm_v2/test_execute_start_clean_start_orchestration_v1.py \
    || FAIL=1

  export HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1
  for i in 1 2 3; do
    run_pytest "2 Nine-step integration run $i (V2 worker ON)" \
      tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py \
      || FAIL=1
  done
  unset HLM_V2_ISOLATED_PRIVATE_WS_WORKER

  run_pytest "3a LOG-1" dashboard/research_charts/tests/test_hlm_hedge_line_submit_trace_persistence_v1.py || FAIL=1
  run_pytest "3b LOG-2" dashboard/research_charts/tests/test_hlm_log2_productive_component_logs_v1.py || FAIL=1
  run_pytest "3c LOG-3" \
    dashboard/research_charts/tests/test_hlm_log3_chart_productive_obs_v1.py \
    dashboard/research_charts/tests/test_hlm_execution_trace_v1.py \
    || FAIL=1

  run_pytest "4a UI-1" \
    dashboard/research_charts/tests/test_hlm_ui_1a_pointer_policy_v1.py \
    dashboard/research_charts/tests/test_hlm_ui_1b_preview_revision_consistency_v1.py \
    dashboard/research_charts/tests/test_hlm_ui_1c_initial_long_tp_chart_binding_v1.py \
    dashboard/research_charts/tests/test_hlm_native_amend_overlay_rebound_v1.py \
    dashboard/research_charts/tests/test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py \
    || FAIL=1
  run_pytest "4b UI-2" \
    dashboard/research_charts/tests/test_hlm_ui2_terminal_order_chart_retirement_v1.py \
    dashboard/research_charts/tests/test_hlm_ui2a_exit_legs_persistence_v1.py \
    || FAIL=1
  run_pytest "4c UI-3" \
    dashboard/research_charts/tests/test_hlm_trading_box_v2_authority_v1.py \
    dashboard/research_charts/tests/test_hlm_flat_cancel_verification_ui3_v1.py \
    tests/hlm_v2/test_dashboard_chart_api_integration.py \
    tests/hlm_v2/test_trading_box_and_drag_sync_browser_v2.py::test_drag_updates_preview_and_trading_box_v2 \
    || FAIL=1

  run_pytest "5 Three prepared cycles" \
    dashboard/research_charts/tests/test_hlm_prepared_drawing_preview_lifecycle_sync_v1.py::test_three_prepared_cycles_after_flat \
    || FAIL=1
  run_pytest "6 Post-trade template" dashboard/research_charts/tests/test_hlm_post_trade_template_completion_v1.py || FAIL=1
  run_pytest "7 Authorized REAL start + clean start" \
    dashboard/research_charts/tests/test_hlm_authorized_real_start_lifecycle_reset_v1.py \
    dashboard/research_charts/tests/test_hlm_real_clean_start_three_trades_v1.py \
    dashboard/research_charts/tests/test_hlm_clean_start_stale_position_authority_incident_v1.py \
    || FAIL=1
  run_pytest "8 Dynamic BE + native amend surfaces" \
    dashboard/research_charts/tests/test_hlm_partial_tp_native_amend_v1.py \
    tests/hlm_v2/test_fee_policy.py::test_dynamic_be_uses_same_fee_rate_after_ledger_replay \
    dashboard/research_charts/tests/test_hlm_native_amend_latency_p3_audit_v1.py \
    || FAIL=1
  run_pytest "9 Order authority / trade generation" \
    dashboard/research_charts/tests/test_hlm_tg20_order_authority_lifecycle_v1.py \
    dashboard/research_charts/tests/test_hlm_historical_order_identity_trade_generation_v1.py \
    tests/hlm_v2/test_real_failure_recovery_resilience.py -k "lagged or trade_generation_26 or stale_generation or prior_generation or stale_entry" \
    || FAIL=1
  run_pytest "9b TG20 + TG22 + WS-1 + WS-2A + historical identity (full modules)" \
    dashboard/research_charts/tests/test_hlm_tg20_order_authority_lifecycle_v1.py \
    dashboard/research_charts/tests/test_hlm_historical_order_identity_trade_generation_v1.py \
    dashboard/research_charts/tests/test_hlm_tg20_baseline_restoration_v1.py \
    dashboard/research_charts/tests/test_hlm_tg22_chart_authority_restoration_v1.py \
    dashboard/research_charts/tests/test_hlm_ws1_disconnect_status_consistency_v1.py \
    dashboard/research_charts/tests/test_hlm_ws2_variant_a_private_ws_ensure_retention_v1.py \
    || FAIL=1
  run_pytest "9c Resilience stale/prior_trade subset" \
    tests/hlm_v2/test_real_failure_recovery_resilience.py -k "stale_entry or prior_trade" \
    || FAIL=1

  echo "INTEGRATED_GATE_FAIL_FLAG=$FAIL"
  exit $FAIL
} 2>&1 | tee "$EVID"