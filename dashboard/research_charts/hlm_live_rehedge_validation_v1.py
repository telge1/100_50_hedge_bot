"""Direction-aware re-hedge vs partial-TP chart placement (price ordering, not fill order)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_direction_config_v1 import normalize_primary_side, primary_side_from_preview


def rehedge_below_partial_tp(
    *,
    rehedge_trigger: Decimal,
    partial_tp_trigger: Decimal,
    partial_tp_direction: str = "down",
) -> bool:
    """LONG-primary continuation: re-hedge trigger below partial TP trigger."""
    _ = partial_tp_direction
    return rehedge_trigger < partial_tp_trigger


def rehedge_above_partial_tp(
    *,
    rehedge_trigger: Decimal,
    partial_tp_trigger: Decimal,
    partial_tp_direction: str = "up",
) -> bool:
    """SHORT-primary continuation: re-hedge trigger above partial TP trigger."""
    _ = partial_tp_direction
    return rehedge_trigger > partial_tp_trigger


def rehedge_placement_ok_for_primary(
    *,
    rehedge_trigger: Decimal,
    partial_tp_trigger: Decimal,
    primary_side: str,
    partial_tp_direction: str = "",
) -> bool:
    side = normalize_primary_side(primary_side)
    if side == "short":
        return rehedge_above_partial_tp(
            rehedge_trigger=rehedge_trigger,
            partial_tp_trigger=partial_tp_trigger,
            partial_tp_direction=partial_tp_direction or "up",
        )
    return rehedge_below_partial_tp(
        rehedge_trigger=rehedge_trigger,
        partial_tp_trigger=partial_tp_trigger,
        partial_tp_direction=partial_tp_direction or "down",
    )


def find_rehedge_preview_line(preview: dict[str, Any] | None) -> dict[str, Any] | None:
    for row in (preview or {}).get("action_lines") or []:
        if str(row.get("hedge_action") or "") == "re_hedge_50":
            return row
    return None


def find_partial_tp_preview_line(preview: dict[str, Any] | None) -> dict[str, Any] | None:
    for row in (preview or {}).get("action_lines") or []:
        if str(row.get("hedge_action") or "") == "hedge_close_25":
            return row
    return None


def validate_rehedge_line_placement(
    *,
    preview: dict[str, Any] | None,
    rehedge_line: dict[str, Any] | None = None,
    session_doc: dict[str, Any] | None = None,
    primary_side: str | None = None,
) -> dict[str, Any]:
    rh = rehedge_line or find_rehedge_preview_line(preview)
    if not rh:
        return {"ok": False, "error": "missing_rehedge_line"}
    tp = find_partial_tp_preview_line(preview)
    if not tp:
        return {"ok": False, "error": "missing_partial_tp_line"}
    try:
        rt = Decimal(str(rh.get("trigger_price_exchange") or "0"))
        tt = Decimal(str(tp.get("trigger_price_exchange") or "0"))
    except Exception:
        return {"ok": False, "error": "invalid_trigger"}
    if rt <= 0 or tt <= 0:
        return {"ok": False, "error": "invalid_trigger"}
    if primary_side is None:
        merged: dict[str, Any] = {}
        if isinstance(session_doc, dict):
            merged.update(session_doc)
        if isinstance(preview, dict):
            merged.update(preview)
        side = primary_side_from_preview(merged)
    else:
        side = normalize_primary_side(primary_side)
    partial_dir = str(tp.get("trigger_direction") or "")
    if not rehedge_placement_ok_for_primary(
        rehedge_trigger=rt,
        partial_tp_trigger=tt,
        primary_side=side,
        partial_tp_direction=partial_dir,
    ):
        err = (
            "rehedge_must_be_above_partial_tp"
            if normalize_primary_side(side) == "short"
            else "rehedge_must_be_below_partial_tp"
        )
        return {
            "ok": False,
            "error": err,
            "primary_side": side,
            "rehedge_trigger": format(rt, "f"),
            "partial_tp_trigger": format(tt, "f"),
        }
    return {
        "ok": True,
        "primary_side": side,
        "rehedge_trigger": format(rt, "f"),
        "partial_tp_trigger": format(tt, "f"),
    }