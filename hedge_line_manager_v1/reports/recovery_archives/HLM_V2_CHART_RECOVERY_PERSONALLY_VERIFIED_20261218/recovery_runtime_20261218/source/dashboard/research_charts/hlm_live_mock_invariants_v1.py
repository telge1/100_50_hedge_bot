"""Mock exchange book invariant checks (test + runtime guard)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_mock_exchange_adapter_v1 import MockExchangeBook
from .hlm_order_ownership_v1 import order_belongs_to_setup


def check_mock_book_invariants(
    *,
    book: MockExchangeBook,
    setup_id: str,
    symbol: str,
) -> dict[str, Any]:
    violations: list[str] = []
    sym = symbol.upper()
    if book.symbol.upper() != sym:
        violations.append("symbol_mismatch")
    active_orders: dict[str, list[str]] = {}
    for oid, row in book.orders.items():
        if row.get("status") not in ("New", "Created", "PartiallyFilled", "Canceling"):
            continue
        link = str(row.get("ws_order_link_id") or "")
        if link and not order_belongs_to_setup(link, setup_id):
            violations.append(f"foreign_order:{oid}")
        tag = row.get("hedge_action") or "unknown"
        active_orders.setdefault(tag, []).append(oid)
    for tag, ids in active_orders.items():
        if len(ids) > 1:
            violations.append(f"duplicate_active:{tag}:{ids}")

    if book.short_qty <= 0:
        sl = book.active_trading_stop("short_sl")
        if sl:
            violations.append("short_sl_without_short_position")

    hedge_target = book.long_qty * Decimal("0.5") if book.long_qty > 0 else Decimal("0")
    if book.short_qty > hedge_target + Decimal("1e-9"):
        violations.append(f"short_above_hedge_cap:{book.short_qty}>{hedge_target}")

    if book.short_qty < 0 or book.long_qty < 0:
        violations.append("negative_position")

    for leg, row in book.trading_stops.items():
        if row.get("status") == "Active":
            link = str(row.get("order_link_id") or "")
            if link and not order_belongs_to_setup(link, setup_id):
                violations.append(f"foreign_exit:{leg}")

    return {"ok": not violations, "violations": violations, "active_orders": len(book.orders), "active_stops": sum(1 for r in book.trading_stops.values() if r.get("status") == "Active")}