"""Entry order terminal classification from REST/history evidence (no session I/O)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from .constants import OPEN_STATUSES, TERMINAL_STATUSES, normalize_order_status

EntryTerminalOutcome = Literal[
    "open",
    "filled",
    "cancelled_no_fill",
    "cancelled_after_partial",
    "rejected",
    "unknown",
]


def classify_entry_terminal(
    *,
    history_row: dict[str, Any] | None,
    terminal_probe: dict[str, Any] | None,
    open_row: dict[str, Any] | None,
    long_qty: Decimal,
) -> tuple[EntryTerminalOutcome, dict[str, Any]]:
    meta: dict[str, Any] = {"long_qty": format(long_qty, "f")}
    row = history_row
    if row is None and terminal_probe and terminal_probe.get("terminal_confirmed"):
        row = (terminal_probe.get("row") or {}).get("raw") or terminal_probe.get("row")
        if isinstance(row, dict) and "orderStatus" not in row and row.get("order_status"):
            row = {
                "orderId": row.get("order_id"),
                "orderLinkId": row.get("order_link_id"),
                "orderStatus": row.get("order_status"),
                "cumExecQty": row.get("cum_exec_qty"),
                "leavesQty": row.get("leaves_qty"),
            }

    if open_row and not row:
        st = normalize_order_status(str(open_row.get("orderStatus") or ""))
        if st in OPEN_STATUSES or st not in TERMINAL_STATUSES:
            meta["order_status"] = open_row.get("orderStatus")
            return "open", meta

    if not row:
        if terminal_probe and not terminal_probe.get("terminal_confirmed"):
            meta["reason"] = terminal_probe.get("reason") or "no_terminal_proof"
            return "unknown", meta
        return "unknown", meta

    st = normalize_order_status(str(row.get("orderStatus") or ""))
    cum = Decimal(str(row.get("cumExecQty") or "0"))
    meta.update(
        {
            "order_id": row.get("orderId"),
            "order_link_id": row.get("orderLinkId"),
            "order_status": row.get("orderStatus"),
            "cancel_type": row.get("cancelType"),
            "price": row.get("price"),
            "qty": row.get("qty"),
            "cum_exec_qty": row.get("cumExecQty"),
            "leaves_qty": row.get("leavesQty"),
        }
    )

    if st == "filled" or (long_qty > 0 and cum > 0 and st not in ("cancelled", "rejected")):
        return "filled", meta
    if st in ("cancelled", "deactivated"):
        if cum > 0:
            return "cancelled_after_partial", meta
        return "cancelled_no_fill", meta
    if st in ("rejected",):
        return "rejected", meta
    if st in OPEN_STATUSES:
        return "open", meta
    if st == "partiallyfilledcanceled":
        if cum > 0:
            return "cancelled_after_partial", meta
        return "cancelled_no_fill", meta
    if st in TERMINAL_STATUSES:
        if cum > 0:
            return "cancelled_after_partial", meta
        return "rejected", meta
    return "unknown", meta


__all__ = ["EntryTerminalOutcome", "classify_entry_terminal"]