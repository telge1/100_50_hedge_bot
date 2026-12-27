"""P1HF-H — cancel open hedge opening conditionals when long absent (gated, no blind retry)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_order_ownership_v1 import filter_setup_orders, order_belongs_to_setup, resolve_tag_for_order_link

OPENING_HEDGE_ACTIONS = frozenset({"hedge_open_50", "re_hedge_50"})
PROTECTIVE_EXIT_ACTIONS = frozenset({"hedge_close_25", "hedge_close_rest"})
_TERMINAL_ORDER_STATUSES = frozenset({"filled", "cancelled", "rejected", "deactivated"})
HEDGE_CANCEL_PLANNED = "HEDGE_CANCEL_PLANNED"
HEDGE_CANCEL_SUBMITTING = "HEDGE_CANCEL_SUBMITTING"
HEDGE_CANCEL_CONFIRMED = "HEDGE_CANCEL_CONFIRMED"
HEDGE_CANCEL_UNKNOWN = "HEDGE_CANCEL_UNKNOWN"
LONG_FLAT_HEDGE_RACE = "LONG_FLAT_HEDGE_RACE"


def _boolish(val: Any) -> bool:
    if val is True:
        return True
    return str(val or "").strip().lower() in ("true", "1", "yes")


def _order_row_terminal(row: dict[str, Any] | None) -> bool:
    if not row:
        return False
    st = str(row.get("orderStatus") or row.get("status") or "").lower()
    return st in _TERMINAL_ORDER_STATUSES


def _exchange_row_is_opening_short_hedge(row: dict[str, Any]) -> bool:
    if _order_row_terminal(row):
        return False
    side = str(row.get("side") or "").lower()
    return side == "sell" and not _boolish(row.get("reduceOnly"))


def _exchange_row_is_protective_short_exit(row: dict[str, Any]) -> bool:
    if _order_row_terminal(row):
        return False
    side = str(row.get("side") or "").lower()
    return side == "buy" and _boolish(row.get("reduceOnly"))


def _infer_opening_action_from_link(
    preview: dict[str, Any] | None, order_link_id: str, *, setup_id: str
) -> str:
    link = str(order_link_id or "")
    sid = setup_id.replace("-live", "")
    tag = resolve_tag_for_order_link(sid, link)
    if tag == "re-hedge-50":
        return "re_hedge_50"
    if tag == "hedge-open-50":
        return "hedge_open_50"
    if not preview or not link:
        return "re_hedge_50"
    for line in preview.get("action_lines") or []:
        action = str(line.get("hedge_action") or "")
        if action not in OPENING_HEDGE_ACTIONS:
            continue
        ref = str(line.get("live_line_ref") or "")
        mapped_link = str((line.get("order_link_id") or ""))
        if mapped_link and mapped_link == link:
            return action
        if ref and ref in link:
            return action
    if "rehedge" in link.lower() or "re-hedge" in link.lower():
        return "re_hedge_50"
    return "hedge_open_50"


def _orphan_ref_for_opening(*, order_id: str, order_link_id: str, hedge_action: str) -> str:
    if order_id:
        return f"orphan-opening-{order_id[:8]}"
    digest = order_link_id[-12:] if order_link_id else "unknown"
    return f"orphan-opening-{hedge_action}-{digest}"


def _merge_exchange_orphan_opening_hedges(
    pending: list[dict[str, Any]],
    *,
    open_orders: list[dict[str, Any]] | None,
    setup_id: str,
    preview: dict[str, Any] | None,
    entry_generation: Any,
) -> None:
    if open_orders is None:
        return
    sym_setup = setup_id.replace("-live", "")
    claimed_ids = {str(p.get("order_id") or "") for p in pending if p.get("order_id")}
    claimed_links = {str(p.get("order_link_id") or "") for p in pending if p.get("order_link_id")}
    for row in filter_setup_orders(list(open_orders), sym_setup):
        oid = str(row.get("orderId") or row.get("order_id") or "")
        link = str(row.get("orderLinkId") or row.get("order_link_id") or "")
        if oid and oid in claimed_ids:
            continue
        if link and link in claimed_links:
            continue
        if not _exchange_row_is_opening_short_hedge(row):
            continue
        if link and not order_belongs_to_setup(link, sym_setup):
            continue
        action = _infer_opening_action_from_link(preview, link, setup_id=setup_id)
        pending.append(
            {
                "live_line_ref": _orphan_ref_for_opening(order_id=oid, order_link_id=link, hedge_action=action),
                "hedge_action": action,
                "order_id": oid or None,
                "order_link_id": link or None,
                "order_status": str(row.get("orderStatus") or row.get("status") or ""),
                "entry_generation": entry_generation,
                "ownership_ok": bool(link and order_belongs_to_setup(link, sym_setup)),
                "exchange_orphan": True,
            }
        )


def _hedge_action_for_ref(preview: dict[str, Any] | None, live_line_ref: str) -> str:
    if not preview:
        return ""
    for row in preview.get("action_lines") or []:
        if str(row.get("live_line_ref") or "") == live_line_ref:
            return str(row.get("hedge_action") or "")
    return ""


def plan_open_hedge_cancels(
    *,
    session_doc: dict[str, Any],
    open_orders: list[dict[str, Any]] | None,
    setup_id: str,
    preview: dict[str, Any] | None = None,
    open_orders_snapshot_ok: bool = True,
) -> dict[str, Any]:
    """Identify owned opening hedge conditionals (diagnostic + cancel prep).

    ``open_orders=None`` with ``open_orders_snapshot_ok=False`` means the book is unknown —
    never treat that as an empty book.
    """
    sym_setup = setup_id.replace("-live", "")
    order_map = dict(session_doc.get("order_map") or {})
    gen = session_doc.get("entry_order_link_generation")
    pending: list[dict[str, Any]] = []
    for ref, mapped in order_map.items():
        if ref == LIVE_ENTRY_REF:
            continue
        action = _hedge_action_for_ref(preview, ref)
        if action and action not in OPENING_HEDGE_ACTIONS:
            continue
        link = str((mapped or {}).get("order_link_id") or "")
        oid = str((mapped or {}).get("order_id") or "")
        if link and not order_belongs_to_setup(link, sym_setup):
            continue
        row_match: dict[str, Any] | None = None
        book = [] if open_orders is None else list(open_orders)
        for row in book:
            rlink = str(row.get("orderLinkId") or row.get("order_link_id") or "")
            roid = str(row.get("orderId") or row.get("order_id") or "")
            if (link and rlink == link) or (oid and roid == oid):
                row_match = row
                break
        st = str((row_match or {}).get("orderStatus") or (row_match or {}).get("status") or "").lower()
        if st in _TERMINAL_ORDER_STATUSES:
            continue
        pending.append(
            {
                "live_line_ref": ref,
                "hedge_action": action or "hedge_open_50",
                "order_id": oid or None,
                "order_link_id": link or None,
                "order_status": st or "mapped_only",
                "entry_generation": gen,
                "ownership_ok": bool(link and order_belongs_to_setup(link, sym_setup)),
            }
        )
    _merge_exchange_orphan_opening_hedges(
        pending,
        open_orders=open_orders,
        setup_id=setup_id,
        preview=preview,
        entry_generation=gen,
    )
    return {
        "ok": True,
        "pending_cancels": pending,
        "pending_count": len(pending),
        "open_orders_snapshot_ok": bool(open_orders_snapshot_ok and open_orders is not None),
        "diagnostic_only": not hedge_execution_writes_allowed(),
    }


def execute_open_hedge_cancel_batch(
    *,
    symbol: str,
    setup_id: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None,
    executor: Any | None,
    allow_exchange_writes: bool | None = None,
    hedge_cancel_authorization: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Canonical cancel + terminal wait per mapped hedge open order."""
    if allow_exchange_writes is None:
        allow_exchange_writes = hedge_execution_writes_allowed()
    book_ok = open_orders is not None
    plan = plan_open_hedge_cancels(
        session_doc=session_doc,
        open_orders=open_orders if book_ok else None,
        setup_id=setup_id,
        preview=preview,
        open_orders_snapshot_ok=book_ok,
    )
    out: dict[str, Any] = {
        **plan,
        "cancel_results": [],
        "actual_exchange_writes": 0,
        "cancel_state": HEDGE_CANCEL_PLANNED if plan.get("pending_count") else None,
    }
    if not plan.get("pending_count"):
        return out
    if not plan.get("open_orders_snapshot_ok", True):
        out["skipped_writes"] = True
        out["reason"] = "open_orders_snapshot_unavailable"
        out["cancel_state"] = HEDGE_CANCEL_UNKNOWN
        out["no_blind_retry"] = True
        return out
    if not allow_exchange_writes or executor is None:
        out["skipped_writes"] = True
        out["reason"] = "hedge_execution_gate_off_or_no_executor"
        return out
    from .hlm_hedge_cancel_authorization_v1 import confirm_hedge_cancel_at_write_boundary

    position_authority = session_doc.get("position_authority")
    if not isinstance(position_authority, dict):
        position_authority = None

    writes = 0
    results: list[dict[str, Any]] = []
    order_map = dict(session_doc.get("order_map") or {})
    for item in plan.get("pending_cancels") or []:
        if not item.get("ownership_ok"):
            results.append({**item, "ok": False, "blocked": True, "reason": "ownership_failed"})
            continue
        item_plan = {
            **plan,
            "pending_cancels": [item],
            "pending_count": 1,
        }
        write_ok, write_reason = confirm_hedge_cancel_at_write_boundary(
            hedge_cancel_authorization,
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            cancel_plan=item_plan,
            position_authority=position_authority,
        )
        if not write_ok:
            results.append({**item, "ok": False, "blocked": True, "reason": write_reason})
            try:
                from .hlm_execution_trace_v1 import trace_hedge_cancel_authorization_decision

                trace_hedge_cancel_authorization_decision(
                    source_path="execute_open_hedge_cancel_batch",
                    symbol=symbol.upper(),
                    live_setup_id=live_setup_id,
                    trade_generation=session_doc.get("trade_generation"),
                    position_authority=position_authority,
                    exit_evidence=None,
                    allowed=False,
                    reason=write_reason,
                    cancel_plan=item_plan,
                    actual_exchange_writes=writes,
                )
            except Exception:
                pass
            continue
        ref = str(item.get("live_line_ref") or "")
        cancel_out = executor.cancel_setup_order(
            symbol=symbol.upper(),
            setup_id=setup_id.replace("-live", ""),
            order_id=item.get("order_id"),
            order_link_id=item.get("order_link_id"),
        )
        w = int(cancel_out.get("actual_exchange_writes") or 0)
        writes += w
        terminal = cancel_out.get("terminal") or cancel_out.get("terminal_resolution") or {}
        row = {
            **item,
            "cancel": cancel_out,
            "terminal_confirmed": bool(cancel_out.get("terminal_confirmed")),
            "ok": bool(cancel_out.get("ok")),
        }
        if cancel_out.get("ok"):
            order_map.pop(ref, None)
            row["cancel_state"] = HEDGE_CANCEL_CONFIRMED
        elif terminal.get("status") == "Unknown" or not cancel_out.get("terminal_confirmed"):
            row["cancel_state"] = HEDGE_CANCEL_UNKNOWN
            row["no_blind_retry"] = True
        else:
            row["cancel_state"] = HEDGE_CANCEL_SUBMITTING
        results.append(row)

    session_doc["order_map"] = order_map
    session_doc["hedge_open_cancel_last"] = {
        "at": "p1hfh",
        "results": results,
        "actual_exchange_writes": writes,
    }
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    if any(r.get("cancel_state") == HEDGE_CANCEL_UNKNOWN for r in results):
        lc["hedge_cancel_state"] = HEDGE_CANCEL_UNKNOWN
    elif results and all(r.get("cancel_state") == HEDGE_CANCEL_CONFIRMED for r in results):
        lc["hedge_cancel_state"] = HEDGE_CANCEL_CONFIRMED
    else:
        lc["hedge_cancel_state"] = HEDGE_CANCEL_SUBMITTING
    lc["opening_writes_blocked"] = True
    session_doc["hedge_lifecycle_p1hfg"] = lc
    out["cancel_results"] = results
    out["actual_exchange_writes"] = writes
    out["cancel_state"] = lc.get("hedge_cancel_state")
    return out


def plan_protective_exit_order_cancels(
    *,
    session_doc: dict[str, Any],
    open_orders: list[dict[str, Any]] | None,
    setup_id: str,
    preview: dict[str, Any] | None = None,
    open_orders_snapshot_ok: bool = True,
    short_qty: Decimal,
) -> dict[str, Any]:
    """When short is flat, drop stale partial TP / close-rest protective orders."""
    if short_qty > 0:
        return {
            "ok": True,
            "pending_cancels": [],
            "pending_count": 0,
            "open_orders_snapshot_ok": bool(open_orders_snapshot_ok and open_orders is not None),
            "skipped": "short_exposure_protective_orders_retained",
        }
    sym_setup = setup_id.replace("-live", "")
    order_map = dict(session_doc.get("order_map") or {})
    gen = session_doc.get("entry_order_link_generation")
    pending: list[dict[str, Any]] = []
    book = [] if open_orders is None else list(open_orders)
    for ref, mapped in order_map.items():
        if ref == LIVE_ENTRY_REF:
            continue
        action = _hedge_action_for_ref(preview, ref) or str((mapped or {}).get("hedge_action") or "")
        if action not in PROTECTIVE_EXIT_ACTIONS:
            continue
        link = str((mapped or {}).get("order_link_id") or "")
        oid = str((mapped or {}).get("order_id") or "")
        if link and not order_belongs_to_setup(link, sym_setup):
            continue
        row_match = None
        for row in book:
            rlink = str(row.get("orderLinkId") or row.get("order_link_id") or "")
            roid = str(row.get("orderId") or row.get("order_id") or "")
            if (link and rlink == link) or (oid and roid == oid):
                row_match = row
                break
        if row_match is not None and _order_row_terminal(row_match):
            continue
        pending.append(
            {
                "live_line_ref": ref,
                "hedge_action": action,
                "order_id": oid or None,
                "order_link_id": link or None,
                "order_status": str((row_match or {}).get("orderStatus") or "mapped_only"),
                "entry_generation": gen,
                "ownership_ok": bool(link and order_belongs_to_setup(link, sym_setup)),
            }
        )
    if open_orders is not None:
        claimed = {str(p.get("order_id") or "") for p in pending} | {
            str(p.get("order_link_id") or "") for p in pending
        }
        for row in filter_setup_orders(book, sym_setup):
            if not _exchange_row_is_protective_short_exit(row):
                continue
            oid = str(row.get("orderId") or "")
            link = str(row.get("orderLinkId") or "")
            if (oid and oid in claimed) or (link and link in claimed):
                continue
            pending.append(
                {
                    "live_line_ref": _orphan_ref_for_opening(order_id=oid, order_link_id=link, hedge_action="hedge_close_rest"),
                    "hedge_action": "hedge_close_rest",
                    "order_id": oid or None,
                    "order_link_id": link or None,
                    "order_status": str(row.get("orderStatus") or ""),
                    "entry_generation": gen,
                    "ownership_ok": bool(link and order_belongs_to_setup(link, sym_setup)),
                    "exchange_orphan": True,
                }
            )
    return {
        "ok": True,
        "pending_cancels": pending,
        "pending_count": len(pending),
        "open_orders_snapshot_ok": bool(open_orders_snapshot_ok and open_orders is not None),
    }


def _execute_cancel_plan_items(
    *,
    plan: dict[str, Any],
    symbol: str,
    setup_id: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    executor: Any,
    hedge_cancel_authorization: dict[str, Any] | None,
    source_path: str,
) -> dict[str, Any]:
    from .hlm_hedge_cancel_authorization_v1 import confirm_hedge_cancel_at_write_boundary

    position_authority = session_doc.get("position_authority")
    if not isinstance(position_authority, dict):
        position_authority = None
    writes = 0
    results: list[dict[str, Any]] = []
    order_map = dict(session_doc.get("order_map") or {})
    for item in plan.get("pending_cancels") or []:
        if not item.get("ownership_ok"):
            results.append({**item, "ok": False, "blocked": True, "reason": "ownership_failed"})
            continue
        item_plan = {**plan, "pending_cancels": [item], "pending_count": 1}
        write_ok, write_reason = confirm_hedge_cancel_at_write_boundary(
            hedge_cancel_authorization,
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            cancel_plan=item_plan,
            position_authority=position_authority,
        )
        if not write_ok:
            results.append({**item, "ok": False, "blocked": True, "reason": write_reason})
            continue
        ref = str(item.get("live_line_ref") or "")
        cancel_out = executor.cancel_setup_order(
            symbol=symbol.upper(),
            setup_id=setup_id.replace("-live", ""),
            order_id=item.get("order_id"),
            order_link_id=item.get("order_link_id"),
        )
        w = int(cancel_out.get("actual_exchange_writes") or 0)
        writes += w
        terminal = cancel_out.get("terminal") or cancel_out.get("terminal_resolution") or {}
        row = {
            **item,
            "cancel": cancel_out,
            "terminal_confirmed": bool(cancel_out.get("terminal_confirmed")),
            "ok": bool(cancel_out.get("ok")),
            "source_path": source_path,
        }
        if cancel_out.get("ok"):
            if ref in order_map:
                order_map.pop(ref, None)
            row["cancel_state"] = HEDGE_CANCEL_CONFIRMED
        elif terminal.get("status") == "Unknown" or not cancel_out.get("terminal_confirmed"):
            row["cancel_state"] = HEDGE_CANCEL_UNKNOWN
            row["no_blind_retry"] = True
        else:
            row["cancel_state"] = HEDGE_CANCEL_SUBMITTING
        results.append(row)
    session_doc["order_map"] = order_map
    return {"cancel_results": results, "actual_exchange_writes": writes}


def process_long_exit_order_cleanup_tick(
    *,
    symbol: str,
    live_setup_id: str,
    setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    executor: Any | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    long_qty: Decimal,
    short_qty: Decimal,
    position_authority: dict[str, Any] | None,
    allow_exchange_writes: bool | None = None,
    source_path: str = "long_exit_order_cleanup",
    ws_confirmed_final: bool = True,
) -> dict[str, Any]:
    """After confirmed full long exit — cancel zombies, reconcile protective orders, refresh authority."""
    from .hlm_hedge_cancel_authorization_v1 import (
        evaluate_opening_hedge_cancel_authorization,
        opening_cleanup_short_primary_unfilled_hedge_path,
    )
    from .hlm_long_exit_evidence_v1 import attempt_rest_long_exit_recovery, get_long_exit_evidence
    from .hlm_trade_coordinator_v1 import ACTION_OPENING_HEDGE_CANCEL, finalize_pending_intent_from_submit_out

    sym = symbol.upper()
    out: dict[str, Any] = {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    if long_qty > 0:
        out["reason"] = "long_still_open"
        return out

    short_primary_opening = opening_cleanup_short_primary_unfilled_hedge_path(
        session_doc,
        position_authority,
        symbol=sym,
        live_setup_id=live_setup_id,
        trade_generation=session_doc.get("trade_generation"),
        ws_confirmed_final=ws_confirmed_final,
        preview=preview,
    )
    exit_ev = get_long_exit_evidence(
        symbol=sym,
        live_setup_id=live_setup_id,
        trade_generation=session_doc.get("trade_generation"),
    )
    if not short_primary_opening:
        if not (exit_ev and exit_ev.get("full_exit_confirmed")) and executor is not None:
            exit_ev = attempt_rest_long_exit_recovery(
                executor,
                symbol=sym,
                live_setup_id=live_setup_id,
                trade_generation=session_doc.get("trade_generation"),
                session_doc=session_doc,
            )
        if not (exit_ev and exit_ev.get("full_exit_confirmed")):
            out["reason"] = "full_long_exit_not_confirmed"
            return out
        out["full_exit_confirmed"] = True
    else:
        out["primary_short_exit_cleanup"] = True
    out["skipped"] = False
    session_doc["hlm_exit_reconciliation_active"] = True
    if isinstance(position_authority, dict):
        session_doc["position_authority"] = position_authority

    book_ok = bool(open_orders_snapshot_ok and open_orders is not None)
    opening_plan = plan_open_hedge_cancels(
        session_doc=session_doc,
        open_orders=open_orders if book_ok else None,
        setup_id=setup_id,
        preview=preview,
        open_orders_snapshot_ok=book_ok,
    )
    protective_plan = plan_protective_exit_order_cancels(
        session_doc=session_doc,
        open_orders=open_orders if book_ok else None,
        setup_id=setup_id,
        preview=preview,
        open_orders_snapshot_ok=book_ok,
        short_qty=short_qty,
    )
    out["opening_cancel_plan"] = {"pending_count": opening_plan.get("pending_count")}
    out["protective_cancel_plan"] = {"pending_count": protective_plan.get("pending_count")}
    if not book_ok:
        out["reason"] = "open_orders_snapshot_unavailable"
        return out
    if allow_exchange_writes is None:
        allow_exchange_writes = hedge_execution_writes_allowed()
    if not allow_exchange_writes or executor is None:
        out["reason"] = "writes_gated"
        out["diagnostic_only"] = True
        return out

    auth_eval = evaluate_opening_hedge_cancel_authorization(
        source_path=source_path,
        symbol=sym,
        live_setup_id=live_setup_id,
        session_doc=session_doc,
        position_authority=position_authority,
        cancel_plan=opening_plan,
        executor=executor,
        preview=preview,
        ws_confirmed_final=ws_confirmed_final,
    )
    out["hedge_cancel_authorization"] = auth_eval
    writes = 0
    if opening_plan.get("pending_count") and auth_eval.get("allowed"):
        batch = _execute_cancel_plan_items(
            plan=opening_plan,
            symbol=sym,
            setup_id=setup_id,
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            executor=executor,
            hedge_cancel_authorization=auth_eval.get("authorization"),
            source_path="long_exit_opening_cancel",
        )
        writes += int(batch.get("actual_exchange_writes") or 0)
        out["opening_cancel"] = batch
        finalize_pending_intent_from_submit_out(
            session_doc=session_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            action=ACTION_OPENING_HEDGE_CANCEL,
            submit_out={
                "ok": True,
                "terminal_confirmed": all(
                    r.get("terminal_confirmed") or r.get("cancel_state") == HEDGE_CANCEL_CONFIRMED
                    for r in batch.get("cancel_results") or []
                ),
                "actual_exchange_writes": batch.get("actual_exchange_writes"),
            },
        )

    if protective_plan.get("pending_count") and auth_eval.get("allowed"):
        prot = _execute_cancel_plan_items(
            plan=protective_plan,
            symbol=sym,
            setup_id=setup_id,
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            executor=executor,
            hedge_cancel_authorization=auth_eval.get("authorization"),
            source_path="long_exit_protective_cancel",
        )
        writes += int(prot.get("actual_exchange_writes") or 0)
        out["protective_cancel"] = prot

    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    lc["opening_writes_blocked"] = True
    session_doc["hedge_lifecycle_p1hfg"] = lc
    out["actual_exchange_writes"] = writes
    try:
        from .hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write, evaluate_s10_completed_eligibility
        from .hlm_hedge_lifecycle_v1 import merge_lifecycle

        apply_central_state_snapshot_dual_write(session_doc)
        s10_ok, s10_blocked = evaluate_s10_completed_eligibility(
            session_doc, merge_lifecycle(session_doc), open_orders=open_orders
        )
        out["s10_eligible"] = s10_ok
        out["s10_blocked"] = s10_blocked
    except Exception:
        pass
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(
            stage="worker",
            event_type="long_exit_order_cleanup",
            payload={
                "full_exit_confirmed": True,
                "long_qty": format(long_qty, "f"),
                "short_qty": format(short_qty, "f"),
                "opening_pending": opening_plan.get("pending_count"),
                "protective_pending": protective_plan.get("pending_count"),
                "actual_exchange_writes": writes,
            },
        )
    except Exception:
        pass
    return out


def assess_long_flat_hedge_race(
    *,
    long_qty: Decimal,
    short_qty: Decimal,
    pending_cancel_count: int,
) -> dict[str, Any] | None:
    if long_qty > 0:
        return None
    if short_qty > 0 or pending_cancel_count > 0:
        return {
            "code": LONG_FLAT_HEDGE_RACE,
            "message": "long flat while short exposure or open hedge conditional remains",
            "short_qty": format(short_qty, "f"),
            "pending_cancel_count": pending_cancel_count,
        }
    return None