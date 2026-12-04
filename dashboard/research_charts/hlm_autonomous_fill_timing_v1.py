"""Timing marks for WS-first autonomous fill reconcile (audit JSONL)."""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Iterator

_current: ContextVar["AutonomousFillTiming | None"] = ContextVar("hlm_autonomous_fill_timing", default=None)


@dataclass
class AutonomousFillTiming:
    correlation_id: str
    symbol: str
    live_setup_id: str
    marks_ms: dict[str, float] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)
    wall_utc: dict[str, str] = field(default_factory=dict)
    _t0: float = field(default_factory=time.monotonic)

    def mark(self, name: str) -> None:
        self.marks_ms[name] = round((time.monotonic() - self._t0) * 1000.0, 2)

    def mark_wall(self, name: str) -> None:
        from .hlm_worker_status_v1 import utc_now

        self.wall_utc[name] = utc_now()

    def to_audit_payload(self) -> dict[str, Any]:
        ordered = sorted(self.marks_ms.keys(), key=lambda k: self.marks_ms[k])
        spans: dict[str, float] = {}
        prev = 0.0
        for key in ordered:
            val = self.marks_ms[key]
            spans[f"span_{key}_ms"] = round(val - prev, 2)
            prev = val
        return {
            "correlation_id": self.correlation_id,
            "symbol": self.symbol,
            "live_setup_id": self.live_setup_id,
            "marks_ms": dict(self.marks_ms),
            "spans_ms": spans,
            "wall_utc": dict(self.wall_utc),
            "meta": dict(self.meta),
        }


def current_autonomous_fill_timing() -> AutonomousFillTiming | None:
    return _current.get()


@contextmanager
def autonomous_fill_timing_scope(
    *,
    symbol: str,
    live_setup_id: str,
    correlation_id: str | None = None,
) -> Iterator[AutonomousFillTiming]:
    timing = AutonomousFillTiming(
        correlation_id=correlation_id or f"hlm-auto-fill:{symbol}:{uuid.uuid4().hex[:12]}",
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
    )
    token = _current.set(timing)
    try:
        yield timing
    finally:
        _current.reset(token)