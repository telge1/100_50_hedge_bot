"""P1F — phase-aware min-notional (configured vs hypothetical lifecycle)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP
from .hlm_live_preflight_v1 import _instrument_rules, _validate_order_qty
from .hlm_instrument_precision_v1 import get_instrument_meta

ALWAYS_START_ACTIONS = frozenset({"main_long_open"})

CONFIGURABLE_HEDGE_ACTIONS = frozenset(
    {
        "hedge_open_50",
        "hedge_close_25",
        "hedge_close_rest",
        "re_hedge_50",
        "emergency_exit",
        "combined_tp",
        "initial_long_tp",
    }
)


def configured_hedge_actions_from_preview(preview: dict[str, Any] | None) -> set[str]:
    if not preview:
        return set()
    out: set[str] = set()
    for ln in preview.get("action_lines") or []:
        act = str(ln.get("hedge_action") or "").strip()
        if act:
            out.add(act)
    return out


def start_gated_hedge_actions(configured: set[str]) -> set[str]:
    """Actions that gate START / planned_qty_exchange_ok for this preview."""
    gated = set(ALWAYS_START_ACTIONS)
    if configured & {"hedge_open_50", "hedge_close_25", "hedge_close_rest", "re_hedge_50", "emergency_exit"}:
        gated.add("hedge_open_50")
    for action in CONFIGURABLE_HEDGE_ACTIONS:
        if action in configured:
            gated.add(action)
    return gated


def opening_notional_blockers(
    *,
    symbol: str,
    qty: Decimal,
    ref_price: Decimal,
    meta: dict[str, Any] | None = None,
) -> list[str]:
    sym = symbol.upper()
    meta = meta or get_instrument_meta(sym, allow_fetch=True)
    if not meta:
        return ["instrument_meta_missing"]
    rules = _instrument_rules(meta)
    if rules is None:
        return ["invalid_instrument_rules"]
    _step, min_q, min_notional = rules
    return _validate_order_qty(
        qty=qty,
        ref_price=ref_price,
        min_q=min_q,
        min_notional=min_notional,
        is_opening=True,
        max_reduce_qty=None,
    )


def re_hedge_notional_detail(
    *,
    symbol: str,
    q0: Decimal,
    ref_price: Decimal,
    meta: dict[str, Any],
    check: dict[str, Any],
) -> dict[str, Any]:
    """Detail payload when configured re_hedge fails notional."""
    rules = _instrument_rules(meta)
    min_notional = format(rules[2], "f") if rules else None
    qty = Decimal(str(check.get("qty") or "0"))
    notional = qty * ref_price if ref_price > 0 else Decimal("0")
    return {
        "hedge_action": "re_hedge_50",
        "qty": format(qty, "f"),
        "reference_price": format(ref_price, "f"),
        "notional_usdt": format(notional, "f"),
        "min_notional_value": min_notional,
        "blockers": list(check.get("blockers") or []),
        "rule": check.get("rule"),
        "max_hedge_target_pct": "50",
        "note": "max re-hedge size remains 0.5*q0 minus short; qty never auto-increased",
    }


def is_opening_action_for_notional(hedge_action: str) -> bool:
    """Opening short / long for exchange min-notional (reduce paths excluded)."""
    if hedge_action in ("hedge_close_25", "hedge_close_rest"):
        return False
    if hedge_action == "emergency_exit":
        # Adds short to close long–short gap (position increase on short leg), not reduce-only.
        return True
    if hedge_action in ("hedge_open_50", "re_hedge_50", "main_long_open", "combined_tp"):
        return True
    return False


def emergency_exit_classification_note() -> dict[str, str]:
    return {
        "hedge_action": "emergency_exit",
        "notional_class": "opening_short_increment",
        "rationale": "Qty = long-short gap via sell stop; not classified as reduce-only.",
    }