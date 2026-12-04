"""REAL emergency paths — gated, reuses hlm_emergency_v1 plans."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_emergency_v1 import HlmEmergencyMode, plan_emergency_close_all, plan_emergency_hedge
from .hlm_hedge_targets_v1 import emergency_hedge_qty, round_qty
from .hlm_live_exchange_snapshot_v1 import qty_step as qty_step_decimal
from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_execution_v1 import HlmLiveRealExecutor
from .hlm_live_real_store_v1 import load_real_session, save_real_session
from .hlm_order_ownership_v1 import order_belongs_to_setup, setup_order_link_id


def _qtys_from_reconcile(reconcile: dict[str, Any], *, symbol: str) -> tuple[Decimal, Decimal]:
    long_q = Decimal("0")
    short_q = Decimal("0")
    pos = reconcile.get("positions")
    if isinstance(pos, dict) and pos.get("ok"):
        for row in pos.get("long") or []:
            long_q = Decimal(str(row.get("size") or "0"))
        for row in pos.get("short") or []:
            short_q = Decimal(str(row.get("size") or "0"))
    return long_q, short_q


def cancel_all_setup_orders_real(
    executor: HlmLiveRealExecutor,
    *,
    symbol: str,
    setup_id: str,
    live_setup_id: str,
) -> dict[str, Any]:
    if not real_execution_armed():
        return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
    om = executor._om_or_load()
    orders = om.fetch_open_orders(symbol=symbol, category="linear") or []
    cancelled: list[str] = []
    writes = 0
    for row in orders:
        link = str(row.get("orderLinkId") or "")
        if not link or not order_belongs_to_setup(link, setup_id):
            continue
        oid = str(row.get("orderId") or "")
        out = executor.cancel_setup_order(symbol=symbol, setup_id=setup_id, order_id=oid or None, order_link_id=link)
        writes += int(out.get("actual_exchange_writes") or 0)
        if out.get("ok"):
            cancelled.append(oid or link)
    append_audit_event(
        symbol=symbol,
        live_setup_id=live_setup_id,
        event_type="emergency_cancel_setup_orders",
        payload={"setup_id": setup_id, "cancelled": cancelled, "actual_exchange_writes": writes},
    )
    return {"ok": True, "cancelled": cancelled, "actual_exchange_writes": writes}


def execute_emergency_hedge_real(
    *,
    symbol: str,
    setup_id: str,
    live_setup_id: str,
    executor: HlmLiveRealExecutor | None = None,
) -> dict[str, Any]:
    if not real_execution_armed():
        return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
    ex = executor or HlmLiveRealExecutor()
    rec = ex.reconcile_positions(symbol=symbol)
    long_q, short_q = _qtys_from_reconcile(rec, symbol=symbol)
    plan = plan_emergency_hedge(symbol=symbol, hedge_setup_id=setup_id, long_qty=long_q, short_qty=short_q)
    gap = emergency_hedge_qty(long_q, short_q, step=qty_step_decimal(symbol))
    if gap <= 0:
        return {"ok": False, "plan": plan.to_dict(), "reason": "no_gap", "actual_exchange_writes": 0}
    writes = 0
    cancel = cancel_all_setup_orders_real(ex, symbol=symbol, setup_id=setup_id, live_setup_id=live_setup_id)
    writes += int(cancel.get("actual_exchange_writes") or 0)
    om = ex._om_or_load()
    placed = None
    if hasattr(om, "place_market_order"):
        placed = om.place_market_order(
            symbol=symbol.upper(),
            side="Sell",
            qty=float(round_qty(gap, step=qty_step_decimal(symbol))),
            price=None,
            position_idx=2,
            category="linear",
            order_link_id=setup_order_link_id(setup_id, "emergency-hedge"),
        )
        writes += 1 if placed else 0
    rec2 = ex.reconcile_positions(symbol=symbol)
    long2, short2 = _qtys_from_reconcile(rec2, symbol=symbol)
    lock = long2 > 0 and long2 == short2
    doc = load_real_session(symbol, live_setup_id) or {"symbol": symbol, "live_setup_id": live_setup_id}
    doc["emergency_lock"] = bool(lock)
    save_real_session(doc)
    append_audit_event(
        symbol=symbol,
        live_setup_id=live_setup_id,
        event_type="emergency_hedge",
        payload={"plan": plan.to_dict(), "gap": format(gap, "f"), "emergency_lock": lock, "placed": placed},
    )
    return {
        "ok": bool(placed),
        "plan": plan.to_dict(),
        "emergency_lock": lock,
        "status": HlmEmergencyMode.LOCKED_100.value if lock else HlmEmergencyMode.HEDGE_ARMED.value,
        "actual_exchange_writes": writes,
    }


def execute_emergency_close_all_real(
    *,
    symbol: str,
    setup_id: str,
    live_setup_id: str,
    hedge_failed: bool = True,
    executor: HlmLiveRealExecutor | None = None,
) -> dict[str, Any]:
    if not real_execution_armed():
        return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
    ex = executor or HlmLiveRealExecutor()
    rec = ex.reconcile_positions(symbol=symbol)
    long_q, short_q = _qtys_from_reconcile(rec, symbol=symbol)
    plan = plan_emergency_close_all(
        symbol=symbol,
        hedge_setup_id=setup_id,
        long_qty=long_q,
        short_qty=short_q,
        emergency_hedge_failed=hedge_failed,
    )
    if plan.mode != HlmEmergencyMode.CLOSE_ALL_ARMED:
        return {"ok": False, "plan": plan.to_dict(), "actual_exchange_writes": 0}
    writes = 0
    cancel = cancel_all_setup_orders_real(ex, symbol=symbol, setup_id=setup_id, live_setup_id=live_setup_id)
    writes += int(cancel.get("actual_exchange_writes") or 0)
    om = ex._om_or_load()
    if long_q > 0 and hasattr(om, "place_reduce_market_order"):
        om.place_reduce_market_order(
            symbol=symbol.upper(),
            side="Sell",
            qty=float(long_q),
            position_idx=1,
            order_link_id=setup_order_link_id(setup_id, "emergency-close-long"),
        )
        writes += 1
    if short_q > 0 and hasattr(om, "place_reduce_market_order"):
        om.place_reduce_market_order(
            symbol=symbol.upper(),
            side="Buy",
            qty=float(short_q),
            position_idx=2,
            order_link_id=setup_order_link_id(setup_id, "emergency-close-short"),
        )
        writes += 1
    doc = load_real_session(symbol, live_setup_id) or {"symbol": symbol, "live_setup_id": live_setup_id}
    doc["emergency_lock"] = True
    save_real_session(doc)
    append_audit_event(
        symbol=symbol,
        live_setup_id=live_setup_id,
        event_type="emergency_close_all",
        payload={"plan": plan.to_dict(), "actual_exchange_writes": writes},
    )
    return {"ok": True, "plan": plan.to_dict(), "actual_exchange_writes": writes}