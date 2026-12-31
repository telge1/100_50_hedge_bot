"""P1HF-G — orchestrate initial hedge open 50% and first partial TP (Variant A)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed, hedge_execution_status
from .hlm_hedge_execution_timing_v1 import HedgeExecutionTiming
from .hlm_hedge_lifecycle_v1 import (
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    HEDGE_PENDING_TRIGGER,
    HEDGE_PREPARED,
    HEDGE_REJECTED,
    HEDGE_SUBMITTING,
    HEDGE_TRIGGER_ALREADY_CROSSED,
    HEDGE_UNKNOWN,
    TP_ACTIVE,
    TP_FILLED,
    TP_REJECTED,
    TP_SUBMITTING,
    TP_UNKNOWN,
    default_lifecycle_doc,
    first_hedge_partial_tp_qty,
    lifecycle_panel_snapshot,
    merge_lifecycle,
    net_initial_hedge_open_qty,
    persist_lifecycle,
    transition_hedge_from_submit,
)
from .hlm_hedge_open_cancel_v1 import (
    assess_long_flat_hedge_race,
    execute_open_hedge_cancel_batch,
    plan_open_hedge_cancels,
    process_long_exit_order_cleanup_tick,
)
from .hlm_hedge_worker_snapshot_v1 import OPEN_ORDERS_SNAPSHOT_UNAVAILABLE
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_order_link_v1 import hedge_line_order_link_id
from .hlm_live_entry_preparation_v1 import hedge_auto_placement_allowed, is_entry_only_preview
from .hlm_live_exchange_snapshot_v1 import qty_step
from .hlm_live_notional_phase_v1 import opening_notional_blockers
from .hlm_instrument_precision_v1 import get_instrument_meta
HEDGE_OPEN_ACTION = "hedge_open_50"
HEDGE_CLOSE_LINE_ACTION = "hedge_close_25"


def _chart_session_for_authoritative(chart_session: Any | None) -> Any | None:
    if chart_session is not None:
        return chart_session
    try:
        from research_charts.workspace_session import get_workspace

        return get_workspace()
    except Exception:
        return None


def _authoritative_trigger_for_line(
    *,
    symbol: str,
    line: dict[str, Any] | None,
    chart_session: Any | None = None,
) -> Decimal | None:
    if not line:
        return None
    from .hlm_live_preview_sync_v1 import (
        apply_authoritative_trigger_to_action_line,
        resolve_authoritative_action_line_trigger,
    )

    ws = _chart_session_for_authoritative(chart_session)
    auth = resolve_authoritative_action_line_trigger(ws, symbol=symbol, line=line)
    apply_authoritative_trigger_to_action_line(line, auth)
    if not auth.get("ok"):
        return None
    try:
        return Decimal(str(auth["trigger_price_exchange"]))
    except Exception:
        return None


def _coordinator_exchange_gate(
    *,
    action: str,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting_long: Decimal,
    accounting_short: Decimal,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
    source_path: str,
    requested_partial_tp_ref: str | None = None,
) -> dict[str, Any] | None:
    from .hlm_trade_coordinator_v1 import require_coordinator_write_authorization

    gate = require_coordinator_write_authorization(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=action,
        accounting_long=accounting_long,
        accounting_short=accounting_short,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        source_path=source_path,
        **(
            {"requested_partial_tp_ref": requested_partial_tp_ref}
            if requested_partial_tp_ref is not None
            else {}
        ),
    )
    if gate.get("authorized"):
        return None
    return gate


def _coordinator_finalize_submit(
    *,
    action: str,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    submit_out: dict[str, Any] | None,
) -> None:
    from .hlm_trade_coordinator_v1 import finalize_pending_intent_from_submit_out, pending_intent_action_id

    finalize_pending_intent_from_submit_out(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=action,
        submit_out=submit_out,
        action_id=pending_intent_action_id(session_doc, action),
    )


def _attach_p1hfg_trade_coordinator_shadow(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: Any | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
    out: dict[str, Any],
) -> dict[str, Any]:
    try:
        from .hlm_trade_coordinator_v1 import run_trade_coordinator_shadow_for_p1hfg

        run_trade_coordinator_shadow_for_p1hfg(
            session_doc=session_doc,
            symbol=symbol,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            legacy_out=out,
        )
    except Exception:
        pass
    return out


def _find_line(preview: dict[str, Any], hedge_action: str) -> dict[str, Any] | None:
    for row in preview.get("action_lines") or []:
        if str(row.get("hedge_action") or "") == hedge_action:
            return row
    return None


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    return Decimal(str(val))


def reconcile_orphan_short_without_long(
    *,
    long_qty: Decimal,
    short_qty: Decimal,
    lifecycle: dict[str, Any],
) -> dict[str, Any] | None:
    if long_qty <= 0 and short_qty > 0:
        lifecycle["critical"] = {
            "code": "SHORT_WITHOUT_LONG",
            "message": "unexpected short without confirmed long — block further hedge opens",
            "short_qty": format(short_qty, "f"),
        }
        lifecycle.setdefault("blockers", []).append("SHORT_WITHOUT_LONG")
        return lifecycle["critical"]
    return None


def process_p1hfg_tick(
    *,
    symbol: str,
    live_setup_id: str,
    setup_id: str,
    preview: dict[str, Any] | None,
    session_doc: dict[str, Any],
    accounting: Any | None,
    executor: Any | None = None,
    submit_hedge_fn: Any | None = None,
    submit_tp_fn: Any | None = None,
    fresh_positions_fn: Any | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    open_orders_snapshot_ok: bool = True,
    allow_cancel_writes: bool | None = None,
    partial_tp_fill_confirmed: bool = False,
    close_rest_fill_confirmed: bool = False,
    hedge_final_close_fill_confirmed: bool = False,
    filled_partial_tp_order_id: str | None = None,
    filled_partial_tp_order_ids: list[str] | None = None,
    submit_close_rest_fn: Any | None = None,
    submit_rehedge_fn: Any | None = None,
    submit_rehedge_qty_amend_fn: Any | None = None,
    cancel_close_rest_fn: Any | None = None,
    cancel_partial_tp_fn: Any | None = None,
    chart_session: Any | None = None,
    priority_entry_hedge_dispatch: bool = False,
) -> dict[str, Any]:
    """One worker tick: optional hedge open submit + first partial TP (gated)."""
    timing = HedgeExecutionTiming()
    timing.mark("tick_begin")
    sym = symbol.upper()
    writes = 0
    gate = hedge_execution_status()
    lifecycle = merge_lifecycle(session_doc)
    from .hlm_central_post_fill_reconcile_v1 import (
        accounting_for_order_functions,
        dependent_position_writes_blocked,
    )
    from .hlm_setup_ledger_v1 import HlmAccountingState

    if isinstance(accounting, HlmAccountingState):
        accounting = accounting_for_order_functions(session_doc, accounting)
    position_reconcile_blocked = (
        False
        if priority_entry_hedge_dispatch
        else dependent_position_writes_blocked(
            session_doc,
            caller="process_p1hfg_tick",
            blocked_action="hedge_partial_tp_and_close_rest",
        )
    )
    if position_reconcile_blocked:
        lifecycle["opening_writes_blocked"] = True
        lifecycle.setdefault("blockers", []).append("POSITION_RECONCILE_PENDING")
        persist_lifecycle(session_doc, lifecycle)
    out: dict[str, Any] = {
        "ok": True,
        "skipped": True,
        "reason": None,
        "actual_exchange_writes": 0,
        "gate": gate,
        "lifecycle": lifecycle_panel_snapshot(lifecycle, gate=gate),
    }

    if not hedge_execution_writes_allowed():
        out["reason"] = "hedge_execution_gate_off"
        lifecycle["blockers"] = ["hedge_execution_gate_off"]
        persist_lifecycle(session_doc, lifecycle)
        out["lifecycle"] = lifecycle_panel_snapshot(lifecycle, gate=gate)
        out["timing"] = timing.to_dict()
        return _attach_p1hfg_trade_coordinator_shadow(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            out=out,
        )

    if not preview or is_entry_only_preview(preview) or not hedge_auto_placement_allowed(preview):
        out["reason"] = "entry_only_or_no_hedge_setup"
        persist_lifecycle(session_doc, lifecycle)
        out["lifecycle"] = lifecycle_panel_snapshot(lifecycle, gate=gate)
        out["timing"] = timing.to_dict()
        return _attach_p1hfg_trade_coordinator_shadow(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            out=out,
        )

    from .hlm_hedge_cancel_position_confirm_v1 import (
        CONFIRMED_SHORT_ACTIVE,
        POSITION_STALE,
        CONFIRMED_LONG_ACTIVE,
    )
    from .hlm_position_authority_contract_v1 import resolve_primary_position_for_hedge_tick

    accounting_long = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    accounting_short = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    timing.mark("position_refresh_begin")
    pos_assess = resolve_primary_position_for_hedge_tick(
        symbol=sym,
        session_doc=session_doc,
        preview=preview,
        accounting_long=accounting_long,
        accounting_short=accounting_short,
        fresh_positions_fn=fresh_positions_fn,
        executor=executor,
    )
    timing.mark("position_refresh_end")
    long_qty = _dec(pos_assess.get("long_qty"))
    short_qty = _dec(pos_assess.get("short_qty"))
    out["long_position_state"] = pos_assess.get("state")
    out["primary_position_state"] = pos_assess.get("state")
    out["long_position_assessment"] = {
        k: v
        for k, v in pos_assess.items()
        if k not in ("long_qty", "short_qty") and not callable(v)
    }
    from .hlm_direction_config_v1 import primary_side_from_preview

    short_primary = primary_side_from_preview(preview) == "short"
    primary_flat = short_qty <= 0 if short_primary else long_qty <= 0
    if pos_assess.get("state") in ("POSITION_READ_FAILED", "POSITION_UNKNOWN") and primary_flat:
        out["reason"] = str(
            pos_assess.get("rest_norm_reason")
            or pos_assess.get("cancel_block_reason")
            or "positions_snapshot_invalid"
        )
        out["skipped"] = False
        lifecycle.setdefault("blockers", []).append("positions_snapshot_invalid")
        persist_lifecycle(session_doc, lifecycle)
        out["lifecycle"] = lifecycle_panel_snapshot(lifecycle, gate=gate)
        out["timing"] = timing.to_dict()
        return _attach_p1hfg_trade_coordinator_shadow(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            out=out,
        )

    snapshot_failed = open_orders is None and not open_orders_snapshot_ok
    book_rows: list[dict[str, Any]] | None
    book_confirmed: bool
    if snapshot_failed:
        book_rows = None
        book_confirmed = False
    elif open_orders is None:
        book_rows = []
        book_confirmed = True
    else:
        book_rows = open_orders
        book_confirmed = bool(open_orders_snapshot_ok)
    if book_confirmed and book_rows is not None:
        timing.mark("open_orders_ready")

    crit = (
        None
        if short_primary
        else reconcile_orphan_short_without_long(long_qty=long_qty, short_qty=short_qty, lifecycle=lifecycle)
    )
    long_exit_cleanup = None
    if not short_primary and long_qty <= 0:
        long_exit_cleanup = process_long_exit_order_cleanup_tick(
            symbol=sym,
            live_setup_id=live_setup_id,
            setup_id=setup_id,
            session_doc=session_doc,
            preview=preview,
            executor=executor,
            open_orders=book_rows if book_confirmed else None,
            open_orders_snapshot_ok=book_confirmed,
            long_qty=long_qty,
            short_qty=short_qty,
            position_authority=pos_assess.get("position_authority"),
            allow_exchange_writes=allow_cancel_writes,
        )
        if long_exit_cleanup and not long_exit_cleanup.get("skipped"):
            out["long_exit_order_cleanup"] = long_exit_cleanup
            writes += int(long_exit_cleanup.get("actual_exchange_writes") or 0)
            lifecycle = merge_lifecycle(session_doc)
    if crit and not (long_exit_cleanup and long_exit_cleanup.get("full_exit_confirmed")):
        persist_lifecycle(session_doc, lifecycle)
        out.update({"skipped": False, "critical": crit, "lifecycle": lifecycle_panel_snapshot(lifecycle, gate=gate)})
        out["timing"] = timing.to_dict()
        out["actual_exchange_writes"] = writes
        return _attach_p1hfg_trade_coordinator_shadow(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            out=out,
        )
    if crit and long_exit_cleanup and long_exit_cleanup.get("full_exit_confirmed"):
        lifecycle.setdefault("blockers", []).append("SHORT_WITHOUT_LONG")
        lifecycle["opening_writes_blocked"] = True
    cancel_out = None
    if not short_primary and long_qty <= 0:
        cancel_plan = plan_open_hedge_cancels(
            session_doc=session_doc,
            open_orders=book_rows,
            setup_id=setup_id,
            preview=preview,
            open_orders_snapshot_ok=book_confirmed,
        )
        if pos_assess.get("state") == POSITION_STALE:
            from .hlm_long_exit_evidence_v1 import attempt_rest_long_exit_recovery, get_long_exit_evidence

            exit_ev = get_long_exit_evidence(
                symbol=sym,
                live_setup_id=live_setup_id,
                trade_generation=session_doc.get("trade_generation"),
            )
            if not (exit_ev and exit_ev.get("full_exit_confirmed")):
                exit_ev = attempt_rest_long_exit_recovery(
                    executor,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    trade_generation=session_doc.get("trade_generation"),
                    session_doc=session_doc,
                )
            if not (exit_ev and exit_ev.get("full_exit_confirmed")):
                reason = str(pos_assess.get("cancel_block_reason") or pos_assess.get("state") or "hedge_cancel_blocked")
                lifecycle["hedge_cancel_position_state"] = pos_assess.get("state")
                lifecycle.setdefault("blockers", []).append(reason)
                lifecycle["opening_writes_blocked"] = True
                persist_lifecycle(session_doc, lifecycle)
                out["reason"] = reason
                out["hedge_cancel"] = {"ok": True, **cancel_plan, "skipped_writes": True, "blocked": True}
                out["lifecycle"] = lifecycle_panel_snapshot(lifecycle, gate=gate)
                out["timing"] = timing.to_dict()
                out["skipped"] = False
                out["actual_exchange_writes"] = writes
                return _attach_p1hfg_trade_coordinator_shadow(
                    session_doc=session_doc,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    accounting=accounting,
                    open_orders=open_orders,
                    open_orders_snapshot_ok=open_orders_snapshot_ok,
                    preview=preview,
                    out=out,
                )
        race = assess_long_flat_hedge_race(
            long_qty=long_qty,
            short_qty=short_qty,
            pending_cancel_count=int(cancel_plan.get("pending_count") or 0),
        )
        if race:
            lifecycle["long_flat_hedge_race"] = race
            lifecycle["opening_writes_blocked"] = True
            lifecycle.setdefault("blockers", []).append(race["code"])
        opening_cleanup_done = bool(
            long_exit_cleanup
            and long_exit_cleanup.get("full_exit_confirmed")
            and isinstance(long_exit_cleanup.get("opening_cancel"), dict)
        )
        if opening_cleanup_done:
            cancel_out = long_exit_cleanup.get("opening_cancel")
            if long_exit_cleanup.get("hedge_cancel_authorization") is not None:
                out["hedge_cancel_authorization"] = long_exit_cleanup.get("hedge_cancel_authorization")
        elif cancel_plan.get("pending_count"):
            from .hlm_hedge_cancel_authorization_v1 import evaluate_opening_hedge_cancel_authorization

            pa_bundle = pos_assess.get("position_authority")
            if isinstance(pa_bundle, dict):
                session_doc["position_authority"] = pa_bundle
            auth_eval = evaluate_opening_hedge_cancel_authorization(
                source_path="p1hfh_hedge_execution",
                symbol=sym,
                live_setup_id=live_setup_id,
                session_doc=session_doc,
                position_authority=pos_assess.get("position_authority"),
                cancel_plan=cancel_plan,
                executor=executor,
            )
            out["hedge_cancel_authorization"] = auth_eval
            if not auth_eval.get("allowed"):
                reason = str(auth_eval.get("blocked_reason") or "hedge_cancel_not_authorized")
                lifecycle.setdefault("blockers", []).append(reason)
                lifecycle["opening_writes_blocked"] = True
                persist_lifecycle(session_doc, lifecycle)
                out["reason"] = reason
                out["hedge_cancel"] = {**cancel_plan, "skipped_writes": True, "blocked": True, **auth_eval}
                out["lifecycle"] = lifecycle_panel_snapshot(lifecycle, gate=gate)
                out["timing"] = timing.to_dict()
                out["skipped"] = False
                out["actual_exchange_writes"] = writes
                return _attach_p1hfg_trade_coordinator_shadow(
                    session_doc=session_doc,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    accounting=accounting,
                    open_orders=open_orders,
                    open_orders_snapshot_ok=open_orders_snapshot_ok,
                    preview=preview,
                    out=out,
                )
            try:
                from .hlm_execution_trace_v1 import trace_cancel_path

                trace_cancel_path(
                    path_id="p1hfh_hedge_execution",
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    payload={
                        "long_qty": format(long_qty, "f"),
                        "short_qty": format(short_qty, "f"),
                        "pending_count": cancel_plan.get("pending_count"),
                        "authorization": auth_eval.get("authorization"),
                    },
                )
            except Exception:
                pass
            from .hlm_trade_coordinator_v1 import ACTION_OPENING_HEDGE_CANCEL

            cancel_deny = _coordinator_exchange_gate(
                action=ACTION_OPENING_HEDGE_CANCEL,
                session_doc=session_doc,
                symbol=sym,
                live_setup_id=live_setup_id,
                accounting_long=long_qty,
                accounting_short=short_qty,
                open_orders=open_orders,
                open_orders_snapshot_ok=open_orders_snapshot_ok,
                preview=preview,
                source_path="p1hfg_opening_hedge_cancel",
            )
            if cancel_deny:
                lifecycle.setdefault("blockers", []).append(
                    str(cancel_deny.get("reason") or "coordinator_denied_cancel")
                )
                out["reason"] = "coordinator_denied"
                out["trade_coordinator_enforcement"] = cancel_deny
                out["hedge_cancel"] = {**cancel_plan, "skipped_writes": True, "blocked": True, **cancel_deny}
                persist_lifecycle(session_doc, lifecycle)
                out["lifecycle"] = lifecycle_panel_snapshot(lifecycle, gate=gate)
                out["timing"] = timing.to_dict()
                out["skipped"] = False
                out["actual_exchange_writes"] = writes
                return _attach_p1hfg_trade_coordinator_shadow(
                    session_doc=session_doc,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    accounting=accounting,
                    open_orders=open_orders,
                    open_orders_snapshot_ok=open_orders_snapshot_ok,
                    preview=preview,
                    out=out,
                )
            cancel_out = execute_open_hedge_cancel_batch(
                symbol=sym,
                setup_id=setup_id,
                live_setup_id=live_setup_id,
                session_doc=session_doc,
                preview=preview,
                open_orders=open_orders,
                executor=executor,
                allow_exchange_writes=allow_cancel_writes,
                hedge_cancel_authorization=auth_eval.get("authorization"),
            )
            writes += int(cancel_out.get("actual_exchange_writes") or 0)
            _coordinator_finalize_submit(
                action=ACTION_OPENING_HEDGE_CANCEL,
                session_doc=session_doc,
                symbol=sym,
                live_setup_id=live_setup_id,
                submit_out=cancel_out if isinstance(cancel_out, dict) else None,
            )
            lifecycle = merge_lifecycle(session_doc)
        out["reason"] = "no_confirmed_long"
        out["hedge_cancel"] = cancel_out or cancel_plan
        persist_lifecycle(session_doc, lifecycle)
        out["lifecycle"] = lifecycle_panel_snapshot(lifecycle, gate=gate)
        out["timing"] = timing.to_dict()
        out["actual_exchange_writes"] = writes
        out["skipped"] = False
        return _attach_p1hfg_trade_coordinator_shadow(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            out=out,
        )

    order_map = dict(session_doc.get("order_map") or {})
    open_line = _find_line(preview, HEDGE_OPEN_ACTION)
    close_line = _find_line(preview, HEDGE_CLOSE_LINE_ACTION)
    step = qty_step(sym)

    from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview

    snap = exchange_snapshot_for_preview(
        preview,
        {"readiness_variant": "B" if (short_qty > 0 if short_primary else long_qty > 0) else "A"},
    )
    snap.long_qty = long_qty
    snap.short_qty = short_qty
    if book_confirmed and book_rows is not None:
        snap.open_orders = book_rows

    hedge_events: list[dict[str, Any]] = []
    tp_events: list[dict[str, Any]] = []

    hedge_state = str(lifecycle.get("hedge_state") or HEDGE_PREPARED)
    hedge_state_before_open = hedge_state
    hedge_ref = str((open_line or {}).get("live_line_ref") or "")
    hedge_mapped = hedge_ref and hedge_ref in order_map
    hedge_leg_qty = long_qty if short_primary else short_qty
    primary_qty_for_target = short_qty if short_primary else long_qty

    if hedge_state in (HEDGE_PREPARED, HEDGE_SUBMITTING) and open_line and not hedge_mapped:
        if snapshot_failed:
            lifecycle["opening_writes_blocked"] = True
            lifecycle.setdefault("blockers", []).append(OPEN_ORDERS_SNAPSHOT_UNAVAILABLE)
            out["reason"] = OPEN_ORDERS_SNAPSHOT_UNAVAILABLE
        elif session_doc.get("entry_cancelled"):
            out["reason"] = "entry_cancelled"
        elif position_reconcile_blocked:
            out["reason"] = "position_reconciliation_pending"
        else:
            qty_plan: dict[str, Any]
            if short_primary and pos_assess.get("state") != CONFIRMED_SHORT_ACTIVE:
                out["reason"] = "short_primary_not_confirmed_for_hedge"
                lifecycle.setdefault("blockers", []).append("short_primary_position_not_confirmed")
                qty_plan = {"ok": False, "error": "short_primary_not_confirmed_for_hedge"}
            elif short_primary and str(open_line.get("trigger_direction") or "down").lower() == "down":
                out["reason"] = "short_primary_hedge_requires_rising_trigger"
                lifecycle.setdefault("blockers", []).append("invalid_hedge_trigger_direction")
                qty_plan = {"ok": False, "error": "short_primary_hedge_requires_rising_trigger"}
            else:
                qty_plan = net_initial_hedge_open_qty(
                    long_qty=long_qty,
                    short_qty=short_qty,
                    snap=snap,
                    order_map=order_map,
                    step=step,
                    primary_side="short" if short_primary else "long",
                )
            if not qty_plan.get("ok"):
                lifecycle["blockers"] = [str(qty_plan.get("error") or "hedge_qty_blocked")]
                out["reason"] = qty_plan.get("error")
            else:
                trig_auth = _authoritative_trigger_for_line(
                    symbol=sym, line=open_line, chart_session=chart_session
                )
                trigger = trig_auth if trig_auth is not None else Decimal(str(open_line.get("trigger_price_exchange") or "0"))
                meta = get_instrument_meta(sym, allow_fetch=True)
                nb = opening_notional_blockers(symbol=sym, qty=qty_plan["qty"], ref_price=trigger, meta=meta)
                if nb:
                    lifecycle["blockers"] = list(nb)
                    out["reason"] = "below_min_notional"
                elif submit_hedge_fn is None:
                    out["reason"] = "missing_submit_fn"
                else:
                    from .hlm_trade_coordinator_v1 import ACTION_HEDGE_OPEN_50

                    deny = _coordinator_exchange_gate(
                        action=ACTION_HEDGE_OPEN_50,
                        session_doc=session_doc,
                        symbol=sym,
                        live_setup_id=live_setup_id,
                        accounting_long=long_qty,
                        accounting_short=short_qty,
                        open_orders=book_rows if book_confirmed else open_orders,
                        open_orders_snapshot_ok=book_confirmed,
                        preview=preview,
                        source_path="p1hfg_hedge_open_submit",
                    )
                    if deny:
                        lifecycle.setdefault("blockers", []).append(
                            str(deny.get("reason") or "coordinator_denied_hedge_open")
                        )
                        out["reason"] = "coordinator_denied"
                        out["trade_coordinator_enforcement"] = deny
                        try:
                            from .hlm_productive_component_obs_v1 import obs_hedge_open_decision

                            obs_hedge_open_decision(
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                trade_generation=session_doc.get("trade_generation"),
                                decision="denied",
                                reason=str(deny.get("reason") or "coordinator_denied_hedge_open"),
                                live_line_ref=hedge_ref or None,
                                qty=format(qty_plan["qty"], "f") if qty_plan.get("qty") is not None else None,
                                hedge_state_before=hedge_state_before_open,
                                hedge_state_after=str(lifecycle.get("hedge_state") or hedge_state_before_open),
                                coordinator_denied=True,
                            )
                        except Exception:
                            pass
                    else:
                        lifecycle["hedge_state"] = HEDGE_SUBMITTING
                        timing.mark("hedge_payload_gate_done")
                        timing.mark("hedge_dispatch_begin")
                        submit_out = submit_hedge_fn(live_line_ref=hedge_ref)
                        timing.mark("hedge_ack")
                        _coordinator_finalize_submit(
                            action=ACTION_HEDGE_OPEN_50,
                            session_doc=session_doc,
                            symbol=sym,
                            live_setup_id=live_setup_id,
                            submit_out=submit_out if isinstance(submit_out, dict) else None,
                        )
                        sub_timing = submit_out.get("hedge_line_timing") if isinstance(submit_out, dict) else None
                        if isinstance(sub_timing, dict):
                            timing.meta["hedge_line_submit"] = sub_timing
                        writes += int(submit_out.get("actual_exchange_writes") or 0)
                        hedge_events.append(submit_out)
                        confirm_obj = (
                            (submit_out.get("confirm") or {})
                            if isinstance(submit_out.get("confirm"), dict)
                            else {}
                        )
                        unknown = bool(
                            submit_out.get("exchange_status_unknown")
                            or (
                                confirm_obj.get("status") == "UNKNOWN_RECONCILIATION_REQUIRED"
                                and not confirm_obj.get("ok")
                            )
                        )
                        rejected = not submit_out.get("ok") and not unknown
                        transition_hedge_from_submit(
                            lifecycle,
                            submit_ok=bool(submit_out.get("ok")),
                            confirm=confirm_obj,
                            unknown=unknown,
                            rejected=rejected,
                        )
                        if submit_out.get("ok") or confirm_obj.get("conditional_confirmed"):
                            oid = confirm_obj.get("order_id") or submit_out.get("order_id")
                            if oid:
                                lifecycle["hedge_order_id"] = str(oid)
                            link = confirm_obj.get("order_link_id")
                            if link:
                                lifecycle["hedge_order_link_id"] = str(link)
                        try:
                            from .hlm_productive_component_obs_v1 import obs_hedge_open_decision

                            oid_log = (
                                (submit_out.get("confirm") or {}).get("order_id")
                                or submit_out.get("order_id")
                                if isinstance(submit_out, dict)
                                else None
                            )
                            obs_hedge_open_decision(
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                trade_generation=session_doc.get("trade_generation"),
                                decision="submitted" if submit_out.get("ok") else "failed",
                                reason=out.get("reason"),
                                live_line_ref=hedge_ref or None,
                                qty=format(qty_plan["qty"], "f") if qty_plan.get("qty") is not None else None,
                                hedge_state_before=hedge_state_before_open,
                                hedge_state_after=str(lifecycle.get("hedge_state") or ""),
                                actual_exchange_writes=int(submit_out.get("actual_exchange_writes") or 0)
                                if isinstance(submit_out, dict)
                                else 0,
                                order_id=str(oid_log) if oid_log else None,
                            )
                        except Exception:
                            pass

    elif hedge_state == HEDGE_PENDING_TRIGGER and hedge_leg_qty > 0:
        lifecycle["hedge_state"] = (
            HEDGE_FILLED
            if hedge_leg_qty >= _dec(lifecycle.get("hedge_target_qty") or "0")
            else HEDGE_PARTIALLY_FILLED
        )
        lifecycle["hedge_cum_filled_qty"] = format(hedge_leg_qty, "f")

    cum_hedge = _dec(lifecycle.get("hedge_cum_filled_qty") or "0")
    if hedge_leg_qty > cum_hedge:
        lifecycle["hedge_cum_filled_qty"] = format(hedge_leg_qty, "f")
        cum_hedge = hedge_leg_qty
        if hedge_state not in (HEDGE_FILLED, HEDGE_REJECTED, HEDGE_UNKNOWN, HEDGE_TRIGGER_ALREADY_CROSSED):
            lifecycle["hedge_state"] = (
                HEDGE_PARTIALLY_FILLED
                if hedge_leg_qty < initial_target(primary_qty_for_target, step)
                else HEDGE_FILLED
            )

    hedge_target = _dec(lifecycle.get("hedge_target_qty") or "0")
    if hedge_target <= 0:
        hedge_target = initial_target(primary_qty_for_target, step)
    try:
        from .hlm_trade_coordinator_v1 import finalize_hedge_open_pending_intent_on_hedge_filled

        finalize_hedge_open_pending_intent_on_hedge_filled(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            lifecycle=lifecycle,
            hedge_line_ref=hedge_ref,
            order_map=order_map,
            short_qty=hedge_leg_qty if short_primary else short_qty,
            hedge_target_qty=hedge_target,
        )
    except Exception:
        pass
    if str(lifecycle.get("hedge_state") or "") == HEDGE_FILLED:
        try:
            from .hlm_live_close_rest_hedge_fill_ref_v1 import try_persist_confirmed_hedge_open_fill_vwap

            try_persist_confirmed_hedge_open_fill_vwap(
                session_doc=session_doc,
                lifecycle=lifecycle,
                executor=executor,
                symbol=sym,
                persist=True,
            )
        except Exception:
            pass
        persist_lifecycle(session_doc, lifecycle)
        try:
            from .hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write

            apply_central_state_snapshot_dual_write(session_doc)
        except Exception:
            pass
        if preview is not None:
            try:
                from .hlm_live_real_chart_order_adapter_v1 import demote_filled_hedge_open_chart_binding

                demote_filled_hedge_open_chart_binding(session_doc=session_doc, preview=preview)
            except Exception:
                pass

    if close_line and executor is not None and preview is not None:
        try:
            from .hlm_central_state_snapshot_v1 import partial_tp_order_bound
            from .hlm_live_partial_tp_bind_v1 import (
                reconcile_partial_tp_chart_bind_if_needed,
                sync_bound_partial_tp_trigger_from_exchange,
            )

            close_ref = str(close_line.get("live_line_ref") or "")
            if partial_tp_order_bound(session_doc, preview=preview):
                sync_bound_partial_tp_trigger_from_exchange(
                    session_doc=session_doc,
                    preview=preview,
                    live_line_ref=close_ref,
                    line=close_line,
                    executor=executor,
                    symbol=sym,
                )
            elif lifecycle.get("tp_ack") or str(lifecycle.get("tp_state") or "") == TP_ACTIVE:
                reconcile_partial_tp_chart_bind_if_needed(
                    session_doc=session_doc,
                    preview=preview,
                    close_line=close_line,
                    executor=executor,
                    symbol=sym,
                )
        except Exception:
            pass

    hedge_tp_leg_qty = long_qty if short_primary else short_qty
    if (
        not position_reconcile_blocked
        and not lifecycle.get("first_tp_done")
        and cum_hedge > 0
        and close_line
        and str(lifecycle.get("tp_state") or "") not in (TP_ACTIVE, TP_SUBMITTING, TP_FILLED)
    ):
        tp_state_before = str(lifecycle.get("tp_state") or "")
        tp_qty = first_hedge_partial_tp_qty(cum_hedge, step=step)
        if tp_qty <= 0:
            lifecycle.setdefault("blockers", []).append("tp_below_min_qty")
        elif hedge_tp_leg_qty < tp_qty:
            lifecycle.setdefault("blockers", []).append(
                "insufficient_long_for_tp" if short_primary else "insufficient_short_for_tp"
            )
        elif submit_tp_fn is None:
            out["reason"] = "missing_tp_submit_fn"
        else:
            trig_auth = _authoritative_trigger_for_line(
                symbol=sym, line=close_line, chart_session=chart_session
            )
            trigger_tp = (
                trig_auth
                if trig_auth is not None
                else Decimal(str(close_line.get("trigger_price_exchange") or "0"))
            )
            close_ref = str(close_line.get("live_line_ref") or "")
            if short_primary:
                prep = _first_partial_long_tp_prep(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    live_line_ref=close_ref,
                    trigger_price=trigger_tp,
                    qty=tp_qty,
                )
            else:
                prep = _first_partial_tp_prep(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    live_line_ref=close_ref,
                    trigger_price=trigger_tp,
                    qty=tp_qty,
                )
            if not prep.get("ok"):
                lifecycle.setdefault("blockers", []).append(str(prep.get("error") or "tp_prepare_failed"))
            else:
                from .hlm_trade_coordinator_v1 import ACTION_HEDGE_CLOSE_25

                tp_deny = _coordinator_exchange_gate(
                    action=ACTION_HEDGE_CLOSE_25,
                    session_doc=session_doc,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    accounting_long=long_qty,
                    accounting_short=short_qty,
                    open_orders=book_rows if book_confirmed else open_orders,
                    open_orders_snapshot_ok=book_confirmed,
                    preview=preview,
                    source_path="p1hfg_partial_tp_submit",
                )
                if tp_deny:
                    lifecycle.setdefault("blockers", []).append(
                        str(tp_deny.get("reason") or "coordinator_denied_partial_tp")
                    )
                    out["reason"] = "coordinator_denied"
                    out["trade_coordinator_enforcement"] = tp_deny
                    try:
                        from .hlm_productive_component_obs_v1 import obs_partial_tp_decision

                        obs_partial_tp_decision(
                            symbol=sym,
                            live_setup_id=live_setup_id,
                            trade_generation=session_doc.get("trade_generation"),
                            decision="denied",
                            reason=str(tp_deny.get("reason") or "coordinator_denied_partial_tp"),
                            live_line_ref=close_ref or None,
                            tp_qty=format(tp_qty, "f"),
                            tp_state_before=tp_state_before,
                            tp_state_after=str(lifecycle.get("tp_state") or tp_state_before),
                        )
                    except Exception:
                        pass
                else:
                    lifecycle["tp_state"] = TP_SUBMITTING
                    open_before_tp = list(book_rows or [])
                    if executor is not None and not open_before_tp:
                        from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows

                        open_before_tp = fetch_open_order_rows(executor, symbol=sym)
                    timing.mark("partial_tp_dispatch_begin")
                    tp_out = submit_tp_fn(prep=prep)
                    timing.mark("partial_tp_ack")
                    _coordinator_finalize_submit(
                        action=ACTION_HEDGE_CLOSE_25,
                        session_doc=session_doc,
                        symbol=sym,
                        live_setup_id=live_setup_id,
                        submit_out=tp_out if isinstance(tp_out, dict) else None,
                    )
                    writes += int(tp_out.get("actual_exchange_writes") or 0)
                    tp_events.append(tp_out)
                    if tp_out.get("ok"):
                        lifecycle["tp_state"] = TP_ACTIVE
                        lifecycle["tp_submitted_qty"] = format(tp_qty, "f")
                        lifecycle["first_tp_done"] = True
                        lifecycle["tp_ack"] = True
                        if executor is not None and close_line:
                            from .hlm_live_partial_tp_bind_v1 import bind_partial_tp_after_create

                            bind_out = bind_partial_tp_after_create(
                                session_doc=session_doc,
                                preview=preview,
                                live_line_ref=close_ref,
                                line=close_line,
                                expected_qty=tp_qty,
                                expected_trigger=trigger_tp,
                                executor=executor,
                                symbol=sym,
                                open_orders_before=open_before_tp,
                            )
                            tp_out["partial_tp_bind"] = bind_out
                            persist_lifecycle(session_doc, lifecycle)
                            try:
                                from .hlm_productive_component_obs_v1 import obs_partial_tp_decision

                                oid_tp = (tp_out.get("confirm") or {}).get("order_id") or tp_out.get("order_id")
                                obs_partial_tp_decision(
                                    symbol=sym,
                                    live_setup_id=live_setup_id,
                                    trade_generation=session_doc.get("trade_generation"),
                                    decision="submitted",
                                    reason=None,
                                    live_line_ref=close_ref or None,
                                    tp_qty=format(tp_qty, "f"),
                                    tp_state_before=tp_state_before,
                                    tp_state_after=str(lifecycle.get("tp_state") or ""),
                                    actual_exchange_writes=int(tp_out.get("actual_exchange_writes") or 0),
                                    order_id=str(oid_tp) if oid_tp else None,
                                )
                            except Exception:
                                pass
                            try:
                                from .hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write

                                apply_central_state_snapshot_dual_write(session_doc)
                            except Exception:
                                pass
                    elif tp_out.get("exchange_status_unknown"):
                        lifecycle["tp_state"] = TP_UNKNOWN
                    else:
                        lifecycle["tp_state"] = TP_REJECTED

    if not position_reconcile_blocked and executor is not None and close_line:
        try:
            from types import SimpleNamespace

            from .hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1

            rh_accounting = accounting
            if short_primary:
                if short_qty > 0:
                    rh_accounting = SimpleNamespace(
                        long_qty=long_qty if long_qty > 0 else accounting_long,
                        short_qty=short_qty,
                    )
            elif long_qty > 0:
                rh_accounting = SimpleNamespace(
                    long_qty=long_qty,
                    short_qty=short_qty if short_qty > 0 else accounting_short,
                )
            rehedge_out = process_automatic_rehedge_v1(
                symbol=sym,
                live_setup_id=live_setup_id,
                session_doc=session_doc,
                preview=preview,
                accounting=rh_accounting,
                executor=executor,
                chart_session=chart_session,
                submit_rehedge_fn=submit_rehedge_fn,
                last_price=snap.last_price if snap else None,
                mark_price=snap.mark_price if snap else None,
            )
            if rehedge_out and not rehedge_out.get("skipped"):
                writes += int(rehedge_out.get("actual_exchange_writes") or 0)
                tp_events.append(rehedge_out)
                lifecycle = merge_lifecycle(session_doc)
        except Exception:
            pass

    if not position_reconcile_blocked:
        secondary_tp_out = _process_secondary_manual_partial_tp(
            symbol=sym,
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            preview=preview,
            long_qty=long_qty,
            short_qty=short_qty,
            cum_hedge=cum_hedge,
            step=step,
            short_primary=short_primary,
            executor=executor,
            chart_session=chart_session,
            submit_tp_fn=submit_tp_fn,
            book_rows=book_rows if book_confirmed else None,
            book_confirmed=book_confirmed,
        )

        if secondary_tp_out is not None:
            writes += int(
                secondary_tp_out.get("actual_exchange_writes") or 0
            )
            tp_events.append(secondary_tp_out)
            lifecycle = merge_lifecycle(session_doc)

    exit_coord_out = None
    if partial_tp_fill_confirmed:
        session_doc["hedge_close_25_fill_confirmed"] = True
        try:
            from .hlm_order_exchange_lifecycle_integration_v1 import mark_hedge_close_25_execution_accounting_complete

            mark_hedge_close_25_execution_accounting_complete(session_doc)
        except Exception:
            pass
        lifecycle = merge_lifecycle(session_doc)
        if lifecycle.get("first_tp_done") or lifecycle.get("tp_ack"):
            lifecycle["tp_state"] = TP_FILLED
        persist_lifecycle(session_doc, lifecycle)

    close_rest_out = None
    if position_reconcile_blocked:
        close_rest_out = {"ok": True, "skipped": True, "reason": "position_reconciliation_pending"}
    try:
        from types import SimpleNamespace

        from .hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

        if not position_reconcile_blocked:
            cr_accounting = accounting
            if long_qty > 0:
                cr_accounting = SimpleNamespace(
                    long_qty=long_qty,
                    short_qty=short_qty if short_qty > 0 else accounting_short,
                    short_avg=getattr(accounting, "short_avg", None) if accounting else None,
                )
            close_rest_out = process_automatic_close_rest_v1(
                symbol=sym,
                live_setup_id=live_setup_id,
                session_doc=session_doc,
                accounting=cr_accounting,
                executor=executor,
                submit_close_rest_fn=submit_close_rest_fn,
                partial_tp_fill_confirmed=partial_tp_fill_confirmed,
                last_price=snap.last_price if snap else None,
                mark_price=snap.mark_price if snap else None,
                preview=preview,
            )
            if close_rest_out and not close_rest_out.get("skipped"):
                writes += int(close_rest_out.get("actual_exchange_writes") or 0)
                lifecycle = merge_lifecycle(session_doc)
    except Exception:
        close_rest_out = {"ok": False, "error": "close_rest_tick_failed"}

    coord_partial_tp_fill = bool(
        partial_tp_fill_confirmed or filled_partial_tp_order_ids
    )
    if (
        not coord_partial_tp_fill
        and close_rest_out
        and close_rest_out.get("close_rest_sibling_reconcile_required")
        and session_doc.get("hedge_close_25_fill_confirmed")
    ):
        coord_partial_tp_fill = True

    if coord_partial_tp_fill or close_rest_fill_confirmed or hedge_final_close_fill_confirmed:
        try:
            from .hlm_live_exit_order_coordination_v1 import process_exit_order_coordination_v1

            exit_coord_out = process_exit_order_coordination_v1(
                symbol=sym,
                live_setup_id=live_setup_id,
                session_doc=session_doc,
                preview=preview,
                accounting=accounting,
                executor=executor,
                open_orders=book_rows if book_confirmed else open_orders,
                partial_tp_fill_confirmed=coord_partial_tp_fill,
                close_rest_fill_confirmed=close_rest_fill_confirmed,
                hedge_final_close_fill_confirmed=hedge_final_close_fill_confirmed,
                filled_partial_tp_order_id=filled_partial_tp_order_id,
                filled_partial_tp_order_ids=filled_partial_tp_order_ids,
                cancel_close_rest_fn=cancel_close_rest_fn,
                cancel_partial_tp_fn=cancel_partial_tp_fn,
                submit_rehedge_qty_amend_fn=submit_rehedge_qty_amend_fn,
                submit_qty_amend_fn=submit_rehedge_qty_amend_fn,
            )
            writes += int(exit_coord_out.get("actual_exchange_writes") or 0)
            lifecycle = merge_lifecycle(session_doc)
        except Exception:
            exit_coord_out = {"ok": False, "error": "exit_order_coordination_failed"}
        if partial_tp_fill_confirmed or coord_partial_tp_fill:
            try:
                from .hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write

                apply_central_state_snapshot_dual_write(session_doc)
            except Exception:
                pass

    rehedge_coord_out = None
    try:
        from .hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1

        rehedge_coord_out = process_rehedge_coordination_tick_v1(
            symbol=sym,
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            preview=preview,
            accounting=accounting,
            executor=executor,
            open_orders=book_rows if book_confirmed else open_orders,
            submit_qty_amend_fn=submit_rehedge_qty_amend_fn,
            cancel_close_rest_fn=cancel_close_rest_fn,
        )
        if rehedge_coord_out and int(rehedge_coord_out.get("actual_exchange_writes") or 0):
            writes += int(rehedge_coord_out.get("actual_exchange_writes") or 0)
            lifecycle = merge_lifecycle(session_doc)
    except Exception:
        rehedge_coord_out = {"ok": False, "error": "rehedge_coordination_failed"}

    if not (coord_partial_tp_fill or close_rest_fill_confirmed or hedge_final_close_fill_confirmed):
        try:
            from .hlm_live_exit_order_coordination_v1 import process_exit_order_coordination_v1

            exit_reconcile_out = process_exit_order_coordination_v1(
                symbol=sym,
                live_setup_id=live_setup_id,
                session_doc=session_doc,
                preview=preview,
                accounting=accounting,
                executor=executor,
                open_orders=book_rows if book_confirmed else open_orders,
                cancel_close_rest_fn=cancel_close_rest_fn,
                cancel_partial_tp_fn=cancel_partial_tp_fn,
                submit_rehedge_qty_amend_fn=submit_rehedge_qty_amend_fn,
                submit_qty_amend_fn=submit_rehedge_qty_amend_fn,
            )
            if exit_reconcile_out and int(exit_reconcile_out.get("actual_exchange_writes") or 0):
                writes += int(exit_reconcile_out.get("actual_exchange_writes") or 0)
                lifecycle = merge_lifecycle(session_doc)
            if exit_coord_out is None:
                exit_coord_out = exit_reconcile_out
            elif isinstance(exit_coord_out, dict) and isinstance(exit_reconcile_out, dict):
                exit_coord_out = {**exit_coord_out, **{k: v for k, v in exit_reconcile_out.items() if v}}
        except Exception:
            pass

    persist_lifecycle(session_doc, lifecycle)
    out.update(
        {
            "skipped": False,
            "actual_exchange_writes": writes,
            "hedge_events": hedge_events,
            "tp_events": tp_events,
            "close_rest": close_rest_out,
            "exit_order_coordination": exit_coord_out,
            "rehedge_coordination": rehedge_coord_out,
            "position_reconciliation_blocked": position_reconcile_blocked,
            "lifecycle": lifecycle_panel_snapshot(lifecycle, gate=gate),
            "timing": timing.to_dict(),
        }
    )
    return _attach_p1hfg_trade_coordinator_shadow(
        session_doc=session_doc,
        symbol=sym,
        live_setup_id=live_setup_id,
        accounting=accounting,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        out=out,
    )


def _process_secondary_manual_partial_tp(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    long_qty: Decimal,
    short_qty: Decimal,
    cum_hedge: Decimal,
    step: Decimal | None,
    short_primary: bool,
    executor: Any | None,
    chart_session: Any | None,
    submit_tp_fn: Any | None,
    book_rows: list[dict[str, Any]] | None,
    book_confirmed: bool,
) -> dict[str, Any] | None:
    """Submit only an independently assigned additional partial TP."""
    from hlm.core.trading_manager.partial_tp_reuse import (
        secondary_partial_tp_assignment_eligible,
    )
    from .hlm_hedge_lifecycle_v1 import second_hedge_partial_tp_qty
    from .hlm_live_partial_tp_bind_v1 import bind_partial_tp_after_create
    from .hlm_trade_coordinator_v1 import ACTION_HEDGE_CLOSE_25

    if (
        executor is None
        or submit_tp_fn is None
        or preview is None
        or book_rows is None
        or not book_confirmed
    ):
        return None

    hedge_qty = long_qty if short_primary else short_qty

    candidates = [
        row
        for row in preview.get("action_lines") or []
        if isinstance(row, dict)
        and row.get("hedge_action") == "hedge_close_25"
        and secondary_partial_tp_assignment_eligible(
            session_doc=session_doc,
            preview=preview,
            live_line_ref=str(row.get("live_line_ref") or ""),
            hedge_qty=hedge_qty,
        )
    ]

    if len(candidates) != 1:
        return None

    line = candidates[0]
    ref = str(line["live_line_ref"])

    qty = second_hedge_partial_tp_qty(
        confirmed_hedge_qty=hedge_qty,
        filled_initial_hedge_qty=cum_hedge,
        step=step,
        order_map=session_doc.get("order_map") or {},
        open_orders=book_rows,
        open_orders_snapshot_ok=book_confirmed,
    )

    if qty <= 0:
        return None

    trigger = _authoritative_trigger_for_line(
        symbol=symbol,
        line=line,
        chart_session=chart_session,
    )

    if trigger is None:
        trigger = Decimal(str(
            line.get("trigger_price_exchange") or "0"
        ))

    if not trigger.is_finite() or trigger <= 0:
        return None

    prepare = (
        _first_partial_long_tp_prep
        if short_primary
        else _first_partial_tp_prep
    )

    prep = prepare(
        symbol=symbol,
        live_setup_id=live_setup_id,
        live_line_ref=ref,
        trigger_price=trigger,
        qty=qty,
    )

    if not prep.get("ok"):
        return {
            "ok": False,
            "skipped": True,
            "reason": prep.get("error") or "secondary_tp_prepare_failed",
            "actual_exchange_writes": 0,
            "live_line_ref": ref,
        }

    denied = _coordinator_exchange_gate(
        action=ACTION_HEDGE_CLOSE_25,
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting_long=long_qty,
        accounting_short=short_qty,
        open_orders=book_rows,
        open_orders_snapshot_ok=book_confirmed,
        preview=preview,
        source_path="p1hfg_secondary_manual_partial_tp_submit",
        requested_partial_tp_ref=ref,
    )

    if denied:
        return {
            "ok": False,
            "skipped": True,
            "reason": "coordinator_denied_secondary_partial_tp",
            "trade_coordinator_enforcement": denied,
            "actual_exchange_writes": 0,
            "live_line_ref": ref,
        }

    try:
        result = submit_tp_fn(prep=prep)

        if not isinstance(result, dict):
            result = {
                "ok": False,
                "exchange_status_unknown": True,
                "reason": "secondary_tp_submit_response_invalid",
            }

    except Exception as exc:
        result = {
            "ok": False,
            "exchange_status_unknown": True,
            "reason": "secondary_tp_submit_exception",
            "error": type(exc).__name__,
        }

    result["live_line_ref"] = ref
    result["partial_tp_primary"] = False

    if result.get("ok"):
        try:
            result["partial_tp_bind"] = bind_partial_tp_after_create(
                session_doc=session_doc,
                preview=preview,
                live_line_ref=ref,
                line=line,
                expected_qty=qty,
                expected_trigger=trigger,
                executor=executor,
                symbol=symbol,
                open_orders_before=book_rows,
                submit_prep=prep,
                primary_tp=False,
            )

        except Exception as exc:
            result["partial_tp_bind"] = {
                "bound": False,
                "reason": "secondary_tp_binding_exception",
                "error": type(exc).__name__,
            }

    _coordinator_finalize_submit(
        action=ACTION_HEDGE_CLOSE_25,
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        submit_out=result,
    )

    return result


def _first_partial_tp_prep(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    trigger_price: Decimal,
    qty: Decimal,
) -> dict[str, Any]:
    """Lab U partial TP market shape (no prepare-only assert)."""
    sym = symbol.upper()
    px = format(trigger_price, "f")
    return {
        "ok": True,
        "action": HEDGE_CLOSE_LINE_ACTION,
        "leg": "short_partial_tp",
        "endpoint": "POST /v5/position/trading-stop",
        "order_link_id": hedge_line_order_link_id(live_setup_id, live_line_ref, hedge_action=HEDGE_CLOSE_LINE_ACTION),
        "body": {
            "category": "linear",
            "symbol": sym,
            "positionIdx": 2,
            "tpslMode": "Partial",
            "takeProfit": px,
            "tpSize": format(qty, "f"),
            "tpOrderType": "Market",
            "tpTriggerBy": "LastPrice",
        },
        "canonical_om_ref": "CentralOrderOperations.set_short_take_profit_partial",
    }


def _first_partial_long_tp_prep(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    trigger_price: Decimal,
    qty: Decimal,
) -> dict[str, Any]:
    """SHORT-primary partial LONG hedge TP (trading-stop idx 1)."""
    sym = symbol.upper()
    px = format(trigger_price, "f")
    return {
        "ok": True,
        "action": HEDGE_CLOSE_LINE_ACTION,
        "leg": "long_partial_tp",
        "endpoint": "POST /v5/position/trading-stop",
        "order_link_id": hedge_line_order_link_id(live_setup_id, live_line_ref, hedge_action=HEDGE_CLOSE_LINE_ACTION),
        "body": {
            "category": "linear",
            "symbol": sym,
            "positionIdx": 1,
            "tpslMode": "Partial",
            "takeProfit": px,
            "tpSize": format(qty, "f"),
            "tpOrderType": "Market",
            "tpTriggerBy": "LastPrice",
        },
        "canonical_om_ref": "CentralOrderOperations.set_long_take_profit_partial",
    }


def initial_target(long_qty: Decimal, step: Decimal | None) -> Decimal:
    from .hlm_hedge_targets_v1 import initial_hedge_qty

    return initial_hedge_qty(long_qty, step=step)


def plan_p1hfg_hedge_open(
    *,
    preview: dict[str, Any],
    long_qty: Decimal,
    short_qty: Decimal,
    order_map: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only plan for UI / observe worker."""
    sym = str(preview.get("symbol") or "").upper()
    from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview

    snap = exchange_snapshot_for_preview(preview, {"readiness_variant": "B"})
    snap.long_qty = long_qty
    snap.short_qty = short_qty
    step = qty_step(sym)
    qty_plan = net_initial_hedge_open_qty(
        long_qty=long_qty,
        short_qty=short_qty,
        snap=snap,
        order_map=order_map or {},
        step=step,
    )
    cum = qty_plan.get("qty") if qty_plan.get("ok") else Decimal("0")
    if isinstance(cum, Decimal):
        tp_qty = first_hedge_partial_tp_qty(cum, step=step)
    else:
        tp_qty = Decimal("0")
    return {
        "qty_plan": {k: (format(v, "f") if isinstance(v, Decimal) else v) for k, v in qty_plan.items()},
        "first_partial_tp_qty_if_full_hedge": format(tp_qty, "f"),
        "gate": hedge_execution_status(),
    }


def cancel_open_hedge_orders_plan(
    *,
    session_doc: dict[str, Any],
    open_orders: list[dict[str, Any]],
    setup_id: str = "",
    preview: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Backward-compatible list shape for tests (diagnostic)."""
    plan = plan_open_hedge_cancels(
        session_doc=session_doc,
        open_orders=open_orders,
        setup_id=setup_id or str(session_doc.get("live_setup_id") or "").replace("-live", ""),
        preview=preview,
    )
    return list(plan.get("pending_cancels") or [])