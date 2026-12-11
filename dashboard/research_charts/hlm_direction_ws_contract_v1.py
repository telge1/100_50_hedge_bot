"""Direction-neutral WebSocket contract (physical idx 1/2).

Strategy identity is ``DirectionProfile`` in ``hlm_direction_config_v1``.
This module only maps an already-validated strategy direction onto physical legs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PHYSICAL_LONG_POSITION_IDX = 1
PHYSICAL_SHORT_POSITION_IDX = 2


@dataclass(frozen=True)
class DirectionWsContract:
    """Strategy interpretation only — shared WS layer uses physical idx 1/2."""

    name: str
    primary_position_idx: int
    hedge_position_idx: int


LONG_PRIMARY_WS = DirectionWsContract(
    name="long_primary",
    primary_position_idx=PHYSICAL_LONG_POSITION_IDX,
    hedge_position_idx=PHYSICAL_SHORT_POSITION_IDX,
)

SHORT_PRIMARY_WS = DirectionWsContract(
    name="short_primary",
    primary_position_idx=PHYSICAL_SHORT_POSITION_IDX,
    hedge_position_idx=PHYSICAL_LONG_POSITION_IDX,
)


def physical_leg_label(position_idx: int) -> str:
    if position_idx == PHYSICAL_LONG_POSITION_IDX:
        return "LONG"
    if position_idx == PHYSICAL_SHORT_POSITION_IDX:
        return "SHORT"
    return f"IDX_{position_idx}"


def resolve_direction_ws_contract(session: dict[str, Any]) -> DirectionWsContract:
    """Map validated strategy direction onto physical idx 1/2.

    Explicit ``primary_side`` wins. Conflicting aliases fail closed.
    Sessions with no direction metadata remain legacy LONG-primary.
    """
    from .hlm_direction_config_v1 import (
        PRIMARY_DIRECTION_CONFLICT,
        explicit_session_primary_side,
    )
    from .hlm_hedge_schema_v1 import HlmHedgeValidationError

    explicit = explicit_session_primary_side(session)
    aliases: list[str] = []
    for key in ("trade_direction", "direction"):
        raw = session.get(key)
        if raw is None or str(raw).strip() == "":
            continue
        token = str(raw).strip().lower()
        if token in ("long", "short"):
            aliases.append(token)
        else:
            raise HlmHedgeValidationError(f"{PRIMARY_DIRECTION_CONFLICT}:{key}={raw!r}")
    unique = list(dict.fromkeys(aliases))
    if explicit is not None:
        if unique and any(item != explicit for item in unique):
            raise HlmHedgeValidationError(PRIMARY_DIRECTION_CONFLICT)
        return SHORT_PRIMARY_WS if explicit == "short" else LONG_PRIMARY_WS
    if unique:
        if len(unique) > 1:
            raise HlmHedgeValidationError(PRIMARY_DIRECTION_CONFLICT)
        return SHORT_PRIMARY_WS if unique[0] == "short" else LONG_PRIMARY_WS
    return LONG_PRIMARY_WS


def readiness_must_ignore_strategy_fields(snapshot: dict[str, Any]) -> bool:
    forbidden = ("primary_side", "trade_direction", "primary_position_idx", "hedge_position_idx", "trade_generation")
    return not any(key in snapshot for key in forbidden)