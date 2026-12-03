"""Block conditional hedge when trigger already crossed (no blind market entry)."""

from __future__ import annotations

from decimal import Decimal

from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP


def trigger_already_crossed(
    *,
    trigger_price: Decimal,
    trigger_direction: str,
    mark_price: Decimal | None,
    last_price: Decimal | None,
) -> bool:
    ref = last_price if last_price is not None else mark_price
    if ref is None or trigger_price <= 0:
        return False
    if trigger_direction == DIRECTION_DOWN:
        return ref <= trigger_price
    if trigger_direction == DIRECTION_UP:
        return ref >= trigger_price
    return False


def blocked_crossed_payload(*, reason: str = "trigger_already_crossed") -> dict[str, object]:
    return {
        "ok": False,
        "prepare_only": True,
        "error": reason,
        "blocked": True,
        "safety": "no automatic market fallback",
    }