"""Close Rest line prices — modular calculator only (signed offset semantics)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.strategy.close_rest import CloseRestTriggerInput, compute_close_rest_trigger, parse_close_rest_offset_percent

from .exchange_projection import ChartPricePrecision, project_trigger_to_exchange

# Operator chart binding requires explicit signed offset (no silent calculator default).
_CLOSE_REST_OFFSET_REQUIRED = "close_rest_offset_required"


def close_rest_trigger_from_executed_hedge(
    *,
    hedge_executed_price: Decimal | str,
    signed_offset_pct: str,
    precision: ChartPricePrecision,
    strategy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """``close_rest_price = hedge * (1 + signed_offset_pct / 100)`` — identical LONG/SHORT."""
    offset_display = str(signed_offset_pct or "").strip()
    if strategy is None and not offset_display:
        return {"ok": False, "error": _CLOSE_REST_OFFSET_REQUIRED, "trigger_price": None}
    hedge_px = hedge_executed_price if isinstance(hedge_executed_price, Decimal) else Decimal(str(hedge_executed_price))
    if strategy is not None:
        calc = compute_close_rest_trigger(
            CloseRestTriggerInput(
                hedge_open_price=hedge_px,
                strategy=strategy,
                tick_size=precision.tick_size,
                price_decimal_places=precision.price_decimal_places,
            )
        )
    else:
        parsed = parse_close_rest_offset_percent(offset_display, apply_legacy_migration=False)
        if not parsed.get("ok"):
            return {**parsed, "trigger_price": None}
        if parsed.get("uses_default"):
            return {"ok": False, "error": _CLOSE_REST_OFFSET_REQUIRED, "trigger_price": None}
        calc = compute_close_rest_trigger(
            CloseRestTriggerInput(
                hedge_open_price=hedge_px,
                offset_raw=offset_display,
                tick_size=precision.tick_size,
                price_decimal_places=precision.price_decimal_places,
            )
        )
    if not calc.get("ok"):
        return calc
    trig = str(calc["trigger_price"])
    raw_unrounded = hedge_px * (Decimal("1") + calc["signed_percent"] / Decimal("100"))
    return {
        **calc,
        "trigger_price_raw": format(raw_unrounded, "f"),
        "trigger_price_exchange": trig,
        "hedge_executed_price": format(hedge_px, "f"),
        "signed_offset_pct": offset_display or str(calc["parsed"].get("display") or ""),
    }


def verify_close_rest_pre_rounding(
    *,
    hedge_executed_price: str,
    signed_offset_pct: str,
) -> Decimal:
    """Pre-tick rounding price for tests (0.04950 * (1 ± 0.3/100))."""
    hedge = Decimal(str(hedge_executed_price))
    parsed = parse_close_rest_offset_percent(signed_offset_pct, apply_legacy_migration=False)
    signed = parsed["signed_percent"]
    return hedge * (Decimal("1") + signed / Decimal("100"))


def project_operator_close_rest_override(
    *,
    operator_trigger_raw: str,
    precision: ChartPricePrecision,
) -> tuple[str, str]:
    ex = project_trigger_to_exchange(trigger_price_raw=operator_trigger_raw, precision=precision)
    return operator_trigger_raw, ex