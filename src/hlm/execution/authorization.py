"""Legacy-compatible re-exports — canonical evaluation in ``hlm.safety``."""

from __future__ import annotations

from hlm.core.direction.profile import DirectionProfile
from hlm.safety.models import AuthorizationContext
from hlm.safety.rejection_codes import (
    AUTH_COORDINATOR,
    AUTH_EXCHANGE_WRITES,
    AUTH_REAL_NOT_ARMED,
    AUTH_SHORT_PRIMARY_BLOCKED,
)


def validate_execution_authorization(
    ctx: AuthorizationContext,
    profile: DirectionProfile,
) -> str | None:
    if not ctx.coordinator_trading_authorized:
        return AUTH_COORDINATOR
    if not ctx.exchange_writes_allowed:
        return AUTH_EXCHANGE_WRITES
    if not ctx.real_execution_armed:
        return AUTH_REAL_NOT_ARMED
    if profile.is_short_primary() and not ctx.short_primary_real_permitted:
        return AUTH_SHORT_PRIMARY_BLOCKED
    return None