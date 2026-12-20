"""Initial LONG TP operator amend preflight helpers (chart rollback prices)."""

from __future__ import annotations

from typing import Any


def confirmed_initial_long_tp_trigger_revert(
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None = None,
) -> str | None:
    """Last exchange-confirmed initial LONG TP price for chart rollback after rejected drag."""
    leg = (session_doc.get("exit_legs") or {}).get("long_tp") or {}
    for src in (leg.get("exchange_confirmed_price"), leg.get("confirmed_price")):
        if src not in (None, ""):
            return str(src)
    if preview:
        strat = preview.get("strategy") or {}
        raw = strat.get("initial_long_tp_price")
        if raw not in (None, ""):
            return str(raw)
    return None