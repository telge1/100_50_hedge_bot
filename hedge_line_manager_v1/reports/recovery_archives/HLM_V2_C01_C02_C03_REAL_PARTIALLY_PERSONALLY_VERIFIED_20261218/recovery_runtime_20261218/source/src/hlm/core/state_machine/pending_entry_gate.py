"""Pending limit-entry session detection for S0/S1 derivation (parity with legacy P3)."""

from __future__ import annotations

from typing import Any

LIVE_ENTRY_REF = "live-entry"

PENDING_ENTRY_STATUSES = frozenset(
    {"SUBMIT_PENDING", "EXCHANGE_ACCEPTED", "UNKNOWN_RECONCILIATION_REQUIRED"}
)


def pending_entry_session_active(doc: dict[str, Any] | None) -> bool:
    if not doc or doc.get("entry_cancelled"):
        return False
    status = doc.get("entry_submit_status")
    if status not in PENDING_ENTRY_STATUSES:
        return False
    omap = doc.get("order_map") or {}
    entry = omap.get(LIVE_ENTRY_REF) or {}
    return bool(entry.get("order_id") or entry.get("order_link_id"))