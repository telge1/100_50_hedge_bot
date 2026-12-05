"""Persist resolved partial TP order id into order_map (same contract as hedge bind)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_PARTIAL_TP


def fetch_open_order_rows(executor: Any | None, *, symbol: str) -> list[dict[str, Any]]:
    if executor is None:
        return []
    try:
        rec = executor.reconcile_positions(symbol=symbol)
    except Exception:
        rec = None
    try:
        om = executor._om_or_load()
        return list(om.fetch_open_orders(symbol.upper(), category="linear") or [])
    except Exception:
        return []


def bind_partial_tp_after_create(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    live_line_ref: str,
    line: dict[str, Any],
    expected_qty: Decimal,
    expected_trigger: Decimal,
    executor: Any | None,
    symbol: str,
    open_orders_before: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from .hlm_live_partial_tp_order_resolve_v1 import resolve_new_partial_tp_order

    sym = symbol.upper()
    before = list(open_orders_before or [])
    if not before and executor is not None:
        before = fetch_open_order_rows(executor, symbol=sym)
    after = fetch_open_order_rows(executor, symbol=sym)
    resolved = resolve_new_partial_tp_order(
        symbol=sym,
        open_orders_before=before,
        open_orders_after=after,
        expected_qty=expected_qty,
        expected_trigger=expected_trigger,
    )
    if not resolved.get("ok"):
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc.setdefault("blockers", []).append(str(resolved.get("reason") or "partial_tp_order_unresolved"))
        session_doc["hedge_lifecycle_p1hfg"] = lc
        return {**resolved, "bound": False}

    gen = int(session_doc.get("entry_order_link_generation") or 1)
    oid = str(resolved["order_id"])
    omap = dict(session_doc.get("order_map") or {})
    omap[live_line_ref] = {
        "order_id": oid,
        "order_link_id": resolved.get("order_link_id"),
        "confirmed_trigger_price": resolved.get("trigger_price"),
        "hedge_action": str(line.get("hedge_action") or "hedge_close_25"),
        "drawing_id": str(line.get("sim_drawing_id") or ""),
        "generation": gen,
        "chart_kind": KIND_HEDGE_CLOSE_PARTIAL_TP,
        "partial_tp_qty": resolved.get("qty"),
    }
    session_doc["order_map"] = omap
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    lc["tp_order_id"] = oid
    if resolved.get("order_link_id"):
        lc["tp_order_link_id"] = resolved["order_link_id"]
    lc.pop("partial_tp_order_unresolved", None)
    session_doc["hedge_lifecycle_p1hfg"] = lc
    if preview and line:
        line["exchange_order_id"] = oid
        line["exchange_trigger_price"] = resolved.get("trigger_price")
        line["trigger_price_exchange"] = resolved.get("trigger_price")
    return {**resolved, "bound": True, "live_line_ref": live_line_ref}