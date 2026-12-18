"""Position authority leg observation states (parity with legacy P2A)."""

from __future__ import annotations

CONFIRMED_ACTIVE = "CONFIRMED_ACTIVE"
CONFIRMED_FLAT = "CONFIRMED_FLAT"
UNKNOWN = "UNKNOWN"
STALE = "STALE"
READ_FAILED = "READ_FAILED"
CONFLICTING = "CONFLICTING"
UNAVAILABLE = "UNAVAILABLE"

SOURCE_REST = "rest_position_snapshot"
SOURCE_HINTS = "position_evidence_hints"

__all__ = [
    "CONFIRMED_ACTIVE",
    "CONFIRMED_FLAT",
    "CONFLICTING",
    "READ_FAILED",
    "SOURCE_HINTS",
    "SOURCE_REST",
    "STALE",
    "UNAVAILABLE",
    "UNKNOWN",
]