"""Single price authority — operator selection vs exchange-normalized projection."""

from __future__ import annotations

from .models import ChartLinePrices


def prices_from_action_line_row(row: dict) -> ChartLinePrices:
    raw = str(row.get("trigger_price_raw") or "").strip() or None
    ex = str(row.get("trigger_price_exchange") or "").strip() or None
    lim = str(row.get("limit_price_exchange") or "").strip() or None
    return ChartLinePrices(
        trigger_price_raw=raw,
        trigger_price_exchange=ex,
        limit_price_exchange=lim,
    )


def projection_must_track_operator(
    prices: ChartLinePrices,
    *,
    require_exchange_when_raw: bool = True,
) -> str | None:
    """Return blocker if exchange projection exists without operator authority."""
    op = prices.operator_price_authority()
    if require_exchange_when_raw and prices.trigger_price_exchange and not op:
        return "exchange_price_without_operator_authority"
    return None