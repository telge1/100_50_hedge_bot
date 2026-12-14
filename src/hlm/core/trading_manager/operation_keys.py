"""Stable logical keys for decision dedupe and execution idempotency."""

from __future__ import annotations

from typing import Any, Mapping

_PREVIEW_ACTION_BY_COORD: dict[str, str] = {
    "HEDGE_OPEN_50": "hedge_open_50",
    "HEDGE_CLOSE_25": "hedge_close_25",
    "RE_HEDGE_50": "re_hedge_50",
    "HEDGE_CLOSE_REST": "hedge_close_rest",
    "REHEDGE_QTY_AMEND": "re_hedge_50",
    "CLOSE_REST_QTY_AMEND": "hedge_close_rest",
    "ORDER_TRIGGER_AMEND": "hedge_open_50",
    "ENTRY_LIMIT_AMEND": "primary_entry",
}

_CYCLE_SCOPED_ACTIONS = frozenset(
    {
        "HEDGE_CLOSE_25",
        "HEDGE_CLOSE_REST",
        "RE_HEDGE_50",
        "REHEDGE_QTY_AMEND",
        "CLOSE_REST_QTY_AMEND",
        "CLOSE_REST_CANCEL",
    }
)


def preview_line_for_coordinator_action(
    preview: Mapping[str, Any] | None,
    action: str,
) -> dict[str, Any] | None:
    if preview is None:
        return None
    hedge_action = _PREVIEW_ACTION_BY_COORD.get(action)
    if not hedge_action:
        return None
    for row in preview.get("action_lines") or []:
        if str(row.get("hedge_action") or "") == hedge_action:
            return dict(row)
    return None


def execution_target_ref(
    *,
    action: str,
    preview: Mapping[str, Any] | None,
    session_doc: Mapping[str, Any],
) -> str:
    line = preview_line_for_coordinator_action(preview, action)
    if line is not None:
        ref = str(line.get("live_line_ref") or "").strip()
        if ref:
            return ref
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    if action in ("REHEDGE_QTY_AMEND", "RE_HEDGE_50"):
        oid = str(lc.get("rehedge_order_id") or lc.get("rehedge_order_link") or "").strip()
        if oid:
            return oid
    if action in ("CLOSE_REST_QTY_AMEND", "CLOSE_REST_CANCEL", "HEDGE_CLOSE_REST"):
        oid = str(lc.get("close_rest_order_id") or "").strip()
        if oid:
            return oid
        return "close_rest_auto_v1"
    if action in ("MAIN_LONG_OPEN", "MAIN_SHORT_OPEN", "ENTRY_LIMIT_AMEND"):
        omap = dict(session_doc.get("order_map") or {})
        entry = dict(omap.get("live-entry") or omap.get("primary_entry") or {})
        oid = str(entry.get("order_id") or "").strip()
        if oid:
            return oid
        return "primary_entry"
    if action == "ORDER_TRIGGER_AMEND":
        omap = dict(session_doc.get("order_map") or {})
        hedge = dict(omap.get("hedge-50") or {})
        oid = str(hedge.get("order_id") or lc.get("hedge_order_id") or "").strip()
        if oid:
            return oid
        line = preview_line_for_coordinator_action(preview, action)
        if line is not None:
            ref = str(line.get("live_line_ref") or "").strip()
            if ref:
                return ref
    return action.lower()


def hedge_cycle_generation(session_doc: Mapping[str, Any] | None) -> int | None:
    if session_doc is None:
        return None
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    raw = lc.get("rehedge_cycle_gen")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def logical_operation_key(
    *,
    live_setup_id: str,
    trade_generation: int | str,
    action: str,
    target_ref: str,
    hedge_cycle_gen: int | None = None,
) -> str:
    base = f"{live_setup_id}:tg{trade_generation}:{action}:{target_ref}"
    if action in _CYCLE_SCOPED_ACTIONS and hedge_cycle_gen is not None:
        return f"{base}:hc{hedge_cycle_gen}"
    return base