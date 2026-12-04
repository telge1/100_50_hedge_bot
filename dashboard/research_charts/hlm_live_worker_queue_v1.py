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
    import time

    from .hlm_entry_amend_timing_v1 import current_timing
    from .hlm_http_request_timing_v1 import current_http_timing

    lock = lock_for(symbol, live_setup_id)
    wait_t0 = time.monotonic()
    lock.acquire()
    wait_ms = (time.monotonic() - wait_t0) * 1000.0
    amend_timing = current_timing()
    if amend_timing is not None:
        amend_timing.marks["setup_lock_wait_ms"] = round(wait_ms, 2)
        amend_timing.mark("lock_acquired")
    http_timing = current_http_timing()
    if http_timing is not None:
        http_timing.marks["serialized_setup_lock_wait_ms"] = round(wait_ms, 2)
        http_timing.mark("serialized_setup_lock_acquired")
    try:
        yield
    finally:
        lock.release()