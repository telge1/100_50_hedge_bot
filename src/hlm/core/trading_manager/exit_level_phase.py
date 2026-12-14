"""Initial manual long TP vs dynamic BE exit phases (coordinator eligibility)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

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
    init = (state.initial_long_tp_price if state else None) or _decimal_or_none(
        (strategy or {}).get("initial_long_tp_price")
    )
    return init is not None and init > 0