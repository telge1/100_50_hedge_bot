"""Direction profiles — LONG Primary and SHORT Primary mapping."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .models import (
    DIRECTION_DOWN,
    DIRECTION_UP,
    PRIMARY_DIRECTION_INVALID,
    PHYSICAL_LONG_POSITION_IDX,
    PHYSICAL_SHORT_POSITION_IDX,
    PrimarySide,
    InvalidPrimaryDirection,
    TRIGGER_DIRECTIONS,
)

_VALID_SIDE_STRINGS = frozenset({PrimarySide.LONG.value, PrimarySide.SHORT.value})


@dataclass(frozen=True, slots=True)
class DirectionProfile:
    """Immutable mapping from primary bias to exchange legs and order sides."""

    name: str
    primary_position_side: str
    hedge_position_side: str
    primary_position_idx: int
    hedge_position_idx: int
    primary_open_side: str
    hedge_open_side: str
    initial_tp_hedge_action: str
    initial_tp_strategy_price_key: str
    initial_tp_exit_leg_key: str

    @property
    def primary_close_side(self) -> str:
        """Reduce-only close on primary leg."""
        return _close_side_for_open(self.primary_open_side)

    @property
    def hedge_close_side(self) -> str:
        """Reduce-only close on hedge leg."""
        return _close_side_for_open(self.hedge_open_side)

    def is_long_primary(self) -> bool:
        return self.primary_position_side == PrimarySide.LONG.value

    def is_short_primary(self) -> bool:
        return self.primary_position_side == PrimarySide.SHORT.value

    @property
    def dynamic_primary_tp_exit_leg_key(self) -> str:
        return "long_tp" if self.is_long_primary() else "short_tp"

    @property
    def dynamic_hedge_sl_exit_leg_key(self) -> str:
        return "short_sl" if self.is_long_primary() else "long_sl"

    def dynamic_exit_price_key_for_leg(self, leg: str) -> str:
        return f"{leg}_price"


def dynamic_primary_tp_exit_leg_key(profile: DirectionProfile) -> str:
    return profile.dynamic_primary_tp_exit_leg_key


def dynamic_hedge_sl_exit_leg_key(profile: DirectionProfile) -> str:
    return profile.dynamic_hedge_sl_exit_leg_key


def _close_side_for_open(open_side: str) -> str:
    if open_side == "Buy":
        return "Sell"
    if open_side == "Sell":
        return "Buy"
    raise InvalidPrimaryDirection(PRIMARY_DIRECTION_INVALID, f"open_side={open_side!r}")


LONG_PRIMARY_PROFILE = DirectionProfile(
    name="long_primary",
    primary_position_side=PrimarySide.LONG.value,
    hedge_position_side=PrimarySide.SHORT.value,
    primary_position_idx=PHYSICAL_LONG_POSITION_IDX,
    hedge_position_idx=PHYSICAL_SHORT_POSITION_IDX,
    primary_open_side="Buy",
    hedge_open_side="Sell",
    initial_tp_hedge_action="initial_long_tp",
    initial_tp_strategy_price_key="initial_long_tp_price",
    initial_tp_exit_leg_key="long_tp",
)

SHORT_PRIMARY_PROFILE = DirectionProfile(
    name="short_primary",
    primary_position_side=PrimarySide.SHORT.value,
    hedge_position_side=PrimarySide.LONG.value,
    primary_position_idx=PHYSICAL_SHORT_POSITION_IDX,
    hedge_position_idx=PHYSICAL_LONG_POSITION_IDX,
    primary_open_side="Sell",
    hedge_open_side="Buy",
    initial_tp_hedge_action="initial_short_tp",
    initial_tp_strategy_price_key="initial_short_tp_price",
    initial_tp_exit_leg_key="short_tp",
)


def require_primary_side(raw: Any) -> PrimarySide:
    """Reject missing, blank, or unknown direction (no implicit default)."""
    if raw is None:
        raise InvalidPrimaryDirection(PRIMARY_DIRECTION_INVALID, "missing")
    text = str(raw).strip().lower()
    if not text:
        raise InvalidPrimaryDirection(PRIMARY_DIRECTION_INVALID, "blank")
    if text not in _VALID_SIDE_STRINGS:
        raise InvalidPrimaryDirection(
            PRIMARY_DIRECTION_INVALID,
            message=f"{PRIMARY_DIRECTION_INVALID}:{text!r}",
        )
    return PrimarySide(text)


def profile_for_primary_side(side: PrimarySide) -> DirectionProfile:
    if side == PrimarySide.LONG:
        return LONG_PRIMARY_PROFILE
    if side == PrimarySide.SHORT:
        return SHORT_PRIMARY_PROFILE
    raise InvalidPrimaryDirection(PRIMARY_DIRECTION_INVALID, str(side))


def profile_for_side(raw: Any) -> DirectionProfile:
    """Explicit selection: parse side then return profile."""
    return profile_for_primary_side(require_primary_side(raw))


def planned_initial_hedge_open_trigger_direction(profile: DirectionProfile) -> str:
    if profile.is_long_primary():
        return DIRECTION_DOWN
    return DIRECTION_UP


def planned_rehedge_trigger_direction(profile: DirectionProfile) -> str:
    if profile.is_long_primary():
        return DIRECTION_DOWN
    return DIRECTION_UP


def planned_partial_hedge_tp_trigger_direction(profile: DirectionProfile) -> str:
    if profile.is_long_primary():
        return DIRECTION_DOWN
    return DIRECTION_UP


def planned_close_rest_trigger_direction(
    profile: DirectionProfile,
    *,
    explicit: str | None = None,
) -> str:
    if explicit in TRIGGER_DIRECTIONS:
        return explicit
    if profile.is_long_primary():
        return DIRECTION_UP
    return DIRECTION_DOWN


def physical_leg_label(position_idx: int) -> str:
    if position_idx == PHYSICAL_LONG_POSITION_IDX:
        return "LONG"
    if position_idx == PHYSICAL_SHORT_POSITION_IDX:
        return "SHORT"
    return f"IDX_{position_idx}"