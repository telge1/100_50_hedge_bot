"""Mandated split of a depth change into window shift and book change.

Total_Change = R(B1, W1) - R(B0, W0)
Window_Shift_Effect = R(B0, W1) - R(B0, W0)
Book_Change_Effect = R(B1, W1) - R(B0, W1)

Tick limits come from the canonical DLR-P2 bound function. Incomplete
coverage stays missing. It is never stored as zero liquidity.
"""

from __future__ import annotations

from fractions import Fraction

from src.dlr_p2.resistance import _bounds

ZONE_EDGES = (
    Fraction(0, 1),
    Fraction(1, 1000),
    Fraction(1, 400),
    Fraction(1, 200),
    Fraction(3, 400),
    Fraction(1, 100),
    Fraction(3, 200),
    Fraction(1, 50),
)


def prepare_side(levels: dict[int, int], *, bid: bool) -> list[tuple[int, int]]:
    ordered = sorted(levels.items(), reverse=bid)
    acc = 0
    out = []
    for price, qty in ordered:
        acc += price * qty
        out.append((price, acc))
    return out


def band_notional(prepared: list[tuple[int, int]], inclusive: int, *, bid: bool) -> int | None:
    """Cumulative notional inside the inclusive tick, or None when the book does not reach it."""
    if not prepared:
        return None
    if bid:
        if prepared[-1][0] > inclusive:
            return None
        total = 0
        for price, prefix in prepared:
            if price >= inclusive:
                total = prefix
            else:
                break
        return total
    if prepared[-1][0] < inclusive:
        return None
    total = 0
    for price, prefix in prepared:
        if price <= inclusive:
            total = prefix
        else:
            break
    return total


def limits(mid_twice: int, distance: Fraction) -> tuple[int, int]:
    ask_inclusive, _ask_reach, bid_inclusive, _bid_reach = _bounds(mid_twice, distance)
    return ask_inclusive, bid_inclusive


def decompose_side(
    old_prepared: list[tuple[int, int]],
    new_prepared: list[tuple[int, int]],
    old_limit: int,
    new_limit: int,
    *,
    bid: bool,
) -> dict:
    r00 = band_notional(old_prepared, old_limit, bid=bid)
    r01 = band_notional(old_prepared, new_limit, bid=bid)
    r11 = band_notional(new_prepared, new_limit, bid=bid)
    r10 = band_notional(new_prepared, old_limit, bid=bid)
    if None in (r00, r01, r11, r10):
        return {"complete": False, "total": None, "window_shift": None, "book_change": None}
    total = r11 - r00
    window = r01 - r00
    book = r11 - r01
    return {
        "complete": True,
        "r_b0_w0": r00,
        "r_b0_w1": r01,
        "r_b1_w1": r11,
        "total": total,
        "window_shift": window,
        "book_change": book,
        "identity_holds": total == window + book,
    }


def zone_notionals(prepared: list[tuple[int, int]], mid_twice: int, *, bid: bool) -> list[int | None]:
    cumulative = []
    complete = True
    for distance in ZONE_EDGES[1:]:
        ask_limit, bid_limit = limits(mid_twice, distance)
        value = band_notional(prepared, bid_limit if bid else ask_limit, bid=bid)
        if value is None:
            complete = False
        cumulative.append(value)
    if not complete:
        return [None] * (len(ZONE_EDGES) - 1)
    zones = []
    previous = 0
    for value in cumulative:
        zones.append(value - previous)
        previous = value
    return zones


def mutually_observed_changes(
    old_levels: dict[int, int],
    new_levels: dict[int, int],
    new_limit: int,
    *,
    bid: bool,
) -> dict:
    """Qty changes only where the price is inside the new band and present in both books."""

    def inside(price: int) -> bool:
        return price >= new_limit if bid else price <= new_limit

    positive = 0
    negative = 0
    unchanged = 0
    newly = 0
    lost = 0
    for price, old_qty in old_levels.items():
        if not inside(price):
            continue
        new_qty = new_levels.get(price)
        if new_qty is None:
            lost += price * old_qty
            continue
        delta = price * (new_qty - old_qty)
        if delta > 0:
            positive += delta
        elif delta < 0:
            negative += delta
        else:
            unchanged += price * old_qty
    for price, new_qty in new_levels.items():
        if price in old_levels or not inside(price):
            continue
        newly += price * new_qty
    return {
        "observed_increase": positive,
        "observed_decrease": negative,
        "unchanged": unchanged,
        "newly_observable": newly,
        "no_longer_observable": lost,
    }
