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
}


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
    if action in ("MAIN_LONG_OPEN", "MAIN_SHORT_OPEN"):
        return "primary_entry"
    return action.lower()


def logical_operation_key(
    *,
    live_setup_id: str,
    trade_generation: int | str,
    action: str,
    target_ref: str,
) -> str:
    return f"{live_setup_id}:tg{trade_generation}:{action}:{target_ref}"