"""REAL hedge conditional — native /v5/order/amend triggerPrice (COLS V1, no CR fallback)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price
from .hlm_live_hedge_stop_amend_v1 import hedge_stop_amend_preflight
from .hlm_live_hedge_trigger_amend_confirm_v1 import confirm_hedge_conditional_trigger_amend
from .hlm_live_real_store_v1 import load_real_session, save_real_session


def execute_hedge_native_trigger_amend(
    sess: Any,
    *,
    live_line_ref: str,
    line: dict[str, Any],
    new_trigger: str,
    mapped_order_id: str | None,
) -> dict[str, Any]:
    """One native amend per release; failure → reconcile, never auto CR."""
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_session_v1 import real_execution_armed
    from .hlm_setup_cooperative_yield_v1 import personal_amend_lock

    if not real_execution_armed():
        return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}

    sym = sess.symbol
    ref = str(live_line_ref or "")
    pre = hedge_stop_amend_preflight(
        symbol=sym,
        session=load_real_session(sym, sess.live_setup_id, root=sess.exec_root) or {},
        line=line,
        live_line_ref=ref,
        new_trigger_raw=Decimal(str(new_trigger)),
    )
    if not pre.get("ok"):
        return {**pre, "actual_exchange_writes": 0, "adapter": "native_trigger_amend"}

    oid = str(mapped_order_id or pre.get("mapped_order_id") or "").strip()
    if not oid:
        return {
            "ok": False,
            "blocked": True,
            "reason": "no_mapped_hedge_order",
            "actual_exchange_writes": 0,
            "adapter": "native_trigger_amend",
        }

    rounded = format_trade_price(sym, round_trade_price(sym, Decimal(str(new_trigger))))
    doc = load_real_session(sym, sess.live_setup_id, root=sess.exec_root) or {}
    if doc.get("entry_amend_inflight") or doc.get("entry_cancel_inflight"):
        return {
            "ok": False,
            "blocked": True,
            "reason": "entry_coordination_inflight",
            "actual_exchange_writes": 0,
            "adapter": "native_trigger_amend",
        }
    if pending_entry_session_active(doc) and doc.get("hedge_lifecycle_p1hfg"):
        pass

    with personal_amend_lock(sym, sess.live_setup_id, kind="hedge_native_trigger") as _amend_req:
        if not _amend_req.acquired:
            return {
                "ok": False,
                "blocked": True,
                "reason": _amend_req.blocked_reason,
                "actual_exchange_writes": 0,
                "adapter": "native_trigger_amend",
            }
        doc = load_real_session(sym, sess.live_setup_id, root=sess.exec_root) or doc
        mapped = (doc.get("order_map") or {}).get(ref) or {}
        old_tr = mapped.get("confirmed_trigger_price") or line.get("trigger_price_exchange")
        if old_tr and str(old_tr) == str(rounded):
            return {
                "ok": True,
                "skipped": "trigger_unchanged",
                "actual_exchange_writes": 0,
                "adapter": "native_trigger_amend",
            }

        from .hlm_trade_coordinator_v1 import (
            ACTION_ORDER_TRIGGER_AMEND,
            finalize_pending_intent_from_submit_out,
            pending_intent_action_id,
            require_coordinator_write_authorization,
        )

        gate = require_coordinator_write_authorization(
            session_doc=doc,
            symbol=sym,
            live_setup_id=sess.live_setup_id,
            action=ACTION_ORDER_TRIGGER_AMEND,
            open_orders=None,
            open_orders_snapshot_ok=bool(doc.get("open_orders_snapshot_ok", True)),
            preview=None,
            source_path="native_hedge_trigger_amend",
        )
        if not gate.get("authorized"):
            return {
                "ok": False,
                "blocked": True,
                "reason": gate.get("reason") or "coordinator_denied",
                "actual_exchange_writes": 0,
                "adapter": "native_trigger_amend",
                "trade_coordinator_enforcement": gate,
            }

        amend_out = sess.executor.submit_hedge_conditional_trigger_amend(
            symbol=sym,
            order_id=oid,
            trigger_price=rounded,
            order_link_id=str(mapped.get("order_link_id") or "") or None,
        )
        writes = int(amend_out.get("actual_exchange_writes") or 0)
        confirm = amend_out.get("confirm") or {}
        action_id = pending_intent_action_id(doc, ACTION_ORDER_TRIGGER_AMEND) or gate.get("action_id")

        if confirm.get("confirmed"):
            mapped = dict((doc.get("order_map") or {}).get(ref) or mapped)
            confirmed_px = confirm.get("trigger_price_exchange") or rounded
            mapped["confirmed_trigger_price"] = confirmed_px
            doc.setdefault("order_map", {})[ref] = mapped
            from .hlm_live_preview_sync_v1 import persist_confirmed_hedge_trigger_to_session_preview

            sync_out = persist_confirmed_hedge_trigger_to_session_preview(
                session_doc=doc,
                preview=sess.preview,
                live_line_ref=ref,
                trigger_price_exchange=mapped["confirmed_trigger_price"],
                preview_root=sess.preview_root,
            )
            line["trigger_price_exchange"] = mapped["confirmed_trigger_price"]
            save_real_session(doc, root=sess.exec_root)
            sess._order_map = dict(doc.get("order_map") or {})
            finalize_pending_intent_from_submit_out(
                session_doc=doc,
                symbol=sym,
                live_setup_id=sess.live_setup_id,
                action=ACTION_ORDER_TRIGGER_AMEND,
                submit_out=amend_out if isinstance(amend_out, dict) else None,
                action_id=action_id,
            )
            sess._persist()
            sim_id = str(line.get("sim_drawing_id") or "")
            drawing_sync: dict[str, Any] = {"ok": False, "skipped": "no_workspace"}
            ws = getattr(sess, "workspace", None)
            if ws is not None and sim_id:
                from .hlm_live_preview_sync_v1 import sync_chart_hedge_hline_price

                drawing_sync = sync_chart_hedge_hline_price(
                    ws,
                    drawing_id=sim_id,
                    symbol=sym,
                    price_exchange=Decimal(str(mapped["confirmed_trigger_price"])),
                )
            return {
                "ok": True,
                "new_trigger": mapped["confirmed_trigger_price"],
                "actual_exchange_writes": max(writes, 1),
                "adapter": "native_trigger_amend",
                "confirm": confirm,
                "amend": amend_out,
                "preview_sync": sync_out,
                "drawing_sync": drawing_sync,
            }

        finalize_pending_intent_from_submit_out(
            session_doc=doc,
            symbol=sym,
            live_setup_id=sess.live_setup_id,
            action=ACTION_ORDER_TRIGGER_AMEND,
            submit_out=amend_out if isinstance(amend_out, dict) else None,
            action_id=action_id,
        )
        if not amend_out.get("ok") or writes <= 0:
            rev = old_tr
            reason = str(amend_out.get("reason") or "")
            if not reason and isinstance(amend_out.get("exchange_error"), dict):
                reason = str(amend_out["exchange_error"].get("message") or "")
            return {
                **amend_out,
                "adapter": "native_trigger_amend",
                "reason": reason or amend_out.get("error") or "hedge_trigger_amend_failed",
                "chart_rollback": True,
                "revert_price": rev,
                "needs_reconcile": bool(amend_out.get("needs_reconcile", True)),
                "no_cr_fallback": True,
            }

        return {
            "ok": False,
            "blocked": True,
            "reason": confirm.get("reason") or "trigger_confirm_failed",
            "actual_exchange_writes": writes,
            "adapter": "native_trigger_amend",
            "chart_rollback": True,
            "revert_price": old_tr,
            "needs_reconcile": True,
            "no_cr_fallback": True,
            "confirm": confirm,
        }