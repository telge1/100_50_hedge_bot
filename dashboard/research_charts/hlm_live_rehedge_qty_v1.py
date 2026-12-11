"""Dynamic Re-Hedge qty — target 50% long minus projected/actual short (round down)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_targets_v1 import initial_hedge_qty, round_qty
from .hlm_live_exchange_snapshot_v1 import qty_step


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    return Decimal(str(val))


def confirmed_pending_partial_tp_qty(
    *,
    lifecycle: dict[str, Any],
    session_doc: dict[str, Any],
    order_map: dict[str, Any] | None = None,
) -> Decimal:
    """Reduce-only partial TP still open on book (for projected short)."""
    tp_state = str(lifecycle.get("tp_state") or "")
    if tp_state not in ("TP_ACTIVE", "TP_SUBMITTING") and not lifecycle.get("tp_ack"):
        return Decimal("0")
    if lifecycle.get("tp_state") == "TP_FILLED":
        return Decimal("0")
    qty = lifecycle.get("tp_submitted_qty")
    if qty is not None:
        return _dec(qty)
    omap = order_map or session_doc.get("order_map") or {}
    for ref, row in omap.items():
        if not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") == "hedge_close_25":
            return _dec(row.get("partial_tp_qty") or row.get("qty"))
    return Decimal("0")


def pending_opening_rehedge_qty(
    *,
    order_map: dict[str, Any],
    open_orders: list[dict[str, Any]] | None,
    exclude_order_id: str | None = None,
    primary_side: str = "long",
) -> Decimal:
    pending = Decimal("0")
    ex_oid = str(exclude_order_id or "").strip()
    open_side = "Buy" if str(primary_side or "long").strip().lower() == "short" else "Sell"
    mapped_links: set[str] = set()
    mapped_ids: set[str] = set()
    for ref, row in (order_map or {}).items():
        if str(row.get("hedge_action") or "") != "re_hedge_50":
            continue
        oid = str(row.get("order_id") or "")
        if oid and oid == ex_oid:
            continue
        if oid:
            mapped_ids.add(oid)
        link = str(row.get("order_link_id") or "")
        if link:
            mapped_links.add(link)
    for row in open_orders or []:
        oid = str(row.get("orderId") or row.get("order_id") or "")
        link = str(row.get("orderLinkId") or row.get("order_link_id") or "")
        if ex_oid and oid == ex_oid:
            continue
        if oid and oid not in mapped_ids and link not in mapped_links:
            continue
        if str(row.get("side") or "") != open_side:
            continue
        if row.get("reduceOnly") in (True, "true", "True", 1):
            continue
        st = str(row.get("orderStatus") or row.get("status") or "").lower()
        if st in ("filled", "cancelled", "rejected", "deactivated"):
            continue
        pending += _dec(row.get("qty") or row.get("leavesQty") or row.get("leaves_qty"))
    return pending


def initial_rehedge_qty(
    *,
    symbol: str,
    long_qty: Decimal,
    short_qty: Decimal,
    lifecycle: dict[str, Any],
    session_doc: dict[str, Any],
    order_map: dict[str, Any] | None = None,
    primary_side: str = "long",
) -> dict[str, Any]:
    step = qty_step(symbol.upper())
    side = str(primary_side or "long").strip().lower()
    pending_tp = confirmed_pending_partial_tp_qty(
        lifecycle=lifecycle, session_doc=session_doc, order_map=order_map
    )
    if side == "short":
        if short_qty <= 0:
            return {"ok": False, "qty": Decimal("0"), "error": "no_confirmed_short_primary", "rule": "initial_rehedge"}
        target = initial_hedge_qty(short_qty, step=step)
        projected_hedge = long_qty - pending_tp
        if projected_hedge < 0:
            projected_hedge = Decimal("0")
        need = target - projected_hedge
        rule = "max(0,0.5*short-(long-pending_partial_tp))"
        projected_label = "projected_long"
    else:
        if long_qty <= 0:
            return {"ok": False, "qty": Decimal("0"), "error": "no_confirmed_long", "rule": "initial_rehedge"}
        target = initial_hedge_qty(long_qty, step=step)
        projected_hedge = short_qty - pending_tp
        if projected_hedge < 0:
            projected_hedge = Decimal("0")
        need = target - projected_hedge
        rule = "max(0,0.5*long-(short-pending_partial_tp))"
        projected_label = "projected_short"
    if need <= 0:
        return {
            "ok": False,
            "qty": Decimal("0"),
            "error": "rehedge_target_satisfied",
            "target": target,
            projected_label: projected_hedge,
            "rule": rule,
        }
    qty = round_qty(need, step=step)
    if qty <= 0:
        return {"ok": False, "qty": Decimal("0"), "error": "below_qty_step", "target": target}
    out = {
        "ok": True,
        "qty": qty,
        "target": target,
        "pending_partial_tp": pending_tp,
        "rule": rule,
    }
    out[projected_label] = projected_hedge
    return out


def required_rehedge_qty(
    *,
    symbol: str,
    long_qty: Decimal,
    short_qty: Decimal,
    order_map: dict[str, Any],
    open_orders: list[dict[str, Any]] | None,
    exclude_rehedge_order_id: str | None = None,
    primary_side: str = "long",
) -> dict[str, Any]:
    step = qty_step(symbol.upper())
    side = str(primary_side or "long").strip().lower()
    pending_other = pending_opening_rehedge_qty(
        order_map=order_map,
        open_orders=open_orders,
        exclude_order_id=exclude_rehedge_order_id,
        primary_side=side,
    )
    if side == "short":
        if short_qty <= 0:
            return {"ok": False, "qty": Decimal("0"), "error": "no_confirmed_short_primary"}
        target = initial_hedge_qty(short_qty, step=step)
        covered = long_qty + pending_other
        rule = "max(0,0.5*short-long-pending_open_excl_self)"
    else:
        if long_qty <= 0:
            return {"ok": False, "qty": Decimal("0"), "error": "no_confirmed_long"}
        target = initial_hedge_qty(long_qty, step=step)
        covered = short_qty + pending_other
        rule = "max(0,0.5*long-short-pending_open_excl_self)"
    need = target - covered
    if need <= 0:
        return {
            "ok": False,
            "qty": Decimal("0"),
            "error": "rehedge_target_satisfied",
            "target": target,
            "covered": covered,
        }
    qty = round_qty(need, step=step)
    if qty <= 0:
        return {"ok": False, "qty": Decimal("0"), "error": "below_qty_step"}
    return {
        "ok": True,
        "qty": qty,
        "target": target,
        "covered": covered,
        "pending_other_open": pending_other,
        "rule": rule,
    }


def rehedge_pct_of_long(*, qty: Decimal, long_qty: Decimal) -> str | None:
    if long_qty <= 0 or qty <= 0:
        return None
    pct = (qty / long_qty * Decimal("100")).quantize(Decimal("0.01"))
    return format(pct, "f")