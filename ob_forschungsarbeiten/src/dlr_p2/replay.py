"""Causal one-second replay. Book state is the state known at the start of the second."""

from __future__ import annotations

from .book import BookStats, ResearchBook
from .conventions import (
    DISTANCES,
    EXPECTED_SECONDS,
    PRICE_SCALE_INT,
    STALE_BOOK_MS,
    TAIL_FILL_MS,
    UNSYNCED_TS_CTS_MS,
)
from .resistance import resistance_row


def _blank(sec_ms: int, status: str) -> dict:
    row = {
        "timestamp_ms": sec_ms,
        "book_valid": False,
        "book_age_ms": None,
        "mid_price": None,
        "best_bid": None,
        "best_ask": None,
        "spread_bps": None,
        "bid_levels": 0,
        "ask_levels": 0,
        "bid_span_pct": None,
        "ask_span_pct": None,
        "liquidity_ratio_100": None,
        "liquidity_imbalance_100": None,
        "data_quality_status": status,
    }
    for key, _dist in DISTANCES:
        row[f"resistance_up_{key}"] = None
        row[f"resistance_down_{key}"] = None
        row[f"resistance_up_{key}_reach"] = None
        row[f"resistance_down_{key}_reach"] = None
        row[f"resistance_up_{key}_clear"] = None
        row[f"resistance_down_{key}_clear"] = None
        row[f"cover_ask_{key}"] = False
        row[f"cover_bid_{key}"] = False
    return row


def _row_from_book(sec_ms: int, book: ResearchBook) -> dict:
    if not book.valid:
        status = book.invalid_reason or "MISSING_SNAPSHOT"
        if status not in {"MISSING_SNAPSHOT", "SEQUENCE_GAP", "INVALID_BOOK"}:
            status = "INVALID_BOOK"
        return _blank(sec_ms, status)
    calc = resistance_row(book.bids, book.asks)
    mid = calc["mid_twice"] / 2 / PRICE_SCALE_INT
    best_bid = calc["best_bid_ticks"] / PRICE_SCALE_INT
    best_ask = calc["best_ask_ticks"] / PRICE_SCALE_INT
    spread_bps = (calc["best_ask_ticks"] - calc["best_bid_ticks"]) * 20_000 / calc["mid_twice"]
    ask_span = (calc["ask_far_ticks"] - (calc["mid_twice"] / 2)) / (calc["mid_twice"] / 2) * 100
    bid_span = ((calc["mid_twice"] / 2) - calc["bid_far_ticks"]) / (calc["mid_twice"] / 2) * 100
    age = None if book.last_event_ms is None else sec_ms - book.last_event_ms
    both_010 = calc["ask_010"]["covered"] and calc["bid_010"]["covered"]
    both_200 = calc["ask_200"]["covered"] and calc["bid_200"]["covered"]
    unsynced = book.last_ts_cts_abs_ms is not None and book.last_ts_cts_abs_ms > UNSYNCED_TS_CTS_MS
    if unsynced:
        status = "UNSYNCED_TIMESTAMPS"
    elif age is not None and age > STALE_BOOK_MS:
        status = "STALE_BOOK"
    elif both_200:
        status = "FULL_COVERAGE"
    elif both_010:
        status = "PARTIAL_COVERAGE"
    else:
        status = "OUTSIDE_BOOK_RANGE"
    row = {
        "timestamp_ms": sec_ms,
        "book_valid": True,
        "book_age_ms": age,
        "mid_price": mid,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread_bps": spread_bps,
        "bid_levels": calc["bid_levels"],
        "ask_levels": calc["ask_levels"],
        "bid_span_pct": bid_span,
        "ask_span_pct": ask_span,
        "data_quality_status": status,
    }
    for key, _dist in DISTANCES:
        ask = calc[f"ask_{key}"]
        bid = calc[f"bid_{key}"]
        row[f"resistance_up_{key}"] = ask["a"]
        row[f"resistance_down_{key}"] = bid["a"]
        row[f"resistance_up_{key}_reach"] = ask["b"]
        row[f"resistance_down_{key}_reach"] = bid["b"]
        row[f"resistance_up_{key}_clear"] = ask["c"]
        row[f"resistance_down_{key}_clear"] = bid["c"]
        row[f"cover_ask_{key}"] = ask["covered"]
        row[f"cover_bid_{key}"] = bid["covered"]
    up = row["resistance_up_100"]
    down = row["resistance_down_100"]
    if up is None or down is None or up == 0 or (up + down) == 0:
        row["liquidity_ratio_100"] = None
        row["liquidity_imbalance_100"] = None if up is None or down is None or (up + down) == 0 else (down - up) / (down + up)
        if up == 0 or down == 0:
            row["liquidity_ratio_100"] = None
            if up is not None and down is not None and (up + down) != 0:
                row["liquidity_imbalance_100"] = (down - up) / (down + up)
            else:
                row["liquidity_imbalance_100"] = None
    else:
        row["liquidity_ratio_100"] = down / up
        row["liquidity_imbalance_100"] = (down - up) / (down + up)
    return row


def replay_events(events, day0_ms: int, day1_ms: int, on_event=None) -> tuple[list[dict], dict]:
    book = ResearchBook()
    stats = BookStats()
    rows: list[dict] = []
    emitted_through: int | None = None
    last_event_ms: int | None = None
    first_snapshot_resistance = None
    n_events = 0

    def emit(sec_ms: int) -> None:
        rows.append(_row_from_book(sec_ms, book))

    for event in events:
        n_events += 1
        if on_event is not None and n_events % 20000 == 0:
            on_event(n_events)
        event_ms = event["event_ms"]
        if event_ms < day0_ms or event_ms >= day1_ms:
            stats.outside_day += 1
            continue
        sec = event_ms // 1000 * 1000
        if emitted_through is None:
            s = day0_ms
            while s < sec:
                emit(s)
                s += 1000
            emit(sec)
            emitted_through = sec
        elif sec > emitted_through:
            s = emitted_through + 1000
            while s <= sec:
                emit(s)
                s += 1000
            emitted_through = sec
        _apply(book, event, stats)
        if first_snapshot_resistance is None and stats.snapshots_applied == 1 and book.valid:
            first_snapshot_resistance = resistance_row(book.bids, book.asks)
        if last_event_ms is not None and event_ms < last_event_ms:
            stats.cts_regression += 1
        last_event_ms = event_ms

    if emitted_through is None:
        s = day0_ms
        while s < day1_ms:
            emit(s)
            s += 1000
    else:
        s = emitted_through + 1000
        # The next second is the first bucket whose start includes the last event.
        if s < day1_ms:
            emit(s)
            s += 1000
        fill = last_event_ms is not None and (day1_ms - last_event_ms) <= TAIL_FILL_MS
        while s < day1_ms:
            if fill:
                emit(s)
            else:
                rows.append(_blank(s, "MISSING_SNAPSHOT"))
            s += 1000

    meta = {
        "events_seen": n_events,
        "rows": len(rows),
        "expected_rows": (day1_ms - day0_ms) // 1000,
        "stats": stats,
        "first_snapshot_resistance": first_snapshot_resistance,
        "last_event_ms": last_event_ms,
        "book_state_timing": "START_OF_SECOND",
        "trade_window": "[second_start, next_second)",
        "causal": "Orderbook fields use only events with cts < second start. Trades in the same row are filled during that second.",
    }
    if (day1_ms - day0_ms) // 1000 == EXPECTED_SECONDS and len(rows) != EXPECTED_SECONDS:
        meta["row_count_error"] = len(rows)
    return rows, meta


def _apply(book: ResearchBook, event: dict, stats: BookStats) -> None:
    ts = event.get("ts")
    cts = event.get("cts")
    if cts is None:
        stats.missing_cts += 1
        event_ms = int(ts)
        ts_cts_abs = None
    else:
        event_ms = int(cts)
        ts_cts_abs = abs(int(ts) - int(cts))
        stats.ts_cts_n += 1
        stats.ts_cts_abs_sum_ms += ts_cts_abs
        if ts_cts_abs > stats.ts_cts_abs_max_ms:
            stats.ts_cts_abs_max_ms = ts_cts_abs
        if ts_cts_abs > UNSYNCED_TS_CTS_MS:
            stats.ts_cts_over_2s += 1
    kind = event["type"]
    if kind == "snapshot":
        book.apply_snapshot(event["bids"], event["asks"], event["u"], event["seq"], event_ms, ts_cts_abs, stats)
    elif kind == "delta":
        book.apply_delta(event["bids"], event["asks"], event["u"], event["seq"], event_ms, ts_cts_abs, stats)
    else:
        stats.unknown_type += 1
        book.clear("INVALID_BOOK")
