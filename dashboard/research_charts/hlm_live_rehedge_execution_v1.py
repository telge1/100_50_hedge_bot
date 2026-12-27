"""Automatic Re-Hedge V1 — create with partial TP (gated)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from .hlm_hedge_lifecycle_v1 import (
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    REHEDGE_REJECTED,
    REHEDGE_SUBMITTING,
    REHEDGE_TRIGGER_ALREADY_CROSSED,
    REHEDGE_UNKNOWN,
    TP_ACTIVE,
    TP_FILLED,
    merge_lifecycle,
    persist_lifecycle,
)
from .hlm_hedge_schema_v1 import DIRECTION_DOWN
from .hlm_live_rehedge_gate_v1 import rehedge_execution_enabled
from .hlm_live_rehedge_prepare_v1 import prepare_automatic_rehedge
from .hlm_live_rehedge_qty_v1 import initial_rehedge_qty
from .hlm_live_rehedge_validation_v1 import find_rehedge_preview_line, validate_rehedge_line_placement
from .hlm_hedge_execution_scope_v1 import hedge_scope_allows_automatic_rehedge


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    return Decimal(str(val))


def _hedge_fill_confirmed(lifecycle: dict[str, Any], hedge_leg_qty: Decimal) -> bool:
    if _dec(lifecycle.get("hedge_cum_filled_qty")) > 0:
        return True
    if hedge_leg_qty > 0 and str(lifecycle.get("hedge_state") or "") in (
        "HEDGE_FILLED",
        "HEDGE_PARTIALLY_FILLED",
        "HEDGE_PENDING_TRIGGER",
    ):
        return True
    return False


def process_automatic_rehedge_v1(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    accounting: Any | None,
    executor: Any | None,
    submit_rehedge_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    last_price: Decimal | None = None,
    mark_price: Decimal | None = None,
    chart_session: Any | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    if not rehedge_execution_enabled() or not hedge_execution_writes_allowed():
        out["reason"] = "rehedge_execution_gate_off"
        return out
    if not hedge_scope_allows_automatic_rehedge():
        out["reason"] = "rehedge_scope_blocked"
        return out

    lifecycle = merge_lifecycle(session_doc)
    rehedge_state_before = str(lifecycle.get("rehedge_state") or "")
    if str(lifecycle.get("rehedge_state") or "") in (
        REHEDGE_ACTIVE,
        REHEDGE_SUBMITTING,
        REHEDGE_FILLED,
        REHEDGE_REJECTED,
        REHEDGE_TRIGGER_ALREADY_CROSSED,
    ):
        out["reason"] = "rehedge_already_handled"
        return out
    if lifecycle.get("rehedge_state") == REHEDGE_UNKNOWN:
        out["reason"] = "rehedge_unknown_no_recreate"
        return out

    if not lifecycle.get("first_tp_done") and str(lifecycle.get("tp_state") or "") not in (TP_ACTIVE, TP_FILLED):
        out["reason"] = "partial_tp_not_submitted_yet"
        return out

    from .hlm_direction_config_v1 import is_short_primary_doc

    long_qty = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    short_qty = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    short_primary = is_short_primary_doc({**(session_doc or {}), **(preview or {})})
    hedge_leg_qty = long_qty if short_primary else short_qty
    primary_qty = short_qty if short_primary else long_qty
    if primary_qty <= 0:
        out["reason"] = "no_confirmed_short_primary" if short_primary else "no_confirmed_long"
        return out
    if not _hedge_fill_confirmed(lifecycle, hedge_leg_qty):
        out["reason"] = "initial_hedge_fill_not_confirmed"
        return out

    rh_line = find_rehedge_preview_line(preview)
    if not rh_line:
        out["reason"] = "missing_rehedge_line"
        return out
    placement = validate_rehedge_line_placement(
        preview=preview,
        rehedge_line=rh_line,
        session_doc=session_doc,
    )
    if not placement.get("ok"):
        lifecycle.setdefault("blockers", []).append(str(placement.get("error") or "rehedge_placement_invalid"))
        persist_lifecycle(session_doc, lifecycle)
        out["reason"] = placement.get("error")
        return out

    ref = str(rh_line.get("live_line_ref") or "")
    if (session_doc.get("order_map") or {}).get(ref, {}).get("order_id"):
        lifecycle["rehedge_state"] = REHEDGE_ACTIVE
        persist_lifecycle(session_doc, lifecycle)
        out["reason"] = "rehedge_already_bound"
        return out
    if session_doc.get("rehedge_create_locked"):
        out["reason"] = "rehedge_create_inflight"
        return out

    qty_plan = initial_rehedge_qty(
        symbol=symbol,
        long_qty=long_qty,
        short_qty=short_qty,
        lifecycle=lifecycle,
        session_doc=session_doc,
        primary_side="short" if short_primary else "long",
    )
    if not qty_plan.get("ok"):
        out["reason"] = qty_plan.get("error")
        try:
            from .hlm_productive_component_obs_v1 import obs_rehedge_order_create

            obs_rehedge_order_create(
                symbol=symbol.upper(),
                live_setup_id=live_setup_id,
                trade_generation=session_doc.get("trade_generation"),
                decision="blocked",
                reason=str(qty_plan.get("error") or "qty_blocked"),
                live_line_ref=ref or None,
                qty_plan=qty_plan,
                trigger=None,
                rehedge_state_before=rehedge_state_before,
                rehedge_state_after=rehedge_state_before,
            )
        except Exception:
            pass
        return out

    if not lifecycle.get("rehedge_manual_trigger"):
        from .hlm_hedge_execution_v1 import _authoritative_trigger_for_line

        trig_auth = _authoritative_trigger_for_line(
            symbol=symbol.upper(),
            line=rh_line,
            chart_session=chart_session,
        )
        if trig_auth is not None:
            trigger_s = format(trig_auth, "f")
        else:
            trigger_s = str(rh_line.get("trigger_price_exchange") or "")
    else:
        trigger_s = str(lifecycle.get("rehedge_submitted_trigger") or rh_line.get("trigger_price_exchange") or "")
    trigger = Decimal(str(trigger_s))
    direction = str(rh_line.get("trigger_direction") or DIRECTION_DOWN)

    if submit_rehedge_fn is None:
        out["reason"] = "missing_submit_fn"
        return out

    revision = int(session_doc.get("preview_revision") or session_doc.get("revision") or 1)
    from .hlm_logical_order_link_v1 import resolve_order_link_generation

    link_gen = resolve_order_link_generation(
        session_doc,
        hedge_action="re_hedge_50",
        live_line_ref=ref,
    )

    if short_primary:
        from .hlm_live_conditional_prepare_v1 import prepare_buy_stop_market_conditional

        prep = prepare_buy_stop_market_conditional(
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            live_line_ref=ref,
            revision=revision,
            hedge_action="re_hedge_50",
            trigger_price=trigger,
            trigger_direction=direction,
            qty=qty_plan["qty"],
            session_doc=session_doc,
        )
    else:
        prep = prepare_automatic_rehedge(
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            live_line_ref=ref,
            revision=revision,
            trigger_price=format(trigger, "f"),
            trigger_direction=direction,
            qty=qty_plan["qty"],
            generation=link_gen,
        )
    if not prep.get("ok"):
        out["reason"] = prep.get("error") or "rehedge_prepare_failed"
        return out

    from .hlm_trade_coordinator_v1 import ACTION_RE_HEDGE_50, require_coordinator_write_authorization

    gate = require_coordinator_write_authorization(
        session_doc=session_doc,
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        action=ACTION_RE_HEDGE_50,
        accounting_long=long_qty,
        accounting_short=short_qty,
        open_orders=None,
        open_orders_snapshot_ok=bool(session_doc.get("open_orders_snapshot_ok", True)),
        preview=preview,
        source_path="automatic_rehedge_submit",
    )
    if not gate.get("authorized"):
        out["reason"] = gate.get("reason") or "coordinator_denied"
        out["trade_coordinator_enforcement"] = gate
        try:
            from .hlm_productive_component_obs_v1 import obs_rehedge_order_create

            obs_rehedge_order_create(
                symbol=symbol.upper(),
                live_setup_id=live_setup_id,
                trade_generation=session_doc.get("trade_generation"),
                decision="denied",
                reason=out["reason"],
                live_line_ref=ref or None,
                qty_plan={
                    k: (format(v, "f") if isinstance(v, Decimal) else v) for k, v in qty_plan.items()
                },
                trigger=format(trigger, "f"),
                rehedge_state_before=rehedge_state_before,
                rehedge_state_after=rehedge_state_before,
            )
        except Exception:
            pass
        return out

    from .hlm_logical_order_link_v1 import apply_order_link_to_prepared_order
    from .hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session

    apply_order_link_to_prepared_order(
        prep,
        live_setup_id=live_setup_id,
        live_line_ref=ref,
        hedge_action="re_hedge_50",
        session_doc=session_doc,
        order_link_generation=link_gen,
    )
    save_real_session(session_doc, root=resolve_real_exec_dir())

    session_doc["rehedge_create_locked"] = True
    lifecycle["rehedge_state"] = REHEDGE_SUBMITTING
    open_before = []
    if executor is not None:
        from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows

        open_before = fetch_open_order_rows(executor, symbol=symbol.upper())
    submit_out = submit_rehedge_fn(prep)
    from .hlm_trade_coordinator_v1 import finalize_pending_intent_from_submit_out, pending_intent_action_id

    finalize_pending_intent_from_submit_out(
        session_doc=session_doc,
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        action=ACTION_RE_HEDGE_50,
        submit_out=submit_out if isinstance(submit_out, dict) else None,
        action_id=pending_intent_action_id(session_doc, ACTION_RE_HEDGE_50),
    )
    writes = int(submit_out.get("actual_exchange_writes") or 0)
    session_doc.pop("rehedge_create_locked", None)

    if submit_out.get("ok") or (submit_out.get("confirm") or {}).get("conditional_confirmed"):
        lifecycle["rehedge_state"] = REHEDGE_ACTIVE
        lifecycle["rehedge_submitted_qty"] = format(qty_plan["qty"], "f")
        lifecycle["rehedge_submitted_trigger"] = format(trigger, "f")
        oid = (submit_out.get("confirm") or {}).get("order_id") or submit_out.get("order_id")
        if oid:
            lifecycle["rehedge_order_id"] = str(oid)
        if executor is not None:
            from .hlm_live_rehedge_bind_v1 import bind_rehedge_after_create

            bind_out = bind_rehedge_after_create(
                session_doc=session_doc,
                preview=preview,
                live_line_ref=ref,
                line=rh_line,
                expected_qty=qty_plan["qty"],
                expected_trigger=trigger,
                executor=executor,
                symbol=symbol.upper(),
                open_orders_before=open_before,
                prepared_order_link_id=str(prep.get("order_link_id") or rh_line.get("order_link_id") or ""),
                trade_generation=session_doc.get("trade_generation"),
                submit_prep=prep if isinstance(prep, dict) else None,
            )
            submit_out["rehedge_bind"] = bind_out
    elif submit_out.get("exchange_status_unknown"):
        lifecycle["rehedge_state"] = REHEDGE_UNKNOWN
    else:
        lifecycle["rehedge_state"] = REHEDGE_REJECTED

    persist_lifecycle(session_doc, lifecycle)
    try:
        from .hlm_productive_component_obs_v1 import obs_rehedge_order_create

        oid_rh = (submit_out.get("confirm") or {}).get("order_id") or submit_out.get("order_id")
        obs_rehedge_order_create(
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            trade_generation=session_doc.get("trade_generation"),
            decision="submitted" if submit_out.get("ok") else "failed",
            reason=None if submit_out.get("ok") else "submit_failed",
            live_line_ref=ref or None,
            qty_plan={k: (format(v, "f") if isinstance(v, Decimal) else v) for k, v in qty_plan.items()},
            trigger=format(trigger, "f"),
            rehedge_state_before=rehedge_state_before,
            rehedge_state_after=str(lifecycle.get("rehedge_state") or ""),
            actual_exchange_writes=writes,
            order_id=str(oid_rh) if oid_rh else None,
        )
    except Exception:
        pass
    return {
        "ok": bool(submit_out.get("ok")),
        "skipped": False,
        "actual_exchange_writes": writes,
        "rehedge_events": [submit_out],
        "qty_plan": {k: (format(v, "f") if isinstance(v, Decimal) else v) for k, v in qty_plan.items()},
    }