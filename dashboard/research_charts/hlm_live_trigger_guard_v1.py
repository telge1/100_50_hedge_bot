"""Block conditional hedge when trigger already crossed (no blind market entry)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP
from .hlm_live_price_snapshot_v1 import LivePriceSnapshot


def trigger_already_crossed(
    *,
    trigger_price: Decimal,
    trigger_direction: str,
    mark_price: Decimal | None,
    last_price: Decimal | None,
    trigger_by: str = "LastPrice",
) -> bool:
    if trigger_by == "LastPrice":
        ref = last_price
        if ref is None:
            return False
    else:
        ref = mark_price if mark_price is not None else last_price
        if ref is None:
            return False
    if trigger_price <= 0:
        return False
    if trigger_direction == DIRECTION_DOWN:
        return ref <= trigger_price
    if trigger_direction == DIRECTION_UP:
        return ref >= trigger_price
    return False


def trigger_block_for_last_price(
    *,
    trigger_price: Decimal,
    trigger_direction: str,
    trigger_by: str,
    prices: LivePriceSnapshot,
) -> dict[str, Any] | None:
    if trigger_by == "LastPrice":
        last = prices.fresh_last_price()
        if last is None:
            return {
                "ok": False,
                "blocked": True,
                "error": "stale_or_missing_last_price",
                "price_snapshot": prices.to_dict(),
            }
        if trigger_already_crossed(
            trigger_price=trigger_price,
            trigger_direction=trigger_direction,
            mark_price=prices.mark_price,
            last_price=last,
            trigger_by=trigger_by,
        ):
            return {**blocked_crossed_payload(), "price_snapshot": prices.to_dict()}
        return None
    mark = prices.mark_price
    if mark is None:
        return {"ok": False, "blocked": True, "error": "missing_mark_price", "price_snapshot": prices.to_dict()}
    if trigger_already_crossed(
        trigger_price=trigger_price,
        trigger_direction=trigger_direction,
        mark_price=mark,
        last_price=None,
        trigger_by=trigger_by,
    ):
        return {**blocked_crossed_payload(), "price_snapshot": prices.to_dict()}
    return None


def blocked_crossed_payload(*, reason: str = "trigger_already_crossed") -> dict[str, object]:
    return {
        "ok": False,
        "error": reason,
        "blocked": True,
        "safety": "no automatic market fallback",
    }