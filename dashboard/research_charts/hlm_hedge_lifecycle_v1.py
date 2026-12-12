"""P1HF-G — initial hedge open 50% + first partial TP state and quantity rules."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_targets_v1 import initial_hedge_qty, round_qty
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot, qty_step
from .hlm_live_trigger_guard_v1 import trigger_already_crossed

HEDGE_PREPARED = "HEDGE_PREPARED"
HEDGE_SUBMITTING = "HEDGE_SUBMITTING"
HEDGE_PENDING_TRIGGER = "HEDGE_PENDING_TRIGGER"
HEDGE_PARTIALLY_FILLED = "HEDGE_PARTIALLY_FILLED"
HEDGE_FILLED = "HEDGE_FILLED"
HEDGE_REJECTED = "HEDGE_REJECTED"
HEDGE_UNKNOWN = "HEDGE_UNKNOWN"
HEDGE_TRIGGER_ALREADY_CROSSED = "HEDGE_TRIGGER_ALREADY_CROSSED"

TP_PREPARED = "TP_PREPARED"
TP_SUBMITTING = "TP_SUBMITTING"
TP_ACTIVE = "TP_ACTIVE"
TP_PARTIALLY_FILLED = "TP_PARTIALLY_FILLED"
TP_FILLED = "TP_FILLED"
TP_REJECTED = "TP_REJECTED"
TP_UNKNOWN = "TP_UNKNOWN"

CLOSE_REST_SUBMITTING = "CLOSE_REST_SUBMITTING"
CLOSE_REST_ACTIVE = "CLOSE_REST_ACTIVE"
CLOSE_REST_FILLED = "CLOSE_REST_FILLED"
CLOSE_REST_CANCELLED = "CLOSE_REST_CANCELLED"
CLOSE_REST_REJECTED = "CLOSE_REST_REJECTED"
CLOSE_REST_UNKNOWN = "CLOSE_REST_UNKNOWN"
CLOSE_REST_TRIGGER_ALREADY_CROSSED = "CLOSE_REST_TRIGGER_ALREADY_CROSSED"

REHEDGE_SUBMITTING = "REHEDGE_SUBMITTING"
REHEDGE_ACTIVE = "REHEDGE_ACTIVE"
REHEDGE_FILLED = "REHEDGE_FILLED"
REHEDGE_REJECTED = "REHEDGE_REJECTED"
REHEDGE_UNKNOWN = "REHEDGE_UNKNOWN"
REHEDGE_TRIGGER_ALREADY_CROSSED = "REHEDGE_TRIGGER_ALREADY_CROSSED"
REHEDGE_QTY_AMEND_SUBMITTING = "REHEDGE_QTY_AMEND_SUBMITTING"
REHEDGE_QTY_AMEND_CONFIRMED = "REHEDGE_QTY_AMEND_CONFIRMED"
REHEDGE_QTY_AMEND_UNKNOWN = "REHEDGE_QTY_AMEND_UNKNOWN"

TERMINAL_HEDGE = frozenset({HEDGE_FILLED, HEDGE_REJECTED, HEDGE_TRIGGER_ALREADY_CROSSED})
TERMINAL_TP = frozenset({TP_FILLED, TP_REJECTED})
TERMINAL_CLOSE_REST = frozenset(
    {CLOSE_REST_FILLED, CLOSE_REST_CANCELLED, CLOSE_REST_REJECTED}
)
# CLOSE_REST_TRIGGER_ALREADY_CROSSED: deferred (re-evaluated each tick), not terminal submission.


def first_hedge_partial_tp_qty(filled_hedge_qty: Decimal, *, step: Decimal | None) -> Decimal:
    """First partial TP = 50% of cumulative initial hedge fill (P1HF-G scope)."""
    if filled_hedge_qty <= 0:
        return Decimal("0")
    return round_qty(filled_hedge_qty * Decimal("0.5"), step=step)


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


def default_lifecycle_doc() -> dict[str, Any]:
    return {
        "schema": "p1hfg_v1",
        "hedge_state": HEDGE_PREPARED,
        "tp_state": None,
        "hedge_cum_filled_qty": "0",
        "tp_submitted_qty": None,
        "first_tp_done": False,
        "close_rest_state": None,
        "close_rest_done": False,
        "rehedge_state": None,
        "rehedge_qty_amend_state": None,
        "rehedge_cycle_gen": 0,
        "blockers": [],
        "timing": {},
    }


def merge_lifecycle(session_doc: dict[str, Any] | None) -> dict[str, Any]:
    base = default_lifecycle_doc()
    cur = (session_doc or {}).get("hedge_lifecycle_p1hfg")
    if isinstance(cur, dict):
        base.update(
            {
                k: v
                for k, v in cur.items()
                if k in base
                or k
                in (
                    "hedge_order_id",
                    "tp_ack",
                    "critical",
                    "close_rest_order_id",
                    "confirmed_hedge_entry_price",
                    "confirmed_hedge_entry_order_id",
                    "confirmed_hedge_entry_price_source",
                    "confirmed_hedge_entry_trade_generation",
                    "confirmed_hedge_entry_live_setup_id",
                    "confirmed_hedge_entry_exec_qty",
                    "confirmed_hedge_entry_final",
                    "close_rest_manual_trigger",
                    "close_rest_submitted_trigger",
                    "rehedge_order_id",
                    "rehedge_submitted_qty",
                    "rehedge_submitted_trigger",
                    "rehedge_manual_trigger",
                    "rehedge_qty_amend_state",
                    "rehedge_cycle_gen",
                    "last_filled_tp_order_id",
                    "close_rest_superseded_by_partial_tp",
                    "close_rest_superseded_by_rehedge",
                    "close_rest_cancel_pending",
                    "partial_tp_clear_pending",
                    "exit_coord_blockers",
                    "opening_writes_blocked",
                )
            }
        )
    return base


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