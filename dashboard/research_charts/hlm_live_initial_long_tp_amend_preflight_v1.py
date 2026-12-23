"""Initial LONG TP operator amend preflight helpers (chart rollback prices)."""

from __future__ import annotations

from typing import Any


def confirmed_initial_long_tp_trigger_revert(
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None = None,
) -> str | None:
    """Last exchange-confirmed initial primary TP price for chart rollback after rejected drag."""
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    profile = direction_profile_for_real(session_doc, preview)
    leg_key = profile.initial_tp_exit_leg_key
    strat_key = profile.initial_tp_strategy_price_key
    leg = (session_doc.get("exit_legs") or {}).get(leg_key) or {}
    for src in (leg.get("exchange_confirmed_price"), leg.get("confirmed_price")):
        if src not in (None, ""):
            return str(src)
    if preview:
        strat = preview.get("strategy") or {}
        raw = strat.get(strat_key)
        if raw not in (None, ""):
            return str(raw)
    return None