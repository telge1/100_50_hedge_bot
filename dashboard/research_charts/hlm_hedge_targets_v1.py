"""Hedge target quantities (Master-Plan reference qty Q0) — math only."""

from __future__ import annotations

from decimal import Decimal, ROUND_DOWN
from typing import Any

_Q = Decimal


def _q(x: Decimal | str | float | int) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def round_qty(qty: Decimal, *, step: Decimal | None) -> Decimal:
    if step is None or step <= 0:
        return qty.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
    if qty <= 0:
        return Decimal("0")
    n = (qty / step).to_integral_value(rounding=ROUND_DOWN)
    return (n * step).quantize(step, rounding=ROUND_DOWN)


def initial_hedge_qty(original_long_qty: Decimal, *, step: Decimal | None = None) -> Decimal:
    """F1 — 50 % of Q0."""
    q = _q(original_long_qty) * _Q("0.5")
    return round_qty(q, step=step)


def partial_close_25_qty(original_long_qty: Decimal, *, step: Decimal | None = None) -> Decimal:
    """F2 — 25 percentage points of Q0 (not 25 % of short)."""
    q = _q(original_long_qty) * _Q("0.25")
    return round_qty(q, step=step)


def re_hedge_target_qty(original_long_qty: Decimal, current_short_qty: Decimal, *, step: Decimal | None = None) -> Decimal:
    """F4 — max(0, 0.5*Q0 - short)."""
    target = _Q("0.5") * _q(original_long_qty) - _q(current_short_qty)
    if target <= 0:
        return Decimal("0")
    return round_qty(target, step=step)


def emergency_hedge_qty(current_long_qty: Decimal, current_short_qty: Decimal, *, step: Decimal | None = None) -> Decimal:
    """G1 — max(0, long - short) toward 100:100."""
    gap = _q(current_long_qty) - _q(current_short_qty)
    if gap <= 0:
        return Decimal("0")
    return round_qty(gap, step=step)


def hedge_ratio_pct(short_qty: Decimal, original_long_qty: Decimal | None) -> Decimal | None:
    if original_long_qty is None or original_long_qty <= 0:
        return None
    if short_qty <= 0:
        return Decimal("0")
    return (short_qty / original_long_qty * _Q("100")).quantize(Decimal("0.0001"))


def is_hedge_locked_100(long_qty: Decimal, short_qty: Decimal, *, eps: Decimal = Decimal("1e-8")) -> bool:
    if long_qty <= eps or short_qty <= eps:
        return False
    return abs(long_qty - short_qty) <= eps


def targets_snapshot(
    *,
    original_long_qty: Decimal,
    long_qty: Decimal,
    short_qty: Decimal,
    qty_step: Decimal | None = None,
) -> dict[str, Any]:
    return {
        "initial_hedge_50": format(initial_hedge_qty(original_long_qty, step=qty_step), "f"),
        "partial_close_25": format(partial_close_25_qty(original_long_qty, step=qty_step), "f"),
        "re_hedge_open": format(re_hedge_target_qty(original_long_qty, short_qty, step=qty_step), "f"),
        "emergency_hedge": format(emergency_hedge_qty(long_qty, short_qty, step=qty_step), "f"),
        "hedge_ratio_pct": (
            format(hedge_ratio_pct(short_qty, original_long_qty), "f")
            if hedge_ratio_pct(short_qty, original_long_qty) is not None
            else None
        ),
        "lock_100_100": is_hedge_locked_100(long_qty, short_qty),
    }