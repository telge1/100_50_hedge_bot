"""Close Rest % offset from Hedge Open — signed parse, legacy migration, tick-rounded trigger."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price

# New default: 0.3% below hedge reference (signed).
DEFAULT_CLOSE_REST_OFFSET_DISPLAY = "-0.3"
HEDGE_OPEN_ACTION = "hedge_open_50"

CLOSE_REST_OFFSET_SEMANTICS_LEGACY = "unsigned_directional_v1"
CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2 = "signed_v2"


def canonical_close_rest_offset_display(signed_percent: Decimal) -> str:
    if signed_percent == 0:
        return "0"
    return format(signed_percent.normalize() if signed_percent == signed_percent.to_integral() else signed_percent, "f")


def migrate_close_rest_offset_legacy(
    raw: str | None,
    semantics: str | None,
) -> tuple[str | None, str, bool]:
    """
    Idempotent legacy → signed_v2 display conversion (read-time / explicit save only).

    Legacy unsigned positive X meant below → signed -X.
    Legacy +X remains positive; legacy -X remains negative.
    """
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
    """Parse signed Close Rest %. Formula uses signed_percent directly."""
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


def close_rest_trigger_from_hedge_open(
    *,
    symbol: str,
    hedge_open_price: Decimal,
    offset_raw: str | None,
    strategy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if strategy is not None:
        parsed = parse_close_rest_offset_from_strategy(strategy)
    else:
        parsed = parse_close_rest_offset_percent(offset_raw, apply_legacy_migration=False)
    if not parsed.get("ok"):
        return {**parsed, "trigger_price": None}
    if hedge_open_price <= 0:
        return {"ok": False, "error": "invalid_hedge_open_price", "trigger_price": None}
    signed = parsed["signed_percent"]
    raw_px = hedge_open_price * (Decimal("1") + signed / Decimal("100"))
    sym = symbol.upper()
    trig = format_trade_price(sym, round_trade_price(sym, raw_px))
    direction = "below" if signed < 0 else ("above" if signed > 0 else "at")
    return {
        "ok": True,
        "trigger_price": trig,
        "hedge_open_price": format(hedge_open_price, "f"),
        "parsed": parsed,
        "signed_percent": signed,
        "trigger_direction_exchange": 1,
        "offset_direction_label": direction,
    }


def _hedge_open_from_preview(preview: dict[str, Any]) -> str | None:
    for row in preview.get("action_lines") or []:
        if str(row.get("hedge_action") or "") == HEDGE_OPEN_ACTION:
            px = row.get("trigger_price_exchange") or row.get("trigger_price_raw")
            if px not in (None, ""):
                return str(px)
    return None


def _hedge_open_from_chart(
    session: Any | None,
    symbol: str,
    *,
    active_setup_id: str | None = None,
) -> str | None:
    if session is None:
        return None
    from .hlm_live_transfer_v1 import collect_sim_hlines

    sym = symbol.upper()
    for row in collect_sim_hlines(session, sym, active_setup_id=active_setup_id):
        if str(row.get("hedge_action") or "") != HEDGE_OPEN_ACTION:
            continue
        px = row.get("price")
        if px is None:
            continue
        px_ex = round_trade_price(sym, Decimal(str(px)))
        return format(px_ex, "f")
    return None


def resolve_hedge_open_price_for_close_rest(
    preview: dict[str, Any],
    session: Any | None = None,
) -> str | None:
    open_px = _hedge_open_from_preview(preview)
    if open_px:
        return open_px
    setup = str(preview.get("hedge_setup_id") or "").replace("-live", "") or None
    return _hedge_open_from_chart(session, str(preview.get("symbol") or ""), active_setup_id=setup)


def close_rest_offset_status(
    *,
    symbol: str,
    offset_raw: str | None,
    hedge_open_price: str | Decimal,
    strategy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Shared status shape for preview doc or inline hedge-open + offset (UI realtime)."""
    if strategy is not None:
        parsed = parse_close_rest_offset_from_strategy(strategy)
    else:
        parsed = parse_close_rest_offset_percent(offset_raw, apply_legacy_migration=False)
    if not parsed.get("ok"):
        return {
            "ok": False,
            "error": parsed.get("error"),
            "display": parsed.get("display"),
            "trigger_preview": None,
        }
    try:
        entry = hedge_open_price if isinstance(hedge_open_price, Decimal) else Decimal(str(hedge_open_price))
    except Exception:
        return {
            "ok": False,
            "error": "invalid_hedge_open_price",
            "display": parsed.get("display"),
            "trigger_preview": None,
        }
    calc = close_rest_trigger_from_hedge_open(
        symbol=symbol.upper(),
        hedge_open_price=entry,
        offset_raw=parsed.get("display"),
    )
    return {
        "ok": bool(calc.get("ok")),
        "display": parsed.get("display"),
        "signed_percent_display": parsed.get("signed_percent_display"),
        "signed_percent": format(parsed.get("signed_percent"), "f") if parsed.get("signed_percent") is not None else None,
        "trigger_preview": calc.get("trigger_price"),
        "hedge_open_price": calc.get("hedge_open_price"),
        "offset_direction_label": calc.get("offset_direction_label"),
        "migration": parsed.get("migration"),
        "semantics": CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
        "error": calc.get("error"),
    }


def close_rest_offset_status_for_preview(
    preview: dict[str, Any] | None,
    session: Any | None = None,
) -> dict[str, Any]:
    if not preview:
        return {"ok": False, "error": "no_preview"}
    strat = preview.get("strategy") or {}
    sym = str(preview.get("symbol") or "")
    open_px = resolve_hedge_open_price_for_close_rest(preview, session=session)
    if not open_px:
        parsed = parse_close_rest_offset_from_strategy(strat if isinstance(strat, dict) else {})
        if not parsed.get("ok"):
            return {
                "ok": False,
                "error": parsed.get("error"),
                "display": parsed.get("display"),
                "trigger_preview": None,
            }
        return {
            "ok": True,
            "display": parsed.get("display"),
            "signed_percent_display": parsed.get("signed_percent_display"),
            "trigger_preview": None,
            "reason": "missing_hedge_open_line",
            "parsed": {k: parsed[k] for k in parsed if k not in ("uses_default",)},
            "migration": parsed.get("migration"),
        }
    return close_rest_offset_status(
        symbol=sym,
        offset_raw=None,
        hedge_open_price=open_px,
        strategy=strat if isinstance(strat, dict) else {},
    )