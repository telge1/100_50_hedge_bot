"""Match Bybit open-order row for position partial TP (post trading-stop create)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price


def _oid(row: dict[str, Any]) -> str:
    return str(row.get("orderId") or row.get("order_id") or "").strip()


def _qty(row: dict[str, Any]) -> Decimal:
    for k in ("qty", "leavesQty", "leaves_qty", "cumExecQty"):
        if row.get(k) not in (None, ""):
            try:
                return Decimal(str(row[k]))
            except Exception:
                pass
    return Decimal("0")


def _position_idx(row: dict[str, Any]) -> int | None:
    raw = row.get("positionIdx") if row.get("positionIdx") is not None else row.get("position_idx")
    if raw is None:
        info = row.get("info") if isinstance(row.get("info"), dict) else {}
        raw = info.get("positionIdx") if info else None
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _trigger_px(symbol: str, row: dict[str, Any]) -> Decimal | None:
    raw = row.get("triggerPrice") or row.get("trigger_price")
    if raw in (None, ""):
        return None
    try:
        return round_trade_price(symbol.upper(), Decimal(str(raw)))
    except Exception:
        return None


def _truthy(val: Any) -> bool:
    return val in (True, "true", "True", 1, "1")


def is_partial_tp_row_shape(
    row: dict[str, Any],
    *,
    symbol: str,
    expected_qty: Decimal,
    qty_tolerance: Decimal | None = None,
) -> bool:
    """Partial-TP open order shape (qty/side) without requiring preview trigger equality."""
    sym = symbol.upper()
    if str(row.get("symbol") or "").upper() not in ("", sym):
        if str(row.get("symbol") or "").upper() != sym:
            return False
    if _position_idx(row) != 2:
        return False
    if str(row.get("side") or "").lower() != "buy":
        return False
    if not _truthy(row.get("reduceOnly")) and not _truthy(row.get("closeOnTrigger")):
        return False
    st = str(row.get("orderStatus") or row.get("status") or "").lower()
    if st in ("filled", "cancelled", "rejected", "deactivated"):
        return False
    got_q = _qty(row)
    tol = qty_tolerance if qty_tolerance is not None else Decimal("0")
    if abs(got_q - expected_qty) > tol:
        return False
    ot = str(row.get("orderType") or row.get("stopOrderType") or "").lower()
    if ot and ot not in ("market", "stop", "takeprofit", "partialtakeprofit", ""):
        if "market" not in ot and "take" not in ot:
            return False
    return _trigger_px(sym, row) is not None


def resolve_partial_tp_singleton_relaxed(
    *,
    symbol: str,
    open_orders_after: list[dict[str, Any]],
    expected_qty: Decimal,
) -> dict[str, Any]:
    """Bind when exactly one partial-TP row exists but exchange trigger diverged from preview (Bybit rounding)."""
    sym = symbol.upper()
    matches = [
        r
        for r in open_orders_after
        if is_partial_tp_row_shape(r, symbol=sym, expected_qty=expected_qty)
    ]
    if len(matches) != 1:
        return {"ok": False, "blocked": True, "reason": "partial_tp_order_not_found"}
    row = matches[0]
    trig = _trigger_px(sym, row)
    return {
        "ok": True,
        "order_id": _oid(row),
        "order_link_id": str(row.get("orderLinkId") or row.get("order_link_id") or "") or None,
        "trigger_price": format(trig or Decimal("0"), "f"),
        "qty": format(_qty(row), "f"),
        "order_row": row,
        "match_source": "relaxed_singleton",
    }


def is_partial_tp_order_candidate(
    row: dict[str, Any],
    *,
    symbol: str,
    expected_qty: Decimal,
    expected_trigger: Decimal,
    qty_tolerance: Decimal | None = None,
) -> bool:
    """Strict match for short partial TP market conditional (Buy, idx 2, reduce-only)."""
    sym = symbol.upper()
    if str(row.get("symbol") or "").upper() not in ("", sym):
        if str(row.get("symbol") or "").upper() != sym:
            return False
    if _position_idx(row) != 2:
        return False
    if str(row.get("side") or "").lower() != "buy":
        return False
    if not _truthy(row.get("reduceOnly")) and not _truthy(row.get("closeOnTrigger")):
        return False
    st = str(row.get("orderStatus") or row.get("status") or "").lower()
    if st in ("filled", "cancelled", "rejected", "deactivated"):
        return False
    got_trig = _trigger_px(sym, row)
    want_trig = round_trade_price(sym, expected_trigger)
    if got_trig is None or got_trig != want_trig:
        return False
    got_q = _qty(row)
    tol = qty_tolerance if qty_tolerance is not None else Decimal("0")
    if abs(got_q - expected_qty) > tol:
        return False
    ot = str(row.get("orderType") or row.get("stopOrderType") or "").lower()
    if ot and ot not in ("market", "stop", "takeprofit", ""):
        if "market" not in ot and "take" not in ot:
            return False
    return True


def resolve_new_partial_tp_order(
    *,
    symbol: str,
    open_orders_before: list[dict[str, Any]],
    open_orders_after: list[dict[str, Any]],
    expected_qty: Decimal,
    expected_trigger: Decimal,
) -> dict[str, Any]:
    before = {_oid(r) for r in open_orders_before if _oid(r)}
    new_rows = [r for r in open_orders_after if _oid(r) and _oid(r) not in before]
    matches = [
        r
        for r in new_rows
        if is_partial_tp_order_candidate(
            r,
            symbol=symbol,
            expected_qty=expected_qty,
            expected_trigger=expected_trigger,
        )
    ]
    if len(matches) == 1:
        row = matches[0]
        return {
            "ok": True,
            "order_id": _oid(row),
            "order_link_id": str(row.get("orderLinkId") or row.get("order_link_id") or "") or None,
            "trigger_price": format(_trigger_px(symbol, row) or expected_trigger, "f"),
            "qty": format(_qty(row), "f"),
            "order_row": row,
            "match_source": "open_orders_diff",
        }
    if not matches and not new_rows:
        candidates = [
            r
            for r in open_orders_after
            if is_partial_tp_order_candidate(
                r,
                symbol=symbol,
                expected_qty=expected_qty,
                expected_trigger=expected_trigger,
            )
        ]
        if len(candidates) == 1:
            row = candidates[0]
            return {
                "ok": True,
                "order_id": _oid(row),
                "order_link_id": str(row.get("orderLinkId") or row.get("order_link_id") or "") or None,
                "trigger_price": format(_trigger_px(symbol, row) or expected_trigger, "f"),
                "qty": format(_qty(row), "f"),
                "order_row": row,
                "match_source": "open_orders_singleton",
            }
        if len(candidates) > 1:
            return {
                "ok": False,
                "blocked": True,
                "reason": "partial_tp_order_ambiguous",
                "candidate_count": len(candidates),
            }
        return {"ok": False, "blocked": True, "reason": "partial_tp_order_not_found"}
    if len(matches) > 1:
        return {
            "ok": False,
            "blocked": True,
            "reason": "partial_tp_order_ambiguous",
            "candidate_count": len(matches),
        }
    return {"ok": False, "blocked": True, "reason": "partial_tp_order_not_found"}