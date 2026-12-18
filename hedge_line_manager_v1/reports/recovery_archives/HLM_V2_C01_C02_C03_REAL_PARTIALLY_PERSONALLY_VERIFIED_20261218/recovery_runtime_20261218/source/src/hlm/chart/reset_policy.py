"""RESET SETUP / SIM reset — chart-line field contract (legacy parity, no new semantics)."""

from __future__ import annotations

from typing import Any, Mapping

# Preserved from legacy ``_extract_preserved_preferences`` (safe_reset_setup_v1).
PRESERVED_STRATEGY_KEYS = frozenset({"planned_long_qty", "entry_type", "close_rest_offset_pct"})

# Preview fields cleared on LIVE safe reset (entire preview file discarded).
LIVE_RESET_DISCARDS_WHOLE_PREVIEW = True

# Preview rows cleared when rebuilding in harness (mirrors discard).
PREVIEW_FIELDS_CLEARED_ON_RESET = frozenset(
    {
        "action_lines",
        "order_plan",
        "live_line_ref",
        "sync_state",
        "order_map",  # preview document only — not session order_map
    }
)

# Session fields that legacy SAFE RESET must never clear (documented guard).
SESSION_FIELDS_PRESERVED_ON_CHART_RESET = frozenset(
    {
        "order_map",
        "hedge_lifecycle_p1hfg",
        "accounting",
        "trade_generation",
        "entry_order_link_generation",
        "real_session_active",
        "ledger",
        "execution_history",
    }
)

IN_FLIGHT_LINE_STATUSES = frozenset({"REPLACING", "ACTIVE", "PENDING", "SUBMITTING"})


def preview_has_in_flight_lines(preview: Mapping[str, Any] | None) -> bool:
    if not preview:
        return False
    for row in preview.get("action_lines") or []:
        st = str(row.get("exchange_status") or "").upper()
        if st in IN_FLIGHT_LINE_STATUSES:
            return True
    return False


def extract_preserved_preferences(
    preview: Mapping[str, Any] | None,
    body: Mapping[str, Any],
) -> dict[str, str]:
    """Same keys as legacy safe reset — trigger/limit prices are not preserved."""
    strat = dict((preview or {}).get("strategy") or {})
    out: dict[str, str] = {}
    for key in PRESERVED_STRATEGY_KEYS:
        src = body.get(key) if body.get(key) not in (None, "") else strat.get(key)
        if src not in (None, ""):
            out[key] = str(src).strip()
    return out