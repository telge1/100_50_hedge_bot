"""P6 — central trade coordinator (legacy import path; body in ``hlm.core.trading_manager``)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.core.trading_manager.coordinator_evaluate import (
    ACTION_CLOSE_REST_CANCEL,
    ACTION_CLOSE_REST_QTY_AMEND,
    ACTION_DL007_SHORT_REMAINDER,
    ACTION_DYNAMIC_BE_EXIT_SYNC,
    ACTION_ENTRY_LIMIT_AMEND,
    ACTION_HEDGE_CLOSE_25,
    ACTION_HEDGE_CLOSE_REST,
    ACTION_HEDGE_OPEN_50,
    ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
    ACTION_INITIAL_LONG_TP_SYNC,
    ACTION_MAIN_LONG_OPEN,
    ACTION_MAIN_SHORT_OPEN,
    ACTION_OPENING_HEDGE_CANCEL,
    ACTION_ORDER_TRIGGER_AMEND,
    ACTION_REHEDGE_QTY_AMEND,
    ACTION_RE_HEDGE_50,
    ACTION_TRADE_EXIT_ORDER_CLEANUP,
    ACTION_WAIT,
    COORDINATOR_VERSION,
    HlmPendingIntentConflictError,
    HlmPendingIntentPersistError,
    evaluate_trade_coordinator as evaluate_trade_coordinator_canonical,
    trade_coordinator_enforcement_enabled,
    trade_coordinator_shadow_enabled,
)
from hlm.core.trading_manager.coordinator_pending_intent import (
    finalize_hedge_open_pending_intent_on_hedge_filled,
    finalize_main_long_open_pending_intent_on_entry_confirmed,
    finalize_main_short_open_pending_intent_on_entry_confirmed,
    finalize_pending_intent_from_submit_out,
    finalize_pending_intent_on_fill_confirmed,
    pending_intent_action_id,
    stage_pending_intent_for_write,
)
from hlm.core.trading_manager.coordinator_runtime_ports import install_coordinator_runtime_ports
from hlm.core.trading_manager.coordinator_shadow_p1hfg import (
    compare_coordinator_shadow,
    infer_legacy_primary_action_from_p1hfg_out,
    run_trade_coordinator_shadow_for_p1hfg as _run_shadow,
)
from hlm.core.trading_manager.coordinator_write_authorization import require_coordinator_write_authorization

from .hlm_central_state_snapshot_v1 import normalize_pending_intent


def evaluate_trade_coordinator(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting_long: Decimal | None = None,
    accounting_short: Decimal | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    open_orders_snapshot_ok: bool = True,
    preview: dict[str, Any] | None = None,
    source_path: str = "coordinator",
    requested_partial_tp_ref: str | None = None,
) -> dict[str, Any]:
    result = evaluate_trade_coordinator_canonical(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting_long=accounting_long,
        accounting_short=accounting_short,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        source_path=source_path,
        **(
            {"requested_partial_tp_ref": requested_partial_tp_ref}
            if requested_partial_tp_ref is not None
            else {}
        ),
    )
    try:
        from .hlm_execution_trace_obs_v1 import emit_coordinator_evaluation

        emit_coordinator_evaluation(
            symbol=symbol,
            live_setup_id=live_setup_id,
            result=result,
            session_doc=session_doc,
        )
    except Exception:
        pass
    return result


def run_trade_coordinator_shadow_for_p1hfg(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: Any | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
    legacy_out: dict[str, Any],
) -> dict[str, Any] | None:
    return _run_shadow(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting=accounting,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        legacy_out=legacy_out,
        evaluate_trade_coordinator=evaluate_trade_coordinator,
    )


def _wire_coordinator_runtime_ports() -> None:
    from .hlm_execution_trace_v1 import (
        bind_trace_context,
        trace_coordinator_write_gate,
        trace_pending_intent_transition,
        trace_trade_coordinator_shadow,
    )
    from .hlm_live_entry_terminal_reconcile_v1 import resolve_entry_order_link_generation
    from .hlm_live_real_store_v1 import HlmSessionRevisionStaleError, mutate_real_session, persist_real_session_patch
    from .hlm_order_ownership_v1 import setup_order_link_id

    install_coordinator_runtime_ports(
        mutate_real_session=mutate_real_session,
        persist_real_session_patch=persist_real_session_patch,
        session_revision_stale_error_type=HlmSessionRevisionStaleError,
        trace_pending_intent_transition=trace_pending_intent_transition,
        trace_coordinator_write_gate=trace_coordinator_write_gate,
        trace_trade_coordinator_shadow=trace_trade_coordinator_shadow,
        bind_trace_context=bind_trace_context,
        resolve_entry_order_link_generation=resolve_entry_order_link_generation,
        setup_order_link_id=setup_order_link_id,
        evaluate_trade_coordinator_hook=evaluate_trade_coordinator,
    )


_wire_coordinator_runtime_ports()

__all__ = [
    "ACTION_CLOSE_REST_CANCEL",
    "ACTION_CLOSE_REST_QTY_AMEND",
    "ACTION_DL007_SHORT_REMAINDER",
    "ACTION_DYNAMIC_BE_EXIT_SYNC",
    "ACTION_ENTRY_LIMIT_AMEND",
    "ACTION_HEDGE_CLOSE_25",
    "ACTION_HEDGE_CLOSE_REST",
    "ACTION_HEDGE_OPEN_50",
    "ACTION_INITIAL_LONG_TP_SETUP_COMPLETION",
    "ACTION_INITIAL_LONG_TP_SYNC",
    "ACTION_MAIN_LONG_OPEN",
    "ACTION_MAIN_SHORT_OPEN",
    "ACTION_OPENING_HEDGE_CANCEL",
    "ACTION_ORDER_TRIGGER_AMEND",
    "ACTION_REHEDGE_QTY_AMEND",
    "ACTION_RE_HEDGE_50",
    "ACTION_TRADE_EXIT_ORDER_CLEANUP",
    "ACTION_WAIT",
    "COORDINATOR_VERSION",
    "HlmPendingIntentConflictError",
    "HlmPendingIntentPersistError",
    "compare_coordinator_shadow",
    "evaluate_trade_coordinator",
    "finalize_hedge_open_pending_intent_on_hedge_filled",
    "finalize_main_long_open_pending_intent_on_entry_confirmed",
    "finalize_main_short_open_pending_intent_on_entry_confirmed",
    "finalize_pending_intent_from_submit_out",
    "finalize_pending_intent_on_fill_confirmed",
    "infer_legacy_primary_action_from_p1hfg_out",
    "normalize_pending_intent",
    "pending_intent_action_id",
    "require_coordinator_write_authorization",
    "run_trade_coordinator_shadow_for_p1hfg",
    "stage_pending_intent_for_write",
    "trade_coordinator_enforcement_enabled",
    "trade_coordinator_shadow_enabled",
]