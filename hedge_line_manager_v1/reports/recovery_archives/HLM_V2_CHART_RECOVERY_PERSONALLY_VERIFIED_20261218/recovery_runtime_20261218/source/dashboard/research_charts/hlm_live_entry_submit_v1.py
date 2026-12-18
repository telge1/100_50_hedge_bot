"""REAL entry submit status — exchange outcome vs HTTP success."""

from __future__ import annotations

from typing import Any, Literal

EntrySubmitStatus = Literal[
    "SUBMIT_PENDING",
    "EXCHANGE_ACCEPTED",
    "ORDER_CONFIRMED",
    "DEFINITIVELY_REJECTED",
    "UNKNOWN_RECONCILIATION_REQUIRED",
    "ENTRY_TERMINAL_CANCELLED",
    "ENTRY_POSITION_FLAT_RECONCILED",
]


def sanitize_exchange_error(raw: Any) -> dict[str, Any] | None:
    if not raw or not isinstance(raw, dict):
        return None
    out: dict[str, Any] = {}
    if raw.get("retCode") is not None:
        out["ret_code"] = raw.get("retCode")
    if raw.get("retMsg"):
        out["ret_msg"] = str(raw.get("retMsg"))
    if raw.get("http_status") is not None:
        out["http_status"] = raw.get("http_status")
    if raw.get("exception"):
        out["exception_type"] = "transport"
        out["message"] = str(raw.get("exception"))[:200]
    elif raw.get("error") and "ret_code" not in out:
        out["message"] = str(raw.get("error"))[:200]
    return out or None


def classify_entry_submit(
    *,
    submit_out: dict[str, Any],
    adopt_existing_long: bool,
    skip_entry: bool,
    entry_type: str | None = None,
) -> EntrySubmitStatus | None:
    if skip_entry or adopt_existing_long:
        return None
    writes = int(submit_out.get("actual_exchange_writes") or 0)
    confirm = submit_out.get("confirm") or {}
    if submit_out.get("blocked"):
        return "DEFINITIVELY_REJECTED"
    if writes <= 0:
        if submit_out.get("exchange_error"):
            return "DEFINITIVELY_REJECTED"
        return "DEFINITIVELY_REJECTED"
    norm = str(confirm.get("normalized_status") or "").lower()
    status = str(confirm.get("order_status") or confirm.get("status") or "").lower()
    if confirm.get("filled_during_create") or norm == "filled" or status == "filled":
        return "ORDER_CONFIRMED"
    if confirm.get("cancelled_during_create") or norm in (
        "cancelled",
        "rejected",
        "deactivated",
        "partiallyfilledcanceled",
    ):
        return "DEFINITIVELY_REJECTED"
    if confirm.get("ok") and (confirm.get("create_confirmed") or confirm.get("price_confirmed")):
        return "EXCHANGE_ACCEPTED"
    if confirm.get("ok"):
        return "EXCHANGE_ACCEPTED"
    if writes > 0:
        return "UNKNOWN_RECONCILIATION_REQUIRED"
    return "DEFINITIVELY_REJECTED"


def entry_allows_live_session(
    status: EntrySubmitStatus | None,
    *,
    adopt: bool,
    entry_type: str | None = None,
) -> bool:
    if adopt:
        return True
    if status is None:
        return True
    et = str(entry_type or "").strip().lower()
    if et == "limit":
        return status == "ORDER_CONFIRMED"
    return status in ("EXCHANGE_ACCEPTED", "ORDER_CONFIRMED", "UNKNOWN_RECONCILIATION_REQUIRED")


def entry_allows_dependent_orders(status: EntrySubmitStatus | None, *, adopt: bool, long_qty: Any) -> bool:
    if adopt:
        return True
    try:
        from decimal import Decimal

        if Decimal(str(long_qty or "0")) > 0:
            return True
    except Exception:
        pass
    return status == "ORDER_CONFIRMED"