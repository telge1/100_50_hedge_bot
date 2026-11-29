"""One streaming pass. The book and the split are the canonical P2 and P2B functions."""

from __future__ import annotations

import csv
import gzip
from datetime import datetime, timezone
from fractions import Fraction

import numpy as np

from src.dlr_p2.book import BookStats, ResearchBook
from src.dlr_p2.conventions import DISTANCES, PRICE_SCALE_INT, TAIL_FILL_MS
from src.dlr_p2.parse import iter_archive
from src.dlr_p2.replay import _apply
from src.dlr_p2b.decomposition import (
    band_notional,
    decompose_side,
    limits,
    mutually_observed_changes,
    prepare_side,
)

N = 86_400
ONE = Fraction(1, 100)
DIST_KEYS = tuple(key for key, _dist in DISTANCES)


def rss_kb() -> int:
    with open("/proc/self/status", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return 0


def _usdt(notional: int | None) -> float:
    if notional is None:
        return np.nan
    return notional / PRICE_SCALE_INT


def load_trade_tape(path: str, day0_ms: int, *, gzip_file: bool) -> dict:
    """Second bins plus an ordered price tape. Gaps are recorded, not treated as silence."""
    buy = np.zeros(N)
    sell = np.zeros(N)
    buy_n = np.zeros(N, dtype=np.int32)
    sell_n = np.zeros(N, dtype=np.int32)
    stamps: list[int] = []
    prices: list[float] = []
    sparse: dict[tuple[int, int], float] = {}
    rows = 0
    opener = gzip.open if gzip_file else open
    with opener(path, "rt", newline="") as handle:
        reader = csv.DictReader(handle)
        for rec in reader:
            rows += 1
            if "timestamp" in rec:
                ms = int(float(rec["timestamp"]) * 1000)
                side = rec["side"]
                price = float(rec["price"])
                notional = float(rec["foreignNotional"])
            else:
                stamp = datetime.strptime(rec["ts"], "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=timezone.utc)
                ms = int(stamp.timestamp() * 1000)
                side = rec["side"]
                price = float(rec["price"])
                notional = float(rec["notional"])
            sec = (ms - day0_ms) // 1000
            if 0 <= sec < N:
                if side == "Buy":
                    buy[sec] += notional
                    buy_n[sec] += 1
                elif side == "Sell":
                    sell[sec] += notional
                    sell_n[sec] += 1
                tick = int(round(price * PRICE_SCALE_INT))
                sparse[(sec, tick)] = sparse.get((sec, tick), 0.0) + notional
                stamps.append(ms - day0_ms)
                prices.append(price)
    order = np.argsort(np.asarray(stamps), kind="mergesort")
    stamp_a = np.asarray(stamps, dtype=np.int32)[order]
    price_a = np.asarray(prices, dtype=np.float64)[order]
    gaps = []
    for prev, cur in zip(stamp_a[:-1], stamp_a[1:]):
        if int(cur) - int(prev) > 60_000:
            gaps.append((int(prev), int(cur)))
    return {
        "buy": buy,
        "sell": sell,
        "buy_n": buy_n,
        "sell_n": sell_n,
        "rows": rows,
        "trade_ms": stamp_a,
        "trade_px": price_a,
        "sparse": sparse,
        "gaps": gaps,
    }


def stream_day(zip_path: str, day0_ms: int, abort_kb: int, sparse: dict | None = None) -> dict:
    book_engine = ResearchBook()
    stats = BookStats()
    day1 = day0_ms + N * 1000
    mid = np.full(N, np.nan)
    spread = np.full(N, np.nan)
    resistance = np.full((N, len(DIST_KEYS), 2), np.nan)
    book = np.full((N, 2), np.nan)
    window = np.full((N, 2), np.nan)
    observed_pos = np.full((N, 2), np.nan)
    observed_neg = np.full((N, 2), np.nan)
    valid = np.zeros(N, dtype=bool)
    repl_bid = np.zeros(N, dtype=np.int32)
    repl_ask = np.zeros(N, dtype=np.int32)
    snaps = [None] * (N // 30)
    ring = [None, None, None]
    drops: dict[tuple[int, int], tuple[int, int]] = {}
    examples: list[dict] = []
    mid_ms: list[int] = []
    mid_px: list[float] = []
    last_mid = None
    identity_breaks = 0
    peak = rss_kb()

    def guard() -> None:
        nonlocal peak
        now = rss_kb()
        peak = max(peak, now)
        if now > abort_kb:
            raise MemoryError(f"RSS {now} kB")

    def note_mid(event_ms: int) -> None:
        nonlocal last_mid
        if not book_engine.valid or not book_engine.bids or not book_engine.asks:
            return
        px = (max(book_engine.bids) + min(book_engine.asks)) / 2 / PRICE_SCALE_INT
        if last_mid is not None and px == last_mid:
            return
        last_mid = px
        mid_ms.append(event_ms - day0_ms)
        mid_px.append(px)

    def replenish(idx: int, old: dict, new: dict, mid_twice: int) -> None:
        for side, is_bid, levels_key in ((1, True, "bids"), (0, False, "asks")):
            limit = limits(mid_twice, ONE)[1 if is_bid else 0]
            old_levels = old[levels_key]
            new_levels = new[levels_key]
            finished = []
            for (drop_side, price), (before_qty, drop_idx) in drops.items():
                if drop_side != side:
                    continue
                if idx - drop_idx > 300 or price not in new_levels:
                    finished.append((drop_side, price))
                    continue
                if new_levels[price] * 5 >= before_qty * 4:
                    target = repl_bid if is_bid else repl_ask
                    target[idx] += 1
                    if len(examples) < 4000 or 52_700 <= idx <= 52_980:
                        traded = 0.0
                        if sparse:
                            for sec in range(drop_idx, idx + 1):
                                traded += sparse.get((sec, price), 0.0)
                        examples.append({
                            "complete_idx": idx,
                            "drop_idx": drop_idx,
                            "side": "bid" if is_bid else "ask",
                            "price_tick": price,
                            "before_qty": before_qty,
                            "after_qty": int(new_levels[price]),
                            "seconds": idx - drop_idx,
                            "trade_notional_at_tick": traded,
                        })
                    finished.append((drop_side, price))
            for key in finished:
                drops.pop(key, None)
            for price, old_qty in old_levels.items():
                if is_bid and price < limit:
                    continue
                if not is_bid and price > limit:
                    continue
                new_qty = new_levels.get(price)
                if new_qty is None or old_qty <= 0:
                    continue
                key = (side, price)
                if key in drops:
                    continue
                if new_qty * 2 <= old_qty:
                    drops[(side, price)] = (int(old_qty), idx)

    def remember(idx: int) -> None:
        nonlocal identity_breaks
        if not book_engine.valid or not book_engine.bids or not book_engine.asks:
            ring[idx % 3] = None
            return
        bids = dict(book_engine.bids)
        asks = dict(book_engine.asks)
        mid_twice = max(bids) + min(asks)
        prep_bid = prepare_side(bids, bid=True)
        prep_ask = prepare_side(asks, bid=False)
        snap = {"bids": bids, "asks": asks, "mid_twice": mid_twice, "prep_bid": prep_bid, "prep_ask": prep_ask}
        ring[idx % 3] = snap
        valid[idx] = True
        mid[idx] = mid_twice / 2 / PRICE_SCALE_INT
        spread[idx] = (min(asks) - max(bids)) / PRICE_SCALE_INT
        for dist_i, (_key, dist) in enumerate(DISTANCES):
            ask_lim, bid_lim = limits(mid_twice, dist)
            resistance[idx, dist_i, 0] = _usdt(band_notional(prep_ask, ask_lim, bid=False))
            resistance[idx, dist_i, 1] = _usdt(band_notional(prep_bid, bid_lim, bid=True))
        if idx % 30 == 0:
            snaps[idx // 30] = {
                "mid_twice": mid_twice,
                "bp": np.asarray(list(bids.keys()), dtype=np.int32),
                "bq": np.asarray(list(bids.values()), dtype=np.int32),
                "ap": np.asarray(list(asks.keys()), dtype=np.int32),
                "aq": np.asarray(list(asks.values()), dtype=np.int32),
            }
        if idx < 1 or ring[(idx - 1) % 3] is None:
            return
        old = ring[(idx - 1) % 3]
        ask_lim = limits(mid_twice, ONE)[0]
        bid_lim = limits(mid_twice, ONE)[1]
        old_ask = limits(old["mid_twice"], ONE)[0]
        old_bid = limits(old["mid_twice"], ONE)[1]
        for side, is_bid, old_lim, new_lim in ((1, True, old_bid, bid_lim), (0, False, old_ask, ask_lim)):
            part = decompose_side(
                old["prep_bid"] if is_bid else old["prep_ask"],
                prep_bid if is_bid else prep_ask,
                old_lim,
                new_lim,
                bid=is_bid,
            )
            if part["complete"]:
                if not part["identity_holds"]:
                    identity_breaks += 1
                book[idx, side] = part["book_change"] / PRICE_SCALE_INT
                window[idx, side] = part["window_shift"] / PRICE_SCALE_INT
            observed = mutually_observed_changes(
                old["bids"] if is_bid else old["asks"],
                bids if is_bid else asks,
                new_lim,
                bid=is_bid,
            )
            observed_pos[idx, side] = observed["observed_increase"] / PRICE_SCALE_INT
            observed_neg[idx, side] = observed["observed_decrease"] / PRICE_SCALE_INT
        replenish(idx, old, snap, mid_twice)

    emitted = None
    last_event = None
    n_events = 0
    for event in iter_archive(zip_path):
        n_events += 1
        if n_events % 50000 == 0:
            guard()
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
        _apply(book_engine, event, stats)
        note_mid(event_ms)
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
        "observed_pos": observed_pos,
        "observed_neg": observed_neg,
        "valid": valid,
        "repl_bid": repl_bid,
        "repl_ask": repl_ask,
        "snaps": snaps,
        "examples": examples,
        "mid_ms": np.asarray(mid_ms, dtype=np.int32),
        "mid_px": np.asarray(mid_px, dtype=np.float64),
        "stats": stats,
        "events_seen": n_events,
        "peak_kb": peak,
        "identity_breaks": identity_breaks,
        "valid_seconds": int(valid.sum()),
    }
