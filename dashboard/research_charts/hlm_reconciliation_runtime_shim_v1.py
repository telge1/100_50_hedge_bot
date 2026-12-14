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
    )


__all__ = ["_wire_reconcile_normalize_trace_port", "_wire_reconciliation_runtime_ports"]