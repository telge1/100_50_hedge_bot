"""REAL session revision errors (599d08ef parity)."""

from __future__ import annotations


class HlmSessionRevisionStaleError(RuntimeError):
    """Raised when an in-memory session copy is older than the on-disk revision."""


class RealSessionPersistError(RuntimeError):
    """Raised when authoritative session persistence fails after a required write."""


__all__ = ["HlmSessionRevisionStaleError", "RealSessionPersistError"]