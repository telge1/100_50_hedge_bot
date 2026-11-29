"""Secondary candle-only outcome labels (separate semantics from P4 mid)."""

from __future__ import annotations

import numpy as np

from src.dlr_p5a.candles import DayCandles
from src.dlr_p5a.features import close_at, _index_map


def movement_touch(bars: DayCandles, t: int, delay: int, horizon: int, distance: float) -> dict:
    index = _index_map(bars.open_sec())
    start = t + delay
    end = start + horizon
    ref = close_at(bars, index, start)
    if ref is None or ref <= 0:
        return {"movement": None, "direction": "DATA_INCOMPLETE", "ambiguous_same_bar": False}
    upper = ref * (1.0 + distance)
    lower = ref * (1.0 - distance)
    touched_up = False
    touched_down = False
    ambiguous = False
    up_time = None
    down_time = None
    for open_sec in bars.open_sec():
        o = int(open_sec)
        if o + 60 <= start:
            continue
        if o >= end:
            break
        i = index[o]
        hi = float(bars.high[i])
        lo = float(bars.low[i])
        hit_up = hi >= upper
        hit_down = lo <= lower
        if hit_up and hit_down:
            ambiguous = True
        if hit_up and up_time is None:
            up_time = o
        if hit_down and down_time is None:
            down_time = o
        if hit_up:
            touched_up = True
        if hit_down:
            touched_down = True
    if not touched_up and not touched_down:
        return {"movement": 0, "direction": "RANGE_NO_TARGET", "ambiguous_same_bar": ambiguous}
    if ambiguous:
        return {"movement": 1, "direction": "AMBIGUOUS", "ambiguous_same_bar": True}
    if up_time is not None and down_time is not None:
        if up_time < down_time:
            direction = "UP_FIRST"
        elif down_time < up_time:
            direction = "DOWN_FIRST"
        else:
            direction = "AMBIGUOUS"
    elif up_time is not None:
        direction = "UP_FIRST"
    else:
        direction = "DOWN_FIRST"
    return {"movement": 1, "direction": direction, "ambiguous_same_bar": ambiguous}