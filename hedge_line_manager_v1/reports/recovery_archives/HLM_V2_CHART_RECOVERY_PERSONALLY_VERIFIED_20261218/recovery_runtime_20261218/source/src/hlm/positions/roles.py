"""Primary / hedge role mapping via DirectionProfile (physical legs preserved)."""

from __future__ import annotations

from typing import Any

from hlm.core.direction.profile import DirectionProfile
from hlm.core.direction.models import PHYSICAL_LONG_POSITION_IDX, PHYSICAL_SHORT_POSITION_IDX

from .constants import UNKNOWN
from .models import RoleQuantities
from .qty import qty_decimal


def role_quantities_from_bundle(
    bundle: dict[str, Any] | None,
    profile: DirectionProfile,
) -> RoleQuantities:
    if not bundle:
        return RoleQuantities(None, None, UNKNOWN, UNKNOWN)

    long_qty = qty_decimal(bundle.get("current_long_qty"))
    if long_qty is None:
        long_qty = qty_decimal(bundle.get("last_confirmed_long_qty"))
    short_qty = qty_decimal(bundle.get("current_short_qty"))
    if short_qty is None:
        short_qty = qty_decimal(bundle.get("last_confirmed_short_qty"))

    long_state = str(bundle.get("long_state") or UNKNOWN)
    short_state = str(bundle.get("short_state") or UNKNOWN)

    if profile.primary_position_idx == PHYSICAL_LONG_POSITION_IDX:
        primary_qty, hedge_qty = long_qty, short_qty
        primary_state, hedge_state = long_state, short_state
    elif profile.primary_position_idx == PHYSICAL_SHORT_POSITION_IDX:
        primary_qty, hedge_qty = short_qty, long_qty
        primary_state, hedge_state = short_state, long_state
    else:
        return RoleQuantities(None, None, UNKNOWN, UNKNOWN)

    return RoleQuantities(
        primary_qty=primary_qty,
        hedge_qty=hedge_qty,
        primary_state=primary_state,
        hedge_state=hedge_state,
    )