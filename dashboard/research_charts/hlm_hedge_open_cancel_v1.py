"""P1HF-H — cancel open hedge opening conditionals when long absent (gated, no blind retry)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_order_ownership_v1 import order_belongs_to_setup

OPENING_HEDGE_ACTIONS = frozenset({"hedge_open_50", "re_hedge_50"})
HEDGE_CANCEL_PLANNED = "HEDGE_CANCEL_PLANNED"
HEDGE_CANCEL_SUBMITTING = "HEDGE_CANCEL_SUBMITTING"
HEDGE_CANCEL_CONFIRMED = "HEDGE_CANCEL_CONFIRMED"
HEDGE_CANCEL_UNKNOWN = "HEDGE_CANCEL_UNKNOWN"
LONG_FLAT_HEDGE_RACE = "LONG_FLAT_HEDGE_RACE"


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
        if st in ("filled", "cancelled", "rejected", "deactivated"):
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