#!/usr/bin/env bash
# HLM full lifecycle regression bundle (isolated env, no production writes)
set -uo pipefail
ROOT="${1:?worktree root}"
LABEL="${2:?label}"
OUT="${3:?output file}"
VENV="${ROOT}/.venv/bin/python"
if [ ! -x "$VENV" ]; then
  VENV="/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/.venv/bin/python"
fi
cd "${ROOT}/dashboard" || exit 1
MODULES=(
  research_charts/tests/test_hlm_p1hfj_worker_open_orders_v1.py
  research_charts/tests/test_hlm_p1hfh_hedge_execution_safety_v1.py
  research_charts/tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py
  research_charts/tests/test_hlm_p1hfe_priority_fill_v1.py
  research_charts/tests/test_hlm_p1hfd_cancel_outcome_ws_lock_v1.py
  research_charts/tests/test_hlm_p1hfd_worker_lock_hold_v1.py
  research_charts/tests/test_hlm_p1hfb_autonomous_worker_v1.py
  research_charts/tests/test_hlm_p1hegf_entry_cancel_lifecycle_v1.py
  research_charts/tests/test_hlm_p1hegl_entry_create_confirm_v1.py
  research_charts/tests/test_hlm_p1hegl_create_fast_path_e2e_v1.py
  research_charts/tests/test_hlm_p1heg_real_entry_amend_fast_path_v1.py
  research_charts/tests/test_hlm_p1hege_entry_coordination_v1.py
  research_charts/tests/test_hlm_p1hegb_entry_overlay_exclusivity_v1.py
  research_charts/tests/test_hlm_p1ga_test_isolation_v1.py
  research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py
  research_charts/tests/test_hlm_worker_trade_generation_reset_v1.py
  research_charts/tests/test_hlm_worker_hedge_entry_link_generation_v1.py
  research_charts/tests/test_hlm_new_entry_start_accounting_reconcile_v1.py
  research_charts/tests/test_hlm_worker_realtime_v1.py
  research_charts/tests/test_hlm_p1gc_pending_entry_ownership_v1.py
  research_charts/tests/test_hlm_p1hflb_preview_ui_sync_v1.py
  research_charts/tests/test_hlm_p1hfld_real_hedge_dispatch_v1.py
  research_charts/tests/test_hlm_p1hfle_dynamic_hedge_assign_sync_v1.py
  research_charts/tests/test_hlm_p1hflh_v1.py
  research_charts/tests/test_hlm_p1hflf1_stale_test_fault_v1.py
  research_charts/tests/test_hlm_p1hfl_hedge_execution_scope_v1.py
  research_charts/tests/test_hlm_live_p7d_fallback_emergency_v1.py
  research_charts/tests/test_hlm_p1hee_production_state_isolation_v1.py
  research_charts/tests/test_hlm_verified_hedge_create_path_restored_v1.py
  research_charts/tests/test_hlm_partial_tp_native_amend_v1.py
  research_charts/tests/test_hlm_cols_v1_native_hedge_amend_v1.py
  research_charts/tests/test_hlm_prepared_line_price_sync_v1.py
  research_charts/tests/test_hlm_cols_v1_simple_verification_v1.py
  research_charts/tests/test_hlm_simple_trading_panel_v1.py
  research_charts/tests/test_hlm_drawing_ownership_persistence_lifecycle_v1.py
  research_charts/tests/test_hlm_automatic_close_rest_v1.py
  research_charts/tests/test_hlm_close_rest_offset_v1.py
  research_charts/tests/test_hlm_prepare_entry_qty_sync_v1.py
  research_charts/tests/test_hlm_prepared_drawing_preview_lifecycle_sync_v1.py
  research_charts/tests/test_hlm_canonical_setup_isolation_minimal_revert_v1.py
  research_charts/tests/test_hlm_safe_reset_setup_v1.py
  research_charts/tests/test_hlm_compact_trading_panel_workflow_v1.py
  research_charts/tests/test_hlm_prepare_long_from_empty_setup_v1.py
  research_charts/tests/test_hlm_prepare_long_from_empty_setup_browser_v1.py
  research_charts/tests/test_hlm_baseline_prepare_transfer_restoration_v1.py
  research_charts/tests/test_hlm_baseline_prepare_transfer_browser_v1.py
  research_charts/tests/test_hlm_final_preview_sync_blocker_v1.py
  research_charts/tests/test_hlm_hedge_close_25_preview_drag_stale_revision_v1.py
  research_charts/tests/test_hlm_trading_drag_role_price_isolation_v1.py
  research_charts/tests/test_hlm_drawing_submit_price_integrity_v1.py
  research_charts/tests/test_hlm_persistent_sync_busy_lifecycle_v1.py
  research_charts/tests/test_hlm_hedge_cancel_position_confirmation_v1.py
  research_charts/tests/test_hlm_execution_trace_v1.py
  research_charts/tests/test_hlm_execution_trace_e2e_v1.py
  research_charts/tests/test_hlm_execution_trace_root_cause_v1.py
  research_charts/tests/test_hlm_pre_live_trace_completion_v1.py
  research_charts/tests/test_hlm_real_amend_intent_completion_v1.py
  research_charts/tests/test_hlm_real_ws_accounting_and_chart_fix_v1.py
  research_charts/tests/test_hlm_long_exit_order_cleanup_v1.py
  research_charts/tests/test_hlm_position_authority_p2a_v1.py
  research_charts/tests/test_hlm_position_authority_p2a_integrity_v1.py
  research_charts/tests/test_hlm_position_authority_p2b_integration_v1.py
  research_charts/tests/test_hlm_hedge_cancel_authorization_p2c_v1.py
  research_charts/tests/test_hlm_hedge_cancel_authorization_p2c_integrity_v1.py
  research_charts/tests/test_hlm_hedge_cancel_authorization_p2c_fail_closed_v1.py
  research_charts/tests/test_hlm_hedge_cancel_authorization_p2c_minimal_patch_v1.py
  research_charts/tests/test_hlm_central_state_snapshot_p3_v1.py
  research_charts/tests/test_hlm_p3_state_integrity_v1.py
  research_charts/tests/test_hlm_trade_coordinator_p4_shadow_v1.py
  research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py
  research_charts/tests/test_hlm_p6_integrated_state_machine_e2e_v1.py
  research_charts/tests/test_hlm_main_long_open_intent_entry_fill_finalize_v1.py
  research_charts/tests/test_hlm_hedge_open_intent_fill_finalize_v1.py
  research_charts/tests/test_hlm_rehedge_after_tp_ack_staging_v1.py
  research_charts/tests/test_hlm_partial_tp_fill_close_rest_gate_v1.py
  research_charts/tests/test_hlm_hedge_overlay_exclusivity_v1.py
  research_charts/tests/test_hlm_real_drawing_ownership_lifecycle_v1.py
)
if [ -f research_charts/tests/test_hlm_dynamic_rehedge_v1.py ]; then
  MODULES+=(research_charts/tests/test_hlm_dynamic_rehedge_v1.py)
fi
{
  echo "=== HLM regression bundle: $LABEL ==="
  echo "ROOT=$ROOT"
  echo "HEAD=$(git -C "$ROOT" rev-parse HEAD)"
  echo "DATE=$(date -u +%Y-%m-%dT%H:%MZ)"
  echo "ENV: unset HLM_HEDGE_EXECUTION_ENABLED HLM_PARTIAL_TP_NATIVE_AMEND HLM_CLOSE_REST_* HLM_REHEDGE_*"
  echo "HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1"
  echo "---"
} > "$OUT"
env -u HLM_HEDGE_EXECUTION_ENABLED \
  -u HLM_PARTIAL_TP_NATIVE_AMEND \
  -u HLM_CLOSE_REST_EXECUTION_ENABLED \
  -u HLM_CLOSE_REST_NATIVE_AMEND \
  -u HLM_REHEDGE_EXECUTION_ENABLED \
  -u HLM_REHEDGE_NATIVE_AMEND \
  POOLS_OB_DELTA_BOT_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot \
  HLM_AUDIT_READ_ONLY=1 \
  HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  PYTHONPATH=research_charts:.. \
  "$VENV" -m pytest "${MODULES[@]}" \
  -k "not test_selected_pytest_modules and not browser_e2e" \
  -q 2>&1 | tee -a "$OUT"
echo "exit_code=${PIPESTATUS[0]}" >> "$OUT"