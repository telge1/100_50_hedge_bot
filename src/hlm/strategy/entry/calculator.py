"""Pure Entry qty resolution, limit price tick rounding, and strategy validation."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from hlm.strategy.hedge.calculator import round_qty

from .models import EntryLimitPriceInput, EntryQtyResolveInput, EntryStrategyValidationInput

_DEFAULT_ENTRY_TYPE = "Market"


def normalize_entry_type(raw: str | None) -> str:
    et = str(raw or _DEFAULT_ENTRY_TYPE).strip()
    return et if et else _DEFAULT_ENTRY_TYPE


def format_entry_order_qty(qty: Decimal) -> str:
    return format(qty, "f")


def compute_entry_limit_price(inp: EntryLimitPriceInput) -> tuple[str | None, str | None]:
    """Tick-round limit price (baseline ``_validate_trigger`` semantics)."""
    if inp.raw_limit_price <= 0:
        return None, "invalid_trigger"
    if inp.tick_size <= 0:
        return None, "invalid_tick_size"
    steps = (inp.raw_limit_price / inp.tick_size).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    rounded = (steps * inp.tick_size).quantize(inp.tick_size)
    if rounded <= 0:
        return None, "invalid_trigger"
    return format(rounded, f".{inp.price_decimal_places}f"), None


def resolve_main_long_open_qty(inp: EntryQtyResolveInput) -> dict[str, Any]:
    step = inp.qty_step
    variant = str(inp.variant or "").upper()
    long = inp.long_qty
    q0 = inp.planned_q0
    if variant == "B" and long > 0:
        if inp.adopt_existing_long:
            st = step or Decimal("0.00000001")
            qty = round_qty(long, step=st)
            return {"ok": True, "qty": qty, "rule": "adopted_existing_long"}
        return {
            "ok": False,
            "qty": Decimal("0"),
            "rule": "entry_blocked_existing_long",
            "error": "existing_long_position",
        }
    qty = round_qty(q0, step=step)
    return {"ok": True, "qty": qty, "rule": "planned_q0"}


def resolve_main_open_qty(inp: EntryQtyResolveInput) -> dict[str, Any]:
    """Dispatch main open qty — explicit ``primary_side`` must be ``long`` or ``short``."""
    side = str(inp.primary_side or "").strip().lower()
    if side not in ("long", "short"):
        return {
            "ok": False,
            "qty": Decimal("0"),
            "rule": "main_open",
            "error": "invalid_primary_side",
        }
    if side == "long":
        return resolve_main_long_open_qty(inp)
    return resolve_main_short_open_qty(inp)


def resolve_main_short_open_qty(inp: EntryQtyResolveInput) -> dict[str, Any]:
    side = str(inp.primary_side or "long").strip().lower()
    if side != "short":
        return {
            "ok": False,
            "qty": Decimal("0"),
            "rule": "main_short_open",
            "error": "not_short_primary",
        }
    step = inp.qty_step
    variant = str(inp.variant or "").upper()
    short = inp.short_qty
    q0 = inp.planned_q0
    if variant == "B" and short > 0:
        if inp.adopt_existing_long:
            st = step or Decimal("0.00000001")
            qty = round_qty(short, step=st)
            return {"ok": True, "qty": qty, "rule": "adopted_existing_short"}
        return {
            "ok": False,
            "qty": Decimal("0"),
            "rule": "entry_blocked_existing_short",
            "error": "existing_short_position",
        }
    qty = round_qty(q0, step=step)
    return {"ok": True, "qty": qty, "rule": "planned_q0"}


def validate_entry_strategy_fields(inp: EntryStrategyValidationInput) -> tuple[bool, list[str]]:
    """Strategy-level entry validation (qty, type, limit) — no preview lifecycle gates."""
    reasons: list[str] = []
    if not str(inp.symbol or "").strip():
        reasons.append("missing_symbol")
    try:
        q = Decimal(str(inp.planned_long_qty_raw or "0"))
        if q <= 0:
            reasons.append("invalid_planned_long_qty")
    except (InvalidOperation, ValueError):
        reasons.append("invalid_planned_long_qty")
    entry_type = normalize_entry_type(str(inp.entry_type_raw) if inp.entry_type_raw is not None else None)
    if entry_type.lower() == "limit":
        lim = inp.limit_price_raw
        if lim in (None, ""):
            reasons.append("limit_price_required")
        else:
            try:
                if Decimal(str(lim)) <= 0:
                    reasons.append("invalid_limit_price")
            except (InvalidOperation, ValueError):
                reasons.append("invalid_limit_price")
    return (not reasons, reasons)