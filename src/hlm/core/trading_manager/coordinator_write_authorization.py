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


def _log_coordinator_write_authorization(
    *,
    authorized: bool,
    action: str,
    source_path: str,
    reason: str | None,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    action_id: str | None = None,
    coordinator: dict[str, Any] | None = None,
    enforcement: str = "on",
) -> None:
    try:
        from hlm.observability import ComponentId, log_decision

        coord = coordinator or {}
        log_decision(
            ComponentId.TRADING_MANAGER,
            event_name="coordinator_write_authorization",
            message="Coordinator write authorization",
            decision="authorized" if authorized else "denied",
            rejection_reason=reason if not authorized else None,
            inputs={
                "action": action,
                "source_path": source_path,
                "symbol": symbol.upper(),
                "live_setup_id": live_setup_id,
                "trade_generation": session_doc.get("trade_generation"),
                "primary_side": session_doc.get("primary_side"),
                "open_orders_snapshot_ok": session_doc.get("open_orders_snapshot_ok"),
                "confirmed_position_status": (
                    session_doc.get("confirmed_position_snapshot") or {}
                ).get("status"),
                "confirmed_long_qty": (
                    session_doc.get("confirmed_position_snapshot") or {}
                ).get("long_qty"),
                "confirmed_short_qty": (
                    session_doc.get("confirmed_position_snapshot") or {}
                ).get("short_qty"),
                "position_authority_status": (
                    session_doc.get("position_authority") or {}
                ).get("status"),
                "primary_next_action_reason": coord.get("primary_next_action_reason"),
                "setup_completed": session_doc.get("setup_completed"),
                "dynamic_exits_armed": session_doc.get("dynamic_exits_armed"),
                "action_id": action_id,
                "main_state": coord.get("main_state"),
                "primary_next_action": coord.get("primary_next_action"),
            },
            result={
                "enforcement": enforcement,
                "primary_reason": coord.get("primary_reason"),
            },
        )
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
    requested_partial_tp_ref: str | None = None,
) -> dict[str, Any]:
    sym_u = symbol.upper()
    sid_s = str(live_setup_id or "")

    if preview and is_short_primary_doc({**(session_doc or {}), **(preview or {})}) and short_primary_unsupported_coordinator_action(action):
        out = {
            "authorized": False,
            "enforcement": "on",
            "action": action,
            "reason": "SHORT_PRIMARY_UNSUPPORTED_PHASE",
        }
        _log_coordinator_write_authorization(
            authorized=False,
            action=action,
            source_path=source_path,
            reason=out["reason"],
            symbol=sym_u,
            live_setup_id=sid_s,
            session_doc=session_doc,
            enforcement="on",
        )
        return out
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
        out = {"authorized": True, "enforcement": "off", "action": action}
        _log_coordinator_write_authorization(
            authorized=True,
            action=action,
            source_path=source_path,
            reason=None,
            symbol=sym_u,
            live_setup_id=sid_s,
            session_doc=session_doc,
            enforcement="off",
        )
        return out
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
        **(
            {"requested_partial_tp_ref": requested_partial_tp_ref}
            if requested_partial_tp_ref is not None
            else {}
        ),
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
        out = {
            "authorized": False,
            "enforcement": "on",
            "action": action,
            "reason": reason,
            "coordinator": coord,
        }
        _log_coordinator_write_authorization(
            authorized=False,
            action=action,
            source_path=source_path,
            reason=reason,
            symbol=sym_u,
            live_setup_id=sid_s,
            session_doc=session_doc,
            coordinator=coord,
            enforcement="on",
        )
        return out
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
            out = {
                "authorized": False,
                "enforcement": "on",
                "action": action,
                "reason": reason,
                "coordinator": coord,
            }
            _log_coordinator_write_authorization(
                authorized=False,
                action=action,
                source_path=source_path,
                reason=reason,
                symbol=sym_u,
                live_setup_id=sid_s,
                session_doc=session_doc,
                action_id=action_id,
                coordinator=coord,
                enforcement="on",
            )
            return out
        try:
            pending = stage_pending_intent_for_write(
                session_doc=session_doc,
                symbol=symbol,
                live_setup_id=live_setup_id,
                action=action,
                action_id=action_id,
                **(
                    {"live_line_ref": requested_partial_tp_ref}
                    if requested_partial_tp_ref is not None
                    else {}
                ),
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
            out = {
                "authorized": False,
                "enforcement": "on",
                "action": action,
                "reason": str(exc),
                "coordinator": coord,
            }
            _log_coordinator_write_authorization(
                authorized=False,
                action=action,
                source_path=source_path,
                reason=str(exc),
                symbol=sym_u,
                live_setup_id=sid_s,
                session_doc=session_doc,
                action_id=action_id,
                coordinator=coord,
                enforcement="on",
            )
            return out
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
    out = {
        "authorized": True,
        "enforcement": "on",
        "action": action,
        "action_id": action_id,
        "pending_intent": pending,
        "coordinator": coord,
    }
    _log_coordinator_write_authorization(
        authorized=True,
        action=action,
        source_path=source_path,
        reason=None,
        symbol=sym_u,
        live_setup_id=sid_s,
        session_doc=session_doc,
        action_id=action_id,
        coordinator=coord,
        enforcement="on",
    )
    return out