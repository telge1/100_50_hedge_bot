"""Coordinator enforcement gate before productive exchange writes."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .coordinator_direction import is_short_primary_doc, short_primary_unsupported_coordinator_action
from .coordinator_evaluate import (
    HlmPendingIntentConflictError,
    HlmPendingIntentPersistError,
    _allowed_action_entry,
    _new_action_id,
    evaluate_trade_coordinator as evaluate_trade_coordinator_canonical,
    trade_coordinator_enforcement_enabled,
)
from .coordinator_pending_intent import stage_pending_intent_for_write
from .coordinator_runtime_ports import (
    COORDINATOR_PORT_MISSING_MUTATE,
    coordinator_runtime_ports,
    mutate_real_session_port_ready,
)


def _trace_coordinator_gate(**kwargs: Any) -> None:
    hook = coordinator_runtime_ports().trace_coordinator_write_gate
    if hook is None:
        return
    try:
        hook(**kwargs)
    except Exception:
        pass


def _evaluate_trade_coordinator(**kwargs: Any) -> dict[str, Any]:
    ports = coordinator_runtime_ports()
    if ports.evaluate_trade_coordinator_hook is not None:
        return ports.evaluate_trade_coordinator_hook(**kwargs)
    return evaluate_trade_coordinator_canonical(**kwargs)


def require_coordinator_write_authorization(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action: str,
    accounting_long: Decimal | None = None,
    accounting_short: Decimal | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    open_orders_snapshot_ok: bool = True,
    preview: dict[str, Any] | None = None,
    source_path: str = "enforcement_gate",
    stage_pending: bool = True,
) -> dict[str, Any]:
    sym_u = symbol.upper()
    sid_s = str(live_setup_id or "")

    if preview and is_short_primary_doc({**(session_doc or {}), **(preview or {})}) and short_primary_unsupported_coordinator_action(action):
        return {
            "authorized": False,
            "enforcement": "on",
            "action": action,
            "reason": "SHORT_PRIMARY_UNSUPPORTED_PHASE",
        }
    if not trade_coordinator_enforcement_enabled():
        _trace_coordinator_gate(
            authorized=True,
            enforcement="off",
            requested_action=action,
            reason=None,
            symbol=sym_u,
            live_setup_id=sid_s,
            session_doc=session_doc,
            source_path=source_path,
        )
        return {"authorized": True, "enforcement": "off", "action": action}
    coord = _evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting_long=accounting_long,
        accounting_short=accounting_short,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        source_path=source_path,
    )
    row = _allowed_action_entry(coord, action)
    if row is None:
        blocked = [b for b in coord.get("blocked_actions") or [] if b.get("action") in (action, "*")]
        reason = blocked[0].get("reason") if blocked else "coordinator_action_not_allowed"
        _trace_coordinator_gate(
            authorized=False,
            enforcement="on",
            requested_action=action,
            reason=str(reason),
            symbol=sym_u,
            live_setup_id=sid_s,
            session_doc=session_doc,
            source_path=source_path,
            main_state=coord.get("main_state"),
        )
        return {
            "authorized": False,
            "enforcement": "on",
            "action": action,
            "reason": reason,
            "coordinator": coord,
        }
    action_id = str(row.get("action_id") or _new_action_id(action))
    pending: dict[str, Any] | None = None
    if stage_pending:
        if not mutate_real_session_port_ready():
            reason = COORDINATOR_PORT_MISSING_MUTATE
            _trace_coordinator_gate(
                authorized=False,
                enforcement="on",
                requested_action=action,
                reason=reason,
                symbol=sym_u,
                live_setup_id=sid_s,
                session_doc=session_doc,
                action_id=action_id,
                source_path=source_path,
                main_state=coord.get("main_state"),
            )
            return {
                "authorized": False,
                "enforcement": "on",
                "action": action,
                "reason": reason,
                "coordinator": coord,
            }
        try:
            pending = stage_pending_intent_for_write(
                session_doc=session_doc,
                symbol=symbol,
                live_setup_id=live_setup_id,
                action=action,
                action_id=action_id,
            )
        except (HlmPendingIntentPersistError, HlmPendingIntentConflictError) as exc:
            _trace_coordinator_gate(
                authorized=False,
                enforcement="on",
                requested_action=action,
                reason=str(exc),
                symbol=sym_u,
                live_setup_id=sid_s,
                session_doc=session_doc,
                action_id=action_id,
                source_path=source_path,
                main_state=coord.get("main_state"),
            )
            return {
                "authorized": False,
                "enforcement": "on",
                "action": action,
                "reason": str(exc),
                "coordinator": coord,
            }
    bind_hook = coordinator_runtime_ports().bind_trace_context
    if bind_hook is not None:
        try:
            bind_hook(
                symbol=sym_u,
                live_setup_id=sid_s or None,
                trade_generation=int(session_doc.get("trade_generation"))
                if session_doc.get("trade_generation") is not None
                else None,
                action_id=action_id,
            )
        except Exception:
            pass
    _trace_coordinator_gate(
        authorized=True,
        enforcement="on",
        requested_action=action,
        reason=None,
        symbol=sym_u,
        live_setup_id=sid_s,
        session_doc=session_doc,
        action_id=action_id,
        source_path=source_path,
        main_state=coord.get("main_state"),
    )
    return {
        "authorized": True,
        "enforcement": "on",
        "action": action,
        "action_id": action_id,
        "pending_intent": pending,
        "coordinator": coord,
    }