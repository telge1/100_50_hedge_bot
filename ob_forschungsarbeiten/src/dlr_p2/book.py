"""Isolated Bybit snapshot/delta book.

Does not import MutableBook. The production class expects a parsed dict and
treats u as last_u+1. This adapter owns the archive rules used for P2.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BookStats:
    snapshots_applied: int = 0
    deltas_applied: int = 0
    deltas_ignored_while_invalid: int = 0
    duplicate_u: int = 0
    u_plus_one: int = 0
    u_jump: int = 0
    u_rewind: int = 0
    u_one_marker: int = 0
    sequence_gaps: int = 0
    crossed_books: int = 0
    negative_qty: int = 0
    fractional_qty: int = 0
    bad_price: int = 0
    empty_side: int = 0
    unknown_type: int = 0
    outside_day: int = 0
    seq_not_increasing: int = 0
    seq_jump: int = 0
    cts_regression: int = 0
    missing_cts: int = 0
    ts_cts_over_2s: int = 0
    ts_cts_abs_sum_ms: int = 0
    ts_cts_n: int = 0
    ts_cts_abs_max_ms: int = 0


@dataclass
class ResearchBook:
    bids: dict[int, int] = field(default_factory=dict)
    asks: dict[int, int] = field(default_factory=dict)
    valid: bool = False
    invalid_reason: str = "MISSING_SNAPSHOT"
    last_u: int | None = None
    last_seq: int | None = None
    last_event_ms: int | None = None
    last_ts_cts_abs_ms: int | None = None
    saw_snapshot: bool = False

    def clear(self, reason: str) -> None:
        self.bids.clear()
        self.asks.clear()
        self.valid = False
        self.invalid_reason = reason

    def apply_snapshot(self, bids: list[tuple[int, int]], asks: list[tuple[int, int]], u: int, seq: int, event_ms: int, ts_cts_abs: int | None, stats: BookStats) -> None:
        if any(q < 0 for _p, q in bids) or any(q < 0 for _p, q in asks):
            stats.negative_qty += 1
            self.clear("INVALID_BOOK")
            self.last_u = u
            self.last_seq = seq
            return
        self.bids = {p: q for p, q in bids if q > 0}
        self.asks = {p: q for p, q in asks if q > 0}
        self.last_u = u
        self.last_seq = seq
        self.last_event_ms = event_ms
        self.last_ts_cts_abs_ms = ts_cts_abs
        self.saw_snapshot = True
        stats.snapshots_applied += 1
        if not self.bids or not self.asks:
            stats.empty_side += 1
            self.clear("INVALID_BOOK")
            return
        if max(self.bids) >= min(self.asks):
            stats.crossed_books += 1
            self.clear("INVALID_BOOK")
            return
        self.valid = True
        self.invalid_reason = ""

    def apply_delta(self, bids: list[tuple[int, int]], asks: list[tuple[int, int]], u: int, seq: int, event_ms: int, ts_cts_abs: int | None, stats: BookStats) -> None:
        if u == 1:
            stats.u_one_marker += 1
            self.clear("MISSING_SNAPSHOT")
            self.last_u = u
            self.last_seq = seq
            return
        if not self.valid:
            stats.deltas_ignored_while_invalid += 1
            return
        if self.last_u is None:
            self.clear("MISSING_SNAPSHOT")
            stats.deltas_ignored_while_invalid += 1
            return
        if u == self.last_u:
            stats.duplicate_u += 1
            return
        if u < self.last_u:
            stats.u_rewind += 1
            stats.sequence_gaps += 1
            self.clear("SEQUENCE_GAP")
            self.last_u = u
            self.last_seq = seq
            return
        if u != self.last_u + 1:
            stats.u_jump += 1
            stats.sequence_gaps += 1
            self.clear("SEQUENCE_GAP")
            self.last_u = u
            self.last_seq = seq
            return
        if any(q < 0 for _p, q in bids) or any(q < 0 for _p, q in asks):
            stats.negative_qty += 1
            self.clear("INVALID_BOOK")
            return
        stats.u_plus_one += 1
        stats.deltas_applied += 1
        if self.last_seq is not None:
            if seq <= self.last_seq:
                stats.seq_not_increasing += 1
            elif seq > self.last_seq + 1:
                stats.seq_jump += 1
        for price, qty in bids:
            if qty == 0:
                self.bids.pop(price, None)
            elif qty > 0:
                self.bids[price] = qty
        for price, qty in asks:
            if qty == 0:
                self.asks.pop(price, None)
            elif qty > 0:
                self.asks[price] = qty
        self.last_u = u
        self.last_seq = seq
        self.last_event_ms = event_ms
        self.last_ts_cts_abs_ms = ts_cts_abs
        if not self.bids or not self.asks:
            stats.empty_side += 1
            self.clear("INVALID_BOOK")
            return
        if max(self.bids) >= min(self.asks):
            stats.crossed_books += 1
            self.clear("INVALID_BOOK")
            return
