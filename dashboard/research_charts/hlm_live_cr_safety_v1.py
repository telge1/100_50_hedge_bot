"""HLM REAL hedge line Cancel/Replace — terminal cancel, price guard, no blind replace."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_hedge_schema_v1 import (
    EXECUTION_STATUS_ACTIVE,
    EXECUTION_STATUS_ERROR,
    EXECUTION_STATUS_FILLED,
    EXECUTION_STATUS_RECOVERY,
)
from .hlm_live_hedge_line_drag_sync_v1 import prepare_hedge_line_cancel_replace
from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview, rebuild_order_preparation
from .hlm_live_order_terminal_v1 import resolve_order_terminal
from .hlm_live_price_snapshot_v1 import LivePriceSnapshot, fetch_live_price_for_real_cr
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price


def _attach_prices_to_body(body: dict[str, Any], prices: LivePriceSnapshot) -> dict[str, Any]:
    out = dict(body or {})
    snap = dict(out.get("exchange_snapshot") or {})
    if prices.last_price is not None:
        snap["last_price"] = format(prices.last_price, "f")
    if prices.mark_price is not None:
        snap["mark_price"] = format(prices.mark_price, "f")
    snap["price_source"] = prices.source
    snap["price_age_sec"] = round(prices.age_sec, 3)
    out["exchange_snapshot"] = snap
    return out


def validate_trigger_for_write(
    *,
    trigger_price: Decimal,
    trigger_direction: str,
    trigger_by: str,
    prices: LivePriceSnapshot,
) -> dict[str, Any] | None:
    block = trigger_block_for_last_price(
        trigger_price=trigger_price,
        trigger_direction=trigger_direction,
        trigger_by=trigger_by,
        prices=prices,
    )
    if block:
        return block
    if trigger_by == "LastPrice" and prices.fresh_last_price() is None:
        return {
            "ok": False,
            "blocked": True,
            "error": "stale_or_missing_last_price",
            "prepare_only": False,
            "price_snapshot": prices.to_dict(),
        }
    return None


def run_hedge_line_cancel_replace_safe(
    *,
    preview: dict[str, Any],
    line: dict[str, Any],
    line_ref: str,
    old_trigger: Decimal,
    new_trigger: Decimal,
    body: dict[str, Any] | None,
    order_id: str | None,
    order_link_id: str | None,
    executor: Any,
    symbol: str,
    base_setup_id: str,
    submit_line_fn: Callable[..., dict[str, Any]],
    session_doc: dict[str, Any],
    persist_session: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Full CR sequence; fails closed on ambiguous cancel or stale LastPrice."""
    cr = dict(session_doc.get("cr_state") or {})
    if cr.get("in_flight"):
        return {
            "ok": False,
            "blocked": True,
            "reason": "cr_already_in_flight",
            "cr_state": cr,
            "actual_exchange_writes": 0,
        }

    om = None
    try:
        om = executor._om_or_load()
    except Exception:
        om = None

    prices = fetch_live_price_for_real_cr(symbol, order_manager=om)
    enriched_body = _attach_prices_to_body(body or {}, prices)
    direction = str(line.get("trigger_direction") or "down")
    trig_by = "LastPrice"

    pre_block = validate_trigger_for_write(
        trigger_price=new_trigger,
        trigger_direction=direction,
        trigger_by=trig_by,
        prices=prices,
    )
    if pre_block:
        line["exchange_status"] = EXECUTION_STATUS_ERROR
        return {**pre_block, "phase": "pre_cancel_validate", "actual_exchange_writes": 0}

    session_doc["cr_state"] = {
        "in_flight": True,
        "line_ref": line_ref,
        "phase": "started",
        "old_order_id": order_id,
    }
    persist_session(session_doc)

    snap = exchange_snapshot_for_preview(preview, enriched_body)
    plan = prepare_hedge_line_cancel_replace(
        preview=preview,
        line=line,
        old_trigger=old_trigger,
        new_trigger=new_trigger,
        snap=snap,
        existing_order={"orderId": order_id, "orderLinkId": order_link_id} if order_id or order_link_id else None,
    )
    if not plan.get("ok"):
        session_doc.pop("cr_state", None)
        persist_session(session_doc)
        return {"ok": False, "cancel_replace_plan": plan, "actual_exchange_writes": 0}

    writes = 0
    cancel_out: dict[str, Any] | None = None
    terminal: dict[str, Any] | None = None
    positions_before = executor.reconcile_positions(symbol=symbol)
    positions_after = positions_before

    try:
        if order_id or order_link_id:
            session_doc["cr_state"]["phase"] = "cancel_sent"
            persist_session(session_doc)
            cancel_out = executor.cancel_setup_order(
                symbol=symbol,
                setup_id=base_setup_id,
                order_id=str(order_id) if order_id else None,
                order_link_id=str(order_link_id) if order_link_id else None,
            )
            writes += int(cancel_out.get("actual_exchange_writes") or 0)
            ack = bool(cancel_out.get("cancel_ack") or cancel_out.get("ok"))
            if not ack:
                line["exchange_status"] = EXECUTION_STATUS_RECOVERY
                return _finish_cr(
                    session_doc,
                    persist_session,
                    ok=False,
                    reason="cancel_ack_failed",
                    plan=plan,
                    cancel=cancel_out,
                    writes=writes,
                    line=line,
                )

            session_doc["cr_state"]["phase"] = "await_terminal"
            persist_session(session_doc)
            if om is not None:
                terminal = resolve_order_terminal(
                    om,
                    symbol=symbol,
                    order_id=order_id,
                    order_link_id=order_link_id,
                )
            else:
                terminal = cancel_out.get("terminal_resolution") or {}

            if not terminal.get("terminal_confirmed"):
                line["exchange_status"] = EXECUTION_STATUS_RECOVERY
                session_doc["cr_state"]["phase"] = "recovery_required"
                persist_session(session_doc)
                return {
                    "ok": False,
                    "reason": terminal.get("reason") or "cancel_not_terminal",
                    "cancel_replace_plan": plan,
                    "cancel": cancel_out,
                    "terminal": terminal,
                    "recovery_required": True,
                    "actual_exchange_writes": writes,
                    "line": line,
                }

            if terminal.get("filled_during_wait") or _norm_terminal_filled(terminal):
                line["exchange_status"] = EXECUTION_STATUS_FILLED
                session_doc.pop("cr_state", None)
                persist_session(session_doc)
                return {
                    "ok": True,
                    "skip_replace": True,
                    "reason": "old_order_filled",
                    "cancel_replace_plan": plan,
                    "cancel": cancel_out,
                    "terminal": terminal,
                    "actual_exchange_writes": writes,
                    "line": line,
                }

            if terminal.get("partial_fill"):
                line["exchange_status"] = EXECUTION_STATUS_RECOVERY
                session_doc["cr_state"]["phase"] = "partial_fill_reconcile"
                persist_session(session_doc)
                return {
                    "ok": False,
                    "reason": "partial_fill_during_cancel",
                    "recovery_required": True,
                    "cancel_replace_plan": plan,
                    "cancel": cancel_out,
                    "terminal": terminal,
                    "actual_exchange_writes": writes,
                    "line": line,
                }

        positions_after = executor.reconcile_positions(symbol=symbol)

        mid_block = validate_trigger_for_write(
            trigger_price=new_trigger,
            trigger_direction=direction,
            trigger_by=trig_by,
            prices=fetch_live_price_for_real_cr(symbol, order_manager=om),
        )
        if mid_block:
            line["exchange_status"] = EXECUTION_STATUS_RECOVERY
            line["no_active_hedge_order"] = True
            session_doc.pop("cr_state", None)
            persist_session(session_doc)
            return {
                "ok": False,
                "reason": "cancel_ok_replace_blocked",
                "cancel_replace_plan": plan,
                "cancel": cancel_out,
                "terminal": terminal,
                "positions_before": positions_before,
                "positions_after": positions_after,
                "no_active_hedge_order": True,
                "actual_exchange_writes": writes,
                "line": line,
                **mid_block,
            }

        line["trigger_price_exchange"] = format(new_trigger, "f")
        preview["revision"] = int(preview.get("revision") or 0) + 1
        rebuild_order_preparation(preview, body=enriched_body)
        session_doc["cr_state"]["phase"] = "replace_submit"
        persist_session(session_doc)
        rep = submit_line_fn(body=enriched_body)
        writes += int(rep.get("actual_exchange_writes") or 0)
        if rep.get("ok"):
            line["exchange_status"] = EXECUTION_STATUS_ACTIVE
        else:
            line["exchange_status"] = EXECUTION_STATUS_RECOVERY
            line["no_active_hedge_order"] = bool(order_id or order_link_id)
        session_doc.pop("cr_state", None)
        persist_session(session_doc)
        return {
            "ok": bool(rep.get("ok")),
            "cancel_replace_plan": plan,
            "cancel": cancel_out,
            "terminal": terminal,
            "replacement": rep,
            "positions_before": positions_before,
            "positions_after": positions_after,
            "actual_exchange_writes": writes,
            "line": line,
            "no_active_hedge_order": line.get("no_active_hedge_order"),
        }
    except Exception as exc:
        line["exchange_status"] = EXECUTION_STATUS_RECOVERY
        session_doc["cr_state"] = {"in_flight": False, "phase": "error", "error": str(exc)}
        persist_session(session_doc)
        raise


def _norm_terminal_filled(terminal: dict[str, Any]) -> bool:
    st = (terminal.get("normalized_status") or "").lower()
    return st == "filled"


def _finish_cr(
    session_doc: dict[str, Any],
    persist: Callable[[dict[str, Any]], None],
    *,
    ok: bool,
    reason: str,
    plan: dict[str, Any],
    cancel: dict[str, Any] | None,
    writes: int,
    line: dict[str, Any],
) -> dict[str, Any]:
    session_doc.pop("cr_state", None)
    persist(session_doc)
    return {
        "ok": ok,
        "reason": reason,
        "cancel_replace_plan": plan,
        "cancel": cancel,
        "actual_exchange_writes": writes,
        "line": line,
    }