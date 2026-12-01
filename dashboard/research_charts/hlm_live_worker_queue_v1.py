"""Per-setup serialization for LIVE mock worker operations."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()


def _key(symbol: str, live_setup_id: str) -> str:
    return f"{symbol.upper()}:{live_setup_id}"


def lock_for(symbol: str, live_setup_id: str) -> threading.Lock:
    k = _key(symbol, live_setup_id)
    with _guard:
        if k not in _locks:
            _locks[k] = threading.Lock()
        return _locks[k]


@contextmanager
def serialized_setup(symbol: str, live_setup_id: str) -> Iterator[None]:
    lock = lock_for(symbol, live_setup_id)
    lock.acquire()
    try:
        yield
    finally:
        lock.release()