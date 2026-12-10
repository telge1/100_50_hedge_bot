"""REAL submit with DL-008 reconcile + emergency escalation (gated)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_decisions_v1 import plan_dl008_cancel_replace_recovery
from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_emergency_v1 import execute_emergency_close_all_real, execute_emergency_hedge_real
from .hlm_live_real_execution_v1 import HlmLiveRealExecutor, _is_hedge_conditional_body
from .hlm_live_real_store_v1 import load_real_session


def _hedge_conditional_ambiguous_exchange_ack(out: dict[str, Any]) -> bool:
    """Create ACK succeeded but conditional confirm ambiguous — reconcile only, no DL-008/emergency."""
    if not out.get("exchange_success"):
        return False
    body = out.get("request_body") or {}
    if not _is_hedge_conditional_body(body if isinstance(body, dict) else None):
        return False
    if out.get("ok"):
        return False
    conf = out.get("confirm") or {}
    if conf.get("conditional_confirmed"):
        return False
    if conf.get("status") == "UNKNOWN_RECONCILIATION_REQUIRED" or conf.get("reason"):
        return True
    if out.get("order_id"):
        return True
    return False


def real_submit_prepared_with_fallback(
    executor: HlmLiveRealExecutor,
    *,
    prep: dict[str, Any],
    symbol: str,
    setup_id: str,
    live_setup_id: str,
    leg: str = "long_tp",
    prior_protection: dict[str, Any] | None = None,
    long_qty: Decimal | None = None,
    short_qty: Decimal | None = None,
    session_doc: dict[str, Any] | None = None,
    live_line_ref: str | None = None,
) -> dict[str, Any]:
    """Order error → reconcile → DL-008 → emergency hedge/close when armed."""
    out = executor.submit_prepared_order(prep, symbol=symbol, setup_id=setup_id)
    if out.get("ok"):
        return {**out, "fallback": None, "actual_exchange_writes": out.get("actual_exchange_writes", 0)}
    ret_code = int(out.get("ret_code") or 0)
    if ret_code == 110072 and session_doc is not None:
        from .hlm_logical_order_link_v1 import apply_order_link_to_prepared_order, bump_logical_order_link_generation
        from .hlm_live_real_store_v1 import save_real_session
        from .hlm_order_link_duplicate_recovery_v1 import recover_duplicate_order_link_create

        req_body = dict(out.get("request_body") or prep.get("body") or {})
        link = str(prep.get("order_link_id") or req_body.get("orderLinkId") or "")
        recovered = recover_duplicate_order_link_create(
            executor,
            prep=prep,
            symbol=symbol,
            request_body=req_body,
            order_link_id=link,
        )
        if recovered.get("ok"):
            append_audit_event(
                symbol=symbol,
                live_setup_id=live_setup_id,
                event_type="order_link_duplicate_recovered",
                payload={"recovery": recovered, "order_link_id": link},
            )
            return {**out, **recovered, "fallback": None}
        if recovered.get("recoverable_bump_generation") and live_line_ref:
            hedge_action = str(prep.get("action") or "")
            bump_logical_order_link_generation(
                session_doc,
                live_line_ref=str(live_line_ref),
                hedge_action=hedge_action,
                reason=str(recovered.get("reason") or "historical_link_collision"),
            )
            apply_order_link_to_prepared_order(
                prep,
                live_setup_id=live_setup_id,
                live_line_ref=str(live_line_ref),
                hedge_action=hedge_action,
                session_doc=session_doc,
            )
            from .hlm_live_real_store_v1 import resolve_real_exec_dir

            save_real_session(session_doc, root=resolve_real_exec_dir())
            append_audit_event(
                symbol=symbol,
                live_setup_id=live_setup_id,
                event_type="order_link_generation_bumped",
                payload={"reason": recovered.get("reason"), "new_link": prep.get("order_link_id")},
            )
            out2 = executor.submit_prepared_order(prep, symbol=symbol, setup_id=setup_id)
            if out2.get("ok"):
                return {**out2, "fallback": None, "order_link_bump_retry": True}
            out = out2
            ret_code = int(out.get("ret_code") or 0)
    if _hedge_conditional_ambiguous_exchange_ack(out):
        append_audit_event(
            symbol=symbol,
            live_setup_id=live_setup_id,
            event_type="hedge_conditional_ambiguous_ack",
            payload={
                "order_id": out.get("order_id"),
                "confirm": out.get("confirm"),
                "note": "reconcile_only_no_emergency_fallback",
            },
        )
        return {
            **out,
            "fallback": None,
            "ambiguous_ack_reconcile_only": True,
            "exchange_status_unknown": True,
            "actual_exchange_writes": int(out.get("actual_exchange_writes") or 0),
        }
    if not real_execution_armed():
        return {
            **out,
            "fallback_plan_only": True,
            "dl008": _dl008_preview(symbol, setup_id, leg, prior_protection, long_qty, short_qty),
            "actual_exchange_writes": 0,
        }
    rec = executor.reconcile_positions(symbol=symbol)
    lq, sq = _positions(rec)
    if long_qty is not None:
        lq = long_qty
    if short_qty is not None:
        sq = short_qty
    dl008 = plan_dl008_cancel_replace_recovery(
        symbol=symbol,
        setup_id=setup_id,
        leg=leg,  # type: ignore[arg-type]
        prior_protection=prior_protection,
        cancel_succeeded=True,
        replace_rejected=True,
        replace_ok=False,
        exchange_status_unknown=not rec.get("ok"),
        long_qty=lq,
        short_qty=sq,
    )
    append_audit_event(
        symbol=symbol,
        live_setup_id=live_setup_id,
        event_type="fallback_dl008",
        payload={"dl008": dl008, "failed_submit": out},
    )
    writes = int(out.get("actual_exchange_writes") or 0)
    restore = dl008.get("restore_plan") if isinstance(dl008.get("restore_plan"), dict) else None
    if dl008.get("status") == "RESTORE_PREPARED" and restore and restore.get("ok"):
        r2 = executor.submit_trading_stop_prep(restore, symbol=symbol, setup_id=setup_id)
        writes += int(r2.get("actual_exchange_writes") or 0)
        if r2.get("ok"):
            return {"ok": True, "restored": r2, "fallback": dl008, "actual_exchange_writes": writes}
    if dl008.get("status") == "CRITICAL_SAFETY" and not load_real_session(symbol, live_setup_id).get("emergency_lock"):
        em = execute_emergency_hedge_real(
            symbol=symbol, setup_id=setup_id, live_setup_id=live_setup_id, executor=executor
        )
        writes += int(em.get("actual_exchange_writes") or 0)
        if not em.get("ok") and em.get("reason") != "no_gap":
            close = execute_emergency_close_all_real(
                symbol=symbol,
                setup_id=setup_id,
                live_setup_id=live_setup_id,
                hedge_failed=True,
                executor=executor,
            )
            writes += int(close.get("actual_exchange_writes") or 0)
            return {"ok": close.get("ok"), "fallback": dl008, "emergency": close, "actual_exchange_writes": writes}
        return {"ok": em.get("ok"), "fallback": dl008, "emergency": em, "actual_exchange_writes": writes}
    return {"ok": False, "placed": out, "fallback": dl008, "reconcile": rec, "actual_exchange_writes": writes}


def _positions(rec: dict[str, Any]) -> tuple[Decimal, Decimal]:
    long_q = Decimal("0")
    short_q = Decimal("0")
    pos = rec.get("positions")
    if isinstance(pos, dict) and pos.get("ok"):
        for row in pos.get("long") or []:
            long_q = Decimal(str(row.get("size") or "0"))
        for row in pos.get("short") or []:
            short_q = Decimal(str(row.get("size") or "0"))
    return long_q, short_q


def _dl008_preview(symbol, setup_id, leg, prior, lq, sq) -> dict[str, Any]:
    return plan_dl008_cancel_replace_recovery(
        symbol=symbol,
        setup_id=setup_id,
        leg=leg,  # type: ignore[arg-type]
        prior_protection=prior,
        cancel_succeeded=None,
        replace_rejected=True,
        replace_ok=False,
        exchange_status_unknown=True,
        long_qty=lq or Decimal("0"),
        short_qty=sq or Decimal("0"),
    )