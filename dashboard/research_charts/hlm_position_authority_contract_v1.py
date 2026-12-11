"""Strategy adapter onto canonical Position Authority (not a second store).

Hedge-tick classification still goes through ``resolve_long_position_for_hedge_tick`` /
``resolve_short_position_for_hedge_tick``, which update the shared
``hlm_position_authority_v1`` generation-scoped physical-leg store.
This module must not persist a parallel authority.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_direction_config_v1 import DEFAULT_PRIMARY_SIDE, direction_profile_for_side, normalize_primary_side
from .hlm_hedge_cancel_position_confirm_v1 import (
    CONFIRMED_SHORT_ACTIVE,
    SessionLongProbe,
    resolve_long_position_for_hedge_tick,
    resolve_short_position_for_hedge_tick,
)

SHORT_PRIMARY_POSITION_AUTHORITY_UNSUPPORTED = "SHORT_PRIMARY_POSITION_AUTHORITY_UNSUPPORTED"


def resolve_primary_position_for_hedge_tick(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    accounting_long: Decimal,
    accounting_short: Decimal,
    fresh_positions_fn: SessionLongProbe | None,
    executor: Any | None,
    primary_side: str | None = None,
) -> dict[str, Any]:
    """
    Direction-aware entry point for future worker phases.
    S2: LONG path only; SHORT fails closed and cannot authorize execution.
    """
    side = normalize_primary_side(primary_side) if primary_side else DEFAULT_PRIMARY_SIDE
    if preview is not None and not primary_side:
        from .hlm_direction_config_v1 import primary_side_from_preview

        side = primary_side_from_preview(preview)
    profile = direction_profile_for_side(side)
    if profile.primary_position_side == "long":
        out = resolve_long_position_for_hedge_tick(
            symbol=symbol,
            session_doc=session_doc,
            preview=preview,
            accounting_long=accounting_long,
            accounting_short=accounting_short,
            fresh_positions_fn=fresh_positions_fn,
            executor=executor,
        )
        out["authorized_for_hedge_execution"] = out.get("state") == "CONFIRMED_LONG_ACTIVE"
        out["primary_side"] = "long"
        return out
    out = resolve_short_position_for_hedge_tick(
        symbol=symbol,
        session_doc=session_doc,
        preview=preview,
        accounting_long=accounting_long,
        accounting_short=accounting_short,
        fresh_positions_fn=fresh_positions_fn,
        executor=executor,
    )
    out["authorized_for_hedge_execution"] = out.get("state") == CONFIRMED_SHORT_ACTIVE
    return out