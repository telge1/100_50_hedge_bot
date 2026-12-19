"""P1H-C — Independent REAL entry preparation vs hedge configuration."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Literal

PreparationMode = Literal["entry_only", "full_hedge", "auto"]

PREP_ENTRY_ONLY: PreparationMode = "entry_only"
PREP_FULL_HEDGE: PreparationMode = "full_hedge"
PREP_AUTO: PreparationMode = "auto"


def preparation_mode_from_preview(preview: dict[str, Any] | None) -> str:
    if not preview:
        return PREP_ENTRY_ONLY
    strat = preview.get("strategy") or {}
    mode = str(strat.get("preparation_mode") or PREP_FULL_HEDGE).strip().lower()
    if mode == PREP_ENTRY_ONLY:
        return PREP_ENTRY_ONLY
    return PREP_FULL_HEDGE


def is_entry_only_preview(preview: dict[str, Any] | None) -> bool:
    return preparation_mode_from_preview(preview) == PREP_ENTRY_ONLY


def resolve_preparation_mode(
    body: dict[str, Any] | None,
    *,
    chart_hedge_line_count: int,
) -> str:
    raw = str((body or {}).get("preparation_mode") or PREP_AUTO).strip().lower()
    if raw == PREP_ENTRY_ONLY:
        return PREP_ENTRY_ONLY
    if raw == PREP_FULL_HEDGE:
        return PREP_FULL_HEDGE
    if chart_hedge_line_count <= 0:
        return PREP_ENTRY_ONLY
    return PREP_FULL_HEDGE


def validate_entry_config(preview: dict[str, Any]) -> tuple[bool, list[str]]:
    import sys
    from pathlib import Path

    _repo = Path(__file__).resolve().parents[2]
    _src = _repo / "src"
    if _src.is_dir():
        s = str(_src)
        if s not in sys.path:
            sys.path.insert(0, s)

    from hlm.strategy.entry import EntryStrategyValidationInput, validate_entry_strategy_fields

    strat = preview.get("strategy") or {}
    ok_strat, reasons = validate_entry_strategy_fields(
        EntryStrategyValidationInput(
            symbol=str(preview.get("symbol") or ""),
            planned_long_qty_raw=strat.get("planned_long_qty"),
            entry_type_raw=strat.get("entry_type"),
            limit_price_raw=strat.get("limit_price"),
        )
    )
    reasons = list(reasons)
    if preview.get("status") != "PREVIEW":
        reasons.append("status_not_preview")
    if not preview.get("execution_locked"):
        reasons.append("execution_not_locked")
    if preview.get("live_armed") is True:
        reasons.append("live_already_armed")
    return (not reasons, reasons)


_FULL_HEDGE_REQUIRED_ACTIONS = frozenset({"hedge_open_50", "hedge_close_25", "re_hedge_50"})


def validate_hedge_config(
    preview: dict[str, Any],
    *,
    require_full_hedge_strategy_legs: bool = False,
) -> tuple[bool, list[str]]:
    if is_entry_only_preview(preview):
        return (False, ["entry_only_no_hedge_configured"])
    reasons: list[str] = []
    lines = preview.get("action_lines") or []
    if not lines:
        reasons.append("no_action_lines")
    for line in lines:
        if not line.get("live_line_ref") or not line.get("sim_drawing_id"):
            reasons.append("incomplete_line_ref")
            break
    if (
        require_full_hedge_strategy_legs
        and not reasons
        and preparation_mode_from_preview(preview) == PREP_FULL_HEDGE
    ):
        present = {str(ln.get("hedge_action") or "") for ln in lines}
        missing = sorted(_FULL_HEDGE_REQUIRED_ACTIONS - present)
        if missing:
            reasons.append("full_hedge_incomplete_strategy")
    return (not reasons, reasons)


def entry_only_start_confirmed(body: dict[str, Any] | None) -> bool:
    b = body or {}
    if b.get("user_confirmed_entry_only_no_hedge") is True:
        return True
    return str(b.get("user_confirmed_entry_only_no_hedge") or "").lower() in ("true", "1", "yes")


def hedge_auto_placement_allowed(preview: dict[str, Any]) -> bool:
    """Defer hedge submits unless full hedge setup is valid."""
    ok, _ = validate_hedge_config(preview)
    return ok and not is_entry_only_preview(preview)


def validation_labels() -> dict[str, str]:
    return {
        "entry_only_no_hedge_configured": "Entry-only — keine Hedge-Aktionslinien",
        "no_action_lines": "Keine Hedge-Aktionslinien",
        "limit_price_required": "Limit-Entry: Preis fehlt",
    }