"""Match Bybit open-order row for position partial TP (post trading-stop create)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price

HEDGE_CLOSE_REST_ACTION = "hedge_close_rest"

# LONG-primary hedge partial TP: reduce short leg (Buy, idx 2). SHORT-primary: reduce long hedge (Sell, idx 1).
_DEFAULT_PARTIAL_TP_SIDE = "Buy"
_DEFAULT_PARTIAL_TP_POSITION_IDX = 2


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


def partial_tp_resolve_rejected_order_ids(
    session_doc: dict[str, Any] | None,
) -> frozenset[str]:
    """Exchange order IDs owned by Close Rest — never bind as hedge_close_25 partial TP."""
    if not session_doc:
        return frozenset()
    rejected: set[str] = set()
    try:
        from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
    except Exception:
        CLOSE_REST_AUTO_LINE_REF = "close_rest_auto_v1"

    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    cr_oid = str(lc.get("close_rest_order_id") or "").strip()
    if cr_oid:
        rejected.add(cr_oid)

    exit_legs = session_doc.get("exit_legs") if isinstance(session_doc.get("exit_legs"), dict) else {}
    for leg_key in ("long_tp", "short_sl"):
        leg_row = exit_legs.get(leg_key)
        if not isinstance(leg_row, dict):
            continue
        if not leg_row.get("native_order_bound"):
            continue
        leg_oid = str(leg_row.get("order_id") or "").strip()
        if leg_oid:
            rejected.add(leg_oid)

    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    for ref, row in omap.items():
        if not isinstance(row, dict):
            continue
        action = str(row.get("hedge_action") or "")
        kind = str(row.get("chart_kind") or "")
        if action == HEDGE_CLOSE_REST_ACTION or ref == CLOSE_REST_AUTO_LINE_REF or "close_rest" in kind:
            oid = str(row.get("order_id") or "").strip()
            if oid:
                rejected.add(oid)
    return frozenset(rejected)


def _reject_non_partial_tp_ownership(
    row: dict[str, Any],
    *,
    session_doc: dict[str, Any] | None,
    live_line_ref: str | None = None,
) -> bool:
    """Return True when open-order row must not be adopted for partial-TP bind."""
    oid = _oid(row)
    if not oid:
        return True
    if oid in partial_tp_resolve_rejected_order_ids(session_doc):
        return True
    link = str(row.get("orderLinkId") or row.get("order_link_id") or "").strip()
    omap = session_doc.get("order_map") if session_doc and isinstance(session_doc.get("order_map"), dict) else {}
    for ref, orow in omap.items():
        if not isinstance(orow, dict):
            continue

        if live_line_ref and str(ref) != str(live_line_ref):
            owned_oid = str(orow.get("order_id") or "").strip()
            owned_link = str(orow.get("order_link_id") or "").strip()

            if owned_oid and oid == owned_oid:
                return True

            if link and owned_link and link == owned_link:
                return True

        if str(orow.get("hedge_action") or "") != HEDGE_CLOSE_REST_ACTION and "close_rest" not in str(
            orow.get("chart_kind") or ""
        ):
            continue
        if link and link == str(orow.get("order_link_id") or "").strip():
            return True
    return False


def is_partial_tp_row_shape(
    row: dict[str, Any],
    *,
    symbol: str,
    expected_qty: Decimal,
    expected_side: str,
    expected_position_idx: int,
    qty_tolerance: Decimal | None = None,
) -> bool:
    """Partial-TP open order shape (qty/side/idx) without requiring preview trigger equality."""
    sym = symbol.upper()
    if str(row.get("symbol") or "").upper() not in ("", sym):
        if str(row.get("symbol") or "").upper() != sym:
            return False
    if _position_idx(row) != int(expected_position_idx):
        return False
    if str(row.get("side") or "").lower() != str(expected_side).lower():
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
    expected_side: str = _DEFAULT_PARTIAL_TP_SIDE,
    expected_position_idx: int = _DEFAULT_PARTIAL_TP_POSITION_IDX,
    session_doc: dict[str, Any] | None = None,
    live_line_ref: str | None = None,
) -> dict[str, Any]:
    """Bind when exactly one partial-TP row exists but exchange trigger diverged from preview (Bybit rounding)."""
    sym = symbol.upper()
    matches = [
        r
        for r in open_orders_after
        if is_partial_tp_row_shape(
            r,
            symbol=sym,
            expected_qty=expected_qty,
            expected_side=expected_side,
            expected_position_idx=expected_position_idx,
        )
        and not _reject_non_partial_tp_ownership(r, session_doc=session_doc, live_line_ref=live_line_ref)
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
    expected_side: str,
    expected_position_idx: int,
    qty_tolerance: Decimal | None = None,
) -> bool:
    """Strict match for partial TP market conditional (side/idx from submit body)."""
    sym = symbol.upper()
    if str(row.get("symbol") or "").upper() not in ("", sym):
        if str(row.get("symbol") or "").upper() != sym:
            return False
    if _position_idx(row) != int(expected_position_idx):
        return False
    if str(row.get("side") or "").lower() != str(expected_side).lower():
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
    expected_side: str = _DEFAULT_PARTIAL_TP_SIDE,
    expected_position_idx: int = _DEFAULT_PARTIAL_TP_POSITION_IDX,
    session_doc: dict[str, Any] | None = None,
    live_line_ref: str | None = None,
) -> dict[str, Any]:
    def _owned_partial_tp(row: dict[str, Any]) -> bool:
        return is_partial_tp_order_candidate(
            row,
            symbol=symbol,
            expected_qty=expected_qty,
            expected_trigger=expected_trigger,
            expected_side=expected_side,
            expected_position_idx=expected_position_idx,
        ) and not _reject_non_partial_tp_ownership(row, session_doc=session_doc, live_line_ref=live_line_ref)

    before = {_oid(r) for r in open_orders_before if _oid(r)}
    new_rows = [r for r in open_orders_after if _oid(r) and _oid(r) not in before]
    matches = [r for r in new_rows if _owned_partial_tp(r)]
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
        candidates = [r for r in open_orders_after if _owned_partial_tp(r)]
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