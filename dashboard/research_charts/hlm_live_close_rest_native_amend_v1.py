"""REAL Close Rest — native /v5/order/amend triggerPrice."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price
from .hlm_live_close_rest_amend_preflight_v1 import close_rest_amend_preflight
from .hlm_live_hedge_trigger_amend_confirm_v1 import confirm_hedge_conditional_trigger_amend
from .hlm_live_real_store_v1 import load_real_session, save_real_session


def execute_close_rest_native_trigger_amend(
    sess: Any,
    *,
    live_line_ref: str,
    line: dict[str, Any],
    new_trigger: str,
    mapped_order_id: str | None,
    short_qty: Decimal | None = None,
) -> dict[str, Any]:
    from .hlm_live_real_session_v1 import real_execution_armed
    from .hlm_setup_cooperative_yield_v1 import personal_amend_lock

    if not real_execution_armed():
        return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}

    sym = sess.symbol
    ref = str(live_line_ref or "")
    pre = close_rest_amend_preflight(
        symbol=sym,
        session=load_real_session(sym, sess.live_setup_id, root=sess.exec_root) or {},
        line=line,
        live_line_ref=ref,
        new_trigger_raw=Decimal(str(new_trigger)),
        short_qty=short_qty,
    )
    if not pre.get("ok"):
        return {**pre, "actual_exchange_writes": 0, "adapter": "native_close_rest_trigger_amend"}

    oid = str(mapped_order_id or pre.get("mapped_order_id") or "").strip()
    rounded = format_trade_price(sym, round_trade_price(sym, Decimal(str(new_trigger))))

    with personal_amend_lock(sym, sess.live_setup_id, kind="close_rest_native_trigger") as _amend_req:
        if not _amend_req.acquired:
            return {
                "ok": False,
                "blocked": True,
                "reason": _amend_req.blocked_reason,
                "actual_exchange_writes": 0,
                "adapter": "native_close_rest_trigger_amend",
            }
        doc = load_real_session(sym, sess.live_setup_id, root=sess.exec_root) or {}
        mapped = (doc.get("order_map") or {}).get(ref) or {}
        old_tr = mapped.get("confirmed_trigger_price") or line.get("trigger_price_exchange")
        if old_tr and str(old_tr) == str(rounded):
            return {
                "ok": True,
                "skipped": "trigger_unchanged",
                "actual_exchange_writes": 0,
                "adapter": "native_close_rest_trigger_amend",
            }

        amend_out = sess.executor.submit_hedge_conditional_trigger_amend(
            symbol=sym,
            order_id=oid,
            trigger_price=rounded,
            order_link_id=str(mapped.get("order_link_id") or pre.get("mapped_order_link_id") or "") or None,
        )
        writes = int(amend_out.get("actual_exchange_writes") or 0)
        if not amend_out.get("ok") or writes <= 0:
            return {
                **amend_out,
                "adapter": "native_close_rest_trigger_amend",
                "chart_rollback": True,
                "revert_price": old_tr,
                "needs_reconcile": bool(amend_out.get("needs_reconcile", True)),
                "no_cr_fallback": True,
            }

        confirm = amend_out.get("confirm") or {}
        if not confirm.get("confirmed"):
            om = None
            try:
                om = sess.executor._om_or_load()
            except Exception:
                om = None
            if om is not None:
                confirm = confirm_hedge_conditional_trigger_amend(
                    om,
                    symbol=sym,
                    order_id=oid,
                    expected_trigger=rounded,
                )
                amend_out["confirm"] = confirm
        if not confirm.get("confirmed"):
            return {
                "ok": False,
                "blocked": True,
                "reason": confirm.get("reason") or "trigger_confirm_failed",
                "actual_exchange_writes": writes,
                "adapter": "native_close_rest_trigger_amend",
                "chart_rollback": True,
                "revert_price": old_tr,
                "needs_reconcile": True,
                "no_cr_fallback": True,
                "confirm": confirm,
            }

        mapped["confirmed_trigger_price"] = confirm.get("trigger_price_exchange") or rounded
        doc.setdefault("order_map", {})[ref] = mapped
        line["trigger_price_exchange"] = mapped["confirmed_trigger_price"]
        lc = dict(doc.get("hedge_lifecycle_p1hfg") or {})
        lc["close_rest_order_id"] = oid
        lc["close_rest_manual_trigger"] = True
        lc["close_rest_submitted_trigger"] = mapped["confirmed_trigger_price"]
        doc["hedge_lifecycle_p1hfg"] = lc
        save_real_session(doc, root=sess.exec_root)
        sess._order_map = dict(doc.get("order_map") or {})
        sess._persist()
        return {
            "ok": True,
            "new_trigger": mapped["confirmed_trigger_price"],
            "actual_exchange_writes": writes,
            "adapter": "native_close_rest_trigger_amend",
            "confirm": confirm,
            "order_id": oid,
        }