"""P11E — Initial long TP lifecycle helpers (mock book only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_phase_v1 import exit_levels_payload_for_sync, worker_fills_arm_dynamic
from .hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop
from .hlm_live_execution_store_v1 import new_exec_id, new_order_id
from .hlm_live_mock_exchange_adapter_v1 import MockExchangeBook
from .hlm_order_ownership_v1 import setup_order_link_id


def flatten_open_short_remainder(book: MockExchangeBook, *, price: Decimal | None = None) -> Decimal:
    """DL-007 mock — close leftover short when initial long TP completes the setup."""
    from .hlm_exit_remainder_apply_v1 import apply_dl007_remainder_on_mock_book
    from .hlm_exit_decisions_v1 import plan_dl007_remainder_close

    if book.short_qty <= 0:
        return Decimal("0")
    qty = book.short_qty
    plan = plan_dl007_remainder_close(
        symbol=book.symbol.upper(),
        setup_id=book.base_setup_id,
        closed_leg="long_tp",
        remaining_leg="short",
        remaining_qty=book.short_qty,
        last_fill_action="long_tp",
        ws_confirmed_final=True,
    )
    apply_dl007_remainder_on_mock_book(book, plan, price=price)
    return qty


def cancel_open_hedge_orders(book: MockExchangeBook) -> list[str]:
    cancelled: list[str] = []
    for oid, row in list(book.orders.items()):
        act = str(row.get("hedge_action") or "")
        if act in ("main_long_open", ""):
            continue
        if row.get("status") in ("New", "Created", "PartiallyFilled", "Canceling"):
            book.cancel(str(oid))
            cancelled.append(str(oid))
    return cancelled


def reduce_long_to_zero(book: MockExchangeBook, *, qty: Decimal, price: Decimal) -> None:
    book._reduce_long(qty, price)


def ws_long_tp_fill_payload(
    *,
    book: MockExchangeBook,
    setup_id: str,
    qty: Decimal,
    price: Decimal,
) -> tuple[dict[str, Any], dict[str, Any]]:
    link = setup_order_link_id(setup_id.replace("-live", ""), "long-tp")
    oid = new_order_id()
    eid = new_exec_id()
    fast = {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": book.symbol.upper(),
                "execId": eid,
                "orderId": oid,
                "orderLinkId": link,
                "side": "Sell",
                "execQty": format(qty, "f"),
                "execPrice": format(price, "f"),
                "execType": "Trade",
                "execTime": "1700000001000",
            }
        ],
    }
    full = {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": book.symbol.upper(),
                "execId": eid,
                "orderId": oid,
                "orderLinkId": link,
                "side": "Sell",
                "execQty": format(qty, "f"),
                "execPrice": format(price, "f"),
                "execType": "Trade",
                "execTime": "1700000001000",
                "positionIdx": 1,
                "execFee": "0.01",
                "feeCurrency": "USDT",
            }
        ],
    }
    return fast, full


def exit_levels_for_mock_session(session: Any) -> dict[str, Any]:
    strat = dict(session.preview.get("strategy") or {})
    state = None
    try:
        from .hlm_exit_state_v1 import load_exit_state

        state = load_exit_state(session.base_setup_id, symbol=session.symbol)
    except Exception:
        state = None
    if state is None and strat.get("initial_long_tp_price") and not session.dynamic_exits_armed:
        return {
            "exit_phase": "initial",
            "long_tp_price": str(strat.get("initial_long_tp_price")),
            "short_sl_price": None,
        }
    if session.dynamic_exits_armed and state:
        from .hlm_exit_phase_v1 import arm_dynamic_exits

        state = arm_dynamic_exits(state) if not state.dynamic_exits_armed else state
    elif session.dynamic_exits_armed and not state:
        pass
    elif not session.dynamic_exits_armed and state and state.dynamic_exits_armed:
        session.dynamic_exits_armed = True
    if session.dynamic_exits_armed:
        strat = {**strat, "exit_phase": "dynamic"}
    overrides = dict(session.manual_exit_overrides)
    mapped = {}
    if overrides.get("long_tp"):
        mapped["long_tp"] = overrides["long_tp"]
    if overrides.get("short_sl"):
        mapped["short_sl"] = overrides["short_sl"]
    return exit_levels_payload_for_sync(
        state=state,
        strategy=strat,
        manual_overrides=mapped,
        dynamic_armed=bool(session.dynamic_exits_armed),
    )


def should_arm_dynamic(session: Any, fills: list[Any]) -> bool:
    if session.dynamic_exits_armed:
        return False
    return worker_fills_arm_dynamic(fills)