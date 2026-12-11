"""Monotonic timing spans for REAL entry limit amend (drag → confirm).

Clock domains:
- ``marks`` / ``mark()``: server ``time.monotonic()`` seconds since scope start.
  ``to_dict`` scales those to milliseconds in ``marks_ms`` and ``spans_ms``.
- ``setup_lock_wait_ms``: server monotonic duration in milliseconds. Not stored
  in ``marks`` and not scaled again.
- ``frontend_dispatch_client_ms``: client ``performance.now()`` milliseconds
  since page navigation. Not a server duration and not stored in ``marks``.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

_current: ContextVar["EntryAmendTiming | None"] = ContextVar("hlm_entry_amend_timing", default=None)


class EntryAmendTiming:
    def __init__(self, *, drag_id: str | None = None) -> None:
        self.drag_id = drag_id
        self._t0 = time.monotonic()
        self.marks: dict[str, float] = {}
        self.rest_reads = 0
        self.rest_writes = 0
        self._ack_mono: float | None = None
        self._price_confirmed_mono: float | None = None
        self.setup_lock_wait_ms: float | None = None
        self.frontend_dispatch_client_ms: float | None = None

    def mark(self, name: str) -> None:
        """Record a server monotonic offset in seconds."""
        self.marks[name] = time.monotonic() - self._t0

    def note_setup_lock_wait_ms(self, wait_ms: float) -> None:
        """Server lock-wait duration already in milliseconds."""
        self.setup_lock_wait_ms = round(float(wait_ms), 2)

    def note_client_dispatch_mono_ms(self, value: float) -> None:
        """Preserve the client clock value. Do not treat it as a server duration."""
        self.frontend_dispatch_client_ms = float(value)

    def note_ack(self) -> None:
        self._ack_mono = time.monotonic()
        self.mark("amend_ack")

    def note_price_confirmed(self) -> None:
        self._price_confirmed_mono = time.monotonic()
        self.mark("exchange_price_confirmed")

    def note_rest_read(self, n: int = 1) -> None:
        self.rest_reads += max(0, int(n))

    def note_rest_write(self, n: int = 1) -> None:
        self.rest_writes += max(0, int(n))

    def ack_latency_ms(self) -> float | None:
        if self._ack_mono is None:
            return None
        return (self._ack_mono - self._t0) * 1000.0

    def price_confirm_latency_ms(self) -> float | None:
        if self._price_confirmed_mono is None:
            return None
        return (self._price_confirmed_mono - self._t0) * 1000.0

    def to_dict(self) -> dict[str, Any]:
        spans: dict[str, float | None] = {}
        prev = 0.0
        ordered = sorted(self.marks.items(), key=lambda kv: kv[1])
        for name, at in ordered:
            spans[f"span_{name}_ms"] = round((at - prev) * 1000.0, 2) if prev else round(at * 1000.0, 2)
            prev = at
        return {
            "drag_id": self.drag_id,
            "marks_ms": {k: round(v * 1000.0, 2) for k, v in self.marks.items()},
            "spans_ms": spans,
            "setup_lock_wait_ms": self.setup_lock_wait_ms,
            "frontend_dispatch_client_ms": self.frontend_dispatch_client_ms,
            "rest_reads": self.rest_reads,
            "rest_writes": self.rest_writes,
            "ack_latency_ms": round(self.ack_latency_ms(), 2) if self.ack_latency_ms() is not None else None,
            "price_confirm_latency_ms": round(self.price_confirm_latency_ms(), 2)
            if self.price_confirm_latency_ms() is not None
            else None,
        }


def current_timing() -> EntryAmendTiming | None:
    return _current.get()


@contextmanager
def entry_amend_timing_scope(*, drag_id: str | None = None) -> Iterator[EntryAmendTiming]:
    timing = EntryAmendTiming(drag_id=drag_id)
    token = _current.set(timing)
    try:
        yield timing
    finally:
        _current.reset(token)