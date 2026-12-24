"""Resolve new close-rest conditional row after create (side/idx from submit body)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price


def _row_qty(row: dict[str, Any]) -> Decimal:
    return Decimal(str(row.get("qty") or row.get("leavesQty") or row.get("leaves_qty") or "0"))


def _row_trigger(row: dict[str, Any]) -> Decimal | None:
    raw = row.get("triggerPrice") or row.get("trigger_price")
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw))
    except Exception:
        return None


def _is_close_rest_candidate(
    row: dict[str, Any],
    *,
    expected_side: str,
    expected_position_idx: int,
) -> bool:
    if str(row.get("side") or "").lower() != str(expected_side).lower():
        return False
    try:
        idx = int(row.get("positionIdx") or row.get("position_idx") or 0)
    except (TypeError, ValueError):
        idx = 0
    if idx != int(expected_position_idx):
        return False
    if row.get("reduceOnly") not in (True, "true", "True", 1):
        return False
    return True


def resolve_new_close_rest_order(
    *,
    symbol: str,
    open_orders_before: list[dict[str, Any]],
    open_orders_after: list[dict[str, Any]],
    expected_qty: Decimal,
    expected_trigger: Decimal,
    expected_side: str = "Buy",
    expected_position_idx: int = 2,
) -> dict[str, Any]:
    sym = symbol.upper()
    before_ids = {str(r.get("orderId") or r.get("order_id") or "") for r in open_orders_before}
    exp_trig = round_trade_price(sym, expected_trigger)
    candidates: list[dict[str, Any]] = []
    for row in open_orders_after:
        oid = str(row.get("orderId") or row.get("order_id") or "")
        if oid and oid in before_ids:
            continue
        if not _is_close_rest_candidate(
            row,
            expected_side=expected_side,
            expected_position_idx=expected_position_idx,
        ):
            continue
        qty = _row_qty(row)
        trig = _row_trigger(row)
        if trig is None:
            continue
        if abs(qty - expected_qty) > Decimal("0.0000001"):
            continue
        if round_trade_price(sym, trig) != exp_trig:
            continue
        candidates.append(row)
    if len(candidates) == 1:
        row = candidates[0]
        trig = _row_trigger(row) or expected_trigger
        return {
            "ok": True,
            "order_id": str(row.get("orderId") or row.get("order_id") or ""),
            "order_link_id": row.get("orderLinkId") or row.get("order_link_id"),
            "trigger_price": format(trig, "f"),
            "qty": format(_row_qty(row), "f"),
        }
    if not candidates:
        return {"ok": False, "reason": "close_rest_order_unresolved"}
    return {"ok": False, "reason": "close_rest_order_ambiguous", "count": len(candidates)}