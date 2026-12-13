"""Dynamic Re-Hedge qty — target 50% long minus projected/actual short (round down)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
if _SRC.is_dir():
    _src = str(_SRC)
    if _src not in sys.path:
        sys.path.insert(0, _src)

from hlm.strategy.rehedge import (
    InitialRehedgeQtyInput,
    RequiredRehedgeQtyInput,
    compute_initial_rehedge_qty,
    compute_required_rehedge_qty,
)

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
    pending_tp = confirmed_pending_partial_tp_qty(
        lifecycle=lifecycle, session_doc=session_doc, order_map=order_map
    )
    return compute_initial_rehedge_qty(
        InitialRehedgeQtyInput(
            long_qty=long_qty,
            short_qty=short_qty,
            pending_partial_tp=pending_tp,
            qty_step=qty_step(symbol.upper()),
            primary_side=primary_side,
        )
    )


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
    side = str(primary_side or "long").strip().lower()
    pending_other = pending_opening_rehedge_qty(
        order_map=order_map,
        open_orders=open_orders,
        exclude_order_id=exclude_rehedge_order_id,
        primary_side=side,
    )
    return compute_required_rehedge_qty(
        RequiredRehedgeQtyInput(
            long_qty=long_qty,
            short_qty=short_qty,
            pending_other_open=pending_other,
            qty_step=qty_step(symbol.upper()),
            primary_side=side,
        )
    )


def rehedge_pct_of_long(*, qty: Decimal, long_qty: Decimal) -> str | None:
    if long_qty <= 0 or qty <= 0:
        return None
    pct = (qty / long_qty * Decimal("100")).quantize(Decimal("0.01"))
    return format(pct, "f")