"""One streaming pass over the canonical DLR-P2 book.

The snapshot/delta rules are ResearchBook.apply_snapshot and apply_delta.
The second clock is the same START_OF_SECOND loop as replay_events:
a row at second T sees only events with cts < T.
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import numpy as np

from src.dlr_p2.book import BookStats, ResearchBook
from src.dlr_p2.conventions import PRICE_SCALE_INT, TAIL_FILL_MS
from src.dlr_p2.parse import iter_archive
from src.dlr_p2.replay import _apply
from src.dlr_p2.resistance import resistance_row
from src.dlr_p2b.decomposition import (
    ZONE_EDGES,
    band_notional,
    decompose_side,
    limits,
    mutually_observed_changes,
    prepare_side,
    zone_notionals,
)

N = 86_400
HORIZONS = (1, 5, 10, 30, 60, 300)
ONE = Fraction(1, 100)
TICK_LO = 5_000
TICK_HI = 7_000
N_TICKS = TICK_HI - TICK_LO
LARGE_PATH_USDT = 100_000.0
RING = 301

EVENT_FROM = {
    52_433: "2026-11-27T14:33:53Z",
    52_715: "2026-11-27T14:38:35Z",
    52_981: "2026-11-27T14:43:01Z",
    76_535: "2026-11-27T21:15:35Z",
    76_739: "2026-11-27T21:18:59Z",
    77_245: "2026-11-27T21:27:25Z",
}
EVENING = (76_535, 76_739, 77_245)
REFS = (51_300, 52_200, 52_500, 52_800, 76_500, 76_800, 77_100)
REF_DIST = (Fraction(1, 400), Fraction(1, 200), Fraction(1, 100))
WINDOWS = {
    "crash": (51_300, 54_900),
    "detail": (52_200, 53_100),
    "evening": (76_500, 77_400),
    "evening_wide": (76_440, 77_440),
    "calm": (69_300, 70_200),
}


def rss_kb() -> int:
    with open("/proc/self/status", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return 0


def load_trades(path: Path, day0_ms: int) -> dict:
    buy = np.zeros(N, dtype=np.float64)
    sell = np.zeros(N, dtype=np.float64)
    buy_n = np.zeros(N, dtype=np.int32)
    sell_n = np.zeros(N, dtype=np.int32)
    per_price: dict[tuple, list] = {}
    stamps: list[int] = []
    rows = 0
    detail_names = ("detail", "evening", "calm")
    with path.open(newline="") as handle:
        for rec in csv.DictReader(handle):
            rows += 1
            stamp = datetime.strptime(rec["ts"], "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=timezone.utc)
            ms = int(stamp.timestamp() * 1000)
            stamps.append(ms)
            idx = (ms - day0_ms) // 1000
            if not 0 <= idx < N:
                continue
            notional = float(rec["notional"])
            side = rec["side"]
            if side == "Buy":
                buy[idx] += notional
                buy_n[idx] += 1
            elif side == "Sell":
                sell[idx] += notional
                sell_n[idx] += 1
            price_tick = int(round(float(rec["price"]) * PRICE_SCALE_INT))
            for name, (lo, hi) in WINDOWS.items():
                if name in detail_names and lo <= idx < hi:
                    key = (name, idx, price_tick)
                    slot = per_price.get(key)
                    if slot is None:
                        slot = [0.0, 0.0, 0]
                        per_price[key] = slot
                    if side == "Buy":
                        slot[0] += notional
                        slot[2] += 1
                    elif side == "Sell":
                        slot[1] += notional
                        slot[2] += 1
    stamps.sort()
    gaps = []
    for prev, cur in zip(stamps, stamps[1:]):
        gap = cur - prev
        if gap > 60_000:
            gaps.append({"from_ms": prev, "to_ms": cur, "gap_ms": gap})
    return {
        "buy": buy,
        "sell": sell,
        "buy_n": buy_n,
        "sell_n": sell_n,
        "per_price": per_price,
        "rows": rows,
        "gaps_over_60s": gaps,
    }


def _heat_column(grid: np.ndarray, col: int, bids: dict[int, int], asks: dict[int, int]) -> int:
    overflow = 0
    column = grid[:, col]
    column[:] = np.nan
    if not bids or not asks:
        return 0
    lo = min(bids)
    hi = max(asks)
    a = lo - TICK_LO
    b = hi - TICK_LO
    if a < 0 or b >= N_TICKS:
        overflow += 1
        a = max(0, a)
        b = min(N_TICKS - 1, b)
    column[a : b + 1] = 0.0
    for price, qty in bids.items():
        j = price - TICK_LO
        if 0 <= j < N_TICKS:
            column[j] = (price * qty) / PRICE_SCALE_INT
        else:
            overflow += 1
    for price, qty in asks.items():
        j = price - TICK_LO
        if 0 <= j < N_TICKS:
            column[j] = (price * qty) / PRICE_SCALE_INT
        else:
            overflow += 1
    return overflow


def _zone_index(price: int, mid_twice: int, bid: bool) -> int | None:
    for i in range(len(ZONE_EDGES) - 1):
        far = ZONE_EDGES[i + 1]
        ask_far, bid_far = limits(mid_twice, far)
        if ZONE_EDGES[i] == 0:
            inside = price >= bid_far if bid else price <= ask_far
        else:
            ask_near, bid_near = limits(mid_twice, ZONE_EDGES[i])
            if bid:
                inside = bid_far <= price < bid_near
            else:
                inside = ask_near < price <= ask_far
        if inside:
            return i
    return None


def _level_zones(old: dict[int, int], new: dict[int, int], mid_twice: int, bid: bool) -> tuple[np.ndarray, np.ndarray]:
    pos = np.zeros(7, dtype=np.float64)
    neg = np.zeros(7, dtype=np.float64)
    for price, old_qty in old.items():
        new_qty = new.get(price)
        if new_qty is None:
            continue
        zone = _zone_index(price, mid_twice, bid)
        if zone is None:
            continue
        delta = price * (new_qty - old_qty) / PRICE_SCALE_INT
        if delta > 0:
            pos[zone] += delta
        elif delta < 0:
            neg[zone] += delta
    return pos, neg


def _inside_band(levels: dict[int, int], low: int, high: int) -> float:
    total = 0
    for price, qty in levels.items():
        if low <= price <= high:
            total += price * qty
    return total / PRICE_SCALE_INT


def stream_day(zip_path: Path, day0_ms: int, trades: dict, abort_kb: int) -> dict:
    book = ResearchBook()
    stats = BookStats()
    day1_ms = day0_ms + N * 1000
    peak = rss_kb()
    overflow = 0
    identity_breaks = 0
    first_snapshot = None

    mid = np.full(N, np.nan)
    best_bid = np.full(N, np.nan)
    best_ask = np.full(N, np.nan)
    far_bid = np.full(N, np.nan)
    far_ask = np.full(N, np.nan)
    valid = np.zeros(N, dtype=bool)
    depth_bid = np.full(N, np.nan)
    depth_ask = np.full(N, np.nan)
    win_bid = np.full(N, np.nan)
    win_ask = np.full(N, np.nan)
    book_bid = np.full(N, np.nan)
    book_ask = np.full(N, np.nan)
    total_bid = np.full(N, np.nan)
    total_ask = np.full(N, np.nan)
    pos = np.full((N, 2), np.nan)
    neg = np.full((N, 2), np.nan)
    unchanged = np.full((N, 2), np.nan)
    newly = np.full((N, 2), np.nan)
    lost = np.full((N, 2), np.nan)
    h_win = np.full((N, len(HORIZONS), 2), np.nan)
    h_book = np.full((N, len(HORIZONS), 2), np.nan)
    h_pos = np.full((N, len(HORIZONS), 2), np.nan)
    h_neg = np.full((N, len(HORIZONS), 2), np.nan)
    h_unchanged = np.full((N, len(HORIZONS), 2), np.nan)
    zone_notional = np.full((N, 7, 2), np.nan)
    zone_window = np.full((N, 7, 2), np.nan)
    zone_book = np.full((N, 7, 2), np.nan)
    zone_pos = np.full((N, 7, 2), np.nan)
    zone_neg = np.full((N, 7, 2), np.nan)

    heat_full = np.full((N_TICKS, N // 30), np.nan, dtype=np.float32)
    heat = {
        name: np.full((N_TICKS, hi - lo), np.nan, dtype=np.float32)
        for name, (lo, hi) in WINDOWS.items()
    }
    ring: list[dict | None] = [None] * RING
    large_paths: dict[tuple, np.ndarray] = {}
    hist = np.zeros((2, 5_000), dtype=np.int64)
    persist: dict[tuple, list] = {}
    event_capture: dict[str, dict] = {}
    reappear: dict[tuple, dict] = {}
    frozen: list[dict] = []
    fixed_rows: list[dict] = []

    def guard() -> None:
        nonlocal peak
        now = rss_kb()
        if now > peak:
            peak = now
        if now > abort_kb:
            raise MemoryError(f"RSS {now} kB exceeds {abort_kb} kB")

    def remember(idx: int) -> None:
        nonlocal overflow, first_snapshot
        if not book.valid or not book.bids or not book.asks:
            ring[idx % RING] = None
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
        ring[idx % RING] = snap
        valid[idx] = True
        mid_px = mid_twice / 2 / PRICE_SCALE_INT
        mid[idx] = mid_px
        best_bid[idx] = max(bids) / PRICE_SCALE_INT
        best_ask[idx] = min(asks) / PRICE_SCALE_INT
        far_bid[idx] = min(bids) / PRICE_SCALE_INT
        far_ask[idx] = max(asks) / PRICE_SCALE_INT
        ask_lim, bid_lim = limits(mid_twice, ONE)
        depth_ask[idx] = band_notional(snap["prep_ask"], ask_lim, bid=False) / PRICE_SCALE_INT
        depth_bid[idx] = band_notional(snap["prep_bid"], bid_lim, bid=True) / PRICE_SCALE_INT
        for side_i, prepared, distance_limit, is_bid in (
            (1, snap["prep_bid"], bid_lim, True),
            (0, snap["prep_ask"], ask_lim, False),
        ):
            zones = zone_notionals(prepared, mid_twice, bid=is_bid)
            if zones[0] is None:
                continue
            for z, value in enumerate(zones):
                zone_notional[idx, z, side_i] = value / PRICE_SCALE_INT
        if idx % 30 == 0:
            overflow += _heat_column(heat_full, idx // 30, bids, asks)
            for key, arr in large_paths.items():
                arr[idx // 30] = 0.0
        for name, (lo, hi) in WINDOWS.items():
            if lo <= idx < hi:
                overflow += _heat_column(heat[name], idx - lo, bids, asks)
        for side_i, levels, side_name in ((1, bids, "bid"), (0, asks, "ask")):
            for price, qty in levels.items():
                notional = price * qty / PRICE_SCALE_INT
                bin_id = int(notional // 1_000)
                if bin_id >= hist.shape[1]:
                    bin_id = hist.shape[1] - 1
                hist[side_i, bin_id] += 1
                key = (side_name, price)
                row = persist.get(key)
                dist_bps = abs(price / PRICE_SCALE_INT - mid_px) / mid_px * 10_000
                if row is None:
                    persist[key] = [idx, idx, 1, notional, notional, notional, notional, dist_bps, notional, idx]
                else:
                    row[1] = idx
                    row[2] += 1
                    if notional > row[3]:
                        row[3] = notional
                    if notional < row[4]:
                        row[4] = notional
                    row[6] = notional
                    if dist_bps < row[7]:
                        row[7] = dist_bps
                        row[8] = notional
                        row[9] = idx
                if idx % 30 == 0 and (notional >= LARGE_PATH_USDT or key in large_paths):
                    arr = large_paths.get(key)
                    if arr is None:
                        arr = np.full(N // 30, np.nan, dtype=np.float32)
                        large_paths[key] = arr
                    arr[idx // 30] = notional
        if idx in REFS:
            frozen.append(_freeze(idx, mid_twice, bids, asks))
        _fixed_step(idx, bids, asks, mid_px)
        _events(idx, snap)

    def _freeze(idx: int, mid_twice: int, bids: dict, asks: dict) -> dict:
        bands = []
        for dist in REF_DIST:
            ask_lim, bid_lim = limits(mid_twice, dist)
            bands.append({"distance": str(dist), "bid_limit": bid_lim, "ask_limit": ask_lim})
        return {"idx": idx, "mid_twice": mid_twice, "mid": mid_twice / 2 / PRICE_SCALE_INT, "bands": bands}

    def _fixed_step(idx: int, bids: dict, asks: dict, mid_px: float) -> None:
        if not book.valid:
            return
        best_b = max(bids)
        best_a = min(asks)
        for spec in frozen:
            if not spec["idx"] <= idx < spec["idx"] + 900:
                continue
            for band in spec["bands"]:
                low = band["bid_limit"]
                high = band["ask_limit"]
                if best_a < low:
                    role = "BAND_ABOVE_MARKET"
                elif best_b > high:
                    role = "BAND_BELOW_MARKET"
                else:
                    role = "BAND_AROUND_MARKET"
                if best_a > high:
                    upper_status = "PASSED"
                    upper = None
                elif max(asks) < high:
                    upper_status = "INCOMPLETE"
                    upper = None
                else:
                    upper_status = "OBSERVED"
                    upper = 0.0
                    for price, qty in asks.items():
                        if price <= high:
                            upper += price * qty
                    upper /= PRICE_SCALE_INT
                if best_b < low:
                    lower_status = "PASSED"
                    lower = None
                elif min(bids) > low:
                    lower_status = "INCOMPLETE"
                    lower = None
                else:
                    lower_status = "OBSERVED"
                    lower = 0.0
                    for price, qty in bids.items():
                        if price >= low:
                            lower += price * qty
                    lower /= PRICE_SCALE_INT
                fixed_rows.append(
                    {
                        "ref_idx": spec["idx"],
                        "idx": idx,
                        "distance": band["distance"],
                        "bid_limit": low / PRICE_SCALE_INT,
                        "ask_limit": high / PRICE_SCALE_INT,
                        "mid": mid_px,
                        "role": role,
                        "notional_on_bid": _inside_band(bids, low, high),
                        "notional_on_ask": _inside_band(asks, low, high),
                        "remaining_to_upper": upper,
                        "remaining_to_lower": lower,
                        "upper_status": upper_status,
                        "lower_status": lower_status,
                    }
                )

    def _events(idx: int, snap: dict) -> None:
        src = idx - 1
        if src in EVENT_FROM and ring[src % RING] is not None:
            old = ring[src % RING]
            event_capture[EVENT_FROM[src]] = _event_detail(src, old, snap)
        for (price_side, origin), payload in list(reappear.items()):
            if idx == origin + 60 or idx == origin + 180:
                side, price = price_side
                levels = snap["bids"] if side == "bid" else snap["asks"]
                payload[idx - origin] = None if price not in levels else levels[price] * price / PRICE_SCALE_INT

    def _event_detail(src: int, old: dict, new: dict) -> dict:
        out = {"from_idx": src, "levels": []}
        for side, is_bid in (("bid", True), ("ask", False)):
            old_levels = old["bids"] if is_bid else old["asks"]
            new_levels = new["bids"] if is_bid else new["asks"]
            old_lim = limits(old["mid_twice"], ONE)[1 if is_bid else 0]
            new_lim = limits(new["mid_twice"], ONE)[1 if is_bid else 0]
            part = decompose_side(
                old["prep_bid"] if is_bid else old["prep_ask"],
                new["prep_bid"] if is_bid else new["prep_ask"],
                old_lim,
                new_lim,
                bid=is_bid,
            )
            out[side] = {
                "complete": part["complete"],
                "total": None if not part["complete"] else part["total"] / PRICE_SCALE_INT,
                "window_shift": None if not part["complete"] else part["window_shift"] / PRICE_SCALE_INT,
                "book_change": None if not part["complete"] else part["book_change"] / PRICE_SCALE_INT,
                "old_limit": old_lim / PRICE_SCALE_INT,
                "new_limit": new_lim / PRICE_SCALE_INT,
                "old_mid": old["mid_twice"] / 2 / PRICE_SCALE_INT,
                "new_mid": new["mid_twice"] / 2 / PRICE_SCALE_INT,
            }
            changes = []
            prices = set(old_levels) | set(new_levels)
            for price in prices:
                old_qty = old_levels.get(price)
                new_qty = new_levels.get(price)
                if old_qty is None:
                    kind = "NEWLY_OBSERVABLE"
                    delta = price * new_qty
                elif new_qty is None:
                    kind = "NO_LONGER_OBSERVABLE"
                    delta = -price * old_qty
                elif new_qty == old_qty:
                    kind = "UNCHANGED"
                    delta = 0
                elif new_qty > old_qty:
                    kind = "OBSERVED_INCREASE"
                    delta = price * (new_qty - old_qty)
                else:
                    kind = "OBSERVED_DECREASE"
                    delta = price * (new_qty - old_qty)
                if kind == "UNCHANGED":
                    continue
                dist = abs(price / PRICE_SCALE_INT - out[side]["new_mid"]) / out[side]["new_mid"] * 10_000
                present = 0
                ago = None
                for back in range(1, 61):
                    prev = ring[(src - back) % RING]
                    if prev is None:
                        continue
                    levels = prev["bids"] if is_bid else prev["asks"]
                    if price in levels:
                        present += 1
                        if back == 60:
                            ago = levels[price] * price / PRICE_SCALE_INT
                changes.append(
                    {
                        "side": side,
                        "price": price / PRICE_SCALE_INT,
                        "kind": kind,
                        "notional_change": delta / PRICE_SCALE_INT,
                        "distance_bps": dist,
                        "present_prior_60s": present,
                        "notional_60s_ago": ago,
                    }
                )
            changes.sort(key=lambda item: abs(item["notional_change"]), reverse=True)
            kept = changes[:12]
            out["levels"].extend(kept)
            if src in EVENING:
                for item in kept:
                    if item["side"] == "bid" and item["kind"] in ("OBSERVED_DECREASE", "NO_LONGER_OBSERVABLE"):
                        reappear[(("bid", int(round(item["price"] * PRICE_SCALE_INT))), src)] = {}
        return out

    def decompose_into(idx: int) -> None:
        nonlocal identity_breaks
        new = ring[idx % RING]
        if new is None:
            return
        for h_i, horizon in enumerate(HORIZONS):
            if idx < horizon:
                continue
            old = ring[(idx - horizon) % RING]
            if old is None:
                continue
            for side_i, is_bid in ((1, True), (0, False)):
                old_lim = limits(old["mid_twice"], ONE)[1 if is_bid else 0]
                new_lim = limits(new["mid_twice"], ONE)[1 if is_bid else 0]
                part = decompose_side(
                    old["prep_bid"] if is_bid else old["prep_ask"],
                    new["prep_bid"] if is_bid else new["prep_ask"],
                    old_lim,
                    new_lim,
                    bid=is_bid,
                )
                if not part["complete"] or not part["identity_holds"]:
                    if part["complete"] and not part["identity_holds"]:
                        identity_breaks += 1
                    continue
                h_win[idx, h_i, side_i] = part["window_shift"] / PRICE_SCALE_INT
                h_book[idx, h_i, side_i] = part["book_change"] / PRICE_SCALE_INT
                old_levels = old["bids"] if is_bid else old["asks"]
                new_levels = new["bids"] if is_bid else new["asks"]
                flow = mutually_observed_changes(old_levels, new_levels, new_lim, bid=is_bid)
                h_pos[idx, h_i, side_i] = flow["observed_increase"] / PRICE_SCALE_INT
                h_neg[idx, h_i, side_i] = flow["observed_decrease"] / PRICE_SCALE_INT
                h_unchanged[idx, h_i, side_i] = flow["unchanged"] / PRICE_SCALE_INT
                if horizon == 1:
                    if is_bid:
                        win_bid[idx] = h_win[idx, h_i, side_i]
                        book_bid[idx] = h_book[idx, h_i, side_i]
                        total_bid[idx] = win_bid[idx] + book_bid[idx]
                    else:
                        win_ask[idx] = h_win[idx, h_i, side_i]
                        book_ask[idx] = h_book[idx, h_i, side_i]
                        total_ask[idx] = win_ask[idx] + book_ask[idx]
                    pos[idx, side_i] = h_pos[idx, h_i, side_i]
                    neg[idx, side_i] = h_neg[idx, h_i, side_i]
                    unchanged[idx, side_i] = h_unchanged[idx, h_i, side_i]
                    newly[idx, side_i] = flow["newly_observable"] / PRICE_SCALE_INT
                    lost[idx, side_i] = flow["no_longer_observable"] / PRICE_SCALE_INT
                    old_zones = zone_notionals(old["prep_bid"] if is_bid else old["prep_ask"], old["mid_twice"], bid=is_bid)
                    new_zones = zone_notionals(new["prep_bid"] if is_bid else new["prep_ask"], new["mid_twice"], bid=is_bid)
                    cross = zone_notionals(old["prep_bid"] if is_bid else old["prep_ask"], new["mid_twice"], bid=is_bid)
                    if None not in old_zones and None not in new_zones and None not in cross:
                        zpos, zneg = _level_zones(old_levels, new_levels, new["mid_twice"], is_bid)
                        for z in range(7):
                            zone_window[idx, z, side_i] = (cross[z] - old_zones[z]) / PRICE_SCALE_INT
                            zone_book[idx, z, side_i] = (new_zones[z] - cross[z]) / PRICE_SCALE_INT
                            zone_pos[idx, z, side_i] = zpos[z]
                            zone_neg[idx, z, side_i] = zneg[z]
                    if is_bid and abs((win_bid[idx] + book_bid[idx]) - (part["total"] / PRICE_SCALE_INT)) > 1e-6:
                        identity_breaks += 1

    emitted: int | None = None
    last_event_ms = None
    n_events = 0
    for event in iter_archive(str(zip_path)):
        n_events += 1
        if n_events % 20000 == 0:
            guard()
            if n_events % 100000 == 0:
                print(f"events {n_events} rss_kb {peak}", flush=True)
        event_ms = event["event_ms"]
        if event_ms < day0_ms or event_ms >= day1_ms:
            stats.outside_day += 1
            continue
        sec = event_ms // 1000 * 1000
        if emitted is None:
            cursor = day0_ms
            while cursor < sec:
                remember((cursor - day0_ms) // 1000)
                cursor += 1000
            remember((sec - day0_ms) // 1000)
            emitted = sec
        elif sec > emitted:
            cursor = emitted + 1000
            while cursor <= sec:
                idx = (cursor - day0_ms) // 1000
                remember(idx)
                decompose_into(idx)
                cursor += 1000
            emitted = sec
        _apply(book, event, stats)
        if first_snapshot is None and stats.snapshots_applied == 1 and book.valid:
            first_snapshot = resistance_row(book.bids, book.asks)
        if last_event_ms is not None and event_ms < last_event_ms:
            stats.cts_regression += 1
        last_event_ms = event_ms
    if emitted is not None:
        cursor = emitted + 1000
        if cursor < day1_ms:
            idx = (cursor - day0_ms) // 1000
            remember(idx)
            decompose_into(idx)
            cursor += 1000
        fill = last_event_ms is not None and (day1_ms - last_event_ms) <= TAIL_FILL_MS
        while cursor < day1_ms:
            idx = (cursor - day0_ms) // 1000
            if fill:
                remember(idx)
                decompose_into(idx)
            cursor += 1000
    guard()
    return {
        "mid": mid,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "far_bid": far_bid,
        "far_ask": far_ask,
        "valid": valid,
        "depth_bid": depth_bid,
        "depth_ask": depth_ask,
        "win_bid": win_bid,
        "win_ask": win_ask,
        "book_bid": book_bid,
        "book_ask": book_ask,
        "total_bid": total_bid,
        "total_ask": total_ask,
        "pos": pos,
        "neg": neg,
        "unchanged": unchanged,
        "newly": newly,
        "lost": lost,
        "h_win": h_win,
        "h_book": h_book,
        "h_pos": h_pos,
        "h_neg": h_neg,
        "h_unchanged": h_unchanged,
        "zone_notional": zone_notional,
        "zone_window": zone_window,
        "zone_book": zone_book,
        "zone_pos": zone_pos,
        "zone_neg": zone_neg,
        "heat_full": heat_full,
        "heat": heat,
        "large_paths": large_paths,
        "hist": hist,
        "persist": persist,
        "events": event_capture,
        "reappear": {
            f"{side}:{price}:{origin}": values
            for side, price, origin, values in _reappear_items(reappear)
        },
        "fixed_rows": fixed_rows,
        "frozen": [
            {
                "idx": spec["idx"],
                "mid": spec["mid"],
                "bands": [
                    {
                        "distance": band["distance"],
                        "bid_limit": band["bid_limit"] / PRICE_SCALE_INT,
                        "ask_limit": band["ask_limit"] / PRICE_SCALE_INT,
                    }
                    for band in spec["bands"]
                ],
            }
            for spec in frozen
        ],
        "first_snapshot": first_snapshot,
        "stats": stats,
        "events_seen": n_events,
        "peak_kb": peak,
        "overflow": overflow,
        "identity_breaks": identity_breaks,
        "valid_seconds": int(valid.sum()),
    }


def _reappear_items(reappear: dict):
    for (side_price, origin), values in reappear.items():
        side, price = side_price
        yield side, price, origin, values
