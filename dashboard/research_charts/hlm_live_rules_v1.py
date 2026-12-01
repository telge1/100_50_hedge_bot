"""LIVE preview rule metadata (no execution)."""

from __future__ import annotations

DYNAMIC_EXIT_RULES = {
    "combined_be": "recomputed_after_each_relevant_live_fill",
    "long_tp": "manual_draggable_between_fills",
    "short_sl": "manual_draggable_between_fills",
    "math_be_not_draggable": True,
    "p2": "rules_only_no_live_fills",
}