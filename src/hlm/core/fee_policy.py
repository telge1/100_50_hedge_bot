"""Central conservative taker fee policy (HLM V2 binding)."""

from __future__ import annotations

from decimal import Decimal

# 0.055% — used for executed open/close accounting and Dynamic BE future-close estimate.
CONSERVATIVE_TAKER_FEE_RATE = Decimal("0.00055")

_FEE_QUANT = Decimal("0.00000001")


def fee_on_executed_notional(*, qty: Decimal, execution_price: Decimal) -> Decimal:
    """Conservative fee for one fill: ``qty × execution_price × fee_rate``."""
    if qty <= 0 or execution_price <= 0:
        return Decimal("0")
    return (qty * execution_price * CONSERVATIVE_TAKER_FEE_RATE).quantize(_FEE_QUANT)


def estimated_future_close_fees_at_price(
    *,
    long_qty: Decimal,
    short_qty: Decimal,
    price: Decimal,
    fee_rate: Decimal = CONSERVATIVE_TAKER_FEE_RATE,
) -> Decimal:
    """Both remaining legs closed at ``price`` — not added to ``fees_paid`` (BE only)."""
    open_qty = long_qty + short_qty
    if open_qty <= 0 or price <= 0:
        return Decimal("0")
    return (fee_rate * open_qty * price).quantize(_FEE_QUANT)