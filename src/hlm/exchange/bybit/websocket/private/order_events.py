"""Order.linear private WebSocket row normalization."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from ._decimal_parse import ParsedDecimal, parse_bool_field, parse_decimal_field, parse_int_field

TERMINAL_ORDER_STATUSES = frozenset({"Filled", "Cancelled", "Rejected", "Deactivated"})


@dataclass(frozen=True, slots=True)
class NormalizedOrderRow:
    category: str
    symbol: str
    order_id: str
    order_link_id: str
    parent_order_link_id: str
    position_idx: int | None
    side: str
    order_status: str
    order_type: str
    stop_order_type: str
    create_type: str
    cancel_type: str
    reject_reason: str
    price: ParsedDecimal
    qty: ParsedDecimal
    avg_price: ParsedDecimal
    leaves_qty: ParsedDecimal
    cum_exec_qty: ParsedDecimal
    cum_exec_value: ParsedDecimal
    trigger_price: ParsedDecimal
    trigger_direction: int | None
    trigger_by: str
    reduce_only: bool | None
    close_on_trigger: bool | None
    closed_pnl: ParsedDecimal
    created_time_ms: int
    updated_time_ms: int
    cum_fee_detail: dict[str, Any] | list[Any] | None
    cum_exec_fee: ParsedDecimal
    is_terminal: bool
    filled_duplicate_class: str | None


@dataclass(frozen=True, slots=True)
class OrderRowResult:
    ok: bool
    reason: str | None = None
    row: NormalizedOrderRow | None = None


def classify_filled_duplicate(row: NormalizedOrderRow) -> str | None:
    if row.order_status != "Filled":
        return None
    rr = row.reject_reason
    ct = row.cancel_type
    if rr == "EC_NoError" and not ct:
        return "filled_execution"
    if rr == "EC_OrigClOrdIDDoesNotExist" and ct == "CancelByUser":
        return "filled_cancel_rejected"
    return "filled_other"


def normalize_order_row(raw: Any) -> OrderRowResult:
    if not isinstance(raw, dict):
        return OrderRowResult(False, "row_not_object")
    sym = str(raw.get("symbol") or "").upper()
    oid = str(raw.get("orderId") or raw.get("order_id") or "").strip()
    if not sym:
        return OrderRowResult(False, "symbol_missing")
    if not oid:
        return OrderRowResult(False, "order_id_missing")
    status = str(raw.get("orderStatus") or raw.get("order_status") or "")
    fee_detail = raw.get("cumFeeDetail")
    if not isinstance(fee_detail, (dict, list)):
        fee_detail = None
    row = NormalizedOrderRow(
        category=str(raw.get("category") or "linear"),
        symbol=sym,
        order_id=oid,
        order_link_id=str(raw.get("orderLinkId") or raw.get("order_link_id") or ""),
        parent_order_link_id=str(raw.get("parentOrderLinkId") or raw.get("parent_order_link_id") or ""),
        position_idx=parse_int_field(raw, "positionIdx", alt_key="position_idx"),
        side=str(raw.get("side") or ""),
        order_status=status,
        order_type=str(raw.get("orderType") or raw.get("order_type") or ""),
        stop_order_type=str(raw.get("stopOrderType") or raw.get("stop_order_type") or ""),
        create_type=str(raw.get("createType") or raw.get("create_type") or ""),
        cancel_type=str(raw.get("cancelType") or raw.get("cancel_type") or ""),
        reject_reason=str(raw.get("rejectReason") or raw.get("reject_reason") or ""),
        price=parse_decimal_field(raw, "price"),
        qty=parse_decimal_field(raw, "qty"),
        avg_price=parse_decimal_field(raw, "avgPrice", alt_key="avg_price"),
        leaves_qty=parse_decimal_field(raw, "leavesQty", alt_key="leaves_qty"),
        cum_exec_qty=parse_decimal_field(raw, "cumExecQty", alt_key="cum_exec_qty"),
        cum_exec_value=parse_decimal_field(raw, "cumExecValue", alt_key="cum_exec_value"),
        trigger_price=parse_decimal_field(raw, "triggerPrice", alt_key="trigger_price"),
        trigger_direction=parse_int_field(raw, "triggerDirection", alt_key="trigger_direction"),
        trigger_by=str(raw.get("triggerBy") or raw.get("trigger_by") or ""),
        reduce_only=parse_bool_field(raw, "reduceOnly", alt_key="reduce_only"),
        close_on_trigger=parse_bool_field(raw, "closeOnTrigger", alt_key="close_on_trigger"),
        closed_pnl=parse_decimal_field(raw, "closedPnl", alt_key="closed_pnl"),
        created_time_ms=parse_int_field(raw, "createdTime", alt_key="created_time") or 0,
        updated_time_ms=parse_int_field(raw, "updatedTime", alt_key="updated_time") or 0,
        cum_fee_detail=fee_detail,
        cum_exec_fee=parse_decimal_field(raw, "cumExecFee", alt_key="cum_exec_fee"),
        is_terminal=status in TERMINAL_ORDER_STATUSES,
        filled_duplicate_class=None,
    )
    dup = classify_filled_duplicate(row)
    if dup:
        row = replace(row, filled_duplicate_class=dup)
    return OrderRowResult(True, row=row)