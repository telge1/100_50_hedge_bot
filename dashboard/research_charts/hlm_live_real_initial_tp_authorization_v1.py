"""Coordinator-gated initial Full Long TP sync + setup completion (initial_p1hfg, no legacy blanket)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_central_post_fill_reconcile_v1 import confirmed_snapshot, dependent_position_writes_blocked
from .hlm_exit_phase_v1 import initial_phase_active
from .hlm_exit_state_v1 import load_exit_state
from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from .hlm_setup_ledger_v1 import HlmAccountingState
from .hlm_trade_coordinator_v1 import (
    ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
    ACTION_INITIAL_LONG_TP_SYNC,
    evaluate_trade_coordinator,
    require_coordinator_write_authorization,
    trade_coordinator_enforcement_enabled,
)


def _trace(event_type: str, payload: dict[str, Any], *, symbol: str | None = None) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(stage="worker", event_type=event_type, payload=payload, symbol=symbol)
    except Exception:
        pass


def _initial_tp_price_ready(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    setup_id: str,
    symbol: str,
) -> tuple[bool, str | None]:
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    sym = symbol.upper()
    base = setup_id.replace("-live", "")
    state = load_exit_state(base, symbol=sym)
    strat = dict((preview or {}).get("strategy") or {})
    if session_doc.get("primary_side") and not strat.get("primary_side"):
        strat["primary_side"] = session_doc["primary_side"]
    if not initial_phase_active(state, strategy=strat, dynamic_armed=bool(session_doc.get("dynamic_exits_armed"))):
        return False, "initial_phase_not_active"
    profile = direction_profile_for_real(session_doc, preview)
    strat_key = profile.initial_tp_strategy_price_key
    init = None
    if state:
        init = state.initial_short_tp_price if profile.is_short_primary() else state.initial_long_tp_price
    elif strat.get(strat_key):
        init = Decimal(str(strat[strat_key]))
    if init is None or init <= 0:
        missing = (
            "missing_initial_short_tp_price" if profile.is_short_primary() else "missing_initial_long_tp_price"
        )
        return False, missing
    return True, format(init, "f")


def _coordinator_allows(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: HlmAccountingState | None,
    action: str,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
) -> dict[str, Any]:
    long_q = accounting.long_qty if accounting else Decimal("0")
    short_q = accounting.short_qty if accounting else Decimal("0")
    coord = evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting_long=long_q,
        accounting_short=short_q,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        source_path="initial_long_tp_authorization",
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    ok = action in allowed
    return {
        "allowed": ok,
        "coordinator": coord,
        "reason": None if ok else f"coordinator_{action.lower()}_not_allowed",
    }


def initial_long_tp_worker_writes_authorized(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: HlmAccountingState | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
    setup_id: str,
    stage_coordinator_intent: bool = False,
) -> dict[str, Any]:
    sym = symbol.upper()
    if not session_doc.get("real_session_active"):
        return {"authorized": False, "reason": "no_real_session"}
    if session_doc.get("dynamic_exits_armed"):
        out = {"authorized": False, "reason": "dynamic_exits_armed", "eligible": False, "submitted": False}
        _trace("initial_long_tp_decision", out, symbol=sym)
        return out
    if not hedge_execution_writes_allowed():
        return {"authorized": False, "reason": "hedge_execution_gate_off"}
    if dependent_position_writes_blocked(session_doc):
        return {"authorized": False, "reason": "position_reconciliation_pending"}
    if accounting is None:
        from .hlm_central_post_fill_reconcile_v1 import accounting_for_order_functions

        accounting = accounting_for_order_functions(session_doc, None)
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    profile = direction_profile_for_real(session_doc, preview)
    primary_qty = accounting.short_qty if profile.is_short_primary() else accounting.long_qty
    hedge_qty = accounting.long_qty if profile.is_short_primary() else accounting.short_qty
    if primary_qty <= 0:
        return {
            "authorized": False,
            "reason": "no_confirmed_short_position" if profile.is_short_primary() else "no_confirmed_long_position",
        }
    if hedge_qty > 0:
        return {
            "authorized": False,
            "reason": "hedge_long_already_open" if profile.is_short_primary() else "hedge_short_already_open",
        }
    if confirmed_snapshot(session_doc) is None:
        return {"authorized": False, "reason": "missing_confirmed_position_snapshot"}
    ready, px_or_reason = _initial_tp_price_ready(
        session_doc=session_doc, preview=preview, setup_id=setup_id, symbol=sym
    )
    if not ready:
        return {"authorized": False, "reason": px_or_reason}

    coord_eval = _coordinator_allows(
        session_doc=session_doc,
        symbol=sym,
        live_setup_id=live_setup_id,
        accounting=accounting,
        action=ACTION_INITIAL_LONG_TP_SYNC,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
    )
    if not coord_eval.get("allowed"):
        _trace(
            "initial_long_tp_auth_denied",
            {"reason": coord_eval.get("reason"), "main_state": (coord_eval.get("coordinator") or {}).get("main_state")},
            symbol=sym,
        )
        return {
            "authorized": False,
            "reason": coord_eval.get("reason"),
            "trade_coordinator_enforcement": coord_eval.get("coordinator"),
        }

    if trade_coordinator_enforcement_enabled():
        gate = require_coordinator_write_authorization(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            action=ACTION_INITIAL_LONG_TP_SYNC,
            accounting_long=accounting.long_qty,
            accounting_short=accounting.short_qty,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            source_path="initial_long_tp_enforcement",
            stage_pending=stage_coordinator_intent,
        )
        if not gate.get("authorized"):
            return {
                "authorized": False,
                "reason": gate.get("reason") or "coordinator_denied",
                "trade_coordinator_enforcement": gate,
            }
        return {"authorized": True, "enforcement": "on", "gate": gate, "initial_long_tp_price": px_or_reason}

    return {
        "authorized": True,
        "enforcement": "off",
        "coordinator": coord_eval.get("coordinator"),
        "initial_long_tp_price": px_or_reason,
    }


def initial_long_tp_setup_completion_authorized(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: HlmAccountingState | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
    setup_id: str,
) -> dict[str, Any]:
    sym = symbol.upper()
    if not session_doc.get("real_session_active"):
        return {"authorized": False, "reason": "no_real_session"}
    if session_doc.get("setup_completed"):
        return {"authorized": False, "reason": "already_completed"}
    if session_doc.get("dynamic_exits_armed"):
        return {"authorized": False, "reason": "dynamic_exits_armed"}
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    profile = direction_profile_for_real(session_doc, preview)
    primary_open = accounting.short_qty if profile.is_short_primary() else accounting.long_qty
    if accounting is None or primary_open > 0:
        return {
            "authorized": False,
            "reason": "short_still_open" if profile.is_short_primary() else "long_still_open",
        }
    base = setup_id.replace("-live", "")
    state = load_exit_state(base, symbol=sym)
    strat = dict((preview or {}).get("strategy") or {})
    init_key = profile.initial_tp_strategy_price_key
    if state is None and not strat.get(init_key):
        missing = (
            "no_initial_short_tp" if profile.is_short_primary() else "no_initial_long_tp"
        )
        return {"authorized": False, "reason": missing}
    if state and state.setup_completed:
        return {"authorized": False, "reason": "exit_state_completed"}

    coord_eval = _coordinator_allows(
        session_doc=session_doc,
        symbol=sym,
        live_setup_id=live_setup_id,
        accounting=accounting,
        action=ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
    )
    if not coord_eval.get("allowed"):
        return {"authorized": False, "reason": coord_eval.get("reason")}

    if trade_coordinator_enforcement_enabled():
        gate = require_coordinator_write_authorization(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            action=ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
            accounting_long=Decimal("0"),
            accounting_short=accounting.short_qty if accounting else Decimal("0"),
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            source_path="initial_long_tp_completion_enforcement",
            stage_pending=False,
        )
        if not gate.get("authorized"):
            return {"authorized": False, "reason": gate.get("reason") or "coordinator_denied", "gate": gate}
        return {"authorized": True, "gate": gate}
    return {"authorized": True}


def recover_initial_long_tp_coordinator_intent_on_fault(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action_id: str | None = None,
    error_type: str | None = None,
    message: str | None = None,
) -> None:
    if not trade_coordinator_enforcement_enabled():
        return
    from .hlm_trade_coordinator_v1 import normalize_pending_intent

    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != ACTION_INITIAL_LONG_TP_SYNC:
        return
    if action_id and str(pi.get("action_id") or "") != str(action_id):
        return
    finalize_initial_long_tp_coordinator_intent(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        submit_out={
            "ok": False,
            "error": "local_execution_fault",
            "error_type": error_type,
            "message": (message or "")[:300],
            "actual_exchange_writes": 0,
        },
        action_id=action_id or str(pi.get("action_id") or ""),
    )


def finalize_initial_long_tp_coordinator_intent(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    submit_out: dict[str, Any] | None,
    action_id: str | None = None,
) -> None:
    if not trade_coordinator_enforcement_enabled():
        return
    from .hlm_trade_coordinator_v1 import finalize_pending_intent_from_submit_out

    finalize_pending_intent_from_submit_out(
        session_doc=session_doc,
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        action=ACTION_INITIAL_LONG_TP_SYNC,
        submit_out=submit_out,
        action_id=action_id,
    )