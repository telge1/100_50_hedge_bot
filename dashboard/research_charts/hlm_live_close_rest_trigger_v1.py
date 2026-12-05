"""Close Rest initial trigger — 0.3% below confirmed hedge entry (tick-rounded)."""

from __future__ import annotations

from decimal import Decimal

from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price

CLOSE_REST_ENTRY_FACTOR = Decimal("0.997")


def initial_close_rest_trigger(*, symbol: str, confirmed_hedge_entry_price: Decimal) -> str:
    if confirmed_hedge_entry_price <= 0:
        raise ValueError("invalid_hedge_entry")
    raw = confirmed_hedge_entry_price * CLOSE_REST_ENTRY_FACTOR
    px = round_trade_price(symbol.upper(), raw)
    return format_trade_price(symbol.upper(), px)