"""Order lifecycle labels — parity with ``hlm_live_order_terminal_v1``."""

from __future__ import annotations

from enum import Enum

TERMINAL_STATUSES = frozenset(
    {
        "filled",
        "cancelled",
        "deactivated",
        "rejected",
        "partiallyfilledcanceled",
    }
)
OPEN_STATUSES = frozenset({"new", "untriggered", "active", "created", "partiallyfilled"})


class OrderLifecycleState(str, Enum):
    ACKNOWLEDGED = "acknowledged"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    UNRESOLVED = "unresolved"


def normalize_order_status(raw: str | None) -> str:
    return (raw or "").strip().lower().replace(" ", "")


__all__ = [
    "OPEN_STATUSES",
    "OrderLifecycleState",
    "TERMINAL_STATUSES",
    "normalize_order_status",
]