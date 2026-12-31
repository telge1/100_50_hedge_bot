"""Coordinator pending-intent reservation, conflict checks, and finalization."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from hlm.core.state_machine.lifecycle_merge import HEDGE_FILLED
from hlm.core.state_machine.snapshot_derive import (
    PENDING_INTENT_SCHEMA,
    TERMINAL_PENDING_INTENT_STATUSES,
    normalize_pending_intent,
)

from .coordinator_evaluate import (
    ACTION_CLOSE_REST_CANCEL,
    ACTION_CLOSE_REST_QTY_AMEND,
    ACTION_DYNAMIC_BE_EXIT_SYNC,
    ACTION_ENTRY_LIMIT_AMEND,
    ACTION_HEDGE_OPEN_50,
    ACTION_HEDGE_CLOSE_25,
    ACTION_MAIN_LONG_OPEN,
    ACTION_MAIN_SHORT_OPEN,
    ACTION_ORDER_TRIGGER_AMEND,
    ACTION_REHEDGE_QTY_AMEND,
    HlmPendingIntentConflictError,
    HlmPendingIntentPersistError,
    _AMEND_WRITE_ACTIONS,
    trade_coordinator_enforcement_enabled,
)
from .coordinator_runtime_ports import (
    COORDINATOR_PORT_MISSING_ENTRY_LINK,
    COORDINATOR_PORT_MISSING_MUTATE,
    COORDINATOR_PORT_MISSING_PERSIST,
    coordinator_runtime_ports,
    entry_order_link_identity_ports_ready,
)


def _trace_pending_intent(**kwargs: Any) -> None:
    hook = coordinator_runtime_ports().trace_pending_intent_transition
    if hook is None:
        return
    try:
        hook(**kwargs)
    except Exception:
        pass


def _assert_no_conflicting_pending(
    doc: dict[str, Any],
    *,
    action: str,
    action_id: str,
    live_line_ref: str | None = None,
) -> None:
    existing = normalize_pending_intent(doc.get("pending_intent"))
    if not existing or not existing.get("action_id"):
        return
    status = str(existing.get("status") or "pending").lower()
    if status in TERMINAL_PENDING_INTENT_STATUSES:
        return
    existing_id = str(existing.get("action_id"))
    if existing_id == action_id:
        return
    if status == "acked" and str(existing.get("action") or "") != action:
        return
    if (
        status == "acked"
        and action == ACTION_HEDGE_CLOSE_25
        and existing.get("action") == ACTION_HEDGE_CLOSE_25
        and live_line_ref
    ):
        lifecycle = doc.get("hedge_lifecycle_p1hfg") or {}
        primary_oid = str(lifecycle.get("tp_order_id") or "")
        previous_ref = str(existing.get("live_line_ref") or "")
        omap = doc.get("order_map") or {}

        if previous_ref:
            candidates = [omap.get(previous_ref) or {}]
        else:
            candidates = [
                row
                for row in omap.values()
                if isinstance(row, dict)
                and row.get("partial_tp_primary") is True
                and str(row.get("order_id") or "") == primary_oid
            ]

        if len(candidates) == 1:
            bound = candidates[0]
            bound_oid = str(bound.get("order_id") or "")
            expected_oid = str(existing.get("order_id") or "")
            expected_link = str(existing.get("order_link_id") or "")

            if (
                bound.get("hedge_action") == "hedge_close_25"
                and bound_oid
                and doc.get("trade_generation") is not None
                and str(bound.get("trade_generation")) == str(
                    doc.get("trade_generation")
                )
                and bound.get("live_setup_id") == doc.get("live_setup_id")
                and (not expected_oid or expected_oid == bound_oid)
                and (
                    not expected_link
                    or expected_link == str(bound.get("order_link_id") or "")
                )
                and (previous_ref or lifecycle.get("tp_ack"))
                and previous_ref != live_line_ref
                and not (omap.get(live_line_ref) or {}).get("order_id")
            ):
                return

    if status == "unknown":
        _trace_pending_intent(
            transition="intent_conflict",
            symbol=str(doc.get("symbol") or ""),
            live_setup_id=str(doc.get("live_setup_id") or ""),
            action=action,
            action_id=action_id,
            from_status=status,
            reason=f"unknown_pending_intent:{existing_id}",
            trade_generation=doc.get("trade_generation"),
        )
        raise HlmPendingIntentConflictError(f"unknown_pending_intent:{existing_id}")
    _trace_pending_intent(
        transition="intent_conflict",
        symbol=str(doc.get("symbol") or ""),
        live_setup_id=str(doc.get("live_setup_id") or ""),
        action=action,
        action_id=action_id,
        from_status=status,
        reason=f"pending_intent_in_flight:{existing_id}",
        trade_generation=doc.get("trade_generation"),
    )
    raise HlmPendingIntentConflictError(f"pending_intent_in_flight:{existing_id}")


def stage_pending_intent_for_write(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action: str,
    action_id: str,
    live_line_ref: str | None = None,
) -> dict[str, Any]:
    pi = normalize_pending_intent(
        {
            "schema": PENDING_INTENT_SCHEMA,
            "action_id": action_id,
            "action": action,
            "status": "pending",
            "started_at": time.time(),
        }
    )
    assert pi is not None

    if live_line_ref is not None:
        if action != ACTION_HEDGE_CLOSE_25 or not str(live_line_ref).strip():
            raise HlmPendingIntentConflictError(
                "invalid_partial_tp_pending_identity"
            )

        pi["live_line_ref"] = str(live_line_ref).strip()
        pi["trade_generation"] = session_doc.get("trade_generation")

    sym = symbol.upper()
    sid = str(live_setup_id or "")
    enforcement = trade_coordinator_enforcement_enabled()
    ports = coordinator_runtime_ports()
    mutate = ports.mutate_real_session
    stale_type = ports.session_revision_stale_error_type

    def mutator(doc: dict[str, Any]) -> None:
        _assert_no_conflicting_pending(
            doc,
            action=action,
            action_id=action_id,
            live_line_ref=live_line_ref,
        )
        doc["pending_intent"] = dict(pi)

    if mutate is None:
        raise HlmPendingIntentPersistError(COORDINATOR_PORT_MISSING_MUTATE)

    try:
        updated = mutate(sym, sid, mutator, base_doc=session_doc)
        session_doc.clear()
        session_doc.update(updated)
    except HlmPendingIntentConflictError:
        raise
    except Exception as exc:
        if stale_type is not None and isinstance(exc, stale_type):
            if enforcement:
                raise HlmPendingIntentPersistError(str(exc)) from exc
            session_doc["pending_intent"] = pi
        elif enforcement:
            raise HlmPendingIntentPersistError(str(exc)) from exc
        else:
            session_doc["pending_intent"] = pi
    else:
        session_doc["pending_intent"] = pi

    _trace_pending_intent(
        transition="reserved",
        symbol=sym,
        live_setup_id=sid,
        action=action,
        action_id=action_id,
        to_status="pending",
        persist_ok=True,
        trade_generation=session_doc.get("trade_generation"),
    )
    return pi


def pending_intent_action_id(session_doc: dict[str, Any], action: str) -> str | None:
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != action:
        return None
    aid = pi.get("action_id")
    return str(aid) if aid else None


def _submit_out_amend_exchange_confirmed(action: str, out: dict[str, Any]) -> bool:
    confirm = out.get("confirm") if isinstance(out.get("confirm"), dict) else {}
    if action == ACTION_ENTRY_LIMIT_AMEND:
        return bool(out.get("price_confirmed") or confirm.get("price_confirmed"))
    if action == ACTION_ORDER_TRIGGER_AMEND:
        return bool(confirm.get("confirmed"))
    if action == ACTION_REHEDGE_QTY_AMEND:
        return bool(confirm.get("confirmed"))
    if action == ACTION_CLOSE_REST_QTY_AMEND:
        return bool(out.get("ok") and confirm.get("confirmed"))
    return False


def finalize_pending_intent_from_submit_out(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action: str,
    submit_out: dict[str, Any] | None,
    action_id: str | None = None,
) -> dict[str, Any] | None:
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != action:
        return pi
    if action_id and str(pi.get("action_id") or "") != str(action_id):
        return pi
    tg_doc = session_doc.get("trade_generation")
    tg_pi = pi.get("trade_generation")
    if tg_pi is not None and tg_doc is not None and int(tg_pi) != int(tg_doc):
        return pi
    out = submit_out or {}
    out_oid = str(out.get("order_id") or "").strip()
    pi_oid = str(pi.get("order_id") or "").strip()
    if pi_oid and out_oid and pi_oid != out_oid:
        return pi
    prior_status = str(pi.get("status") or "pending")
    unknown = bool(
        out.get("exchange_status_unknown")
        or str((out.get("confirm") or {}).get("status") or "") == "UNKNOWN_RECONCILIATION_REQUIRED"
    )
    if unknown:
        pi["status"] = "unknown"
        pi["outcome"] = "unknown_reconciliation_required"
    elif action == ACTION_HEDGE_CLOSE_25 and pi.get("live_line_ref"):
        ref = str(pi["live_line_ref"])
        bound = (session_doc.get("order_map") or {}).get(ref) or {}
        bind_out = out.get("partial_tp_bind") or {}

        oid = str(bound.get("order_id") or "")
        persist_out = bind_out.get("authoritative_binding_persist") or {}

        if (
            out.get("ok")
            and bind_out.get("bound")
            and bind_out.get("live_line_ref") == ref
            and oid
            and oid == str(bind_out.get("order_id") or "")
            and persist_out.get("persisted")
            and bound.get("hedge_action") == "hedge_close_25"
            and str(bound.get("trade_generation")) == str(tg_doc)
            and bound.get("live_setup_id") == session_doc.get("live_setup_id")
        ):
            pi["order_id"] = oid

            if bound.get("order_link_id"):
                pi["order_link_id"] = bound["order_link_id"]

            pi["status"] = "completed"
            pi["outcome"] = "partial_tp_binding_confirmed"

        elif out.get("ok") or out.get("actual_exchange_writes"):
            pi["status"] = "unknown"
            pi["outcome"] = "partial_tp_binding_unconfirmed"

        else:
            pi["status"] = "discarded"
            pi["outcome"] = "rejected_or_skipped"

    elif action in _AMEND_WRITE_ACTIONS and _submit_out_amend_exchange_confirmed(action, out):
        pi["status"] = "completed"
        pi["outcome"] = "amend_confirmed"
    elif action in _AMEND_WRITE_ACTIONS:
        if out.get("ok"):
            pi["status"] = "unknown"
            pi["outcome"] = "amend_unconfirmed"
        else:
            pi["status"] = "discarded"
            pi["outcome"] = "rejected_or_skipped"
    elif action == ACTION_DYNAMIC_BE_EXIT_SYNC:
        if out.get("dynamic_be_exit_sync_confirmed"):
            pi["status"] = "completed"
            pi["outcome"] = "exit_sync_confirmed"
        elif out.get("ok"):
            pi["status"] = "acked"
            pi["outcome"] = "exchange_ack"
        else:
            pi["status"] = "discarded"
            pi["outcome"] = "rejected_or_skipped"
    elif action == ACTION_CLOSE_REST_CANCEL:
        results = list(out.get("cancel_results") or [])
        if results and all(r.get("ok") and r.get("terminal_confirmed") for r in results):
            pi["status"] = "completed"
            pi["outcome"] = "cancel_confirmed"
        elif out.get("ok") or (out.get("confirm") or {}).get("conditional_confirmed"):
            pi["status"] = "acked"
            pi["outcome"] = "exchange_ack"
        elif out.get("terminal_confirmed") or out.get("fill_confirmed"):
            pi["status"] = "completed"
            pi["outcome"] = "fill_confirmed"
        else:
            pi["status"] = "discarded"
            pi["outcome"] = "rejected_or_skipped"
    elif out.get("ok") or (out.get("confirm") or {}).get("conditional_confirmed"):
        pi["status"] = "acked"
        pi["outcome"] = "exchange_ack"
    elif out.get("terminal_confirmed") or out.get("fill_confirmed"):
        pi["status"] = "completed"
        pi["outcome"] = "fill_confirmed"
    else:
        pi["status"] = "discarded"
        pi["outcome"] = "rejected_or_skipped"
    pi["finished_at"] = time.time()
    persist_ok = True
    persist = coordinator_runtime_ports().persist_real_session_patch
    if persist is None:
        persist_ok = False
        port_reason = COORDINATOR_PORT_MISSING_PERSIST
        _trace_pending_intent(
            transition="finalized",
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            action=action,
            action_id=str(pi.get("action_id") or action_id or ""),
            from_status=prior_status,
            to_status=str(pi.get("status") or ""),
            outcome=str(pi.get("outcome") or ""),
            persist_ok=False,
            reason=port_reason,
            order_id=str(pi.get("order_id") or "") or None,
            order_link_id=str(pi.get("order_link_id") or "") or None,
            trade_generation=session_doc.get("trade_generation"),
        )
        if trade_coordinator_enforcement_enabled():
            raise HlmPendingIntentPersistError(port_reason)
    else:
        try:
            persist(symbol.upper(), live_setup_id, {"pending_intent": pi})
        except Exception as exc:
            persist_ok = False
            _trace_pending_intent(
                transition="finalized",
                symbol=symbol.upper(),
                live_setup_id=live_setup_id,
                action=action,
                action_id=str(pi.get("action_id") or action_id or ""),
                from_status=prior_status,
                to_status=str(pi.get("status") or ""),
                outcome=str(pi.get("outcome") or ""),
                persist_ok=False,
                reason=str(exc),
                order_id=str(pi.get("order_id") or "") or None,
                order_link_id=str(pi.get("order_link_id") or "") or None,
                trade_generation=session_doc.get("trade_generation"),
            )
            if trade_coordinator_enforcement_enabled():
                raise HlmPendingIntentPersistError(str(exc)) from exc
    session_doc["pending_intent"] = pi
    _trace_pending_intent(
        transition="finalized",
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        action=action,
        action_id=str(pi.get("action_id") or action_id or ""),
        from_status=prior_status,
        to_status=str(pi.get("status") or ""),
        outcome=str(pi.get("outcome") or ""),
        persist_ok=persist_ok,
        order_id=str(pi.get("order_id") or "") or None,
        order_link_id=str(pi.get("order_link_id") or "") or None,
        trade_generation=session_doc.get("trade_generation"),
    )
    return pi


def finalize_pending_intent_on_fill_confirmed(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action: str,
    order_id: str | None = None,
    order_link_id: str | None = None,
) -> dict[str, Any] | None:
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != action:
        return None
    status = str(pi.get("status") or "pending").lower()
    if status in TERMINAL_PENDING_INTENT_STATUSES:
        return pi

    tg_doc = session_doc.get("trade_generation")
    tg_pi = pi.get("trade_generation")
    if tg_pi is not None and tg_doc is not None and int(tg_pi) != int(tg_doc):
        return pi
    if pi.get("order_id") and order_id and str(pi.get("order_id")) != str(order_id):
        return pi
    if pi.get("order_link_id") and order_link_id and str(pi.get("order_link_id")) != str(order_link_id):
        return pi

    if action == ACTION_HEDGE_CLOSE_25 and pi.get("live_line_ref"):
        # A fill alone must not finalize a different or unresolved submission.
        return pi

    action_id = str(pi.get("action_id") or "")
    return finalize_pending_intent_from_submit_out(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=action,
        submit_out={"fill_confirmed": True},
        action_id=action_id or None,
    )


def _require_entry_link_identity_ports() -> None:
    if not entry_order_link_identity_ports_ready():
        raise HlmPendingIntentPersistError(COORDINATOR_PORT_MISSING_ENTRY_LINK)


def _entry_link_matches(session_doc: dict[str, Any], live_setup_id: str, entry_order_link_id: str) -> bool:
    _require_entry_link_identity_ports()
    ports = coordinator_runtime_ports()
    setup = str(live_setup_id or "").replace("-live", "")
    gen = ports.resolve_entry_order_link_generation(session_doc)  # type: ignore[misc]
    expected = ports.setup_order_link_id(setup, "live-entry", generation=gen)  # type: ignore[misc]
    return str(entry_order_link_id) == str(expected)


def finalize_main_long_open_pending_intent_on_entry_confirmed(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    entry_order_id: str | None = None,
    entry_order_link_id: str | None = None,
) -> dict[str, Any] | None:
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != ACTION_MAIN_LONG_OPEN:
        return None
    if entry_order_link_id:
        if not _entry_link_matches(session_doc, live_setup_id, entry_order_link_id):
            return pi
    return finalize_pending_intent_on_fill_confirmed(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=ACTION_MAIN_LONG_OPEN,
        order_id=entry_order_id,
        order_link_id=entry_order_link_id,
    )


def finalize_main_short_open_pending_intent_on_entry_confirmed(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    entry_order_id: str | None = None,
    entry_order_link_id: str | None = None,
) -> dict[str, Any] | None:
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != ACTION_MAIN_SHORT_OPEN:
        return None
    if entry_order_link_id:
        if not _entry_link_matches(session_doc, live_setup_id, entry_order_link_id):
            return pi
    return finalize_pending_intent_on_fill_confirmed(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=ACTION_MAIN_SHORT_OPEN,
        order_id=entry_order_id,
        order_link_id=entry_order_link_id,
    )


def finalize_hedge_open_pending_intent_on_hedge_filled(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    lifecycle: dict[str, Any],
    hedge_line_ref: str,
    order_map: dict[str, Any],
    short_qty: Decimal,
    hedge_target_qty: Decimal,
) -> dict[str, Any] | None:
    if str(lifecycle.get("hedge_state") or "") != HEDGE_FILLED:
        return None
    if hedge_target_qty > 0 and short_qty < hedge_target_qty:
        return None
    mapped = (order_map or {}).get(hedge_line_ref) or {}
    oid = lifecycle.get("hedge_order_id") or mapped.get("order_id")
    link = lifecycle.get("hedge_order_link_id") or mapped.get("order_link_id")
    return finalize_pending_intent_on_fill_confirmed(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=ACTION_HEDGE_OPEN_50,
        order_id=str(oid) if oid else None,
        order_link_id=str(link) if link else None,
    )