"""Wire execution runtime ports for dashboard legacy import paths."""

from __future__ import annotations

from hlm.execution.canonical_order_manager_bridge import audit_order_manager_capabilities
from hlm.execution.execution_runtime_ports import install_execution_runtime_ports


def _wire_execution_runtime_ports() -> None:
    from . import hlm_dev_runtime_v1 as hlm_dev
    from .hlm_entry_amend_timing_v1 import current_timing as current_entry_amend_timing
    from .hlm_execution_trace_v1 import (
        bind_trace_context,
        maybe_wrap_order_manager_for_trace,
        trace_order_confirmation_result,
        trace_order_pipeline_stage,
        trace_position_cancel_assessment,
        trace_reconcile_positions_outcome,
    )
    from .hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare
    from .hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop
    from .hlm_hedge_open_cancel_v1 import plan_open_hedge_cancels
    from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from hlm.execution.order_confirm import (
        confirm_entry_limit_amend,
        confirm_entry_limit_create,
        confirm_hedge_conditional_qty_amend,
        confirm_hedge_conditional_trigger_amend,
        confirm_hedge_stop_market_create,
    )
    from hlm.execution.order_confirm.hedge_create import _is_hedge_stop_market_body
    from .hlm_live_entry_submit_v1 import sanitize_exchange_error
    from .hlm_instrument_precision_v1 import round_trade_price
    from .hlm_live_exchange_snapshot_v1 import qty_step
    from .hlm_live_start_timing_v1 import current_start_timing
    from .hlm_long_exit_evidence_v1 import get_long_exit_evidence, ingest_rest_execution_rows
    from hlm.execution.long_exit_recovery import recover_long_exit_evidence_for_hlm_executor
    from .hlm_direction_config_v1 import (
        DEFAULT_PRIMARY_SIDE,
        direction_profile_for_side,
        normalize_primary_side,
        primary_side_from_preview,
    )

    def _runtime_load_canonical_order_manager(*, require_credentials: bool = True):
        from . import hlm_canonical_order_manager_v1 as com

        return com.load_canonical_order_manager(require_credentials=require_credentials)

    def _executor_wait_for_order_terminal(
        order_manager,
        *,
        symbol: str,
        order_id: str | None,
        order_link_id: str | None,
        timeout: float = 8.0,
    ):
        from . import hlm_live_real_execution_v1 as real_exec

        return real_exec._wait_for_order_terminal(
            order_manager,
            symbol=symbol,
            order_id=order_id,
            order_link_id=order_link_id,
            timeout=timeout,
        )

    install_execution_runtime_ports(
        executor_wait_for_order_terminal=_executor_wait_for_order_terminal,
        sanitize_exchange_error=sanitize_exchange_error,
        plan_open_hedge_cancels=plan_open_hedge_cancels,
        live_entry_ref=LIVE_ENTRY_REF,
        trace_position_cancel_assessment=trace_position_cancel_assessment,
        normalize_primary_side=normalize_primary_side,
        direction_profile_for_side=direction_profile_for_side,
        default_primary_side=DEFAULT_PRIMARY_SIDE,
        primary_side_from_preview=primary_side_from_preview,
        load_canonical_order_manager=_runtime_load_canonical_order_manager,
        audit_order_manager_capabilities=audit_order_manager_capabilities,
        maybe_wrap_order_manager_for_trace=maybe_wrap_order_manager_for_trace,
        manual_box_credentials_import_scope=hlm_dev.manual_box_credentials_import_scope,
        load_manual_box_settings=lambda: __import__(
            "research.manual_long_box_live_sync_v1.order_settings.config",
            fromlist=["load_settings"],
        ).load_settings(),
        round_trade_price=round_trade_price,
        qty_step=qty_step,
        is_hedge_stop_market_body=_is_hedge_stop_market_body,
        confirm_entry_limit_create=confirm_entry_limit_create,
        confirm_hedge_stop_market_create=confirm_hedge_stop_market_create,
        confirm_entry_limit_amend=confirm_entry_limit_amend,
        confirm_hedge_conditional_trigger_amend=confirm_hedge_conditional_trigger_amend,
        confirm_hedge_conditional_qty_amend=confirm_hedge_conditional_qty_amend,
        current_start_timing=current_start_timing,
        current_entry_amend_timing=current_entry_amend_timing,
        bind_trace_context=bind_trace_context,
        trace_order_pipeline_stage=trace_order_pipeline_stage,
        trace_order_confirmation_result=trace_order_confirmation_result,
        trace_reconcile_positions_outcome=trace_reconcile_positions_outcome,
        get_long_exit_evidence=get_long_exit_evidence,
        ingest_rest_execution_rows=ingest_rest_execution_rows,
        recover_long_exit_evidence_for_hlm_executor=recover_long_exit_evidence_for_hlm_executor,
        build_e1_full_long_tp_trading_stop=build_e1_full_long_tp_trading_stop,
        build_e2_full_short_sl_trading_stop=build_e2_full_short_sl_trading_stop,
        cancel_replace_context_type=CancelReplaceContext,
        run_cancel_replace_prepare=run_cancel_replace_prepare,
    )


__all__ = ["_wire_execution_runtime_ports"]