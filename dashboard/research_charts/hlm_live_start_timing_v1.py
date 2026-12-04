"""Monotonic timing spans for REAL live/start (limit entry create path)."""

from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

_current: ContextVar["LiveStartTiming | None"] = ContextVar("hlm_live_start_timing", default=None)


class LiveStartTiming:
    def __init__(self, *, correlation_id: str | None = None) -> None:
        self.correlation_id = correlation_id
        self._t0 = time.monotonic()
        self.marks: dict[str, float] = {}
        self.rest_reads = 0
        self.rest_writes = 0

    def mark(self, name: str) -> None:
        self.marks[name] = time.monotonic() - self._t0

    def note_rest_read(self, n: int = 1) -> None:
        self.rest_reads += max(0, int(n))

    def note_rest_write(self, n: int = 1) -> None:
        self.rest_writes += max(0, int(n))

    def to_dict(self) -> dict[str, Any]:
        spans: dict[str, float | None] = {}
        prev = 0.0
        ordered = sorted(self.marks.items(), key=lambda kv: kv[1])
        for name, at in ordered:
            spans[f"span_{name}_ms"] = round((at - prev) * 1000.0, 2) if prev else round(at * 1000.0, 2)
            prev = at
        wall_ms = round((time.monotonic() - self._t0) * 1000.0, 2)
        return {
            "correlation_id": self.correlation_id,
            "marks_ms": {k: round(v * 1000.0, 2) for k, v in self.marks.items()},
            "spans_ms": spans,
            "rest_reads": self.rest_reads,
            "rest_writes": self.rest_writes,
            "wall_ms": wall_ms,
        }


def current_start_timing() -> LiveStartTiming | None:
    return _current.get()


@contextmanager
def live_start_timing_scope(*, correlation_id: str | None = None) -> Iterator[LiveStartTiming]:
    timing = LiveStartTiming(correlation_id=correlation_id)
    token = _current.set(timing)
    try:
        yield timing
    finally:
        _current.reset(token)