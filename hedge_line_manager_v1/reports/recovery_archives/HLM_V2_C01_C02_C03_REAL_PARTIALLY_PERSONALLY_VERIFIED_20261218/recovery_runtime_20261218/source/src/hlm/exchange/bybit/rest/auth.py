"""Private read authentication representation (fail-closed, no credential I/O)."""

from __future__ import annotations

from typing import Protocol

from .models import PrivateAuthOutcome, PrivateReadAuthStatus


class PrivateReadAuthProbe(Protocol):
    def probe(self) -> PrivateReadAuthStatus:
        """Return current private-read authorization state."""


def auth_status_from_legacy_dict(payload: dict) -> PrivateReadAuthStatus:
    """Map ``hlm_bybit_readonly_v1.private_read_status()`` without importing legacy."""
    enabled = bool(payload.get("private_read_enabled"))
    if enabled:
        return PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
            order_execution_disabled=bool(payload.get("order_execution_disabled", True)),
            reason=None,
        )
    reason = str(payload.get("reason") or "")
    outcome = PrivateAuthOutcome.BLOCKED
    lower = reason.lower()
    if "credential" in lower or "missing" in lower:
        outcome = PrivateAuthOutcome.MISSING_CREDENTIALS
    elif "enabled" in lower:
        outcome = PrivateAuthOutcome.BLOCKED
    return PrivateReadAuthStatus(
        outcome=outcome,
        private_read_enabled=False,
        order_execution_disabled=bool(payload.get("order_execution_disabled", True)),
        reason=reason or None,
    )