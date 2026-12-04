"""REAL entry cancel user-visible outcomes (P1HF-D) — terminal_confirmed ≠ cancel success."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

CANCEL_OUTCOME_CANCELLED = "cancelled"
CANCEL_OUTCOME_FILLED = "filled"
CANCEL_OUTCOME_PARTIALLY_FILLED = "partially_filled"
CANCEL_OUTCOME_STILL_OPEN = "still_open"
CANCEL_OUTCOME_REJECTED = "rejected"
CANCEL_OUTCOME_UNKNOWN = "unknown"

VALID_CANCEL_OUTCOMES = frozenset(
    {
        CANCEL_OUTCOME_CANCELLED,
        CANCEL_OUTCOME_FILLED,
        CANCEL_OUTCOME_PARTIALLY_FILLED,
        CANCEL_OUTCOME_STILL_OPEN,
        CANCEL_OUTCOME_REJECTED,
        CANCEL_OUTCOME_UNKNOWN,
    }
)


def _exchange_cancel_meta(cancel_exchange_result: dict[str, Any]) -> dict[str, Any]:
    err = cancel_exchange_result.get("last_post_error") or cancel_exchange_result.get("exchange_error") or {}
    if not isinstance(err, dict):
        err = {}
    ret_code = err.get("retCode")
    if ret_code is None and isinstance(cancel_exchange_result.get("retCode"), int):
        ret_code = cancel_exchange_result.get("retCode")
    return {
        "exchange_cancel_attempted": bool(cancel_exchange_result.get("cancel_attempted", True)),
        "exchange_cancel_ack": bool(cancel_exchange_result.get("cancel_ack")),
        "ret_code": ret_code,
        "ret_msg": str(err.get("retMsg") or cancel_exchange_result.get("retMsg") or "")[:120] or None,
    }


def map_terminal_to_cancel_outcome(
    *,
    terminal_outcome: str | None,
    terminal_meta: dict[str, Any] | None,
    long_qty: Decimal | float | str | None = None,
    open_row_present: bool = False,
) -> str:
    """Map internal entry terminal classification to API cancel_outcome."""
    outcome = str(terminal_outcome or "").strip().lower()
    meta = terminal_meta or {}
    lq = Decimal(str(long_qty or meta.get("long_qty") or "0"))
    leaves = meta.get("leaves_qty")
    try:
        leaves_d = Decimal(str(leaves)) if leaves is not None else Decimal("0")
    except Exception:
        leaves_d = Decimal("0")

    if outcome == "cancelled_no_fill":
        return CANCEL_OUTCOME_CANCELLED
    if outcome == "rejected":
        return CANCEL_OUTCOME_REJECTED
    if outcome == "filled":
        return CANCEL_OUTCOME_FILLED
    if outcome == "cancelled_after_partial":
        if open_row_present or leaves_d > 0:
            return CANCEL_OUTCOME_PARTIALLY_FILLED
        if lq > 0:
            return CANCEL_OUTCOME_PARTIALLY_FILLED
        return CANCEL_OUTCOME_CANCELLED
    if outcome == "open":
        return CANCEL_OUTCOME_STILL_OPEN
    return CANCEL_OUTCOME_UNKNOWN


def enrich_cancel_response(
    out: dict[str, Any],
    *,
    cancel_exchange_result: dict[str, Any],
    terminal_outcome: str | None = None,
    terminal_meta: dict[str, Any] | None = None,
    open_row_present: bool = False,
    user_intent: str = "cancel_limit",
) -> dict[str, Any]:
    """Attach cancel_outcome UX flags to session/cancel HTTP payload."""
    outcome = terminal_outcome or out.get("terminal_outcome")
    meta = terminal_meta or out.get("terminal_meta") or {}
    cancel_outcome = map_terminal_to_cancel_outcome(
        terminal_outcome=outcome,
        terminal_meta=meta,
        long_qty=meta.get("long_qty"),
        open_row_present=open_row_present,
    )
    exch = _exchange_cancel_meta(cancel_exchange_result)
    show_cancel_success = cancel_outcome == CANCEL_OUTCOME_CANCELLED
    if cancel_outcome == CANCEL_OUTCOME_PARTIALLY_FILLED and out.get("released"):
        show_cancel_success = True

    overlay_purge_allowed = cancel_outcome in (
        CANCEL_OUTCOME_CANCELLED,
        CANCEL_OUTCOME_FILLED,
        CANCEL_OUTCOME_PARTIALLY_FILLED,
    )
    if cancel_outcome in (CANCEL_OUTCOME_STILL_OPEN, CANCEL_OUTCOME_UNKNOWN):
        overlay_purge_allowed = False
    if cancel_outcome == CANCEL_OUTCOME_PARTIALLY_FILLED and (open_row_present or out.get("partial_fill_open_retained")):
        overlay_purge_allowed = False

    user_message_key = {
        CANCEL_OUTCOME_CANCELLED: "cancel_success",
        CANCEL_OUTCOME_FILLED: "cancel_aborted_order_filled",
        CANCEL_OUTCOME_PARTIALLY_FILLED: "cancel_partial_or_position_retained",
        CANCEL_OUTCOME_STILL_OPEN: "cancel_outcome_still_open",
        CANCEL_OUTCOME_REJECTED: "cancel_rejected",
        CANCEL_OUTCOME_UNKNOWN: "cancel_outcome_unknown",
    }.get(cancel_outcome, "cancel_outcome_unknown")

    out["user_intent"] = user_intent
    out["cancel_outcome"] = cancel_outcome
    out["show_cancel_success"] = show_cancel_success
    out["overlay_purge_allowed"] = overlay_purge_allowed
    out["user_message_key"] = user_message_key
    out["exchange_cancel"] = exch
    return out