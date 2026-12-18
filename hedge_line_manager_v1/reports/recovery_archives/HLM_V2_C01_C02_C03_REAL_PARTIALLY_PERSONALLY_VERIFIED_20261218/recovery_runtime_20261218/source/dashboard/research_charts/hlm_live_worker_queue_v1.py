"""Per-setup serialization for LIVE mock worker operations."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Iterator

_locks: dict[str, threading.RLock] = {}
_guard = threading.Lock()


def _key(symbol: str, live_setup_id: str) -> str:
    return f"{symbol.upper()}:{live_setup_id}"


def lock_for(symbol: str, live_setup_id: str) -> threading.RLock:
    k = _key(symbol, live_setup_id)
    with _guard:
        if k not in _locks:
            _locks[k] = threading.RLock()
        return _locks[k]


@contextmanager
def serialized_setup(
    symbol: str,
    live_setup_id: str,
    *,
    blocking: bool = True,
    amend_request_id: int | None = None,
    lock_hold: Any = None,
) -> Iterator[bool]:
    """Serialize per-setup mutations. Interactive paths use blocking=True (default).

    ``amend_request_id`` selects the personal-amend handoff. ``lock_hold`` lets a
    periodic tick release and re-acquire the same ownership once. Other callers
    keep a single acquire and a matching release.
    """
    import time

    from .hlm_entry_amend_timing_v1 import current_timing
    from .hlm_entry_cancel_timing_v1 import current_cancel_timing
    from .hlm_http_request_timing_v1 import current_http_timing
    from .hlm_setup_cooperative_yield_v1 import (
        AmendRequestBlocked,
        acquire_personal_amend_lock,
        amend_blocked_reason,
        notify_setup_waiters,
    )

    lock = lock_for(symbol, live_setup_id)
    wait_t0 = time.monotonic()
    if amend_request_id is not None:
        acquired = acquire_personal_amend_lock(lock, symbol, live_setup_id, int(amend_request_id))
        if not acquired:
            raise AmendRequestBlocked(amend_blocked_reason(symbol, live_setup_id, int(amend_request_id)))
    else:
        acquired = lock.acquire(blocking=blocking)
    if acquired and lock_hold is not None:
        lock_hold.held = True
    wait_ms = (time.monotonic() - wait_t0) * 1000.0 if acquired else 0.0
    amend_timing = current_timing()
    if amend_timing is not None and acquired:
        amend_timing.note_setup_lock_wait_ms(wait_ms)
        amend_timing.mark("lock_acquired")
    cancel_timing = current_cancel_timing()
    if cancel_timing is not None and acquired:
        cancel_timing.note_setup_lock_wait_ms(wait_ms)
        cancel_timing.mark("lock_acquired")
    http_timing = current_http_timing()
    if http_timing is not None and acquired:
        http_timing.note_serialized_setup_lock_wait_ms(wait_ms)
        http_timing.mark("serialized_setup_lock_acquired")
    try:
        yield bool(acquired)
    finally:
        if lock_hold is not None:
            if lock_hold.held:
                lock.release()
                lock_hold.held = False
                notify_setup_waiters(symbol, live_setup_id)
        elif acquired:
            lock.release()
            notify_setup_waiters(symbol, live_setup_id)