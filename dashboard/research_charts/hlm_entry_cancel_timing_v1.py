"""Monotonic timing for REAL entry limit cancel (UI → terminal confirmation).

Clock domains:
- ``marks`` / ``mark()``: server ``time.monotonic()`` seconds since scope start.
  ``to_dict`` scales those to milliseconds.
- ``setup_lock_wait_ms``: server monotonic duration in milliseconds. Not stored
  in ``marks`` and not scaled again.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

_current: ContextVar["EntryCancelTiming | None"] = ContextVar("hlm_entry_cancel_timing", default=None)


class EntryCancelTiming:
    def __init__(self, *, correlation_id: str | None = None) -> None:
        self.correlation_id = correlation_id
        self._t0 = time.monotonic()
        self.marks: dict[str, float] = {}
        self.rest_writes = 0
        self.setup_lock_wait_ms: float | None = None

    def mark(self, name: str) -> None:
        """Record a server monotonic offset in seconds."""
        self.marks[name] = time.monotonic() - self._t0

    def note_setup_lock_wait_ms(self, wait_ms: float) -> None:
        """Server lock-wait duration already in milliseconds."""
        self.setup_lock_wait_ms = round(float(wait_ms), 2)

    def note_rest_write(self, n: int = 1) -> None:
        self.rest_writes += max(0, int(n))

    def wall_ms(self) -> float:
        return (time.monotonic() - self._t0) * 1000.0

    def to_dict(self) -> dict[str, Any]:
        ordered = sorted(self.marks.items(), key=lambda kv: kv[1])
        spans: dict[str, float] = {}
        prev = 0.0
        for name, at in ordered:
            spans[f"span_{name}_ms"] = round((at - prev) * 1000.0, 2) if prev else round(at * 1000.0, 2)
            prev = at
        return {
            "correlation_id": self.correlation_id,
            "marks_ms": {k: round(v * 1000.0, 2) for k, v in self.marks.items()},
            "spans_ms": spans,
            "setup_lock_wait_ms": self.setup_lock_wait_ms,
            "rest_writes": self.rest_writes,
            "wall_ms": round(self.wall_ms(), 2),
        }


def current_cancel_timing() -> EntryCancelTiming | None:
    return _current.get()


@contextmanager
def entry_cancel_timing_scope(*, correlation_id: str | None = None) -> Iterator[EntryCancelTiming]:
    timing = EntryCancelTiming(correlation_id=correlation_id)
    token = _current.set(timing)
    try:
        yield timing
    finally:
        _current.reset(token)