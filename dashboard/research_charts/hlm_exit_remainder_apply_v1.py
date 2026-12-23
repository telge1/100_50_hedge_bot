"""Apply DL-007 remainder close after final long exit (initial-TP setup completion)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_decisions_v1 import plan_dl007_remainder_close
from .hlm_exit_phase_v1 import mark_setup_completed
from .hlm_exit_state_v1 import load_exit_state
from .hlm_setup_ledger_v1 import HlmAccountingState


def apply_dl007_remainder_on_mock_book(
    book: Any,
    plan: dict[str, Any],
    *,
    price: Decimal | None = None,
) -> dict[str, Any]:
    if plan.get("status") != "ARMED":
        return {"ok": False, "plan": plan}
    cp = plan.get("close_plan") or {}
    qty = Decimal(str(cp.get("qty") or "0"))
    if qty <= 0:
        return {"ok": False, "reason": "zero_qty"}
    px = price if price is not None else (book.short_avg or book.long_avg or Decimal("0.1"))
    if str(cp.get("side") or "").upper() == "BUY" and int(cp.get("positionIdx") or 2) == 2:
        book._reduce_short(qty, px)
        return {"ok": True, "qty": format(qty, "f"), "price": format(px, "f")}
    return {"ok": False, "reason": "unsupported_close_plan"}


def _exit_state_for_real(hedge_setup_id: str, *, symbol: str, executor: Any | None) -> HlmExitLevelState | None:
    from dataclasses import replace

    state = load_exit_state(hedge_setup_id, symbol=symbol)
    if executor is None:
        return state
    from .hlm_exit_state_v1 import _load_all, _key

    row = _load_all().get(_key(hedge_setup_id)) or {}
    if row.get("exit_status") == "SIMULATION" and state is not None:
        return replace(state, setup_completed=False, deferred_disabled=False)
    return state


def reconcile_initial_long_tp_setup_completion(
    *,
    symbol: str,
    setup_id: str,
    accounting: HlmAccountingState | None,
    book: Any | None = None,
    executor: Any | None = None,
    ws_confirmed_final: bool = True,
    reference_price: Decimal | None = None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Initial-TP phase: long flat → cancel setup hedges, DL-007 short remainder, mark setup completed.
    Mock: pass book. REAL: pass executor (gated); prepare-only when REAL not armed.
    """
    sym = symbol.upper()
    base = setup_id.replace("-live", "")
    out: dict[str, Any] = {"ok": True, "actual_exchange_writes": 0, "symbol": sym, "setup_id": base}
    if accounting is None:
        out["skipped"] = "no_accounting"
        return out
    state = _exit_state_for_real(base, symbol=sym, executor=executor)
    if state and state.setup_completed:
        out["skipped"] = "already_completed"
        return out
    sess = session_doc or {}
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    profile = direction_profile_for_real(sess, None)
    if profile.is_short_primary():
        init_short = getattr(state, "initial_short_tp_price", None) if state else None
        if state is None or init_short is None:
            out["skipped"] = "no_initial_short_tp"
            return out
        if accounting.short_qty > 0:
            out["skipped"] = "short_still_open"
            return out
    else:
        if state is None or state.initial_long_tp_price is None:
            out["skipped"] = "no_initial_long_tp"
            return out
        if accounting.long_qty > 0:
            out["skipped"] = "long_still_open"
            return out
    entry_status = sess.get("entry_submit_status")
    if executor is not None and accounting.long_qty <= 0:
        if entry_status == "DEFINITIVELY_REJECTED":
            out["skipped"] = "no_confirmed_entry"
            return out
        if entry_status in ("SUBMIT_PENDING", "EXCHANGE_ACCEPTED", "UNKNOWN_RECONCILIATION_REQUIRED"):
            out["skipped"] = "pending_entry"
            return out

    if book is not None:
        from .hlm_live_mock_initial_tp_v1 import cancel_open_hedge_orders

        out["cancelled_hedges"] = cancel_open_hedge_orders(book)

    if book is None and executor is not None and accounting.long_qty <= 0 and session_doc is not None:
        from decimal import Decimal as _Dec

        from .hlm_hedge_open_cancel_v1 import process_long_exit_order_cleanup_tick

        cleanup = process_long_exit_order_cleanup_tick(
            symbol=sym,
            live_setup_id=str(session_doc.get("live_setup_id") or ""),
            setup_id=base,
            session_doc=session_doc,
            preview=None,
            executor=executor,
            open_orders=None,
            open_orders_snapshot_ok=True,
            long_qty=_Dec("0"),
            short_qty=accounting.short_qty,
            position_authority=session_doc.get("position_authority"),
            allow_exchange_writes=True,
        )
        out["opening_hedge_cleanup"] = cleanup
        out["actual_exchange_writes"] += int(cleanup.get("actual_exchange_writes") or 0)

    if profile.is_short_primary():
        remainder_qty = accounting.long_qty
        if remainder_qty > 0:
            plan = plan_dl007_remainder_close(
                symbol=sym,
                setup_id=base,
                closed_leg="short_tp",
                remaining_leg="long",
                remaining_qty=remainder_qty,
                last_fill_action="short_tp",
                ws_confirmed_final=ws_confirmed_final,
            )
            out["dl007"] = plan
            if plan.get("status") == "ARMED":
                if book is not None:
                    px = reference_price if reference_price is not None else (book.long_avg or Decimal("0.1"))
                    side = str((plan.get("close_plan") or {}).get("side") or "").upper()
                    idx = int((plan.get("close_plan") or {}).get("positionIdx") or 1)
                    qty = Decimal(str((plan.get("close_plan") or {}).get("qty") or "0"))
                    if qty > 0 and side == "SELL" and idx == 1:
                        book._reduce_long(qty, px)
                        out["remainder"] = {"ok": True, "qty": format(qty, "f"), "price": format(px, "f")}
                elif executor is not None and hasattr(executor, "submit_dl007_remainder_close"):
                    sub = executor.submit_dl007_remainder_close(plan, symbol=sym, setup_id=base)
                    out["remainder"] = sub
                    out["actual_exchange_writes"] += int(sub.get("actual_exchange_writes") or 0)
                else:
                    out["remainder"] = {"ok": True, "prepare_only": True, "plan": plan}
        long_open = book.long_qty if book is not None else accounting.long_qty
        if long_open <= 0:
            mark_setup_completed(hedge_setup_id=base, symbol=sym)
            out["setup_completed"] = True
            out["deferred_disabled"] = True
        else:
            out["setup_completed"] = False
            out["long_remainder_open"] = True
        return out

    if accounting.short_qty > 0:
        plan = plan_dl007_remainder_close(
            symbol=sym,
            setup_id=base,
            closed_leg="long_tp",
            remaining_leg="short",
            remaining_qty=accounting.short_qty,
            last_fill_action="long_tp",
            ws_confirmed_final=ws_confirmed_final,
        )
        out["dl007"] = plan
        if plan.get("status") == "ARMED":
            if book is not None:
                out["remainder"] = apply_dl007_remainder_on_mock_book(
                    book, plan, price=reference_price
                )
            elif executor is not None and hasattr(executor, "submit_dl007_remainder_close"):
                sub = executor.submit_dl007_remainder_close(plan, symbol=sym, setup_id=base)
                out["remainder"] = sub
                out["actual_exchange_writes"] += int(sub.get("actual_exchange_writes") or 0)
            else:
                out["remainder"] = {"ok": True, "prepare_only": True, "plan": plan}

    if accounting.short_qty <= 0:
        mark_setup_completed(hedge_setup_id=base, symbol=sym)
        out["setup_completed"] = True
        out["deferred_disabled"] = True
    else:
        out["setup_completed"] = False
        out["short_remainder_open"] = True
    return out