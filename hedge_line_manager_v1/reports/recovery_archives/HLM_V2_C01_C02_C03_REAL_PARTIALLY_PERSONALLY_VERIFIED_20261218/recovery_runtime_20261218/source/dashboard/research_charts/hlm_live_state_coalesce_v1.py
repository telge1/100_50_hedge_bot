"""Prevent overlapping heavy live/real/state reconciles (per symbol+setup)."""

from __future__ import annotations

import threading

_lock = threading.Lock()
_active_full: set[str] = set()


def _key(symbol: str, live_setup_id: str) -> str:
    return f"{symbol.upper()}:{live_setup_id}"


def full_state_inflight(symbol: str, live_setup_id: str) -> bool:
    k = _key(symbol, live_setup_id)
    with _lock:
        return k in _active_full


def begin_full_state(symbol: str, live_setup_id: str) -> bool:
    """Return True if this caller should run full reconcile; False if another is in flight."""
    k = _key(symbol, live_setup_id)
    with _lock:
        if k in _active_full:
            return False
        _active_full.add(k)
        return True


def end_full_state(symbol: str, live_setup_id: str) -> None:
    k = _key(symbol, live_setup_id)
    with _lock:
        _active_full.discard(k)