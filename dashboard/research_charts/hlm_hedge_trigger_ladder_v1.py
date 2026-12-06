"""Planned trigger price ladder for LONG full-hedge (variant A / pre-fill)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

INVALID_HEDGE_TRIGGER_LADDER = "INVALID_HEDGE_TRIGGER_LADDER"


def _line_px(line: dict[str, Any] | None) -> Decimal | None:
    if not line:
        return None
    raw = line.get("trigger_price_exchange") or line.get("trigger_price_raw")
    if raw in (None, ""):
        return None
    try:
        return Decimal(str(raw))
    except Exception:
        return None


def _find_action(lines: list[dict[str, Any]], action: str) -> dict[str, Any] | None:
    for row in lines:
        if str(row.get("hedge_action") or "") == action:
            return row
    return None


def long_hedge_trigger_ladder_blockers(preview: dict[str, Any]) -> list[str]:
    """
    Before REAL start (no long on exchange): for downward triggers require
    hedge_open trigger > partial_tp trigger > re_hedge trigger (prices).
    """
    strat = preview.get("strategy") or {}
    if str(strat.get("preparation_mode") or "") != "full_hedge":
        return []
    if str(preview.get("bias") or "").upper() not in ("", "LONG"):
        return []
    readiness = preview.get("readiness") or {}
    if str(readiness.get("variant") or "A") == "B":
        return []
    lines = list(preview.get("action_lines") or [])
    open_ln = _find_action(lines, "hedge_open_50")
    close_ln = _find_action(lines, "hedge_close_25")
    re_ln = _find_action(lines, "re_hedge_50")
    open_px = _line_px(open_ln)
    close_px = _line_px(close_ln)
    re_px = _line_px(re_ln)
    blockers: list[str] = []
    violations: list[str] = []

    def _down(row: dict[str, Any] | None) -> bool:
        return str((row or {}).get("trigger_direction") or "").lower() == "down"

    if open_px is not None and close_px is not None and _down(open_ln) and _down(close_ln):
        if close_px >= open_px:
            violations.append("partial_tp_not_below_hedge_open")
    if close_px is not None and re_px is not None and _down(close_ln) and _down(re_ln):
        if re_px >= close_px:
            violations.append("re_hedge_not_below_partial_tp")
    if open_px is not None and re_px is not None and _down(open_ln) and _down(re_ln):
        if re_px >= open_px:
            violations.append("re_hedge_not_below_hedge_open")

    if violations:
        blockers.append(INVALID_HEDGE_TRIGGER_LADDER)
    return blockers