"""Bounded queue drop accounting."""

from __future__ import annotations

import threading

_dropped = 0
_lock = threading.Lock()


def record_dropped_events(count: int = 1) -> None:
    global _dropped
    with _lock:
        _dropped += count


def dropped_event_count() -> int:
    with _lock:
        return _dropped


def reset_dropped_event_count() -> None:
    global _dropped
    with _lock:
        _dropped = 0