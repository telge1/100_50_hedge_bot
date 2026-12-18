"""REAL Close Rest — operator drag release (deferred submit or native amend)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_CANCELLED,
    CLOSE_REST_FILLED,
    CLOSE_REST_REJECTED,
    CLOSE_REST_TRIGGER_ALREADY_CROSSED,
    CLOSE_REST_UNKNOWN,
    merge_lifecycle,
    persist_lifecycle,
)
from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP
from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from .hlm_live_close_rest_projection_v1 import build_close_rest_visibility


def _terminal_close_rest(lifecycle: dict[str, Any]) -> bool:
    if lifecycle.get("close_rest_done"):
        return True
    st = str(lifecycle.get("close_rest_state") or "")
    return st in (CLOSE_REST_FILLED, CLOSE_REST_CANCELLED, CLOSE_REST_REJECTED)


def execute_close_rest_operator_drag_release(
    *,
    symbol: str,
    live_setup_id: str,
    new_trigger_raw: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None = None,
    accounting: Any | None = None,
    executor: Any | None = None,
    submit_close_rest_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Commit manual trigger; submit if placeable else retain deferred line at requested price."""
    sym = symbol.upper()
    lifecycle = merge_lifecycle(session_doc)
    if _terminal_close_rest(lifecycle):
        return {
            "ok": False,
            "blocked": True,
            "reason": "close_rest_terminal",
            "chart_rollback": True,
            "actual_exchange_writes": 0,
        }
    st = str(lifecycle.get("close_rest_state") or "")
    if st == CLOSE_REST_UNKNOWN:
        return {
            "ok": False,
            "blocked": True,
            "reason": "close_rest_unknown_reconcile_required",
            "needs_reconcile": True,
            "chart_rollback": True,
            "actual_exchange_writes": 0,
        }
    if session_doc.get("close_rest_create_locked"):
        return {
            "ok": False,
            "blocked": True,
            "reason": "close_rest_create_inflight",
            "chart_rollback": True,
            "actual_exchange_writes": 0,
        }
    vis0 = build_close_rest_visibility(session_doc=session_doc, symbol=sym)
    if not vis0.get("partial_tp_ready"):
        return {
            "ok": False,
            "blocked": True,
            "reason": "partial_tp_fill_not_confirmed",
            "chart_rollback": True,
            "actual_exchange_writes": 0,
        }
    try:
        rounded = format_trade_price(sym, round_trade_price(sym, Decimal(str(new_trigger_raw))))
    except (InvalidOperation, ValueError, TypeError):
        return {
            "ok": False,
            "blocked": True,
            "reason": "invalid_trigger_price",
            "chart_rollback": True,
            "actual_exchange_writes": 0,
        }

    ref = CLOSE_REST_AUTO_LINE_REF
    omap = dict(session_doc.get("order_map") or {})
    mapped = dict(omap.get(ref) or {})
    oid = str(mapped.get("order_id") or lifecycle.get("close_rest_order_id") or "").strip()

    lifecycle["close_rest_manual_trigger"] = True
    lifecycle["close_rest_submitted_trigger"] = rounded
    lifecycle.pop("close_rest_deferred_abort_reason", None)
    blockers = lifecycle.get("blockers")
    if isinstance(blockers, list):
        lifecycle["blockers"] = [b for b in blockers if b != CLOSE_REST_TRIGGER_ALREADY_CROSSED]
    session_doc.pop("close_rest_deferred_at_ms", None)
    persist_lifecycle(session_doc, lifecycle)

    if oid:
        return {
            "ok": False,
            "blocked": True,
            "reason": "close_rest_use_native_amend_path",
            "mapped_order_id": oid,
            "actual_exchange_writes": 0,
        }

    from .hlm_direction_config_v1 import is_short_primary_doc

    short_primary = is_short_primary_doc({**(session_doc or {}), **(preview or {})})
    rest_trig_dir = DIRECTION_DOWN if short_primary else DIRECTION_UP
    from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
    from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price

    prices = fetch_live_price_snapshot(sym)
    block = trigger_block_for_last_price(
        trigger_price=Decimal(rounded),
        trigger_direction=rest_trig_dir,
        trigger_by="LastPrice",
        prices=prices,
    )
    if block and str(block.get("error") or "") == "trigger_already_crossed":
        lifecycle["close_rest_state"] = CLOSE_REST_TRIGGER_ALREADY_CROSSED
        lifecycle["close_rest_done"] = False
        bl = lifecycle.setdefault("blockers", [])
        if CLOSE_REST_TRIGGER_ALREADY_CROSSED not in bl:
            bl.append(CLOSE_REST_TRIGGER_ALREADY_CROSSED)
        persist_lifecycle(session_doc, lifecycle)
        vis = build_close_rest_visibility(session_doc=session_doc, symbol=sym)
        return {
            "ok": True,
            "deferred": True,
            "manual_trigger": rounded,
            "reason": CLOSE_REST_TRIGGER_ALREADY_CROSSED,
            "new_trigger": rounded,
            "requested_trigger": rounded,
            "chart_rollback": False,
            "actual_exchange_writes": 0,
            "close_rest_visibility": vis,
        }

    if submit_close_rest_fn is None:
        return {
            "ok": False,
            "blocked": True,
            "reason": "missing_submit_fn",
            "chart_rollback": False,
            "requested_trigger": rounded,
            "actual_exchange_writes": 0,
        }

    from .hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    out = process_automatic_close_rest_v1(
        symbol=sym,
        live_setup_id=live_setup_id,
        session_doc=session_doc,
        accounting=accounting,
        executor=executor,
        submit_close_rest_fn=submit_close_rest_fn,
        partial_tp_fill_confirmed=True,
        preview=preview,
        last_price=prices.fresh_last_price() if prices else None,
    )
    out["requested_trigger"] = rounded
    out["manual_trigger"] = rounded
    out["chart_rollback"] = False
    if not out.get("ok") and out.get("deferred"):
        out["ok"] = True
    return out