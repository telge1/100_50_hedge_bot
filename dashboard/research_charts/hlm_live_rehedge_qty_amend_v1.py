"""Automatic Re-Hedge native qty amend (same orderId, trigger unchanged)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from .hlm_hedge_lifecycle_v1 import (
    REHEDGE_ACTIVE,
    REHEDGE_QTY_AMEND_SUBMITTING,
    REHEDGE_QTY_AMEND_UNKNOWN,
    REHEDGE_QTY_AMEND_CONFIRMED,
    REHEDGE_UNKNOWN,
    merge_lifecycle,
    persist_lifecycle,
)
from .hlm_live_rehedge_gate_v1 import rehedge_execution_enabled
from .hlm_live_rehedge_qty_v1 import required_rehedge_qty
from .hlm_live_rehedge_validation_v1 import find_rehedge_preview_line


def process_rehedge_qty_amend_v1(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    accounting: Any | None,
    executor: Any | None,
    submit_qty_amend_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    open_orders: list[dict[str, Any]] | None = None,
    force_after_close_rest: bool = False,
) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    if not rehedge_execution_enabled() or not hedge_execution_writes_allowed():
        out["reason"] = "rehedge_execution_gate_off"
        return out

    lifecycle = merge_lifecycle(session_doc)
    state = str(lifecycle.get("rehedge_state") or "")
    if state not in (REHEDGE_ACTIVE, REHEDGE_QTY_AMEND_UNKNOWN) and not lifecycle.get("rehedge_order_id"):
        out["reason"] = "no_active_rehedge"
        return out
    if state == REHEDGE_QTY_AMEND_SUBMITTING:
        out["reason"] = "rehedge_qty_amend_inflight"
        return out
    if state == REHEDGE_UNKNOWN:
        out["reason"] = "rehedge_unknown_no_auto_retry"
        return out

    if session_doc.get("rehedge_qty_amend_locked"):
        out["reason"] = "rehedge_qty_amend_locked"
        return out
    if session_doc.get("rehedge_price_amend_inflight"):
        out["reason"] = "rehedge_price_amend_inflight"
        return out

    from .hlm_direction_config_v1 import primary_side_from_preview

    long_qty = Decimal(str(getattr(accounting, "long_qty", None) if accounting else 0))
    short_qty = Decimal(str(getattr(accounting, "short_qty", None) if accounting else 0))
    primary = primary_side_from_preview({**(session_doc or {}), **(preview or {})})
    if primary == "short":
        if short_qty <= 0:
            out["reason"] = "no_short_for_rehedge_qty"
            return out
    elif long_qty <= 0:
        out["reason"] = "no_long_for_rehedge_qty"
        return out

    rh_line = find_rehedge_preview_line(preview)
    if not rh_line:
        out["reason"] = "missing_rehedge_line"
        return out
    ref = str(rh_line.get("live_line_ref") or "")
    mapped = dict((session_doc.get("order_map") or {}).get(ref) or {})
    oid = str(mapped.get("order_id") or lifecycle.get("rehedge_order_id") or "")
    if not oid:
        out["reason"] = "missing_rehedge_order_id"
        return out

    plan = required_rehedge_qty(
        symbol=symbol,
        long_qty=long_qty,
        short_qty=short_qty,
        order_map=session_doc.get("order_map") or {},
        open_orders=open_orders,
        exclude_rehedge_order_id=oid,
        primary_side=primary,
    )
    if not plan.get("ok"):
        out["reason"] = plan.get("error") or "rehedge_qty_not_needed"
        return out

    want_qty = plan["qty"]
    if force_after_close_rest and plan.get("target") is not None:
        want_qty = Decimal(str(plan["target"]))
    cur_qty = Decimal(str(mapped.get("rehedge_qty") or lifecycle.get("rehedge_submitted_qty") or "0"))
    if cur_qty == want_qty and not force_after_close_rest:
        out["reason"] = "rehedge_qty_already_target"
        return out

    if submit_qty_amend_fn is None:
        out["reason"] = "missing_submit_fn"
        return out

    long_qty = Decimal(str(getattr(accounting, "long_qty", None) if accounting else 0))
    short_qty = Decimal(str(getattr(accounting, "short_qty", None) if accounting else 0))
    from .hlm_trade_coordinator_v1 import (
        ACTION_REHEDGE_QTY_AMEND,
        finalize_pending_intent_from_submit_out,
        pending_intent_action_id,
        require_coordinator_write_authorization,
    )

    gate = require_coordinator_write_authorization(
        session_doc=session_doc,
        symbol=symbol.upper(),
        live_setup_id=str(session_doc.get("live_setup_id") or ""),
        action=ACTION_REHEDGE_QTY_AMEND,
        accounting_long=long_qty,
        accounting_short=short_qty,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders is not None,
        preview=preview,
        source_path="rehedge_qty_amend",
    )
    if not gate.get("authorized"):
        out["reason"] = gate.get("reason") or "coordinator_denied"
        out["trade_coordinator_enforcement"] = gate
        try:
            from .hlm_productive_component_obs_v1 import obs_rehedge_qty_amend

            obs_rehedge_qty_amend(
                symbol=symbol.upper(),
                live_setup_id=str(session_doc.get("live_setup_id") or ""),
                trade_generation=session_doc.get("trade_generation"),
                decision="denied",
                reason=out["reason"],
                live_line_ref=ref or None,
                qty_plan=plan,
                prior_qty=format(cur_qty, "f"),
                wanted_qty=format(want_qty, "f"),
            )
        except Exception:
            pass
        return out

    session_doc["rehedge_qty_amend_locked"] = True
    lifecycle["rehedge_qty_amend_state"] = REHEDGE_QTY_AMEND_SUBMITTING
    persist_lifecycle(session_doc, lifecycle)
    amend_out = submit_qty_amend_fn(
        {
            "symbol": symbol.upper(),
            "order_id": oid,
            "qty": format(want_qty, "f"),
            "order_link_id": mapped.get("order_link_id"),
            "live_line_ref": ref,
        }
    )
    finalize_pending_intent_from_submit_out(
        session_doc=session_doc,
        symbol=symbol.upper(),
        live_setup_id=str(session_doc.get("live_setup_id") or ""),
        action=ACTION_REHEDGE_QTY_AMEND,
        submit_out=amend_out if isinstance(amend_out, dict) else None,
        action_id=pending_intent_action_id(session_doc, ACTION_REHEDGE_QTY_AMEND),
    )
    session_doc.pop("rehedge_qty_amend_locked", None)
    writes = int(amend_out.get("actual_exchange_writes") or 0)
    lifecycle = merge_lifecycle(session_doc)

    if amend_out.get("ok") and (amend_out.get("confirm") or {}).get("confirmed"):
        lifecycle["rehedge_qty_amend_state"] = REHEDGE_QTY_AMEND_CONFIRMED
        lifecycle["rehedge_submitted_qty"] = format(want_qty, "f")
        mapped["rehedge_qty"] = format(want_qty, "f")
        omap = dict(session_doc.get("order_map") or {})
        omap[ref] = mapped
        session_doc["order_map"] = omap
    elif amend_out.get("exchange_status_unknown") or amend_out.get("needs_reconcile"):
        lifecycle["rehedge_qty_amend_state"] = REHEDGE_QTY_AMEND_UNKNOWN
    else:
        lifecycle["rehedge_qty_amend_state"] = REHEDGE_QTY_AMEND_UNKNOWN

    persist_lifecycle(session_doc, lifecycle)
    try:
        from .hlm_productive_component_obs_v1 import obs_rehedge_qty_amend

        obs_rehedge_qty_amend(
            symbol=symbol.upper(),
            live_setup_id=str(session_doc.get("live_setup_id") or ""),
            trade_generation=session_doc.get("trade_generation"),
            decision="amended" if amend_out.get("ok") else "failed",
            reason=None if amend_out.get("ok") else str(amend_out.get("error") or "amend_failed"),
            live_line_ref=ref or None,
            qty_plan=plan,
            prior_qty=format(cur_qty, "f"),
            wanted_qty=format(want_qty, "f"),
            actual_exchange_writes=writes,
            order_id=oid,
        )
    except Exception:
        pass
    return {
        "ok": bool(amend_out.get("ok")),
        "skipped": False,
        "actual_exchange_writes": writes,
        "rehedge_qty_amend": amend_out,
        "wanted_qty": format(want_qty, "f"),
        "prior_qty": format(cur_qty, "f"),
    }