"""Initial manual long TP vs dynamic BE exit phases (coordinator eligibility)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.core.direction.profile import profile_for_side
from hlm.core.state_machine.session_primary_side import primary_side_from_session_doc

from .exit_level_state import HlmExitLevelState


def _decimal_or_none(v: Any) -> Decimal | None:
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def initial_phase_active(
    state: HlmExitLevelState | None,
    *,
    strategy: dict[str, Any] | None = None,
    dynamic_armed: bool = False,
) -> bool:
    if dynamic_armed:
        return False
    if state and state.setup_completed:
        return False
    if state and state.dynamic_exits_armed:
        return False
    profile = profile_for_side(
        primary_side_from_session_doc({"strategy": strategy or {}})
    )
    key = profile.initial_tp_strategy_price_key

    init = (
        getattr(state, key) if state else None
    ) or _decimal_or_none((strategy or {}).get(key))
    return init is not None and init > 0