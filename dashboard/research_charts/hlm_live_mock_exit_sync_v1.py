"""Apply E4 dynamic exit sync to MockExchangeBook (mock-only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop
from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from .hlm_live_mock_exchange_adapter_v1 import MockExchangeBook
from .hlm_position_model_v1 import HlmPositionSnapshot
from .hlm_setup_ledger_v1 import HlmAccountingState


def exit_legs_meta_from_book(book: MockExchangeBook) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for leg, row in (book.trading_stops or {}).items():
        if row.get("status") == "Active":
            out[leg] = {
                "order_id": row.get("leg_id"),
                "order_link_id": row.get("order_link_id"),
                "confirmed_price": row.get("price"),
                "sync_status": "New",
                "ws_confirmed": True,
            }
    return out


def sync_dynamic_exits_to_mock_book(
    *,
    book: MockExchangeBook,
    symbol: str,
    setup_id: str,
    accounting: HlmAccountingState,
    existing_legs: dict[str, Any] | None,
    manual_drag_leg: str | None = None,
    manual_drag_price: Decimal | None = None,
    exit_levels: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Plan DL-007 exits and place/cancel trading stops on mock book."""
    sync = plan_dynamic_be_exit_sync(
        symbol=symbol,
        setup_id=setup_id,
        accounting=accounting,
        position_snapshot=None,
        calculated_at="mock",
        exit_levels=exit_levels or {},
        existing_legs=existing_legs or {},
        manual_drag_leg=manual_drag_leg,
        manual_drag_price=manual_drag_price,
    )
    applied: dict[str, Any] = {
        "sync_plan": sync,
        "legs": {},
        "mock_write_count": book.mock_write_count,
        "actual_exchange_writes": 0,
    }
    if sync.get("status") not in ("PREPARED", "PREPARED_DL006_FULL_CLOSE"):
        applied["ok"] = False
        applied["reason"] = sync.get("reason") or sync.get("status")
        return applied

    if accounting.short_qty <= 0:
        stop_row = book.trading_stops.get("short_sl")
        if stop_row and stop_row.get("status") == "Active":
            book.cancel_trading_stop("short_sl")

    targets: dict[str, Decimal | None] = {
        "long_tp": Decimal(str(sync["long_tp_price"])) if sync.get("long_tp_price") else None,
        "short_sl": Decimal(str(sync["short_sl_price"])) if sync.get("short_sl_price") else None,
    }
    if manual_drag_leg in targets and manual_drag_price is not None:
        targets[manual_drag_leg] = manual_drag_price
    if exit_levels and exit_levels.get("long_tp_price"):
        targets["long_tp"] = Decimal(str(exit_levels["long_tp_price"]))
    if exit_levels and exit_levels.get("short_sl_price"):
        targets["short_sl"] = Decimal(str(exit_levels["short_sl_price"]))

    phase_initial = str((exit_levels or {}).get("exit_phase") or "") == "initial"
    if phase_initial:
        targets["short_sl"] = None

    if accounting.long_qty > 0 and targets["long_tp"] is not None:
        row = _apply_exit_leg(
            book=book,
            leg="long_tp",
            setup_id=setup_id,
            symbol=symbol,
            target=targets["long_tp"],
            accounting=accounting,
        )
        applied["legs"]["long_tp"] = row

    if accounting.short_qty > 0 and targets["short_sl"] is not None:
        row = _apply_exit_leg(
            book=book,
            leg="short_sl",
            setup_id=setup_id,
            symbol=symbol,
            target=targets["short_sl"],
            accounting=accounting,
        )
        applied["legs"]["short_sl"] = row
    elif accounting.short_qty <= 0:
        applied["legs"]["short_sl"] = {"ok": True, "skipped": "no_short_position"}

    applied["ok"] = True
    applied["dl007"] = sync.get("approved_decisions", {}).get("DL-007") or sync.get("long_tp_price")
    applied["mock_write_count"] = book.mock_write_count
    return applied


def _apply_exit_leg(
    *,
    book: MockExchangeBook,
    leg: str,
    setup_id: str,
    symbol: str,
    target: Decimal,
    accounting: HlmAccountingState,
) -> dict[str, Any]:
    prev = book.trading_stops.get(leg) or {}
    prev_px = prev.get("price")
    if prev.get("status") == "Active" and prev_px == format(target, "f"):
        return {"ok": True, "unchanged": True, "leg_id": prev.get("leg_id"), "price": prev_px}
    if prev.get("status") == "Active":
        cancel = book.cancel_trading_stop(leg)
        if not cancel.get("ok"):
            return {"ok": False, "error": cancel.get("error"), "phase": "cancel"}
    if leg == "long_tp":
        prep = build_e1_full_long_tp_trading_stop(symbol=symbol, setup_id=setup_id, take_profit=target)
    else:
        prep = build_e2_full_short_sl_trading_stop(
            symbol=symbol,
            setup_id=setup_id,
            short_qty=accounting.short_qty,
            stop_loss=target,
        )
    if not prep.get("ok"):
        return {"ok": False, "error": prep.get("error"), "prepare": prep}
    placed = book.place_trading_stop(leg, prep)
    placed["confirmed_price"] = format(target, "f")
    return placed


def execute_exit_drag_on_book(
    *,
    book: MockExchangeBook,
    leg: str,
    symbol: str,
    setup_id: str,
    target_price: Decimal,
    long_qty: Decimal,
    short_qty: Decimal,
) -> dict[str, Any]:
    """Manual exit drag — cancel prior mock trading stop, set new price."""
    from .hlm_live_exit_cr_mock_v1 import prepare_exit_drag_mock

    existing = (book.trading_stops.get(leg) or {}).get("leg_id")
    plan = prepare_exit_drag_mock(
        leg=leg,
        symbol=symbol,
        setup_id=setup_id,
        long_qty=long_qty,
        short_qty=short_qty,
        target_price=target_price,
        existing_order_id=existing,
    )
    if leg == "short_sl" and short_qty <= 0:
        return {"ok": False, "blocked": True, "reason": "no_short_position", "plan": plan}
    prev = book.trading_stops.get(leg) or {}
    if prev.get("status") == "Active":
        cancel = book.cancel_trading_stop(leg)
        if not cancel.get("ok") and cancel.get("error") != "unknown_leg":
            return {"ok": False, "error": cancel.get("error"), "plan": plan}
    if leg == "long_tp":
        prep = build_e1_full_long_tp_trading_stop(symbol=symbol, setup_id=setup_id, take_profit=target_price)
    else:
        prep = build_e2_full_short_sl_trading_stop(
            symbol=symbol, setup_id=setup_id, short_qty=short_qty, stop_loss=target_price
        )
    if not prep.get("ok"):
        return {"ok": False, "plan": plan, "replace_error": prep.get("error")}
    row = book.place_trading_stop(leg, prep)
    return {
        "ok": True,
        "cancel_replace_plan": plan,
        "replacement": row,
        "manual_price": format(target_price, "f"),
        "mock_write_count": book.mock_write_count,
        "actual_exchange_writes": 0,
    }