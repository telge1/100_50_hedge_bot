"""Direction-aware hedge-tick position contract onto canonical Position Authority."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hedge_position_confirm import (
    CONFIRMED_LONG_ACTIVE,
    CONFIRMED_SHORT_ACTIVE,
    SessionLongProbe,
    resolve_long_position_for_hedge_tick,
    resolve_short_position_for_hedge_tick,
)
from .execution_runtime_ports import execution_runtime_ports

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
    ports = execution_runtime_ports()
    normalize_primary_side = ports.extras.get("normalize_primary_side")
    direction_profile_for_side = ports.extras.get("direction_profile_for_side")
    default_primary_side = ports.extras.get("default_primary_side", "long")
    primary_side_from_preview = ports.extras.get("primary_side_from_preview")

    if normalize_primary_side is None or direction_profile_for_side is None:
        return {
            "state": "POSITION_UNKNOWN",
            "authorized_for_hedge_execution": False,
            "primary_side": primary_side or "long",
            "cancel_block_reason": "direction_runtime_port_missing",
        }

    side = normalize_primary_side(primary_side) if primary_side else default_primary_side
    if preview is not None and not primary_side and primary_side_from_preview is not None:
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
        out["authorized_for_hedge_execution"] = out.get("state") == CONFIRMED_LONG_ACTIVE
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


__all__ = [
    "SHORT_PRIMARY_POSITION_AUTHORITY_UNSUPPORTED",
    "resolve_primary_position_for_hedge_tick",
]