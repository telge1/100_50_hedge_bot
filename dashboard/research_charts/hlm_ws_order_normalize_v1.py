"""Normalize Bybit private order.linear rows (direction-neutral, no strategy inference)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

TERMINAL_ORDER_STATUSES = frozenset({"Filled", "Cancelled", "Rejected", "Deactivated"})
ACTIVE_ORDER_STATUSES = frozenset(
    {"New", "Untriggered", "Triggered", "PartiallyFilled", "Active", "Created"}
)


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not d.is_finite():
        return None
    return d


def _int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def normalize_ws_order_row(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"ok": False, "reason": "row_not_object"}
    sym = str(raw.get("symbol") or "").upper()
    oid = str(raw.get("orderId") or raw.get("order_id") or "").strip()
    if not sym:
        return {"ok": False, "reason": "symbol_missing"}
    if not oid:
        return {"ok": False, "reason": "order_id_missing"}
    status = str(raw.get("orderStatus") or raw.get("order_status") or "")
    qty = _dec(raw.get("qty"))
    cum = _dec(raw.get("cumExecQty") or raw.get("cum_exec_qty"))
    leaves = _dec(raw.get("leavesQty") or raw.get("leaves_qty"))
    row = {
        "category": str(raw.get("category") or "linear"),
        "symbol": sym,
        "order_id": oid,
        "order_link_id": str(raw.get("orderLinkId") or raw.get("order_link_id") or ""),
        "parent_order_link_id": str(raw.get("parentOrderLinkId") or raw.get("parent_order_link_id") or ""),
        "position_idx": _int(raw.get("positionIdx") or raw.get("position_idx")),
        "side": str(raw.get("side") or ""),
        "order_status": status,
        "order_type": str(raw.get("orderType") or raw.get("order_type") or ""),
        "stop_order_type": str(raw.get("stopOrderType") or raw.get("stop_order_type") or ""),
        "qty": format(qty, "f") if qty is not None else None,
        "price": format(_dec(raw.get("price")), "f") if _dec(raw.get("price")) is not None else None,
        "avg_price": format(_dec(raw.get("avgPrice") or raw.get("avg_price")), "f")
        if _dec(raw.get("avgPrice") or raw.get("avg_price")) is not None
        else None,
        "cum_exec_qty": format(cum, "f") if cum is not None else None,
        "cum_exec_value": format(_dec(raw.get("cumExecValue") or raw.get("cum_exec_value")), "f")
        if _dec(raw.get("cumExecValue") or raw.get("cum_exec_value")) is not None
        else None,
        "leaves_qty": format(leaves, "f") if leaves is not None else None,
        "trigger_price": format(_dec(raw.get("triggerPrice") or raw.get("trigger_price")), "f")
        if _dec(raw.get("triggerPrice") or raw.get("trigger_price")) is not None
        else None,
        "trigger_direction": _int(raw.get("triggerDirection") or raw.get("trigger_direction")),
        "trigger_by": str(raw.get("triggerBy") or raw.get("trigger_by") or ""),
        "reduce_only": raw.get("reduceOnly") if "reduceOnly" in raw else raw.get("reduce_only"),
        "close_on_trigger": raw.get("closeOnTrigger") if "closeOnTrigger" in raw else raw.get("close_on_trigger"),
        "take_profit": format(_dec(raw.get("takeProfit") or raw.get("take_profit")), "f")
        if _dec(raw.get("takeProfit") or raw.get("take_profit")) is not None
        else None,
        "stop_loss": format(_dec(raw.get("stopLoss") or raw.get("stop_loss")), "f")
        if _dec(raw.get("stopLoss") or raw.get("stop_loss")) is not None
        else None,
        "reject_reason": str(raw.get("rejectReason") or raw.get("reject_reason") or ""),
        "cancel_type": str(raw.get("cancelType") or raw.get("cancel_type") or ""),
        "created_time_ms": _int(raw.get("createdTime") or raw.get("created_time")) or 0,
        "updated_time_ms": _int(raw.get("updatedTime") or raw.get("updated_time")) or 0,
        "cum_fee_detail": raw.get("cumFeeDetail") if isinstance(raw.get("cumFeeDetail"), (dict, list)) else None,
    }
    return {"ok": True, "row": row, "is_terminal": status in TERMINAL_ORDER_STATUSES}