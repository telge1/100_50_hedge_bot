"""Wire reconciliation runtime ports for dashboard legacy import paths."""

from __future__ import annotations

from typing import Any

from hlm.reconciliation.reconciliation_runtime_ports import install_reconciliation_runtime_ports


def _resolve_find_limit_order() -> Any:
    try:
        from . import hlm_dev_runtime_v1 as hlm_dev

        with hlm_dev.canonical_research_import_scope():
            from research.manual_long_box_live_sync_v1.order_settings.reconcile import find_limit_order

        return find_limit_order
    except Exception:
        return None


def _wire_reconcile_normalize_trace_port() -> None:
    try:
        from hlm.positions.normalize_trace_port import install_reconcile_normalize_trace_port

        from .hlm_execution_trace_v1 import trace_positions_normalize_step

        install_reconcile_normalize_trace_port(trace_positions_normalize_step=trace_positions_normalize_step)
    except Exception:
        pass


def _wire_reconciliation_runtime_ports() -> None:
    _wire_reconcile_normalize_trace_port()
    from .hlm_execution_accounting_gate_convergence_v1 import (
        SESSION_PATCH_UNSET,
        reconcile_execution_accounting_recovery_gate,
        transient_hint_accounting_mismatch,
    )
    from .hlm_execution_trace_v1 import trace_emit
    from .hlm_live_real_store_v1 import load_real_session, persist_real_session_patch  # wires persistence ports
    from .hlm_setup_ledger_v1 import HlmAccountingState
    from .hlm_ws_position_normalize_v1 import normalize_ws_position_row

    from .hlm_live_entry_dedup_v1 import matching_setup_open_orders
    from .hlm_live_orphan_entry_recovery_v1 import prefetch_exchange_snapshot
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_audit_v1 import append_audit_event
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview

    def _write_guard_symbol(**kwargs: Any) -> None:
        from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import write_guard_symbol as _guard

        _guard(**kwargs)

    def _clear_obsolete_real_entry_fill_fields(session: dict) -> None:
        from .hlm_live_entry_fill_authority_v1 import clear_obsolete_real_entry_fill_fields as _fn

        _fn(session)

    def _reconcile_historical_session_retirement_lazy(**kwargs: Any) -> Any:
        from .hlm_historical_session_retirement_v1 import reconcile_historical_session_retirement

        return reconcile_historical_session_retirement(**kwargs)

    install_reconciliation_runtime_ports(
        load_real_session=load_real_session,
        persist_real_session_patch=persist_real_session_patch,
        normalize_ws_position_row=normalize_ws_position_row,
        transient_hint_accounting_mismatch=transient_hint_accounting_mismatch,
        reconcile_execution_accounting_recovery_gate=reconcile_execution_accounting_recovery_gate,
        session_patch_unset=SESSION_PATCH_UNSET,
        accounting_state_type=HlmAccountingState,
        trace_execution=trace_emit,
        find_limit_order=_resolve_find_limit_order(),
        matching_setup_open_orders=matching_setup_open_orders,
        save_preview=save_preview,
        load_preview=load_preview,
        resolve_live_preview_dir=resolve_live_preview_dir,
        prefetch_exchange_snapshot=prefetch_exchange_snapshot,
        append_audit_event=append_audit_event,
        write_guard_symbol=_write_guard_symbol,
        pending_entry_session_active=pending_entry_session_active,
        get_order_observation=__import__(
            "research_charts.hlm_order_authority_v1", fromlist=["get_order_observation"]
        ).get_order_observation,
        observation_lifecycle_evidence=__import__(
            "research_charts.hlm_order_authority_v1", fromlist=["observation_lifecycle_evidence"]
        ).observation_lifecycle_evidence,
        emit_flat_reconcile_decision=__import__(
            "research_charts.hlm_execution_trace_obs_v1", fromlist=["emit_flat_reconcile_decision"]
        ).emit_flat_reconcile_decision,
        accounting_deficits_for_session=__import__(
            "research_charts.hlm_flat_accounting_recovery_v1", fromlist=["accounting_deficits_for_session"]
        ).accounting_deficits_for_session,
        apply_exchange_flat_accounting_pending=__import__(
            "research_charts.hlm_flat_accounting_recovery_v1", fromlist=["apply_exchange_flat_accounting_pending"]
        ).apply_exchange_flat_accounting_pending,
        try_recover_session_accounting_deficits=__import__(
            "research_charts.hlm_flat_accounting_recovery_v1", fromlist=["try_recover_session_accounting_deficits"]
        ).try_recover_session_accounting_deficits,
        worker_ledger_residual_qtys=__import__(
            "research_charts.hlm_worker_external_position_closure_v1",
            fromlist=["worker_ledger_residual_qtys"],
        ).worker_ledger_residual_qtys,
        recover_attributed_external_position_closures=__import__(
            "research_charts.hlm_worker_external_position_closure_v1",
            fromlist=["recover_attributed_external_position_closures"],
        ).recover_attributed_external_position_closures,
        flat_accounting_recovery_pending_status=__import__(
            "research_charts.hlm_flat_accounting_recovery_v1",
            fromlist=["FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS"],
        ).FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
        clear_obsolete_real_entry_fill_fields=_clear_obsolete_real_entry_fill_fields,
        execution_status_draft=__import__(
            "research_charts.hlm_hedge_schema_v1", fromlist=["EXECUTION_STATUS_DRAFT"]
        ).EXECUTION_STATUS_DRAFT,
        apply_central_state_snapshot_dual_write=__import__(
            "research_charts.hlm_central_state_snapshot_v1",
            fromlist=["apply_central_state_snapshot_dual_write"],
        ).apply_central_state_snapshot_dual_write,
        retire_worker_trade_for_completed_session=__import__(
            "research_charts.hlm_worker_engine_v1",
            fromlist=["retire_worker_trade_for_completed_session"],
        ).retire_worker_trade_for_completed_session,
        hlm_worker_engine_type=__import__(
            "research_charts.hlm_worker_engine_v1", fromlist=["HlmWorkerEngine"]
        ).HlmWorkerEngine,
        release_stale_real_hedge_drawings_for_preview=__import__(
            "research_charts.hlm_live_drawing_ownership_release_v1",
            fromlist=["release_stale_real_hedge_drawings_for_preview"],
        ).release_stale_real_hedge_drawings_for_preview,
        resolve_order_manager_for_accounting_recovery=__import__(
            "research_charts.hlm_worker_execution_accounting_recovery_v1",
            fromlist=["resolve_order_manager_for_accounting_recovery"],
        ).resolve_order_manager_for_accounting_recovery,
        load_canonical_order_manager=__import__(
            "research_charts.hlm_canonical_order_manager_v1", fromlist=["load_canonical_order_manager"]
        ).load_canonical_order_manager,
        reconcile_historical_session_retirement=_reconcile_historical_session_retirement_lazy,
        get_workspace=__import__(
            "research_charts.workspace_session", fromlist=["get_workspace"]
        ).get_workspace,
        cancel_all_setup_orders_real=__import__(
            "research_charts.hlm_live_real_emergency_v1",
            fromlist=["cancel_all_setup_orders_real"],
        ).cancel_all_setup_orders_real,
    )


__all__ = ["_wire_reconcile_normalize_trace_port", "_wire_reconciliation_runtime_ports"]