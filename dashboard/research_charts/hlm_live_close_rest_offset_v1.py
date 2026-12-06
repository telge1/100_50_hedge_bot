"""Close Rest % offset from Hedge Open — parse, preview, tick-rounded trigger."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price

DEFAULT_CLOSE_REST_OFFSET_DISPLAY = "0.3"
HEDGE_OPEN_ACTION = "hedge_open_50"


def parse_close_rest_offset_percent(raw: str | None) -> dict[str, Any]:
    """Parse UI value. No sign => below hedge open; leading + => above; 0 => exact open."""
    if raw is None or str(raw).strip() == "":
        mag = Decimal(DEFAULT_CLOSE_REST_OFFSET_DISPLAY)
        return {
            "ok": True,
            "display": DEFAULT_CLOSE_REST_OFFSET_DISPLAY,
            "percent_magnitude": mag,
            "direction": "below",
            "signed_percent": -mag,
            "uses_default": True,
        }
    display = str(raw).strip().replace(",", ".")
    work = display
    direction = "below"
    if work.startswith("+"):
        direction = "above"
        work = work[1:].strip()
    elif work.startswith("-"):
        direction = "below"
        work = work[1:].strip()
    try:
        mag = Decimal(work)
    except (InvalidOperation, ValueError):
        return {"ok": False, "error": "invalid_close_rest_offset", "display": display}
    if mag < 0:
        return {"ok": False, "error": "negative_close_rest_offset", "display": display}
    signed = Decimal("0") if mag == 0 else (mag if direction == "above" else -mag)
    return {
        "ok": True,
        "display": display,
        "percent_magnitude": mag,
        "direction": direction,
        "signed_percent": signed,
        "uses_default": False,
    }


def close_rest_trigger_from_hedge_open(
    *,
    symbol: str,
    hedge_open_price: Decimal,
    offset_raw: str | None,
) -> dict[str, Any]:
    parsed = parse_close_rest_offset_percent(offset_raw)
    if not parsed.get("ok"):
        return {**parsed, "trigger_price": None}
    if hedge_open_price <= 0:
        return {"ok": False, "error": "invalid_hedge_open_price", "trigger_price": None}
    mag = parsed["percent_magnitude"]
    if mag == 0:
        raw_px = hedge_open_price
    elif parsed["direction"] == "below":
        raw_px = hedge_open_price * (Decimal("1") - mag / Decimal("100"))
    else:
        raw_px = hedge_open_price * (Decimal("1") + mag / Decimal("100"))
    sym = symbol.upper()
    trig = format_trade_price(sym, round_trade_price(sym, raw_px))
    return {
        "ok": True,
        "trigger_price": trig,
        "hedge_open_price": format(hedge_open_price, "f"),
        "parsed": parsed,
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
) -> dict[str, Any]:
    """Shared status shape for preview doc or inline hedge-open + offset (UI realtime)."""
    parsed = parse_close_rest_offset_percent(offset_raw)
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
        offset_raw=offset_raw,
    )
    return {
        "ok": bool(calc.get("ok")),
        "display": parsed.get("display"),
        "trigger_preview": calc.get("trigger_price"),
        "hedge_open_price": calc.get("hedge_open_price"),
        "error": calc.get("error"),
    }


def close_rest_offset_status_for_preview(
    preview: dict[str, Any] | None,
    session: Any | None = None,
) -> dict[str, Any]:
    if not preview:
        return {"ok": False, "error": "no_preview"}
    strat = preview.get("strategy") or {}
    raw = strat.get("close_rest_offset_pct")
    sym = str(preview.get("symbol") or "")
    open_px = resolve_hedge_open_price_for_close_rest(preview, session=session)
    if not open_px:
        parsed = parse_close_rest_offset_percent(raw)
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
            "trigger_preview": None,
            "reason": "missing_hedge_open_line",
            "parsed": {k: parsed[k] for k in parsed if k != "uses_default"},
        }
    return close_rest_offset_status(symbol=sym, offset_raw=raw, hedge_open_price=open_px)