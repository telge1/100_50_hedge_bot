"""Pure direction types and constants — no I/O or session semantics."""

from __future__ import annotations

from enum import Enum

# Bybit conditional trigger semantics (matches ``hlm_hedge_schema_v1``).
DIRECTION_DOWN = "down"
DIRECTION_UP = "up"

TRIGGER_DIRECTIONS = frozenset({DIRECTION_DOWN, DIRECTION_UP})

PHYSICAL_LONG_POSITION_IDX = 1
PHYSICAL_SHORT_POSITION_IDX = 2

PRIMARY_DIRECTION_INVALID = "PRIMARY_DIRECTION_INVALID"
PRIMARY_DIRECTION_CONFLICT = "PRIMARY_DIRECTION_CONFLICT"


class PrimarySide(str, Enum):
    """Authoritative primary trade direction."""

    LONG = "long"
    SHORT = "short"


class HlmHedgeValidationError(ValueError):
    """Canonical validation failure (compatible with legacy ``hlm_hedge_schema_v1`` handlers)."""


class InvalidPrimaryDirection(HlmHedgeValidationError):
    """Explicit direction required or value not in ``PrimarySide``."""

    def __init__(self, code: str, detail: str = "", *, message: str | None = None) -> None:
        self.code = code
        if message is not None:
            super().__init__(message)
        elif detail:
            super().__init__(f"{code}:{detail}")
        else:
            super().__init__(code)