"""Static visible resistance. Three quantities, not interchangeable.

A. Visible quote notional on levels inside the inclusive tick boundary.
B. Notional to first print at or through the reach tick: everything strictly
   before that tick, plus one minimum quantity at the first visible level
   at or beyond it.
C. Same walk, but the entire first reach level is included.

A is null when the furthest visible level does not reach the inclusive
boundary. That is missing coverage, not zero liquidity.
"""

from __future__ import annotations

from fractions import Fraction

from .conventions import DISTANCES, PRICE_SCALE_INT, QTY_STEP


def _bounds(mid_twice: int, distance: Fraction) -> tuple[int, int, int, int]:
    den = distance.denominator
    num = distance.numerator
    den2 = 2 * den
    upper_num = mid_twice * (den + num)
    lower_num = mid_twice * (den - num)
    ask_inclusive = upper_num // den2
    ask_reach = (upper_num + den2 - 1) // den2
    bid_inclusive = (lower_num + den2 - 1) // den2
    bid_reach = lower_num // den2
    return ask_inclusive, ask_reach, bid_inclusive, bid_reach


def _usdt(notional_ticks: int) -> float:
    return notional_ticks / PRICE_SCALE_INT


def side_resistance(levels_asc: list[tuple[int, int]], inclusive: int, reach: int, *, bid: bool) -> dict:
    """levels_asc is low to high for asks. For bids pass high to low and set bid=True.

    Comparison direction:
    asks inside: price <= inclusive
    bids inside: price >= inclusive
    """
    if not levels_asc:
        return {"covered": False, "a": None, "b": None, "c": None}
    inside = 0
    covered_a = False
    if bid:
        ordered = levels_asc  # already best (high) to low
        if ordered and ordered[-1][0] <= inclusive:
            covered_a = True
        for price, qty in ordered:
            if price >= inclusive:
                inside += price * qty
    else:
        ordered = levels_asc
        if ordered and ordered[-1][0] >= inclusive:
            covered_a = True
        for price, qty in ordered:
            if price <= inclusive:
                inside += price * qty
    if not covered_a:
        return {"covered": False, "a": None, "b": None, "c": None}

    before = 0
    reach_level = None
    if bid:
        for price, qty in ordered:
            if price > reach:
                before += price * qty
            else:
                reach_level = (price, qty)
                break
    else:
        for price, qty in ordered:
            if price < reach:
                before += price * qty
            else:
                reach_level = (price, qty)
                break
    if reach_level is None:
        return {"covered": True, "a": _usdt(inside), "b": None, "c": None}
    price, qty = reach_level
    step = min(QTY_STEP, qty)
    return {
        "covered": True,
        "a": _usdt(inside),
        "b": _usdt(before + price * step),
        "c": _usdt(before + price * qty),
    }


def resistance_row(bids: dict[int, int], asks: dict[int, int]) -> dict:
    best_bid = max(bids)
    best_ask = min(asks)
    mid_twice = best_bid + best_ask
    asks_asc = sorted(asks.items())
    bids_desc = sorted(bids.items(), reverse=True)
    out = {
        "best_bid_ticks": best_bid,
        "best_ask_ticks": best_ask,
        "mid_twice": mid_twice,
        "bid_levels": len(bids),
        "ask_levels": len(asks),
        "bid_far_ticks": bids_desc[-1][0],
        "ask_far_ticks": asks_asc[-1][0],
    }
    for key, dist in DISTANCES:
        ask_inc, ask_reach, bid_inc, bid_reach = _bounds(mid_twice, dist)
        ask = side_resistance(asks_asc, ask_inc, ask_reach, bid=False)
        bid = side_resistance(bids_desc, bid_inc, bid_reach, bid=True)
        out[f"ask_{key}"] = ask
        out[f"bid_{key}"] = bid
    return out
