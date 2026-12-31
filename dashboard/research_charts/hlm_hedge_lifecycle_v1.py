"""P1HF-G — initial hedge open 50% + first partial TP state and quantity rules."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.core.state_machine.lifecycle_merge import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_CANCELLED,
    CLOSE_REST_FILLED,
    CLOSE_REST_REJECTED,
    CLOSE_REST_SUBMITTING,
    CLOSE_REST_TRIGGER_ALREADY_CROSSED,
    CLOSE_REST_UNKNOWN,
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    HEDGE_PENDING_TRIGGER,
    HEDGE_PREPARED,
    HEDGE_REJECTED,
    HEDGE_SUBMITTING,
    HEDGE_TRIGGER_ALREADY_CROSSED,
    HEDGE_UNKNOWN,
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    REHEDGE_QTY_AMEND_CONFIRMED,
    REHEDGE_QTY_AMEND_SUBMITTING,
    REHEDGE_QTY_AMEND_UNKNOWN,
    REHEDGE_REJECTED,
    REHEDGE_SUBMITTING,
    REHEDGE_TRIGGER_ALREADY_CROSSED,
    REHEDGE_UNKNOWN,
    TERMINAL_CLOSE_REST,
    TERMINAL_HEDGE,
    TERMINAL_TP,
    TP_ACTIVE,
    TP_FILLED,
    TP_PARTIALLY_FILLED,
    TP_PREPARED,
    TP_REJECTED,
    TP_SUBMITTING,
    TP_UNKNOWN,
    default_lifecycle_doc,
    merge_lifecycle,
)

from .hlm_hedge_targets_v1 import initial_hedge_qty, round_qty
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot, qty_step
from .hlm_live_trigger_guard_v1 import trigger_already_crossed

# CLOSE_REST_TRIGGER_ALREADY_CROSSED: deferred (re-evaluated each tick), not terminal submission.


def first_hedge_partial_tp_qty(filled_hedge_qty: Decimal, *, step: Decimal | None) -> Decimal:
    """First partial TP = 50% of cumulative initial hedge fill (P1HF-G scope)."""
    if filled_hedge_qty <= 0:
        return Decimal("0")
    return round_qty(filled_hedge_qty * Decimal("0.5"), step=step)


def second_hedge_partial_tp_qty(
    *,
    confirmed_hedge_qty: Decimal,
    filled_initial_hedge_qty: Decimal,
    step: Decimal | None,
    order_map: dict[str, Any],
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
) -> Decimal:
    """One additional manual partial TP, bounded by unreserved hedge exposure."""
    zero = Decimal("0")

    if (
        not confirmed_hedge_qty.is_finite()
        or confirmed_hedge_qty <= zero
        or not open_orders_snapshot_ok
        or open_orders is None
    ):
        return zero

    nominal = first_hedge_partial_tp_qty(
        filled_initial_hedge_qty,
        step=step,
    )

    if nominal <= zero:
        return zero

    reserved = zero
    seen = set()

    for mapped in order_map.values():
        if not isinstance(mapped, dict):
            continue

        if mapped.get("hedge_action") != "hedge_close_25":
            continue

        status = str(
            mapped.get("exchange_status") or ""
        ).upper()

        if status in (
            "FILLED",
            "CANCELLED",
            "CANCELED",
            "REJECTED",
            "DEACTIVATED",
        ):
            continue

        oid = str(mapped.get("order_id") or "").strip()

        if not oid:
            if status:
                return zero
            continue

        if oid in seen:
            continue

        seen.add(oid)

        matches = [
            row
            for row in open_orders
            if str(
                row.get("orderId")
                or row.get("order_id")
                or ""
            ) == oid
        ]

        if len(matches) != 1:
            return zero

        row = matches[0]

        exchange_status = str(
            row.get("orderStatus")
            or row.get("status")
            or ""
        ).lower()

        if exchange_status not in (
            "new",
            "untriggered",
            "triggered",
            "partiallyfilled",
            "active",
        ):
            return zero

        try:
            leaves = row.get("leavesQty")

            if leaves in (None, ""):
                leaves = row.get("leaves_qty")

            if leaves not in (None, ""):
                remaining = Decimal(str(leaves))
            else:
                raw_qty = row.get("qty")
                raw_cum = row.get("cumExecQty")

                if raw_qty in (None, ""):
                    return zero

                if (
                    exchange_status == "partiallyfilled"
                    and raw_cum in (None, "")
                ):
                    return zero

                remaining = (
                    Decimal(str(raw_qty))
                    - Decimal(str(raw_cum or "0"))
                )

            if not remaining.is_finite() or remaining < zero:
                return zero

        except (ValueError, ArithmeticError):
            return zero

        reserved += remaining

    if len(seen) >= 2:
        return zero

    available = max(zero, confirmed_hedge_qty - reserved)

    return round_qty(
        min(nominal, available),
        step=step,
    )



def _pending_hedge_open_qty_for_side(
    snap: LiveExchangeSnapshot,
    *,
    order_map: dict[str, Any],
    hedge_open_side: str,
) -> Decimal:
    pending = Decimal("0")
    mapped_ids = {str(v.get("order_id") or "") for v in (order_map or {}).values() if isinstance(v, dict)}
    mapped_links = {str(v.get("order_link_id") or "") for v in (order_map or {}).values() if isinstance(v, dict)}
    want_side = str(hedge_open_side or "Sell")
    for row in snap.open_orders or []:
        oid = str(row.get("orderId") or row.get("order_id") or "")
        link = str(row.get("orderLinkId") or row.get("order_link_id") or "")
        if oid and oid not in mapped_ids and link not in mapped_links:
            continue
        side = str(row.get("side") or "")
        if side != want_side:
            continue
        if row.get("reduceOnly") in (True, "true", "True", 1):
            continue
        if str(row.get("orderStatus") or row.get("status") or "").lower() in ("filled", "cancelled", "rejected"):
            continue
        qty = Decimal(str(row.get("qty") or row.get("leavesQty") or row.get("leaves_qty") or "0"))
        pending += qty
    return pending


def _pending_hedge_open_qty(snap: LiveExchangeSnapshot, *, order_map: dict[str, Any]) -> Decimal:
    return _pending_hedge_open_qty_for_side(snap, order_map=order_map, hedge_open_side="Sell")


def net_initial_hedge_open_qty(
    *,
    long_qty: Decimal,
    short_qty: Decimal,
    snap: LiveExchangeSnapshot | None = None,
    order_map: dict[str, Any] | None = None,
    step: Decimal | None = None,
    primary_side: str = "long",
) -> dict[str, Any]:
    """Target 50% of confirmed primary minus filled hedge leg and pending hedge opening orders."""
    side = str(primary_side or "long").strip().lower()
    st = step or (qty_step(snap.symbol) if snap else None)
    if side == "short":
        if short_qty <= 0:
            return {
                "ok": False,
                "qty": Decimal("0"),
                "error": "no_confirmed_short",
                "target": Decimal("0"),
                "covered": Decimal("0"),
            }
        target = initial_hedge_qty(short_qty, step=st)
        pending = (
            _pending_hedge_open_qty_for_side(snap, order_map=order_map or {}, hedge_open_side="Buy")
            if snap
            else Decimal("0")
        )
        covered = long_qty + pending
        need = target - covered
        rule = "0.5*confirmed_short-long-pending_open"
    else:
        if long_qty <= 0:
            return {
                "ok": False,
                "qty": Decimal("0"),
                "error": "no_confirmed_long",
                "target": Decimal("0"),
                "covered": Decimal("0"),
            }
        target = initial_hedge_qty(long_qty, step=st)
        pending = _pending_hedge_open_qty(snap, order_map=order_map or {}) if snap else Decimal("0")
        covered = short_qty + pending
        need = target - covered
        rule = "0.5*confirmed_long-short-pending_open"
    if need <= 0:
        return {
            "ok": False,
            "qty": Decimal("0"),
            "error": "hedge_target_satisfied",
            "target": target,
            "covered": covered,
            "pending_open": pending,
        }
    need = round_qty(need, step=st)
    if need <= 0:
        return {
            "ok": False,
            "qty": Decimal("0"),
            "error": "below_qty_step",
            "target": target,
            "covered": covered,
            "blockers": ["MIN_QTY"],
        }
    return {
        "ok": True,
        "qty": need,
        "rule": rule,
        "target": target,
        "covered": covered,
        "pending_open": pending,
    }


def hedge_trigger_crossed_block(
    *,
    trigger_price: Decimal,
    trigger_direction: str,
    last_price: Decimal | None,
    mark_price: Decimal | None,
) -> dict[str, Any] | None:
    if trigger_already_crossed(
        trigger_price=trigger_price,
        trigger_direction=trigger_direction,
        mark_price=mark_price,
        last_price=last_price,
        trigger_by="LastPrice",
    ):
        return {
            "ok": False,
            "blocked": True,
            "error": HEDGE_TRIGGER_ALREADY_CROSSED,
            "state": HEDGE_TRIGGER_ALREADY_CROSSED,
            "safety": "no automatic market fallback",
        }
    return None


def persist_lifecycle(session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> None:
    session_doc["hedge_lifecycle_p1hfg"] = lifecycle


def transition_hedge_from_submit(
    lifecycle: dict[str, Any],
    *,
    submit_ok: bool,
    confirm: dict[str, Any] | None,
    unknown: bool = False,
    rejected: bool = False,
    trigger_crossed: bool = False,
) -> None:
    if trigger_crossed:
        lifecycle["hedge_state"] = HEDGE_TRIGGER_ALREADY_CROSSED
        return
    if (confirm or {}).get("conditional_confirmed") and submit_ok:
        lifecycle["hedge_state"] = HEDGE_PENDING_TRIGGER
        lifecycle["blockers"] = []
        return
    if unknown:
        lifecycle["hedge_state"] = HEDGE_UNKNOWN
        return
    if rejected or not submit_ok:
        lifecycle["hedge_state"] = HEDGE_REJECTED
        return
    status = str((confirm or {}).get("status") or (confirm or {}).get("order_status") or "").lower()
    if status in ("filled", "partiallyfilled"):
        lifecycle["hedge_state"] = HEDGE_PARTIALLY_FILLED if status == "partiallyfilled" else HEDGE_FILLED
    else:
        lifecycle["hedge_state"] = HEDGE_PENDING_TRIGGER


def lifecycle_panel_snapshot(lifecycle: dict[str, Any], *, gate: dict[str, Any]) -> dict[str, Any]:
    return {
        "hedge_state": lifecycle.get("hedge_state"),
        "tp_state": lifecycle.get("tp_state"),
        "first_tp_done": bool(lifecycle.get("first_tp_done")),
        "hedge_cum_filled_qty": lifecycle.get("hedge_cum_filled_qty"),
        "tp_submitted_qty": lifecycle.get("tp_submitted_qty"),
        "close_rest_state": lifecycle.get("close_rest_state"),
        "rehedge_state": lifecycle.get("rehedge_state"),
        "rehedge_submitted_qty": lifecycle.get("rehedge_submitted_qty"),
        "rehedge_qty_amend_state": lifecycle.get("rehedge_qty_amend_state"),
        "blockers": list(lifecycle.get("blockers") or []),
        "gate": gate,
        "critical": lifecycle.get("critical"),
    }