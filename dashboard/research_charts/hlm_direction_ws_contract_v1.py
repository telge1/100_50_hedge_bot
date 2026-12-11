"""Direction-neutral WebSocket contract (mirrors S2 DirectionProfile idx mapping).

Reference: SHORT worktree ``hlm_direction_config_v1.DirectionProfile`` — not imported here
to avoid cross-worktree coupling; indices must stay aligned on merge.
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
    """Strategy adapter for shared physical idx 1/2 reconciliation."""
    td = str(session.get("trade_direction") or session.get("direction") or "LONG").strip().upper()
    if td == "SHORT":
        return SHORT_PRIMARY_WS
    return LONG_PRIMARY_WS


def readiness_must_ignore_strategy_fields(snapshot: dict[str, Any]) -> bool:
    forbidden = ("primary_side", "trade_direction", "primary_position_idx", "hedge_position_idx", "trade_generation")
    return not any(key in snapshot for key in forbidden)