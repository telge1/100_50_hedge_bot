"""Pure Close Rest offset, trigger, and remaining-leg quantity math."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from hlm.strategy.hedge.calculator import initial_hedge_qty, round_qty

from .models import CloseRestOffsetParseInput, CloseRestQtyInput, CloseRestTriggerInput

DEFAULT_CLOSE_REST_OFFSET_DISPLAY = "-0.3"
CLOSE_REST_OFFSET_SEMANTICS_LEGACY = "unsigned_directional_v1"
CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2 = "signed_v2"

_Q = Decimal


def _to_decimal(x: Decimal | str | float | int) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def canonical_close_rest_offset_display(signed_percent: Decimal) -> str:
    if signed_percent == 0:
        return "0"
    return format(
        signed_percent.normalize() if signed_percent == signed_percent.to_integral() else signed_percent,
        "f",
    )


def migrate_close_rest_offset_legacy(
    raw: str | None,
    semantics: str | None,
) -> tuple[str | None, str, bool]:
    sem = str(semantics or "").strip() or CLOSE_REST_OFFSET_SEMANTICS_LEGACY
    if sem == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2:
        return raw, sem, False
    if raw is None or str(raw).strip() == "":
        return raw, CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, False
    display = str(raw).strip().replace(",", ".")
    work = display
    if work.startswith("+"):
        work = work[1:].strip()
        try:
            mag = Decimal(work)
        except (InvalidOperation, ValueError):
            return display, CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, True
        if mag < 0:
            return display, CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, True
        return canonical_close_rest_offset_display(mag), CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, True
    if work.startswith("-"):
        try:
            signed = Decimal(work)
        except (InvalidOperation, ValueError):
            return display, CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, True
        return canonical_close_rest_offset_display(signed), CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, True
    try:
        mag = Decimal(work)
    except (InvalidOperation, ValueError):
        return display, CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, True
    if mag == 0:
        return "0", CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, True
    return canonical_close_rest_offset_display(-mag), CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2, True


def effective_close_rest_offset_raw(strategy: dict[str, Any] | None) -> tuple[str | None, dict[str, Any]]:
    strat = strategy or {}
    raw = strat.get("close_rest_offset_pct")
    sem = strat.get("close_rest_offset_pct_semantics")
    migrated, new_sem, did = migrate_close_rest_offset_legacy(raw, sem if isinstance(sem, str) else None)
    meta = {
        "semantics": new_sem,
        "legacy_migrated": did,
        "storage_raw": raw,
        "effective_raw": migrated,
    }
    return migrated, meta


def parse_close_rest_offset_percent(raw: str | None, *, apply_legacy_migration: bool = True) -> dict[str, Any]:
    _ = apply_legacy_migration
    if raw is None or str(raw).strip() == "":
        signed = Decimal(DEFAULT_CLOSE_REST_OFFSET_DISPLAY)
        return {
            "ok": True,
            "display": DEFAULT_CLOSE_REST_OFFSET_DISPLAY,
            "signed_percent": signed,
            "signed_percent_display": canonical_close_rest_offset_display(signed),
            "uses_default": True,
            "semantics": CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
        }
    display = str(raw).strip().replace(",", ".")
    work = display
    if work.startswith("+"):
        work = work[1:].strip()
    try:
        signed = Decimal(work)
    except (InvalidOperation, ValueError):
        return {"ok": False, "error": "invalid_close_rest_offset", "display": display}
    return {
        "ok": True,
        "display": display,
        "signed_percent": signed,
        "signed_percent_display": canonical_close_rest_offset_display(signed),
        "uses_default": False,
        "semantics": CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
    }


def parse_close_rest_offset_from_strategy(strategy: dict[str, Any] | None) -> dict[str, Any]:
    effective_raw, mig = effective_close_rest_offset_raw(strategy)
    parsed = parse_close_rest_offset_percent(effective_raw, apply_legacy_migration=False)
    if parsed.get("ok"):
        parsed["migration"] = mig
    return parsed


def round_close_rest_trigger_price(price: Decimal, *, tick_size: Decimal) -> Decimal:
    if tick_size <= 0:
        raise ValueError("invalid_tick_size")
    steps = (price / tick_size).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return (steps * tick_size).quantize(tick_size)


def format_close_rest_trigger_price(price: Decimal, *, decimal_places: int) -> str:
    return format(price, f".{decimal_places}f")


def compute_close_rest_trigger(inp: CloseRestTriggerInput) -> dict[str, Any]:
    if inp.strategy is not None:
        parsed = parse_close_rest_offset_from_strategy(inp.strategy)
    else:
        parsed = parse_close_rest_offset_percent(inp.offset_raw, apply_legacy_migration=False)
    if not parsed.get("ok"):
        return {**parsed, "trigger_price": None}
    if inp.hedge_open_price <= 0:
        return {"ok": False, "error": "invalid_hedge_open_price", "trigger_price": None}
    if inp.tick_size is None or inp.price_decimal_places is None:
        return {"ok": False, "error": "missing_price_precision", "trigger_price": None}
    signed = parsed["signed_percent"]
    raw_px = inp.hedge_open_price * (_Q("1") + signed / _Q("100"))
    trig_dec = round_close_rest_trigger_price(raw_px, tick_size=inp.tick_size)
    trig = format_close_rest_trigger_price(trig_dec, decimal_places=inp.price_decimal_places)
    direction = "below" if signed < 0 else ("above" if signed > 0 else "at")
    return {
        "ok": True,
        "trigger_price": trig,
        "hedge_open_price": format(inp.hedge_open_price, "f"),
        "parsed": parsed,
        "signed_percent": signed,
        "trigger_direction_exchange": 1,
        "offset_direction_label": direction,
    }


def assess_close_rest_qty_eligibility(inp: CloseRestQtyInput) -> dict[str, Any]:
    long_qty = _to_decimal(inp.long_qty)
    short_qty = _to_decimal(inp.short_qty)
    step = inp.qty_step
    if inp.short_primary:
        if short_qty <= 0:
            return {"ok": False, "error": "no_confirmed_short_primary"}
        if long_qty <= 0:
            return {"ok": False, "error": "no_remaining_long_hedge"}
        half = initial_hedge_qty(short_qty, step=step)
        if long_qty >= half:
            return {"ok": False, "error": "close_rest_requires_partial_tp_first", "half_target": half}
    else:
        if long_qty <= 0 or short_qty <= 0:
            return {"ok": False, "error": "no_remaining_short_leg"}
        half = initial_hedge_qty(long_qty, step=step)
        if short_qty >= half:
            return {"ok": False, "error": "close_rest_requires_partial_tp_first", "half_target": half}
    return {"ok": True}


def compute_close_rest_order_qty(inp: CloseRestQtyInput) -> dict[str, Any]:
    elig = assess_close_rest_qty_eligibility(inp)
    if not elig.get("ok"):
        return {**elig, "qty": Decimal("0")}
    long_qty = _to_decimal(inp.long_qty)
    short_qty = _to_decimal(inp.short_qty)
    close_leg_qty = long_qty if inp.short_primary else short_qty
    qty = round_qty(close_leg_qty, step=inp.qty_step)
    if qty <= 0:
        return {"ok": False, "error": "close_rest_qty_below_step", "qty": Decimal("0")}
    return {"ok": True, "qty": qty, "close_leg_qty": close_leg_qty}