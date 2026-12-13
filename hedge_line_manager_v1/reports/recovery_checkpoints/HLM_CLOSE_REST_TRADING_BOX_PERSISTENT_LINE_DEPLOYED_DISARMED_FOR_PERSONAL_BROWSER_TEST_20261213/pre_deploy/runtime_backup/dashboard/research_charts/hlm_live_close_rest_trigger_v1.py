"""Close Rest initial trigger — offset % from hedge open (tick-rounded)."""

from __future__ import annotations

from decimal import Decimal

from .hlm_live_close_rest_offset_v1 import (
    DEFAULT_CLOSE_REST_OFFSET_DISPLAY,
    close_rest_trigger_from_hedge_open,
    parse_close_rest_offset_from_strategy,
    parse_close_rest_offset_percent,
)

CLOSE_REST_ENTRY_FACTOR = Decimal("1") + Decimal(DEFAULT_CLOSE_REST_OFFSET_DISPLAY) / Decimal("100")


def initial_close_rest_trigger(
    *,
    symbol: str,
    confirmed_hedge_entry_price: Decimal,
    offset_pct_raw: str | None = None,
    strategy: dict | None = None,
) -> str:
    if confirmed_hedge_entry_price <= 0:
        raise ValueError("invalid_hedge_entry")
    calc = close_rest_trigger_from_hedge_open(
        symbol=symbol,
        hedge_open_price=confirmed_hedge_entry_price,
        offset_raw=offset_pct_raw,
        strategy=strategy,
    )
    if not calc.get("ok") or not calc.get("trigger_price"):
        parsed = (
            parse_close_rest_offset_from_strategy(strategy)
            if strategy
            else parse_close_rest_offset_percent(offset_pct_raw)
        )
        if not parsed.get("ok"):
            parsed = parse_close_rest_offset_percent(None)
        calc = close_rest_trigger_from_hedge_open(
            symbol=symbol,
            hedge_open_price=confirmed_hedge_entry_price,
            offset_raw=parsed.get("display"),
        )
    return str(calc["trigger_price"])