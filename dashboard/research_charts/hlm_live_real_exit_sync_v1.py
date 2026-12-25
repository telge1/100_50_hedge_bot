"""REAL dynamic exit sync — plan + submit trading stops (gated)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_combined_be_v1 import compute_combined_be
from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_execution_v1 import HlmLiveRealExecutor
from .hlm_live_real_exit_leg_v1 import (
    apply_sync_leg_result,
    maybe_record_applied_exit_revision,
    merge_exit_leg_into_store,
)
from .hlm_position_model_v1 import HlmPositionSnapshot
from .hlm_setup_ledger_v1 import HlmAccountingState


def _trace(event_type: str, payload: dict[str, Any], *, symbol: str | None = None) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(stage="worker", event_type=event_type, payload=payload, symbol=symbol)
    except Exception:
        pass


def _prep_ok(prep: dict[str, Any]) -> bool:
    if prep.get("blocked") or str(prep.get("status") or "") == "BLOCKED":
        return False
    if prep.get("ok"):
        return True
    if str(prep.get("status") or "") == "PREPARED":
        return True
    rep = prep.get("replace_plan")
    return isinstance(rep, dict) and bool(rep.get("ok"))


def _leg_target_price(sync: dict[str, Any], leg: str, exit_levels: dict[str, Any] | None) -> str | None:
    from .hlm_live_real_exit_leg_v1 import leg_target_from_plan

    return leg_target_from_plan(sync, leg, exit_levels)


def sync_dynamic_exits_to_real_exchange(
    *,
    symbol: str,
    setup_id: str,
    accounting: HlmAccountingState,
    position_snapshot: HlmPositionSnapshot | None,
    existing_legs: dict[str, Any] | None,
    live_setup_id: str,
    executor: HlmLiveRealExecutor | None = None,
    manual_drag_leg: str | None = None,
    manual_drag_price: Decimal | None = None,
    exit_levels: dict[str, Any] | None = None,
    sync_plan: dict[str, Any] | None = None,
    skip_automatic_sync: bool = False,
    skip_reason: str | None = None,
    composite_exit_revision: str | None = None,
    session_doc: dict[str, Any] | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    open_orders_snapshot_ok: bool = True,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Mirror mock exit sync — submits Full TP/SL when REAL consent armed."""
    levels = exit_levels or {}
    phase_initial = str(levels.get("exit_phase") or "") == "initial"
    if sync_plan is None and phase_initial:
        from .hlm_exit_sync_v1 import plan_initial_primary_tp_exit_sync
        from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

        profile = direction_profile_for_real(session_doc or {}, preview)
        sync = plan_initial_primary_tp_exit_sync(
            symbol=symbol,
            setup_id=setup_id,
            accounting=accounting,
            exit_levels=levels,
            existing_legs=existing_legs or {},
            manual_drag_leg=manual_drag_leg,
            manual_drag_price=manual_drag_price,
            profile=profile,
        )
    elif sync_plan is None:
        from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

        _dyn_profile = direction_profile_for_real(session_doc or {}, preview)
        sync = plan_dynamic_be_exit_sync(
            symbol=symbol,
            setup_id=setup_id,
            accounting=accounting,
            position_snapshot=position_snapshot,
            calculated_at="real",
            exit_levels=levels,
            existing_legs=existing_legs or {},
            manual_drag_leg=manual_drag_leg,
            manual_drag_price=manual_drag_price,
            profile=_dyn_profile,
        )
    else:
        sync = sync_plan
    out: dict[str, Any] = {
        "ok": sync.get("status") in ("PREPARED", "PREPARED_DL006_FULL_CLOSE"),
        "sync_plan": sync,
        "legs": {},
        "actual_exchange_writes": 0,
        "prepare_only": not real_execution_armed(),
        "exit_levels": levels,
    }
    auth_meta: dict[str, Any] | None = None
    if not skip_automatic_sync and session_doc is not None:
        if phase_initial:
            from .hlm_live_real_initial_tp_authorization_v1 import initial_long_tp_worker_writes_authorized

            auth_meta = initial_long_tp_worker_writes_authorized(
                session_doc=session_doc,
                symbol=symbol,
                live_setup_id=live_setup_id,
                accounting=accounting,
                open_orders=open_orders,
                open_orders_snapshot_ok=open_orders_snapshot_ok,
                preview=preview,
                setup_id=setup_id,
                stage_coordinator_intent=False,
            )
        else:
            from .hlm_live_real_dynamic_be_authorization_v1 import dynamic_be_exit_worker_writes_authorized

            auth_meta = dynamic_be_exit_worker_writes_authorized(
                session_doc=session_doc,
                symbol=symbol,
                live_setup_id=live_setup_id,
                accounting=accounting,
                open_orders=open_orders,
                open_orders_snapshot_ok=open_orders_snapshot_ok,
                preview=preview,
                stage_coordinator_intent=False,
            )
        if not auth_meta.get("authorized"):
            return {
                "ok": False,
                "blocked": True,
                "reason": auth_meta.get("reason"),
                "authorization_blockers": [auth_meta.get("reason")],
                "trade_coordinator_enforcement": auth_meta.get("trade_coordinator_enforcement"),
                "sync_plan": sync,
            }

    if skip_automatic_sync:
        out.update({"ok": True, "skipped": True, "skip_reason": skip_reason or "exit_revision_current"})
        _trace(
            "real_be_exit_sync_skipped",
            {"skip_reason": skip_reason, "composite_exit_revision": composite_exit_revision},
            symbol=symbol.upper(),
        )
        return out
    if accounting.long_qty <= 0 and accounting.short_qty <= 0:
        out.update({"ok": True, "skipped": True, "reason": "both_positions_flat"})
        return out
    if not out["ok"]:
        out["reason"] = sync.get("reason") or sync.get("status")
        return out
    be = None if phase_initial else compute_combined_be(accounting, position_snapshot, calculated_at="real")
    ex = executor or HlmLiveRealExecutor()
    legs_plan = sync.get("legs") or {}

    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    _profile = direction_profile_for_real(session_doc or {}, preview)
    _hedge_sl_leg = _profile.dynamic_hedge_sl_exit_leg_key
    _hedge_flat = accounting.short_qty <= 0 if _hedge_sl_leg == "short_sl" else accounting.long_qty <= 0
    if _hedge_flat and (existing_legs or {}).get(_hedge_sl_leg):
        out["legs"][_hedge_sl_leg] = {"cancel_obsolete": True}
        if real_execution_armed():
            if _hedge_sl_leg == "short_sl":
                cancel = ex.clear_obsolete_short_sl(symbol=symbol)
            else:
                cancel = ex.clear_obsolete_long_sl(symbol=symbol)
            out["legs"][_hedge_sl_leg]["cancel"] = cancel
            out["actual_exchange_writes"] += int(cancel.get("actual_exchange_writes") or 0)
        else:
            out["legs"][_hedge_sl_leg]["cancel"] = {"ok": True, "prepare_only": True}

    coordinator_intent_staged = False
    staged_action_id: str | None = None
    last_submit: dict[str, Any] | None = None
    submit_fault: BaseException | None = None
    try:
        from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows

        from .hlm_native_exit_order_binding_v1 import bind_native_exit_rest_after_trading_stop

        for leg, prep in legs_plan.items():
            if not isinstance(prep, dict) or not _prep_ok(prep):
                continue
            if leg == "short_sl" and (accounting.short_qty <= 0 or phase_initial):
                continue
            if leg == "long_sl" and (accounting.long_qty <= 0 or phase_initial):
                continue
            if leg == "long_tp" and accounting.long_qty <= 0:
                continue
            if leg == "short_tp" and accounting.short_qty <= 0:
                continue
            want = _leg_target_price(sync, leg, levels)
            if manual_drag_leg != leg and want:
                from .hlm_live_real_exit_lifecycle_v1 import manual_override_map
                from .hlm_live_real_store_v1 import load_real_session

                fresh_doc: dict[str, Any] | None
                try:
                    loaded = load_real_session(symbol.upper(), live_setup_id)
                    fresh_doc = dict(loaded) if loaded else None
                except Exception:
                    fresh_doc = None
                if not fresh_doc:
                    out["legs"][leg] = {
                        "skipped_stale_override": True,
                        "reason": "fresh_session_read_failed",
                    }
                    _trace(
                        "real_be_exit_sync_skipped",
                        {
                            "skip_reason": "fresh_session_read_failed",
                            "leg": leg,
                            "planned_target": want,
                        },
                        symbol=symbol.upper(),
                    )
                    continue
                fresh_price = manual_override_map(fresh_doc).get(leg)
                if fresh_price is not None and str(fresh_price) != str(want):
                    out["legs"][leg] = {
                        "skipped_stale_override": True,
                        "fresh_override_price": fresh_price,
                        "stale_plan_target": want,
                    }
                    _trace(
                        "real_be_exit_sync_skipped",
                        {
                            "skip_reason": "stale_manual_override_superseded",
                            "leg": leg,
                            "planned_target": want,
                            "fresh_override_price": fresh_price,
                        },
                        symbol=symbol.upper(),
                    )
                    continue
            prev = (existing_legs or {}).get(leg) or {}
            pend = str(prev.get("confirmation_status") or "")
            if (
                want
                and str(prev.get("confirmed_price") or prev.get("exchange_confirmed_price") or "") == str(want)
                and pend in ("exchange_confirmed", "api_ack_pending_rest", "api_ack_only")
                and not manual_drag_leg
            ):
                row = apply_sync_leg_result(
                    out["legs"],
                    leg=leg,
                    symbol=symbol,
                    session_doc=session_doc or {},
                    prep=prep,
                    submit=None,
                    existing_legs=existing_legs,
                    want_price=want,
                    exit_revision=composite_exit_revision,
                    executor=ex,
                    unchanged=True,
                )
                out["legs"][leg] = {**row, "unchanged": True}
                continue
            out["legs"][leg] = {"prepare": prep}
            if real_execution_armed():
                if (
                    session_doc is not None
                    and auth_meta
                    and auth_meta.get("enforcement") == "on"
                    and not coordinator_intent_staged
                ):
                    if phase_initial:
                        from .hlm_live_real_initial_tp_authorization_v1 import (
                            initial_long_tp_worker_writes_authorized,
                        )

                        auth_meta = initial_long_tp_worker_writes_authorized(
                            session_doc=session_doc,
                            symbol=symbol,
                            live_setup_id=live_setup_id,
                            accounting=accounting,
                            open_orders=open_orders,
                            open_orders_snapshot_ok=open_orders_snapshot_ok,
                            preview=preview,
                            setup_id=setup_id,
                            stage_coordinator_intent=True,
                        )
                    else:
                        from .hlm_live_real_dynamic_be_authorization_v1 import (
                            dynamic_be_exit_worker_writes_authorized,
                        )

                        auth_meta = dynamic_be_exit_worker_writes_authorized(
                            session_doc=session_doc,
                            symbol=symbol,
                            live_setup_id=live_setup_id,
                            accounting=accounting,
                            open_orders=open_orders,
                            open_orders_snapshot_ok=open_orders_snapshot_ok,
                            preview=preview,
                            stage_coordinator_intent=True,
                        )
                    coordinator_intent_staged = True
                    staged_action_id = str(
                        ((auth_meta.get("gate") or {}).get("action_id") or "")
                    ) or None
                open_before_leg: list[dict[str, Any]] = list(open_orders or [])
                if not open_before_leg and ex is not None:
                    open_before_leg = fetch_open_order_rows(ex, symbol=symbol.upper())
                sub = ex.submit_trading_stop_prep(prep, symbol=symbol, setup_id=setup_id)
                out["legs"][leg]["submit"] = sub
                last_submit = sub
                out["actual_exchange_writes"] += int(sub.get("actual_exchange_writes") or 0)
                leg_row = apply_sync_leg_result(
                    out["legs"],
                    leg=leg,
                    symbol=symbol,
                    session_doc=session_doc or {},
                    prep=prep,
                    submit=sub,
                    existing_legs=existing_legs,
                    want_price=want,
                    exit_revision=composite_exit_revision,
                    executor=ex,
                )
                merge_exit_leg_into_store(out["legs"], leg, leg_row)
                if (
                    session_doc is not None
                    and leg in ("long_tp", "short_sl", "short_tp", "long_sl")
                    and isinstance(leg_row, dict)
                ):
                    sess_legs = dict(session_doc.get("exit_legs") or {})
                    merge_exit_leg_into_store(sess_legs, leg, out["legs"].get(leg) or leg_row)
                    session_doc["exit_legs"] = sess_legs
                    bind_meta = bind_native_exit_rest_after_trading_stop(
                        session_doc,
                        leg=leg,
                        symbol=symbol,
                        executor=ex,
                        open_orders_before=open_before_leg,
                        poll_for_delayed_row=bool(sub.get("exchange_success")),
                    )
                    if bind_meta.get("bound"):
                        bound_row = dict((session_doc.get("exit_legs") or {}).get(leg) or {})
                        merge_exit_leg_into_store(out["legs"], leg, bound_row)
                append_audit_event(
                    symbol=symbol,
                    live_setup_id=live_setup_id,
                    event_type="trading_stop_sync",
                    payload={
                        "setup_id": setup_id,
                        "leg": leg,
                        "combined_be": be.to_dict() if be else None,
                        "order_params": prep.get("body") or (prep.get("replace_plan") or {}).get("body"),
                        "exchange_confirm": sub.get("confirm"),
                        "actual_exchange_writes": int(sub.get("actual_exchange_writes") or 0),
                        "exit_levels": levels,
                    },
                )
    except BaseException as exc:
        submit_fault = exc
        raise
    finally:
        if session_doc is not None and coordinator_intent_staged:
            action_id = staged_action_id or (
                (auth_meta.get("gate") or {}).get("action_id") if auth_meta else None
            )
            if phase_initial:
                from .hlm_live_real_initial_tp_authorization_v1 import (
                    finalize_initial_long_tp_coordinator_intent,
                    recover_initial_long_tp_coordinator_intent_on_fault,
                )

                if submit_fault is not None:
                    recover_initial_long_tp_coordinator_intent_on_fault(
                        session_doc=session_doc,
                        symbol=symbol,
                        live_setup_id=live_setup_id,
                        action_id=str(action_id) if action_id else None,
                        error_type=type(submit_fault).__name__,
                        message=str(submit_fault),
                    )
                elif last_submit is not None:
                    finalize_initial_long_tp_coordinator_intent(
                        session_doc=session_doc,
                        symbol=symbol,
                        live_setup_id=live_setup_id,
                        submit_out=last_submit,
                        action_id=str(action_id) if action_id else None,
                    )
            else:
                from .hlm_live_real_dynamic_be_authorization_v1 import (
                    finalize_dynamic_be_exit_coordinator_intent,
                    recover_dynamic_be_exit_coordinator_intent_on_fault,
                )

                if submit_fault is not None:
                    recover_dynamic_be_exit_coordinator_intent_on_fault(
                        session_doc=session_doc,
                        symbol=symbol,
                        live_setup_id=live_setup_id,
                        action_id=str(action_id) if action_id else None,
                        error_type=type(submit_fault).__name__,
                        message=str(submit_fault),
                    )
                elif last_submit is not None:
                    finalize_dynamic_be_exit_coordinator_intent(
                        session_doc=session_doc,
                        symbol=symbol,
                        live_setup_id=live_setup_id,
                        submit_out=last_submit,
                        action_id=str(action_id) if action_id else None,
                    )
    if (
        session_doc is not None
        and composite_exit_revision
        and not skip_automatic_sync
        and accounting is not None
    ):
        maybe_record_applied_exit_revision(
            session_doc,
            revision=composite_exit_revision,
            accounting=accounting,
            exit_levels=levels,
            legs=out.get("legs") or {},
        )
    if session_doc is not None and live_setup_id and not phase_initial:
        from .hlm_live_real_dynamic_be_authorization_v1 import (
            try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed,
        )

        try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed(
            session_doc=session_doc,
            symbol=symbol,
            live_setup_id=live_setup_id,
        )
    _trace(
        "real_be_exit_sync_applied",
        {
            "composite_exit_revision": composite_exit_revision,
            "legs": list(out["legs"].keys()),
            "writes": out["actual_exchange_writes"],
        },
        symbol=symbol.upper(),
    )
    return out