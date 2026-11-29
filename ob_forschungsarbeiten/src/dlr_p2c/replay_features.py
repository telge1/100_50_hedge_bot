"""Thin feature replay. The book engine is the canonical DLR-P2 ResearchBook."""

from __future__ import annotations

import gzip
from datetime import datetime, timezone
from fractions import Fraction

import numpy as np

from src.dlr_p2.book import BookStats, ResearchBook
from src.dlr_p2.conventions import PRICE_SCALE_INT, TAIL_FILL_MS
from src.dlr_p2.parse import iter_archive
from src.dlr_p2.replay import _apply
from src.dlr_p2b.decomposition import (
    ZONE_EDGES,
    band_notional,
    decompose_side,
    limits,
    prepare_side,
    zone_notionals,
)

N = 86_400
ONE = Fraction(1, 100)
TICK_LO = 5_000
TICK_HI = 7_000
N_TICKS = TICK_HI - TICK_LO
ZONE_INDEX = 2  # 0.25% to 0.50%


def rss_kb() -> int:
    with open("/proc/self/status", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return 0


def load_original_trades(path: str, day0_ms: int) -> dict:
    buy = np.zeros(N)
    sell = np.zeros(N)
    ids = set()
    dup = 0
    rows = 0
    bad = 0
    stamps = []
    with gzip.open(path, "rt") as handle:
        header = handle.readline().strip().split(",")
        idx = {name: pos for pos, name in enumerate(header)}
        for line in handle:
            rows += 1
            parts = line.rstrip("\n").split(",")
            trade_id = parts[idx["trdMatchID"]]
            if trade_id in ids:
                dup += 1
            else:
                ids.add(trade_id)
            ts = float(parts[idx["timestamp"]])
            ms = int(ts * 1000)
            stamps.append(ms)
            price = float(parts[idx["price"]])
            size = float(parts[idx["size"]])
            foreign = float(parts[idx["foreignNotional"]])
            if abs(price * size - foreign) > 0.01:
                bad += 1
            sec = (ms - day0_ms) // 1000
            if not 0 <= sec < N:
                continue
            if parts[idx["side"]] == "Buy":
                buy[sec] += foreign
            elif parts[idx["side"]] == "Sell":
                sell[sec] += foreign
    stamps.sort()
    gaps = []
    for prev, cur in zip(stamps, stamps[1:]):
        if cur - prev > 60_000:
            gaps.append(cur - prev)
    return {"buy": buy, "sell": sell, "rows": rows, "duplicate_ids": dup, "notional_mismatches": bad, "gaps_over_60s": len(gaps), "max_gap_ms": max(gaps) if gaps else 0}


def replay(zip_path: str, day0_ms: int, abort_kb: int, store_heat: bool = True) -> dict:
    book = ResearchBook()
    stats = BookStats()
    day1 = day0_ms + N * 1000
    mid = np.full(N, np.nan)
    best_bid = np.full(N, np.nan)
    best_ask = np.full(N, np.nan)
    spread = np.full(N, np.nan)
    depth_bid = np.full(N, np.nan)
    depth_ask = np.full(N, np.nan)
    book_bid = np.full(N, np.nan)
    book_ask = np.full(N, np.nan)
    win_bid = np.full(N, np.nan)
    win_ask = np.full(N, np.nan)
    zones = np.full((N, 7, 2), np.nan)
    centroid = np.full((N, 2), np.nan)
    centroid_dist = np.full((N, 2), np.nan)
    heat = np.full((N_TICKS, N // 30), np.nan, dtype=np.float32)
    valid = np.zeros(N, dtype=bool)
    ring = [None] * 3
    peak = rss_kb()
    overflow = 0
    identity_breaks = 0

    def guard() -> None:
        nonlocal peak
        now = rss_kb()
        peak = max(peak, now)
        if now > abort_kb:
            raise MemoryError(f"RSS {now} kB")

    def remember(idx: int) -> None:
        nonlocal overflow, identity_breaks
        if not book.valid or not book.bids or not book.asks:
            ring[idx % 3] = None
            return
        bids = dict(book.bids)
        asks = dict(book.asks)
        mid_twice = max(bids) + min(asks)
        snap = {
            "bids": bids,
            "asks": asks,
            "mid_twice": mid_twice,
            "prep_bid": prepare_side(bids, bid=True),
            "prep_ask": prepare_side(asks, bid=False),
        }
        ring[idx % 3] = snap
        valid[idx] = True
        mid_px = mid_twice / 2 / PRICE_SCALE_INT
        mid[idx] = mid_px
        best_bid[idx] = max(bids) / PRICE_SCALE_INT
        best_ask[idx] = min(asks) / PRICE_SCALE_INT
        spread[idx] = best_ask[idx] - best_bid[idx]
        ask_lim, bid_lim = limits(mid_twice, ONE)
        depth_ask[idx] = band_notional(snap["prep_ask"], ask_lim, bid=False) / PRICE_SCALE_INT
        depth_bid[idx] = band_notional(snap["prep_bid"], bid_lim, bid=True) / PRICE_SCALE_INT
        for side_i, prepared, is_bid, levels in (
            (1, snap["prep_bid"], True, bids),
            (0, snap["prep_ask"], False, asks),
        ):
            zone = zone_notionals(prepared, mid_twice, bid=is_bid)
            if zone[0] is None:
                continue
            for z, value in enumerate(zone):
                zones[idx, z, side_i] = value / PRICE_SCALE_INT
            _centroid(idx, side_i, levels, mid_twice, mid_px, is_bid)
        if store_heat and idx % 30 == 0:
            overflow += _heat(heat, idx // 30, bids, asks)
        if idx >= 1 and ring[(idx - 1) % 3] is not None:
            old = ring[(idx - 1) % 3]
            for side_i, is_bid in ((1, True), (0, False)):
                old_lim = limits(old["mid_twice"], ONE)[1 if is_bid else 0]
                new_lim = limits(mid_twice, ONE)[1 if is_bid else 0]
                part = decompose_side(
                    old["prep_bid"] if is_bid else old["prep_ask"],
                    snap["prep_bid"] if is_bid else snap["prep_ask"],
                    old_lim,
                    new_lim,
                    bid=is_bid,
                )
                if not part["complete"]:
                    continue
                if not part["identity_holds"]:
                    identity_breaks += 1
                if is_bid:
                    book_bid[idx] = part["book_change"] / PRICE_SCALE_INT
                    win_bid[idx] = part["window_shift"] / PRICE_SCALE_INT
                else:
                    book_ask[idx] = part["book_change"] / PRICE_SCALE_INT
                    win_ask[idx] = part["window_shift"] / PRICE_SCALE_INT

    def _centroid(idx, side_i, levels, mid_twice, mid_px, is_bid):
        near = ZONE_EDGES[2]
        far = ZONE_EDGES[3]
        ask_far, bid_far = limits(mid_twice, far)
        ask_near, bid_near = limits(mid_twice, near)
        weighted = 0.0
        total = 0.0
        for price, qty in levels.items():
            if is_bid:
                inside = bid_far <= price < bid_near
            else:
                inside = ask_near < price <= ask_far
            if not inside:
                continue
            notional = price * qty / PRICE_SCALE_INT
            weighted += (price / PRICE_SCALE_INT) * notional
            total += notional
        if total > 0:
            centroid[idx, side_i] = weighted / total
            centroid_dist[idx, side_i] = (centroid[idx, side_i] - mid_px) / mid_px * 100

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
        _apply(book, event, stats)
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
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread": spread,
        "depth_bid": depth_bid,
        "depth_ask": depth_ask,
        "book_bid": book_bid,
        "book_ask": book_ask,
        "win_bid": win_bid,
        "win_ask": win_ask,
        "zones": zones,
        "centroid": centroid,
        "centroid_dist": centroid_dist,
        "heat": heat,
        "valid": valid,
        "stats": stats,
        "events_seen": n_events,
        "peak_kb": peak,
        "overflow": overflow,
        "identity_breaks": identity_breaks,
        "valid_seconds": int(valid.sum()),
    }


def _heat(grid, col, bids, asks) -> int:
    column = grid[:, col]
    column[:] = np.nan
    if not bids or not asks:
        return 0
    lo = min(bids)
    hi = max(asks)
    a = max(0, lo - TICK_LO)
    b = min(N_TICKS - 1, hi - TICK_LO)
    overflow = int(lo < TICK_LO or hi >= TICK_HI)
    column[a : b + 1] = 0.0
    for price, qty in list(bids.items()) + list(asks.items()):
        j = price - TICK_LO
        if 0 <= j < N_TICKS:
            column[j] = (price * qty) / PRICE_SCALE_INT
        else:
            overflow += 1
    return overflow


def classify_liquidity(mid: np.ndarray, centroid: np.ndarray, window: int) -> dict:
    """Backward window only. A second is classified from t-window through t."""
    out = {"window_s": window, "bid": {}, "ask": {}}
    for side in (0, 1):
        counts = {"moving": 0, "persistent": 0, "uncertain": 0, "insufficient": 0}
        name = "ask" if side == 0 else "bid"
        for t in range(window, N):
            c0 = centroid[t - window, side]
            c1 = centroid[t, side]
            m0 = mid[t - window]
            m1 = mid[t]
            if not np.isfinite([c0, c1, m0, m1]).all():
                counts["insufficient"] += 1
                continue
            mid_ticks = abs(m1 - m0) / 0.00001
            centroid_ticks = abs(c1 - c0) / 0.00001
            followed = abs((c1 - c0) - (m1 - m0)) / 0.00001
            if mid_ticks <= 5:
                counts["uncertain"] += 1
            elif centroid_ticks <= 3 and mid_ticks > 5:
                counts["persistent"] += 1
            elif followed <= 3:
                counts["moving"] += 1
            else:
                counts["uncertain"] += 1
        out[name] = counts
    out["rule"] = "Persistent: centroid stays within 3 ticks while mid moves more than 5. Moving: centroid follows mid within 3 ticks. Otherwise CLASSIFICATION_UNCERTAIN. No forced label."
    return out
