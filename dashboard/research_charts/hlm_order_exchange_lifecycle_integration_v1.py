"""Exchange-confirmed owned-order lifecycle (independent of execution ledger publication)."""

from __future__ import annotations

from typing import Any

from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    TP_FILLED,
    TP_PARTIALLY_FILLED,
    TP_REJECTED,
    merge_lifecycle,
    persist_lifecycle,
)
from .hlm_order_authority_v1 import observation_lifecycle_evidence
from .hlm_ws_order_normalize_v1 import TERMINAL_ORDER_STATUSES
from .hlm_setup_actions_v1 import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_OPEN_50,
    MAIN_LONG_OPEN,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
)

EXCHANGE_LIFECYCLE_SCHEMA = "hlm_exchange_lifecycle_confirmations_v1"

_OWNED_CHART_EXIT_ACTIONS = frozenset({HEDGE_CLOSE_25, RE_HEDGE_50})
_CANCELLED_ORDER_STATUSES = frozenset({"Cancelled", "Deactivated", "Rejected"})
_ACTIVE_ORDER_STATUSES = frozenset(
    {"Filled", "PartiallyFilled", "Triggered", "Untriggered", "Active", "New"}
)

_ACTION_CONFIRMATION_KEY: dict[str, str] = {
    MAIN_LONG_OPEN: "main_long_open",
    MAIN_SHORT_OPEN: "main_short_open",
    HEDGE_OPEN_50: "hedge_open_50",
    HEDGE_CLOSE_25: "hedge_close_25",
    HEDGE_CLOSE_REST: "hedge_close_rest",
    RE_HEDGE_50: "re_hedge_50",
}


def _accounting_complete_for_key(session_doc: dict[str, Any], key: str) -> bool:
    if key == "hedge_close_25":
        return bool(session_doc.get("hedge_close_25_fill_confirmed"))
    elc = (session_doc.get("exchange_lifecycle_confirmations") or {}).get(key) or {}
    return bool(elc.get("accounting_complete"))


def mark_action_execution_accounting_complete(session_doc: dict[str, Any], confirmation_key: str) -> None:
    """Clear pending accounting marker after canonical ledger apply (does not set hedge_close_25_fill_confirmed)."""
    if not confirmation_key:
        return
    pending = dict(session_doc.get("execution_accounting_pending") or {})
    if confirmation_key in pending:
        pending.pop(confirmation_key, None)
        if pending:
            session_doc["execution_accounting_pending"] = pending
        else:
            session_doc.pop("execution_accounting_pending", None)
    elc_root = dict(session_doc.get("exchange_lifecycle_confirmations") or {})
    row = dict(elc_root.get(confirmation_key) or {})
    if row:
        row["accounting_complete"] = True
        elc_root[confirmation_key] = row
        session_doc["exchange_lifecycle_confirmations"] = elc_root
    if not session_doc.get("execution_accounting_pending"):
        from .hlm_execution_accounting_gate_convergence_v1 import reconcile_execution_accounting_recovery_gate

        reconcile_execution_accounting_recovery_gate(session_doc)


def mark_hedge_close_25_execution_accounting_complete(session_doc: dict[str, Any]) -> None:
    mark_action_execution_accounting_complete(session_doc, "hedge_close_25")


def mark_re_hedge_50_execution_accounting_complete(session_doc: dict[str, Any]) -> None:
    mark_action_execution_accounting_complete(session_doc, "re_hedge_50")


def record_execution_ws_fill_exchange_confirmation(
    session_doc: dict[str, Any],
    *,
    action: str,
    order_id: str | None = None,
    order_link_id: str | None = None,
    live_line_ref: str | None = None,
    cum_exec_qty: str | None = None,
) -> dict[str, Any]:
    """Execution (trade) WS fill → same exchange_lifecycle_confirmations store as order WS."""
    key = _ACTION_CONFIRMATION_KEY.get(str(action or ""))
    if not key:
        return {"ok": False, "skipped": "no_lifecycle_mapping", "action": action}
    ownership = {"ownership": "owned", "action": action, "live_line_ref": live_line_ref}
    observation: dict[str, Any] = {
        "order_id": order_id,
        "order_link_id": order_link_id,
        "order_status": "Filled",
        "is_filled": True,
        "source": "execution_ws",
    }
    if cum_exec_qty is not None:
        observation["cum_exec_qty"] = cum_exec_qty
    lc = observation_lifecycle_evidence(observation)
    _record_exchange_confirmation(
        session_doc,
        confirmation_key=key,
        observation=observation,
        ownership=ownership,
        exchange_fill_confirmed=True,
    )
    _apply_lifecycle_substates(session_doc=session_doc, action=action, lc=lc)
    oid = str(order_id or lc.get("order_id") or "").strip()
    link = str(order_link_id or lc.get("order_link_id") or "").strip()
    omap = dict(session_doc.get("order_map") or {})
    hedge_action_row = {
        HEDGE_OPEN_50: "hedge_open_50",
        HEDGE_CLOSE_25: "hedge_close_25",
        HEDGE_CLOSE_REST: "hedge_close_rest",
        RE_HEDGE_50: "re_hedge_50",
    }.get(str(action or ""))
    for ref, mapped in list(omap.items()):
        if not isinstance(mapped, dict):
            continue
        if hedge_action_row and str(mapped.get("hedge_action") or "") != hedge_action_row:
            continue
        if oid and str(mapped.get("order_id") or "") != oid and (
            not link or str(mapped.get("order_link_id") or "") != link
        ):
            continue
        row = dict(mapped)
        row["exchange_status"] = "Filled"
        row["is_filled"] = True
        if oid:
            row["order_id"] = oid
        if link:
            row["order_link_id"] = link
        omap[ref] = row
        break
    session_doc["order_map"] = omap
    return {"ok": True, "confirmation_key": key, "exchange_fill_confirmed": True}


def _record_exchange_confirmation(
    session_doc: dict[str, Any],
    *,
    confirmation_key: str,
    observation: dict[str, Any],
    ownership: dict[str, Any],
    exchange_fill_confirmed: bool,
) -> None:
    lc = observation_lifecycle_evidence(observation)
    elc_root = dict(session_doc.get("exchange_lifecycle_confirmations") or {})
    prev = dict(elc_root.get(confirmation_key) or {})
    accounting_done = _accounting_complete_for_key(session_doc, confirmation_key)
    elc_root[confirmation_key] = {
        "schema": EXCHANGE_LIFECYCLE_SCHEMA,
        "confirmation_key": confirmation_key,
        "trade_generation": session_doc.get("trade_generation"),
        "action": ownership.get("action"),
        "live_line_ref": ownership.get("live_line_ref"),
        "order_id": lc.get("order_id") or observation.get("order_id"),
        "order_link_id": lc.get("order_link_id") or observation.get("order_link_id"),
        "order_status": lc.get("order_status"),
        "exchange_fill_confirmed": exchange_fill_confirmed,
        "accounting_complete": accounting_done,
        "cum_exec_qty": lc.get("cum_exec_qty"),
        "leaves_qty": lc.get("leaves_qty"),
        "trigger_price": lc.get("trigger_price"),
        "updated_time_ms": lc.get("updated_time_ms") or observation.get("updated_time_ms"),
        "source": observation.get("source") or "order_ws",
    }
    session_doc["exchange_lifecycle_confirmations"] = elc_root
    if exchange_fill_confirmed and not accounting_done:
        pending = dict(session_doc.get("execution_accounting_pending") or {})
        pending[confirmation_key] = True
        session_doc["execution_accounting_pending"] = pending
        session_doc["execution_accounting_recovery_recommended"] = True


def _apply_lifecycle_substates(
    session_doc: dict[str, Any],
    *,
    action: str | None,
    lc: dict[str, Any],
) -> bool:
    if not action:
        return False
    raw_lifecycle = dict((session_doc or {}).get("hedge_lifecycle_p1hfg") or {})
    lifecycle = merge_lifecycle(session_doc)
    changed = False
    status = str(lc.get("order_status") or "")
    filled = status == "Filled" or lc.get("is_filled") is True
    partial = status == "PartiallyFilled"

    if action == HEDGE_CLOSE_25:
        if filled:
            tp_oid = str(lc.get("order_id") or "")
            bound = str(raw_lifecycle.get("tp_order_id") or "")
            if bound and tp_oid and bound != tp_oid:
                pass
            else:
                if lifecycle.get("tp_state") != TP_FILLED:
                    lifecycle["tp_state"] = TP_FILLED
                    changed = True
                if not lifecycle.get("first_tp_done"):
                    lifecycle["first_tp_done"] = True
                    changed = True
                if tp_oid and lifecycle.get("tp_order_id") != tp_oid:
                    lifecycle["tp_order_id"] = tp_oid
                    changed = True
        elif partial and str(lifecycle.get("tp_state") or "") not in (TP_FILLED,):
            if lifecycle.get("tp_state") != TP_PARTIALLY_FILLED:
                lifecycle["tp_state"] = TP_PARTIALLY_FILLED
                changed = True
        elif status in _CANCELLED_ORDER_STATUSES:
            tp_oid = str(lc.get("order_id") or "")
            if tp_oid and str(raw_lifecycle.get("tp_order_id") or "") == tp_oid:
                if lifecycle.get("tp_state") != TP_REJECTED:
                    lifecycle["tp_state"] = TP_REJECTED
                    changed = True
    elif action == HEDGE_OPEN_50:
        if filled:
            if lifecycle.get("hedge_state") != HEDGE_FILLED:
                lifecycle["hedge_state"] = HEDGE_FILLED
                changed = True
        elif partial and str(lifecycle.get("hedge_state") or "") != HEDGE_FILLED:
            if lifecycle.get("hedge_state") != HEDGE_PARTIALLY_FILLED:
                lifecycle["hedge_state"] = HEDGE_PARTIALLY_FILLED
                changed = True
    elif action == RE_HEDGE_50:
        if filled:
            rh_oid = str(lc.get("order_id") or "")
            bound = str(raw_lifecycle.get("rehedge_order_id") or lifecycle.get("rehedge_order_id") or "")
            if bound and rh_oid and bound != rh_oid:
                pass
            elif lifecycle.get("rehedge_state") != REHEDGE_FILLED:
                lifecycle["rehedge_state"] = REHEDGE_FILLED
                changed = True
        elif partial and str(lifecycle.get("rehedge_state") or "") not in (REHEDGE_FILLED, REHEDGE_ACTIVE):
            if lifecycle.get("rehedge_state") != REHEDGE_ACTIVE:
                lifecycle["rehedge_state"] = REHEDGE_ACTIVE
                changed = True
        elif status in _CANCELLED_ORDER_STATUSES:
            rh_oid = str(lc.get("order_id") or "")
            if rh_oid and str(raw_lifecycle.get("rehedge_order_id") or lifecycle.get("rehedge_order_id") or "") == rh_oid:
                if lifecycle.get("rehedge_state") is not None:
                    lifecycle["rehedge_state"] = None
                    changed = True
                if lifecycle.get("rehedge_order_id"):
                    lifecycle.pop("rehedge_order_id", None)
                    changed = True
                if lifecycle.get("rehedge_order_link_id"):
                    lifecycle.pop("rehedge_order_link_id", None)
                    changed = True
    elif action == HEDGE_CLOSE_REST:
        if filled:
            if lifecycle.get("close_rest_state") != CLOSE_REST_FILLED:
                lifecycle["close_rest_state"] = CLOSE_REST_FILLED
                changed = True
            if not lifecycle.get("close_rest_done"):
                lifecycle["close_rest_done"] = True
                changed = True

    if changed:
        for key in ("tp_order_id", "tp_order_link_id"):
            if key in raw_lifecycle and key not in lifecycle:
                lifecycle[key] = raw_lifecycle[key]
        persist_lifecycle(session_doc, lifecycle)
    return changed


def _binding_ids_match_action(session_doc: dict[str, Any], *, action: str, lc: dict[str, Any]) -> bool:
    lifecycle = dict((session_doc or {}).get("hedge_lifecycle_p1hfg") or {})
    oid = str(lc.get("order_id") or "")
    if not oid:
        return False
    if action == HEDGE_CLOSE_25:
        bound = str(lifecycle.get("tp_order_id") or "")
        return not bound or bound == oid
    if action == RE_HEDGE_50:
        bound = str(lifecycle.get("rehedge_order_id") or "")
        return not bound or bound == oid
    return True


def _update_order_map_exchange_status(
    session_doc: dict[str, Any],
    *,
    ownership: dict[str, Any],
    lc: dict[str, Any],
    exchange_status: str,
) -> None:
    ref = str(ownership.get("live_line_ref") or "")
    oid = str(lc.get("order_id") or ownership.get("order_id") or "")
    omap = dict(session_doc.get("order_map") or {})
    if ref and isinstance(omap.get(ref), dict):
        row = dict(omap[ref])
        if oid and str(row.get("order_id") or "") not in ("", oid):
            return
        row["exchange_status"] = exchange_status
        omap[ref] = row
        session_doc["order_map"] = omap


def _maybe_retire_owned_exit_chart_binding(
    session_doc: dict[str, Any],
    *,
    ownership: dict[str, Any],
    lc: dict[str, Any],
    terminal: str,
    preview: dict[str, Any] | None = None,
    workspace: Any | None = None,
) -> dict[str, Any] | None:
    action = str(ownership.get("action") or "")
    if action not in _OWNED_CHART_EXIT_ACTIONS:
        return None
    from .hlm_live_real_chart_order_adapter_v1 import demote_terminal_owned_hedge_chart_binding

    return demote_terminal_owned_hedge_chart_binding(
        session_doc=session_doc,
        ownership=ownership,
        order_id=str(lc.get("order_id") or ownership.get("order_id") or ""),
        terminal=terminal,
        preview=preview,
        workspace=workspace,
    )


def sync_owned_binding_from_order_terminal_proof(
    session_doc: dict[str, Any],
    *,
    ownership: dict[str, Any],
    order_terminal: dict[str, Any],
    preview: dict[str, Any] | None = None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    """Reuse WS lifecycle apply when readonly terminal proof already confirms exchange state."""
    if ownership.get("ownership") != "owned":
        return {"ok": False, "skipped": ownership.get("reason")}
    if not order_terminal.get("terminal_confirmed"):
        return {"ok": False, "skipped": "order_not_terminal_confirmed"}
    status = str(order_terminal.get("status") or order_terminal.get("normalized_status") or "")
    if not status:
        return {"ok": False, "skipped": "missing_terminal_status"}
    observation = {
        "order_id": order_terminal.get("order_id"),
        "order_link_id": order_terminal.get("order_link_id"),
        "order_status": status,
        "is_filled": status == "Filled",
        "source": "order_terminal_proof",
    }
    return apply_owned_order_exchange_lifecycle(
        session_doc,
        ownership=ownership,
        observation=observation,
        preview=preview,
        workspace=workspace,
    )


def apply_owned_order_exchange_lifecycle(
    session_doc: dict[str, Any],
    *,
    ownership: dict[str, Any],
    observation: dict[str, Any],
    duplicate_filled_message: bool = False,
    preview: dict[str, Any] | None = None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    """
    Persist exchange order evidence on the session lifecycle without fabricating ledger fills.
    hedge_close_25_fill_confirmed remains ledger/accounting completion only.
    """
    if ownership.get("ownership") != "owned":
        return {"ok": False, "skipped": ownership.get("reason")}
    if duplicate_filled_message:
        return {"ok": True, "skipped": "duplicate_filled_message"}
    action = ownership.get("action")
    key = _ACTION_CONFIRMATION_KEY.get(str(action or ""))
    if not key:
        return {"ok": True, "skipped": "no_lifecycle_mapping", "action": action}
    lc = observation_lifecycle_evidence(observation)
    status = str(lc.get("order_status") or "")
    if status in _ACTIVE_ORDER_STATUSES:
        exchange_fill = status == "Filled" or lc.get("is_filled") is True
        if exchange_fill or status == "PartiallyFilled":
            _record_exchange_confirmation(
                session_doc,
                confirmation_key=key,
                observation=observation,
                ownership=ownership,
                exchange_fill_confirmed=exchange_fill,
            )
        lifecycle_changed = _apply_lifecycle_substates(session_doc, action=action, lc=lc)
        chart_retire = None
        if exchange_fill and str(action or "") in _OWNED_CHART_EXIT_ACTIONS and _binding_ids_match_action(
            session_doc, action=str(action or ""), lc=lc
        ):
            chart_retire = _maybe_retire_owned_exit_chart_binding(
                session_doc,
                ownership=ownership,
                lc=lc,
                terminal="filled",
                preview=preview,
                workspace=workspace,
            )
            _update_order_map_exchange_status(session_doc, ownership=ownership, lc=lc, exchange_status="Filled")
        return {
            "ok": True,
            "confirmation_key": key,
            "exchange_fill_confirmed": exchange_fill,
            "lifecycle_changed": lifecycle_changed,
            "order_status": status,
            "chart_retire": chart_retire,
        }

    if status in _CANCELLED_ORDER_STATUSES and status in TERMINAL_ORDER_STATUSES:
        _record_exchange_confirmation(
            session_doc,
            confirmation_key=key,
            observation=observation,
            ownership=ownership,
            exchange_fill_confirmed=False,
        )
        lifecycle_changed = _apply_lifecycle_substates(session_doc, action=action, lc=lc)
        chart_retire = None
        if str(action or "") in _OWNED_CHART_EXIT_ACTIONS and _binding_ids_match_action(
            session_doc, action=str(action or ""), lc=lc
        ):
            chart_retire = _maybe_retire_owned_exit_chart_binding(
                session_doc,
                ownership=ownership,
                lc=lc,
                terminal="cancelled",
                preview=preview,
                workspace=workspace,
            )
            _update_order_map_exchange_status(session_doc, ownership=ownership, lc=lc, exchange_status=status)
        return {
            "ok": True,
            "confirmation_key": key,
            "exchange_fill_confirmed": False,
            "lifecycle_changed": lifecycle_changed,
            "order_status": status,
            "chart_retire": chart_retire,
        }

    if status in TERMINAL_ORDER_STATUSES:
        return {"ok": True, "skipped": "unhandled_terminal_status", "order_status": status}
    return {"ok": True, "skipped": "non_actionable_status", "order_status": status}