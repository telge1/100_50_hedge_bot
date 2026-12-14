"""Fail-closed execution authorization (no transport without valid context)."""

from __future__ import annotations

from hlm.core.direction.profile import DirectionProfile

from .models import AuthorizationContext


AUTH_COORDINATOR = "coordinator_trading_not_authorized"
AUTH_EXCHANGE_WRITES = "exchange_writes_forbidden"
AUTH_REAL_NOT_ARMED = "real_execution_not_armed"
AUTH_SHORT_PRIMARY_BLOCKED = "short_primary_real_blocked"


def validate_execution_authorization(
    ctx: AuthorizationContext,
    profile: DirectionProfile,
) -> str | None:
    """Return rejection code or None when all guards pass."""
    if not ctx.coordinator_trading_authorized:
        return AUTH_COORDINATOR
    if not ctx.exchange_writes_allowed:
        return AUTH_EXCHANGE_WRITES
    if not ctx.real_execution_armed:
        return AUTH_REAL_NOT_ARMED
    if profile.is_short_primary() and not ctx.short_primary_real_permitted:
        return AUTH_SHORT_PRIMARY_BLOCKED
    return None