"""Sibling exit coordination — Partial TP, Close Rest, Re-Hedge (exchange-confirmed, no fake fills)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_CANCELLED,
    CLOSE_REST_FILLED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    TP_SUBMITTING,
    merge_lifecycle,
    persist_lifecycle,
)
from .hlm_hedge_targets_v1 import initial_hedge_qty, round_qty
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from .hlm_live_exchange_snapshot_v1 import qty_step
from .hlm_live_partial_tp_reuse_v1 import (
    HEDGE_CLOSE_25_ACTION,
    archive_filled_partial_tp_for_reuse,
    partial_tp_in_flight,
)
from .hlm_live_rehedge_coordination_v1 import (
    execute_close_rest_cancel_for_rehedge,
    plan_close_rest_cancel_for_rehedge_fill,
)
from .hlm_live_rehedge_qty_amend_v1 import process_rehedge_qty_amend_v1

HEDGE_CLOSE_REST_ACTION = "hedge_close_rest"


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    return Decimal(str(val))


def _trace(event_type: str, payload: dict[str, Any], *, symbol: str | None = None) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(stage="worker", event_type=event_type, payload=payload, symbol=symbol)
    except Exception:
        pass


def _order_open_on_book(order_id: str, open_orders: list[dict[str, Any]] | None) -> bool:
    oid = str(order_id or "").strip()
    if not oid:
        return False
    for row in open_orders or []:
        if str(row.get("orderId") or row.get("order_id") or "") == oid:
            st = str(row.get("orderStatus") or row.get("status") or "").lower()
            if st in ("filled", "cancelled", "rejected", "deactivated"):
                return False
            return True
    return False


def active_close_rest_row(session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> dict[str, Any] | None:
    if str(lifecycle.get("close_rest_state") or "") != CLOSE_REST_ACTIVE:
        return None
    mapped = dict((session_doc.get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF) or {})
    oid = str(mapped.get("order_id") or lifecycle.get("close_rest_order_id") or "").strip()
    if not oid:
        return None
    return {
        "live_line_ref": CLOSE_REST_AUTO_LINE_REF,
        "hedge_action": HEDGE_CLOSE_REST_ACTION,
        "order_id": oid,
        "order_link_id": mapped.get("order_link_id"),
        "submitted_qty": mapped.get("qty") or mapped.get("close_rest_qty"),
    }


def active_partial_tp_rows(
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    omap = session_doc.get("order_map") or {}
    for ref, row in omap.items():
        if not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != HEDGE_CLOSE_25_ACTION:
            continue
        oid = str(row.get("order_id") or "").strip()

        if not oid:
            continue

        if str(row.get("exchange_status") or "").upper() in (
            "FILLED", "CANCELLED", "CANCELED", "REJECTED", "DEACTIVATED"
        ):
            continue
        out.append(
            {
                "live_line_ref": str(ref),
                "hedge_action": HEDGE_CLOSE_25_ACTION,
                "order_id": oid,
                "order_link_id": row.get("order_link_id"),
                "partial_tp_qty": row.get("partial_tp_qty"),
            }
        )
    tp_oid = str(lifecycle.get("tp_order_id") or "").strip()
    if (
        tp_oid
        and (partial_tp_in_flight(lifecycle) or lifecycle.get("tp_ack"))
        and not any(r["order_id"] == tp_oid for r in out)
        and not any(
            isinstance(row, dict)
            and str(row.get("order_id") or "") == tp_oid
            and str(row.get("exchange_status") or "").upper() in (
                "FILLED", "CANCELLED", "CANCELED", "REJECTED", "DEACTIVATED"
            )
            for row in omap.values()
        )
    ):
        out.append(
            {
                "live_line_ref": "",
                "hedge_action": HEDGE_CLOSE_25_ACTION,
                "order_id": tp_oid,
                "order_link_id": lifecycle.get("tp_order_link_id"),
                "partial_tp_qty": lifecycle.get("tp_submitted_qty"),
            }
        )
    return out


def close_rest_terminal_allows_rehedge_amend(lifecycle: dict[str, Any]) -> bool:
    st = str(lifecycle.get("close_rest_state") or "")
    if st == CLOSE_REST_FILLED:
        return True
    if st == CLOSE_REST_CANCELLED:
        return True
    if lifecycle.get("close_rest_done") and st not in (CLOSE_REST_ACTIVE, ""):
        return True
    return False


def _mark_close_rest_cancelled(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    reason: str,
) -> None:
    lifecycle["close_rest_state"] = CLOSE_REST_CANCELLED
    lifecycle["close_rest_done"] = True
    if reason == "partial_tp_obsolete":
        lifecycle["close_rest_superseded_by_partial_tp"] = True
        lifecycle.pop("close_rest_superseded_by_rehedge", None)
    elif reason == "rehedge_obsolete":
        lifecycle["close_rest_superseded_by_rehedge"] = True
        lifecycle.pop("close_rest_superseded_by_partial_tp", None)
    omap = dict(session_doc.get("order_map") or {})
    row = dict(omap.get(CLOSE_REST_AUTO_LINE_REF) or {})
    if row.get("order_id"):
        row["prior_order_id"] = row.get("order_id")
        row.pop("order_id", None)
        row.pop("order_link_id", None)
        row["exchange_status"] = "CANCELLED"
        omap[CLOSE_REST_AUTO_LINE_REF] = row
        session_doc["order_map"] = omap
    lifecycle.pop("close_rest_cancel_pending", None)


def _clear_partial_tp_binding(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    live_line_ref: str,
    order_id: str,
    reason: str,
) -> None:
    omap = dict(session_doc.get("order_map") or {})
    if live_line_ref and live_line_ref in omap:
        row = dict(omap[live_line_ref])
        row["prior_order_id"] = order_id
        row.pop("order_id", None)
        row.pop("order_link_id", None)
        row["exchange_status"] = "CANCELLED"
        row["superseded_reason"] = reason
        omap[live_line_ref] = row
        session_doc["order_map"] = omap
    primary_oid = str(lifecycle.get("tp_order_id") or "")
    row = omap.get(live_line_ref) or {}

    primary_binding = (
        primary_oid == order_id
        or (
            not primary_oid
            and row.get("partial_tp_primary") is not False
        )
    )

    if primary_binding:
        lifecycle.pop("tp_order_id", None)
        lifecycle.pop("tp_order_link_id", None)

        if str(lifecycle.get("tp_state") or "") in (
            TP_ACTIVE, TP_SUBMITTING
        ):
            lifecycle["tp_state"] = None

        lifecycle["tp_ack"] = False

    lifecycle.pop("partial_tp_clear_pending", None)


def plan_close_rest_cancel_for_obsolete_sibling(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> dict[str, Any]:
    row = active_close_rest_row(session_doc, lifecycle)
    if not row:
        return {"ok": True, "pending_cancels": [], "pending_count": 0}
    return {
        "ok": True,
        "pending_cancels": [row],
        "pending_count": 1,
        "reason": "sibling_exit_obsolete",
    }


def execute_close_rest_cancel_confirmed(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    cancel_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    plan: dict[str, Any],
    supersede_reason: str,
) -> dict[str, Any]:
    if not plan.get("pending_count"):
        return {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    lifecycle["close_rest_cancel_pending"] = True
    persist_lifecycle(session_doc, lifecycle)
    out = execute_close_rest_cancel_for_rehedge(
        symbol=symbol,
        session_doc=session_doc,
        executor=None,
        cancel_fn=cancel_fn,
        plan=plan,
    )
    lifecycle = merge_lifecycle(session_doc)
    results = list(out.get("cancel_results") or [])
    all_terminal = bool(results) and all(
        r.get("ok") and r.get("terminal_confirmed") for r in results
    )
    if all_terminal:
        _mark_close_rest_cancelled(session_doc=session_doc, lifecycle=lifecycle, reason=supersede_reason)
        _trace(
            "exit_coord_close_rest_cancel_confirmed",
            {
                "reason": supersede_reason,
                "order_id": (plan.get("pending_cancels") or [{}])[0].get("order_id"),
            },
            symbol=symbol,
        )
    else:
        lifecycle["close_rest_cancel_pending"] = True
        lifecycle.setdefault("exit_coord_blockers", []).append("close_rest_cancel_unconfirmed")
        _trace(
            "exit_coord_close_rest_cancel_failed",
            {"reason": supersede_reason, "results": results},
            symbol=symbol,
        )
    persist_lifecycle(session_doc, lifecycle)
    out["all_terminal"] = all_terminal
    return out


def cancel_obsolete_partial_tp_sibling(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    cancel_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    open_orders: list[dict[str, Any]] | None,
    reason: str,
) -> dict[str, Any]:
    rows = active_partial_tp_rows(session_doc, lifecycle)
    if not rows:
        return {"ok": True, "skipped": True, "cancelled": 0}
    if cancel_fn is None:
        return {"ok": False, "error": "missing_cancel_partial_tp_fn", "blocked": True}
    writes = 0
    cancelled = 0
    results: list[dict[str, Any]] = []
    for row in rows:
        oid = str(row.get("order_id") or "")
        _trace(
            "exit_coord_partial_tp_cancel_request",
            {"order_id": oid, "reason": reason, "live_line_ref": row.get("live_line_ref")},
            symbol=symbol,
        )
        out = cancel_fn({**row, "cancel_reason": reason})
        writes += int(out.get("actual_exchange_writes") or 0)
        results.append(out)
        if out.get("ok") and out.get("terminal_confirmed"):
            cancelled += 1
            _clear_partial_tp_binding(
                session_doc=session_doc,
                lifecycle=lifecycle,
                live_line_ref=str(row.get("live_line_ref") or ""),
                order_id=oid,
                reason=reason,
            )
            _trace(
                "exit_coord_partial_tp_cancel_confirmed",
                {"order_id": oid, "reason": reason},
                symbol=symbol,
            )
        elif out.get("ok") and not _order_open_on_book(oid, open_orders):
            cancelled += 1
            _clear_partial_tp_binding(
                session_doc=session_doc,
                lifecycle=lifecycle,
                live_line_ref=str(row.get("live_line_ref") or ""),
                order_id=oid,
                reason=reason,
            )
        else:
            lifecycle["partial_tp_clear_pending"] = True
            lifecycle.setdefault("exit_coord_blockers", []).append("partial_tp_cancel_unconfirmed")
            _trace(
                "exit_coord_partial_tp_cancel_failed",
                {"order_id": oid, "reason": reason, "out": out},
                symbol=symbol,
            )
    persist_lifecycle(session_doc, lifecycle)
    return {
        "ok": cancelled == len(rows),
        "cancelled": cancelled,
        "attempted": len(rows),
        "actual_exchange_writes": writes,
        "results": results,
    }


def reconcile_active_close_rest_qty(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    short_qty: Decimal,
    long_qty: Decimal,
    submit_qty_amend_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    open_orders: list[dict[str, Any]] | None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .hlm_direction_config_v1 import is_short_primary_doc

    row = active_close_rest_row(session_doc, lifecycle)
    short_primary = is_short_primary_doc({**(session_doc or {}), **(preview or {})})
    hedge_qty = long_qty if short_primary else short_qty
    if not row or hedge_qty <= 0:
        return {"ok": True, "skipped": True}
    step = qty_step(symbol.upper())
    want = round_qty(hedge_qty, step=step)
    if want <= 0:
        return {"ok": True, "skipped": True, "reason": "no_short_to_resize"}
    cur_s = str(row.get("submitted_qty") or "")
    try:
        cur = Decimal(cur_s) if cur_s else Decimal("0")
    except Exception:
        cur = Decimal("0")
    if cur == want:
        return {"ok": True, "skipped": True, "reason": "close_rest_qty_current"}
    oid = str(row.get("order_id") or "")
    if not oid or not _order_open_on_book(oid, open_orders):
        return {"ok": True, "skipped": True, "reason": "close_rest_not_on_book"}
    if submit_qty_amend_fn is None:
        lifecycle.setdefault("exit_coord_blockers", []).append("close_rest_qty_resize_unavailable")
        persist_lifecycle(session_doc, lifecycle)
        return {"ok": False, "blocked": True, "reason": "missing_qty_amend_fn"}
    from .hlm_trade_coordinator_v1 import ACTION_CLOSE_REST_QTY_AMEND, require_coordinator_write_authorization

    from .hlm_trade_coordinator_v1 import evaluate_trade_coordinator, trade_coordinator_enforcement_enabled

    coord = evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol=symbol.upper(),
        live_setup_id=str(session_doc.get("live_setup_id") or ""),
        accounting_long=long_qty,
        accounting_short=short_qty,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders is not None,
        source_path="close_rest_qty_resize",
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    if ACTION_CLOSE_REST_QTY_AMEND not in allowed:
        return {
            "ok": False,
            "blocked": True,
            "reason": "coordinator_close_rest_qty_amend_not_allowed",
            "coordinator": coord,
        }
    if trade_coordinator_enforcement_enabled():
        gate = require_coordinator_write_authorization(
            session_doc=session_doc,
            symbol=symbol.upper(),
            live_setup_id=str(session_doc.get("live_setup_id") or ""),
            action=ACTION_CLOSE_REST_QTY_AMEND,
            accounting_long=long_qty,
            accounting_short=short_qty,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders is not None,
            source_path="close_rest_qty_resize",
            stage_pending=False,
        )
        if not gate.get("authorized"):
            return {
                "ok": False,
                "blocked": True,
                "reason": gate.get("reason") or "coordinator_denied_close_rest_qty_amend",
                "trade_coordinator_enforcement": gate,
            }
    _trace(
        "exit_coord_close_rest_qty_resize",
        {"order_id": oid, "from_qty": format(cur, "f"), "to_qty": format(want, "f")},
        symbol=symbol,
    )
    amend_out = submit_qty_amend_fn(
        {
            "order_id": oid,
            "order_link_id": row.get("order_link_id"),
            "qty": format(want, "f"),
            "hedge_action": HEDGE_CLOSE_REST_ACTION,
        }
    )
    if amend_out.get("ok"):
        omap = dict(session_doc.get("order_map") or {})
        omap_row = dict(omap.get(CLOSE_REST_AUTO_LINE_REF) or {})
        omap_row["qty"] = format(want, "f")
        omap[CLOSE_REST_AUTO_LINE_REF] = omap_row
        session_doc["order_map"] = omap
    return amend_out


def maybe_rehedge_qty_amend_after_short_flat(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    preview: dict[str, Any] | None,
    accounting: Any | None,
    executor: Any | None,
    open_orders: list[dict[str, Any]] | None,
    submit_qty_amend_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
) -> dict[str, Any]:
    from .hlm_direction_config_v1 import is_short_primary_doc

    long_qty = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    short_qty = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    short_primary = is_short_primary_doc({**(session_doc or {}), **(preview or {})})
    hedge_qty = long_qty if short_primary else short_qty
    if hedge_qty > 0:
        return {
            "ok": True,
            "skipped": True,
            "reason": "long_hedge_not_flat" if short_primary else "short_not_flat",
        }
    if lifecycle.get("close_rest_cancel_pending") or lifecycle.get("partial_tp_clear_pending"):
        return {"ok": True, "skipped": True, "reason": "sibling_cancel_pending", "blocked": True}
    if str(lifecycle.get("close_rest_state") or "") == CLOSE_REST_ACTIVE:
        return {"ok": True, "skipped": True, "reason": "close_rest_still_active_on_exchange", "blocked": True}
    if str(lifecycle.get("rehedge_state") or "") != REHEDGE_ACTIVE:
        return {"ok": True, "skipped": True, "reason": "rehedge_not_active"}
    if not close_rest_terminal_allows_rehedge_amend(lifecycle) and active_close_rest_row(session_doc, lifecycle):
        return {"ok": True, "skipped": True, "reason": "close_rest_not_terminal", "blocked": True}
    force = hedge_qty <= 0 and (
        close_rest_terminal_allows_rehedge_amend(lifecycle)
        or lifecycle.get("close_rest_superseded_by_partial_tp")
        or lifecycle.get("close_rest_superseded_by_rehedge")
    )
    if not force and str(lifecycle.get("close_rest_state") or "") != CLOSE_REST_FILLED:
        return {"ok": True, "skipped": True, "reason": "rehedge_amend_not_eligible"}
    out = process_rehedge_qty_amend_v1(
        symbol=symbol,
        session_doc=session_doc,
        preview=preview,
        accounting=accounting,
        executor=executor,
        submit_qty_amend_fn=submit_qty_amend_fn,
        open_orders=open_orders,
        force_after_close_rest=False,
    )
    if not out.get("skipped"):
        _trace(
            "exit_coord_rehedge_qty_amend",
            {
                "short_qty": format(short_qty, "f"),
                "close_rest_state": lifecycle.get("close_rest_state"),
                "writes": out.get("actual_exchange_writes"),
            },
            symbol=symbol,
        )
    return out


def process_exit_order_coordination_v1(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    accounting: Any | None,
    executor: Any | None,
    open_orders: list[dict[str, Any]] | None,
    partial_tp_fill_confirmed: bool = False,
    close_rest_fill_confirmed: bool = False,
    hedge_final_close_fill_confirmed: bool = False,
    filled_partial_tp_order_id: str | None = None,
    filled_partial_tp_order_ids: list[str] | None = None,
    cancel_close_rest_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    cancel_partial_tp_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    submit_qty_amend_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    submit_rehedge_qty_amend_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": True, "actual_exchange_writes": 0}
    lifecycle = merge_lifecycle(session_doc)
    acct_long = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    acct_short = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    from .hlm_coordinator_action_evidence_v1 import coordinator_exposure_qtys
    from .hlm_direction_config_v1 import is_short_primary_doc

    long_qty, short_qty = coordinator_exposure_qtys(
        session_doc, accounting_long=acct_long, accounting_short=acct_short
    )
    short_primary = is_short_primary_doc({**(session_doc or {}), **(preview or {})})
    hedge_exposure = long_qty if short_primary else short_qty

    amend_fn = submit_rehedge_qty_amend_fn or submit_qty_amend_fn

    if partial_tp_fill_confirmed:
        fill_oid = (
            str(filled_partial_tp_order_id or "").strip()
            or str(lifecycle.get("tp_order_id") or "").strip()
            or str(lifecycle.get("last_filled_tp_order_id") or "")
        )
        _trace(
            "exit_coord_partial_tp_fill",
            {"filled_order_id": fill_oid or None, "short_qty": format(short_qty, "f")},
            symbol=symbol,
        )
        if hedge_exposure <= 0:
            cr_plan = plan_close_rest_cancel_for_obsolete_sibling(session_doc=session_doc, lifecycle=lifecycle)
            if cr_plan.get("pending_count"):
                _trace(
                    "exit_coord_close_rest_obsolete",
                    {"close_rest_order_id": (cr_plan.get("pending_cancels") or [{}])[0].get("order_id")},
                    symbol=symbol,
                )
                cr_cancel = execute_close_rest_cancel_confirmed(
                    symbol=symbol,
                    session_doc=session_doc,
                    lifecycle=merge_lifecycle(session_doc),
                    cancel_fn=cancel_close_rest_fn,
                    plan=cr_plan,
                    supersede_reason="partial_tp_obsolete",
                )
                out["close_rest_cancel"] = cr_cancel
                out["actual_exchange_writes"] += int(cr_cancel.get("actual_exchange_writes") or 0)
                lifecycle = merge_lifecycle(session_doc)
        else:
            lifecycle = merge_lifecycle(session_doc)
            resize = reconcile_active_close_rest_qty(
                symbol=symbol,
                session_doc=session_doc,
                preview=preview,
                lifecycle=lifecycle,
                short_qty=short_qty,
                long_qty=long_qty,
                submit_qty_amend_fn=submit_qty_amend_fn,
                open_orders=open_orders,
            )
            out["close_rest_qty_reconcile"] = resize
            out["actual_exchange_writes"] += int(resize.get("actual_exchange_writes") or 0)
            lifecycle = merge_lifecycle(session_doc)

        try:
            if filled_partial_tp_order_ids is not None:
                archive_ids = list(dict.fromkeys(
                    str(oid).strip()
                    for oid in filled_partial_tp_order_ids
                    if oid
                ))
            else:
                archive_ids = [fill_oid or None]

            archived_count = 0
            archived_ids = []

            for confirmed_oid in archive_ids:
                arch = archive_filled_partial_tp_for_reuse(
                    session_doc=session_doc,
                    lifecycle=lifecycle,
                    filled_order_id=confirmed_oid,
                )

                archived_count += int(arch.get("archived") or 0)
                archived_ids.extend(arch.get("order_ids") or [])

            out["partial_tp_archive"] = {
                "archived": archived_count,
                "order_ids": archived_ids,
            }
        except Exception:
            pass
        lifecycle = merge_lifecycle(session_doc)
        persist_lifecycle(session_doc, lifecycle)

        rh_amend = maybe_rehedge_qty_amend_after_short_flat(
            symbol=symbol,
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            lifecycle=lifecycle,
            preview=preview,
            accounting=accounting,
            executor=executor,
            open_orders=open_orders,
            submit_qty_amend_fn=amend_fn,
        )
        out["rehedge_qty_amend"] = rh_amend
        out["actual_exchange_writes"] += int(rh_amend.get("actual_exchange_writes") or 0)

    if close_rest_fill_confirmed:
        lifecycle = merge_lifecycle(session_doc)
        lifecycle["close_rest_state"] = CLOSE_REST_FILLED
        lifecycle["close_rest_done"] = True
        persist_lifecycle(session_doc, lifecycle)
        _trace(
            "exit_coord_close_rest_fill",
            {"short_qty": format(short_qty, "f")},
            symbol=symbol,
        )
        pt_cancel = cancel_obsolete_partial_tp_sibling(
            symbol=symbol,
            session_doc=session_doc,
            lifecycle=lifecycle,
            cancel_fn=cancel_partial_tp_fn,
            open_orders=open_orders,
            reason="close_rest_filled",
        )
        out["partial_tp_cancel"] = pt_cancel
        out["actual_exchange_writes"] += int(pt_cancel.get("actual_exchange_writes") or 0)
        lifecycle = merge_lifecycle(session_doc)
        rh_amend = maybe_rehedge_qty_amend_after_short_flat(
            symbol=symbol,
            live_setup_id=live_setup_id,
            session_doc=session_doc,
            lifecycle=lifecycle,
            preview=preview,
            accounting=accounting,
            executor=executor,
            open_orders=open_orders,
            submit_qty_amend_fn=amend_fn,
        )
        out["rehedge_qty_amend_after_cr"] = rh_amend
        out["actual_exchange_writes"] += int(rh_amend.get("actual_exchange_writes") or 0)

    if (
        hedge_final_close_fill_confirmed
        and not partial_tp_fill_confirmed
        and hedge_exposure <= 0
    ):
        lifecycle = merge_lifecycle(session_doc)
        _trace(
            "exit_coord_hedge_final_close",
            {"short_qty": format(short_qty, "f"), "close_rest_state": lifecycle.get("close_rest_state")},
            symbol=symbol,
        )
        cr_plan = plan_close_rest_cancel_for_obsolete_sibling(session_doc=session_doc, lifecycle=lifecycle)
        if cr_plan.get("pending_count"):
            cr_cancel = execute_close_rest_cancel_confirmed(
                symbol=symbol,
                session_doc=session_doc,
                lifecycle=merge_lifecycle(session_doc),
                cancel_fn=cancel_close_rest_fn,
                plan=cr_plan,
                supersede_reason="sibling_exit_obsolete",
            )
            out["close_rest_cancel_after_sl"] = cr_cancel
            out["actual_exchange_writes"] += int(cr_cancel.get("actual_exchange_writes") or 0)
        else:
            lifecycle = merge_lifecycle(session_doc)
            rh_amend = maybe_rehedge_qty_amend_after_short_flat(
                symbol=symbol,
                live_setup_id=live_setup_id,
                session_doc=session_doc,
                lifecycle=lifecycle,
                preview=preview,
                accounting=accounting,
                executor=executor,
                open_orders=open_orders,
                submit_qty_amend_fn=amend_fn,
            )
            out["rehedge_qty_amend_after_sl"] = rh_amend
            out["actual_exchange_writes"] += int(rh_amend.get("actual_exchange_writes") or 0)

    from .hlm_live_rehedge_coordination_v1 import hedge_leg_at_or_above_target
    from .hlm_direction_config_v1 import is_short_primary_doc

    lifecycle = merge_lifecycle(session_doc)
    short_primary = is_short_primary_doc({**(session_doc or {}), **(preview or {})})
    primary = "short" if short_primary else "long"
    if (
        str(lifecycle.get("rehedge_state") or "") == REHEDGE_ACTIVE
        and hedge_leg_at_or_above_target(
            symbol=symbol.upper(),
            long_qty=long_qty,
            short_qty=short_qty,
            primary_side=primary,
        )
        and str(lifecycle.get("close_rest_state") or "") == CLOSE_REST_ACTIVE
    ):
        plan = plan_close_rest_cancel_for_rehedge_fill(
            session_doc=session_doc,
            lifecycle=lifecycle,
            long_qty=long_qty,
            short_qty=short_qty,
            preview=preview,
        )
        if plan.get("pending_count"):
            pt_cancel = cancel_obsolete_partial_tp_sibling(
                symbol=symbol,
                session_doc=session_doc,
                lifecycle=lifecycle,
                cancel_fn=cancel_partial_tp_fn,
                open_orders=open_orders,
                reason="rehedge_restored_full_hedge",
            )
            out["partial_tp_cancel_rehedge"] = pt_cancel
            out["actual_exchange_writes"] += int(pt_cancel.get("actual_exchange_writes") or 0)

    resize = reconcile_active_close_rest_qty(
        symbol=symbol,
        session_doc=session_doc,
        preview=preview,
        lifecycle=merge_lifecycle(session_doc),
        short_qty=short_qty,
        long_qty=long_qty,
        submit_qty_amend_fn=submit_qty_amend_fn,
        open_orders=open_orders,
    )
    if not resize.get("skipped"):
        out["close_rest_qty_resize"] = resize
        out["actual_exchange_writes"] += int(resize.get("actual_exchange_writes") or 0)

    if lifecycle.get("exit_coord_blockers"):
        out["exit_coord_blockers"] = list(lifecycle.get("exit_coord_blockers") or [])
        out["opening_writes_blocked"] = True
        lifecycle["opening_writes_blocked"] = True
        persist_lifecycle(session_doc, lifecycle)

    return out