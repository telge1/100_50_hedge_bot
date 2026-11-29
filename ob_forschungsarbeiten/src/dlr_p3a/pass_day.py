"""One streaming pass. Book and split stay the canonical P2 and P2B functions."""

from __future__ import annotations

from fractions import Fraction

import numpy as np

from src.dlr_p2.book import BookStats, ResearchBook
from src.dlr_p2.conventions import DISTANCES, PRICE_SCALE_INT, TAIL_FILL_MS
from src.dlr_p2.parse import iter_archive
from src.dlr_p2.replay import _apply
from src.dlr_p2b.decomposition import band_notional, decompose_side, limits, prepare_side

N = 86_400
ONE = Fraction(1, 100)


def rss_kb() -> int:
    with open("/proc/self/status", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return 0


def stream(zip_path: str, day0_ms: int, abort_kb: int) -> dict:
    engine = ResearchBook()
    stats = BookStats()
    day1 = day0_ms + N * 1000
    n_dist = len(DISTANCES)
    mid = np.full(N, np.nan)
    spread = np.full(N, np.nan)
    resistance = np.full((N, n_dist, 2), np.nan, dtype=np.float64)
    book = np.full((N, n_dist, 2), np.nan, dtype=np.float64)
    window = np.full((N, n_dist, 2), np.nan, dtype=np.float64)
    valid = np.zeros(N, dtype=bool)
    repl_count = np.zeros((N, 2), dtype=np.int32)
    repl_notional = np.zeros((N, 2), dtype=np.float64)
    repl_time = np.zeros((N, 2), dtype=np.float64)
    ring = [None, None, None]
    drops: dict[tuple[int, int], tuple[int, int]] = {}
    ev_ms: list[int] = []
    ev_u: list[int] = []
    ev_seq: list[int] = []
    ev_mid: list[float] = []
    last_mid = None
    identity_breaks = 0
    peak = rss_kb()

    def guard() -> None:
        nonlocal peak
        now = rss_kb()
        peak = max(peak, now)
        if now > abort_kb:
            raise MemoryError(f"RSS {now} kB")

    def note(event: dict) -> None:
        nonlocal last_mid
        if not engine.valid or not engine.bids or not engine.asks:
            return
        px = (max(engine.bids) + min(engine.asks)) / 2 / PRICE_SCALE_INT
        if last_mid is not None and px == last_mid:
            return
        last_mid = px
        ev_ms.append(int(event["event_ms"]) - day0_ms)
        ev_u.append(int(event["u"]))
        ev_seq.append(int(event["seq"]))
        ev_mid.append(px)

    def replenish(idx: int, old: dict, new: dict, mid_twice: int) -> None:
        bid_lim = limits(mid_twice, ONE)[1]
        ask_lim = limits(mid_twice, ONE)[0]
        for side, is_bid, key, limit in ((1, True, "bids", bid_lim), (0, False, "asks", ask_lim)):
            old_levels = old[key]
            new_levels = new[key]
            done = []
            for (drop_side, price), (before_qty, drop_idx) in drops.items():
                if drop_side != side:
                    continue
                if idx - drop_idx > 300 or price not in new_levels:
                    done.append((drop_side, price))
                    continue
                if new_levels[price] * 5 >= before_qty * 4:
                    added = new_levels[price] * price / PRICE_SCALE_INT
                    repl_count[idx, side] += 1
                    repl_notional[idx, side] += added
                    repl_time[idx, side] += idx - drop_idx
                    done.append((drop_side, price))
            for item in done:
                drops.pop(item, None)
            for price, old_qty in old_levels.items():
                if is_bid and price < limit:
                    continue
                if not is_bid and price > limit:
                    continue
                new_qty = new_levels.get(price)
                if new_qty is None or old_qty <= 0 or (side, price) in drops:
                    continue
                if new_qty * 2 <= old_qty:
                    drops[(side, price)] = (int(old_qty), idx)

    def remember(idx: int) -> None:
        nonlocal identity_breaks
        if not engine.valid or not engine.bids or not engine.asks:
            ring[idx % 3] = None
            return
        bids = dict(engine.bids)
        asks = dict(engine.asks)
        mid_twice = max(bids) + min(asks)
        prep_bid = prepare_side(bids, bid=True)
        prep_ask = prepare_side(asks, bid=False)
        snap = {"bids": bids, "asks": asks, "mid_twice": mid_twice, "prep_bid": prep_bid, "prep_ask": prep_ask}
        ring[idx % 3] = snap
        valid[idx] = True
        mid_px = mid_twice / 2 / PRICE_SCALE_INT
        mid[idx] = mid_px
        spread[idx] = (min(asks) - max(bids)) / PRICE_SCALE_INT
        for dist_i, (_key, dist) in enumerate(DISTANCES):
            ask_lim, bid_lim = limits(mid_twice, dist)
            ask_n = band_notional(prep_ask, ask_lim, bid=False)
            bid_n = band_notional(prep_bid, bid_lim, bid=True)
            resistance[idx, dist_i, 0] = np.nan if ask_n is None else ask_n / PRICE_SCALE_INT
            resistance[idx, dist_i, 1] = np.nan if bid_n is None else bid_n / PRICE_SCALE_INT
        if idx < 1 or ring[(idx - 1) % 3] is None:
            return
        old = ring[(idx - 1) % 3]
        for dist_i, (_key, dist) in enumerate(DISTANCES):
            for side, is_bid in ((1, True), (0, False)):
                old_lim = limits(old["mid_twice"], dist)[1 if is_bid else 0]
                new_lim = limits(mid_twice, dist)[1 if is_bid else 0]
                part = decompose_side(
                    old["prep_bid"] if is_bid else old["prep_ask"],
                    prep_bid if is_bid else prep_ask,
                    old_lim,
                    new_lim,
                    bid=is_bid,
                )
                if not part["complete"]:
                    continue
                if not part["identity_holds"]:
                    identity_breaks += 1
                book[idx, dist_i, side] = part["book_change"] / PRICE_SCALE_INT
                window[idx, dist_i, side] = part["window_shift"] / PRICE_SCALE_INT
        replenish(idx, old, snap, mid_twice)

    emitted = None
    last_event = None
    n_events = 0
    for event in iter_archive(zip_path):
        n_events += 1
        if n_events % 50000 == 0:
            guard()
            print(f"events {n_events} rss {peak}", flush=True)
        event_ms = event["event_ms"]
        if event_ms < day0_ms or event_ms >= day1:
            stats.outside_day += 1
            continue
        sec = event_ms // 1000 * 1000
        if emitted is None:
            cursor = day0_ms
            while cursor <= sec:
                remember((cursor - day0_ms) // 1000)
                cursor += 1000
            emitted = sec
        elif sec > emitted:
            cursor = emitted + 1000
            while cursor <= sec:
                remember((cursor - day0_ms) // 1000)
                cursor += 1000
            emitted = sec
        _apply(engine, event, stats)
        note(event)
        if last_event is not None and event_ms < last_event:
            stats.cts_regression += 1
        last_event = event_ms
    if emitted is not None:
        cursor = emitted + 1000
        fill = last_event is not None and (day1 - last_event) <= TAIL_FILL_MS
        while cursor < day1:
            if fill or cursor == emitted + 1000:
                remember((cursor - day0_ms) // 1000)
            cursor += 1000
    guard()
    return {
        "mid": mid,
        "spread": spread,
        "resistance": resistance,
        "book": book,
        "window": window,
        "valid": valid,
        "repl_count": repl_count,
        "repl_notional": repl_notional,
        "repl_time": repl_time,
        "event_ms": np.asarray(ev_ms, dtype=np.int32),
        "event_u": np.asarray(ev_u, dtype=np.int64),
        "event_seq": np.asarray(ev_seq, dtype=np.int64),
        "event_mid": np.asarray(ev_mid, dtype=np.float64),
        "stats": stats,
        "events_seen": n_events,
        "peak_kb": peak,
        "identity_breaks": identity_breaks,
        "valid_seconds": int(valid.sum()),
    }
