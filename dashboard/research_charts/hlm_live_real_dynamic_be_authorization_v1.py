"""Coordinator-gated dynamic BE exit writes (initial_p1hfg without legacy dependent-write blanket)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_central_post_fill_reconcile_v1 import confirmed_snapshot, dependent_position_writes_blocked
from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from .hlm_setup_ledger_v1 import HlmAccountingState
from .hlm_trade_coordinator_v1 import (
    ACTION_DYNAMIC_BE_EXIT_SYNC,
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


def _coordinator_allows_dynamic_be(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: HlmAccountingState | None,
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
        source_path="dynamic_be_exit_authorization",
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    ok = ACTION_DYNAMIC_BE_EXIT_SYNC in allowed
    return {
        "allowed": ok,
        "coordinator": coord,
        "reason": None if ok else "coordinator_dynamic_be_not_allowed",
    }


def dynamic_be_exit_worker_writes_authorized(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: HlmAccountingState | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
    stage_coordinator_intent: bool = False,
) -> dict[str, Any]:
    """
    Production path for automatic BE TP/SL sync under initial_p1hfg.
    Does NOT use hedge_worker_legacy_dependent_writes_allowed().
    """
    sym = symbol.upper()
    if not session_doc.get("real_session_active"):
        return {"authorized": False, "reason": "no_real_session"}
    if not hedge_execution_writes_allowed():
        return {"authorized": False, "reason": "hedge_execution_gate_off"}
    if dependent_position_writes_blocked(session_doc):
        return {"authorized": False, "reason": "position_reconciliation_pending"}
    if accounting is None:
        return {"authorized": False, "reason": "no_accounting"}
    if (
        accounting.long_qty <= 0
        and accounting.short_qty <= 0
    ):
        return {"authorized": False, "reason": "both_positions_flat"}
    if accounting.long_qty > 0 or accounting.short_qty > 0:
        if confirmed_snapshot(session_doc) is None:
            return {"authorized": False, "reason": "missing_confirmed_position_snapshot"}

    coord_eval = _coordinator_allows_dynamic_be(
        session_doc=session_doc,
        symbol=sym,
        live_setup_id=live_setup_id,
        accounting=accounting,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
    )
    if not coord_eval.get("allowed"):
        _trace(
            "dynamic_be_exit_auth_denied",
            {"reason": coord_eval.get("reason"), "main_state": (coord_eval.get("coordinator") or {}).get("main_state")},
            symbol=sym,
        )
        try:
            from .hlm_productive_component_obs_v1 import obs_coordinator_dynamic_be_evaluation

            coord = coord_eval.get("coordinator") or {}
            obs_coordinator_dynamic_be_evaluation(
                symbol=sym,
                live_setup_id=live_setup_id,
                allowed=False,
                reason=str(coord_eval.get("reason") or "coordinator_dynamic_be_not_allowed"),
                trade_generation=session_doc.get("trade_generation"),
                main_state=str(coord.get("main_state") or "") or None,
            )
        except Exception:
            pass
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
            action=ACTION_DYNAMIC_BE_EXIT_SYNC,
            accounting_long=accounting.long_qty,
            accounting_short=accounting.short_qty,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            source_path="dynamic_be_exit_enforcement",
            stage_pending=stage_coordinator_intent,
        )
        if not gate.get("authorized"):
            return {
                "authorized": False,
                "reason": gate.get("reason") or "coordinator_denied",
                "trade_coordinator_enforcement": gate,
            }
        _trace("dynamic_be_exit_auth_granted", {"enforcement": "on"}, symbol=sym)
        return {"authorized": True, "enforcement": "on", "gate": gate}

    _trace("dynamic_be_exit_auth_granted", {"enforcement": "off", "coordinator_allowed": True}, symbol=sym)
    return {
        "authorized": True,
        "enforcement": "off",
        "coordinator": coord_eval.get("coordinator"),
    }


def recover_dynamic_be_exit_coordinator_intent_on_fault(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action_id: str | None = None,
    error_type: str | None = None,
    message: str | None = None,
) -> None:
    """Finalize or discard staged BE intent after a local fault before/after exchange submit."""
    if not trade_coordinator_enforcement_enabled():
        return
    from .hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC, normalize_pending_intent

    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != ACTION_DYNAMIC_BE_EXIT_SYNC:
        return
    if action_id and str(pi.get("action_id") or "") != str(action_id):
        return
    if str(pi.get("status") or "pending").lower() not in ("pending", "acked"):
        return
    fault_out: dict[str, Any] = {
        "ok": False,
        "error": "local_execution_fault",
        "error_type": error_type,
        "message": (message or "")[:300],
        "actual_exchange_writes": 0,
    }
    finalize_dynamic_be_exit_coordinator_intent(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        submit_out=fault_out,
        action_id=action_id or str(pi.get("action_id") or ""),
    )


def finalize_dynamic_be_exit_coordinator_intent(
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
        action=ACTION_DYNAMIC_BE_EXIT_SYNC,
        submit_out=submit_out,
        action_id=action_id,
    )