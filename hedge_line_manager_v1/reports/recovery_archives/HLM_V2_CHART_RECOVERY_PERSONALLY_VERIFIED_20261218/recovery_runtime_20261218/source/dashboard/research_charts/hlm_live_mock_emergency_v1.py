"""Emergency hedge / lock / close — mock book only (P5B V1)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_emergency_v1 import HlmEmergencyMode, plan_emergency_close_all, plan_emergency_hedge
from .hlm_hedge_targets_v1 import emergency_hedge_qty, round_qty
from .hlm_live_exchange_snapshot_v1 import qty_step as qty_step_decimal
from .hlm_live_gate_v1 import assert_live_execution_locked, require_mock_execution_enabled
from .hlm_live_mock_exchange_adapter_v1 import MockExchangeBook, ws_order_link
from .hlm_live_execution_store_v1 import new_order_id
from .hlm_order_ownership_v1 import order_belongs_to_setup


def cancel_all_setup_orders(book: MockExchangeBook, setup_id: str) -> dict[str, Any]:
    require_mock_execution_enabled()
    assert_live_execution_locked()
    cancelled: list[str] = []
    for oid, row in list(book.orders.items()):
        link = str(row.get("ws_order_link_id") or "")
        if link and order_belongs_to_setup(link, setup_id):
            if row.get("status") in ("New", "Created", "Canceling"):
                book.cancel(oid)
                cancelled.append(oid)
    for leg in list(book.trading_stops.keys()):
        if book.trading_stops[leg].get("status") == "Active":
            book.cancel_trading_stop(leg)
            cancelled.append(f"ts:{leg}")
    return {"ok": True, "cancelled": cancelled, "mock_write_count": book.mock_write_count}


def execute_emergency_hedge_mock(
    *,
    book: MockExchangeBook,
    symbol: str,
    setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
) -> dict[str, Any]:
    require_mock_execution_enabled()
    plan = plan_emergency_hedge(symbol=symbol, hedge_setup_id=setup_id, long_qty=long_qty, short_qty=short_qty)
    gap = emergency_hedge_qty(long_qty, short_qty, step=qty_step_decimal(symbol))
    if gap <= 0:
        return {"ok": False, "plan": plan.to_dict(), "reason": "no_gap"}
    cancel_all_setup_orders(book, setup_id)
    oid = new_order_id()
    link = ws_order_link(setup_id, "emergency-hedge")
    book.orders[oid] = {
        "order_id": oid,
        "status": "New",
        "symbol": symbol.upper(),
        "hedge_action": "emergency_hedge",
        "ws_order_link_id": link,
        "qty": format(round_qty(gap, step=qty_step_decimal(symbol)), "f"),
        "side": "Sell",
        "position_idx": 2,
    }
    book.mock_write_count += 1
    px = book.long_avg or Decimal("0.1")
    book._apply_short(gap, px)
    return {
        "ok": True,
        "plan": plan.to_dict(),
        "emergency_gap_filled": format(gap, "f"),
        "mock_write_count": book.mock_write_count,
        "actual_exchange_writes": 0,
    }


def execute_emergency_lock_mock(
    *,
    book: MockExchangeBook,
    setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
) -> dict[str, Any]:
    if long_qty != short_qty or long_qty <= 0:
        return {"ok": False, "reason": "not_100_100"}
    out = cancel_all_setup_orders(book, setup_id)
    return {
        "ok": True,
        "status": HlmEmergencyMode.LOCKED_100.value,
        "emergency_lock": True,
        "block_normal_be": True,
        "cancellations": out,
        "actual_exchange_writes": 0,
    }


def execute_emergency_close_mock(
    *,
    book: MockExchangeBook,
    symbol: str,
    setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
    hedge_failed: bool = True,
) -> dict[str, Any]:
    plan = plan_emergency_close_all(
        symbol=symbol,
        hedge_setup_id=setup_id,
        long_qty=long_qty,
        short_qty=short_qty,
        emergency_hedge_failed=hedge_failed,
    )
    if plan.mode != HlmEmergencyMode.CLOSE_ALL_ARMED:
        return {"ok": False, "plan": plan.to_dict()}
    cancel_all_setup_orders(book, setup_id)
    px = Decimal("0.1")
    if long_qty > 0:
        oid_l = new_order_id()
        book.orders[oid_l] = {
            "order_id": oid_l,
            "status": "New",
            "symbol": symbol.upper(),
            "hedge_action": "emergency_close_long",
            "ws_order_link_id": ws_order_link(setup_id, "emergency-close-long"),
            "qty": format(long_qty, "f"),
            "side": "Sell",
            "position_idx": 1,
        }
        book.long_qty = Decimal("0")
        book.long_avg = None
        book.mock_write_count += 1
    if short_qty > 0:
        oid_s = new_order_id()
        book.orders[oid_s] = {
            "order_id": oid_s,
            "status": "New",
            "symbol": symbol.upper(),
            "hedge_action": "emergency_close_short",
            "ws_order_link_id": ws_order_link(setup_id, "emergency-close-short"),
            "qty": format(short_qty, "f"),
            "side": "Buy",
            "position_idx": 2,
        }
        book._reduce_short(short_qty, px)
        book.mock_write_count += 1
    return {
        "ok": True,
        "plan": plan.to_dict(),
        "long_qty": format(book.long_qty, "f"),
        "short_qty": format(book.short_qty, "f"),
        "actual_exchange_writes": 0,
    }


def assert_foreign_order_blocked(order_link_id: str, setup_id: str) -> dict[str, Any]:
    """Ownership isolation check — no mutation."""
    foreign = not order_belongs_to_setup(order_link_id, setup_id)
    return {"ok": not foreign, "blocked": foreign, "reason": "foreign_order" if foreign else None}