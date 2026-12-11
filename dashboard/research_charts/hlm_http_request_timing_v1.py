"""HTTP wall-clock spans correlated with entry-amend drag ids.

Clock domains:
- ``marks`` / ``mark()``: server ``time.monotonic()`` seconds since scope start.
  ``to_dict`` scales those to milliseconds.
- ``serialized_setup_lock_wait_ms``: server monotonic duration in milliseconds.
  Not stored in ``marks`` and not scaled again.
"""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

_current: ContextVar["HttpRequestTiming | None"] = ContextVar("hlm_http_request_timing", default=None)


class HttpRequestTiming:
    def __init__(self, *, endpoint: str, correlation_id: str | None = None) -> None:
        self.endpoint = endpoint
        self.correlation_id = correlation_id or uuid.uuid4().hex[:16]
        self._t0 = time.monotonic()
        self.marks: dict[str, float] = {}
        self.serialized_setup_lock_wait_ms: float | None = None

    def mark(self, name: str) -> None:
        """Record a server monotonic offset in seconds."""
        self.marks[name] = time.monotonic() - self._t0

    def note_serialized_setup_lock_wait_ms(self, wait_ms: float) -> None:
        """Server lock-wait duration already in milliseconds."""
        self.serialized_setup_lock_wait_ms = round(float(wait_ms), 2)

    def to_dict(self) -> dict[str, Any]:
        ordered = sorted(self.marks.items(), key=lambda kv: kv[1])
        spans: dict[str, float] = {}
        prev = 0.0
        for name, at in ordered:
            spans[f"span_{name}_ms"] = round((at - prev) * 1000.0, 2) if prev else round(at * 1000.0, 2)
            prev = at
        wall_ms = round((time.monotonic() - self._t0) * 1000.0, 2)
        return {
            "correlation_id": self.correlation_id,
            "endpoint": self.endpoint,
            "marks_ms": {k: round(v * 1000.0, 2) for k, v in self.marks.items()},
            "spans_ms": spans,
            "serialized_setup_lock_wait_ms": self.serialized_setup_lock_wait_ms,
            "wall_ms": wall_ms,
        }


def current_http_timing() -> HttpRequestTiming | None:
    return _current.get()


@contextmanager
def http_request_timing_scope(*, endpoint: str, correlation_id: str | None = None) -> Iterator[HttpRequestTiming]:
    timing = HttpRequestTiming(endpoint=endpoint, correlation_id=correlation_id)
    token = _current.set(timing)
    timing.mark("http_request_receive")
    try:
        yield timing
    finally:
        timing.mark("http_response_complete")
        _current.reset(token)