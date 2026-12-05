"""Re-Hedge trigger must sit below partial TP line (rising market semantics)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def rehedge_below_partial_tp(
    *,
    rehedge_trigger: Decimal,
    partial_tp_trigger: Decimal,
    partial_tp_direction: str = "down",
) -> bool:
    """Partial TP closes on down cross; re-hedge opens on down cross — re-hedge price lower."""
    _ = partial_tp_direction
    return rehedge_trigger < partial_tp_trigger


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
    if not rehedge_below_partial_tp(rehedge_trigger=rt, partial_tp_trigger=tt):
        return {"ok": False, "error": "rehedge_must_be_below_partial_tp", "rehedge_trigger": format(rt, "f"), "partial_tp_trigger": format(tt, "f")}
    return {"ok": True, "rehedge_trigger": format(rt, "f"), "partial_tp_trigger": format(tt, "f")}