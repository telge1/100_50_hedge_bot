"""Operator vs exchange-requested vs REST-confirmed order prices."""

from __future__ import annotations

from typing import Any


def apply_operator_prices_to_line(
    row: dict[str, Any],
    *,
    operator_raw: str,
    exchange_requested: str,
) -> int:
    seq = int(row.get("operator_edit_seq") or 0) + 1
    row["operator_edit_seq"] = seq
    row["operator_requested_price"] = operator_raw
    row["trigger_price_raw"] = operator_raw
    row["exchange_requested_price"] = exchange_requested
    row["trigger_price_exchange"] = exchange_requested
    return seq


def bind_confirmed_price_to_order_map(
    omap_entry: dict[str, Any],
    *,
    confirmed_price: str,
    operator_edit_seq: int,
    preview_revision: int,
) -> bool:
    """Apply REST confirmation only when it matches the latest operator edit."""
    pending_seq = int(omap_entry.get("pending_operator_edit_seq") or operator_edit_seq)
    if operator_edit_seq < pending_seq:
        return False
    omap_entry["confirmed_exchange_price"] = confirmed_price
    omap_entry["confirmed_at_preview_revision"] = preview_revision
    omap_entry.pop("pending_amend_ambiguous", None)
    return True


def reject_stale_confirmation(
    *,
    line_operator_edit_seq: int,
    confirmation_operator_edit_seq: int,
) -> bool:
    return confirmation_operator_edit_seq < line_operator_edit_seq


def mark_pending_cancel(omap_entry: dict[str, Any], *, live_line_ref: str) -> None:
    omap_entry["pending_cancel"] = True
    omap_entry["pending_cancel_line_ref"] = live_line_ref


def mark_cancel_ambiguous(omap_entry: dict[str, Any]) -> None:
    omap_entry["pending_cancel"] = True
    omap_entry["pending_amend_ambiguous"] = True