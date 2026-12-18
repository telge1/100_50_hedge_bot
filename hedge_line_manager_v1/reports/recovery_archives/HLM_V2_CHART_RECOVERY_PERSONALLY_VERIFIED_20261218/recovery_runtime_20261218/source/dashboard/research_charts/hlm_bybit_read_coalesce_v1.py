"""In-process coalesce + short TTL cache for preview/display Bybit reads only."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, TypeVar

from .hlm_perf_v1 import perf_bybit_inc

T = TypeVar("T")

_PREVIEW_CACHE_TTL_SEC = 2.0

_lock = threading.Lock()
_cache: dict[str, tuple[float, Any]] = {}
_inflight: dict[str, tuple[threading.Event, list[Any]]] = {}


def clear_preview_read_cache() -> None:
    with _lock:
        _cache.clear()


def coalesced_read(key: str, fn: Callable[[], T], *, use_cache: bool = True) -> T:
    """Merge parallel identical reads; optional TTL cache for preview paths."""
    now = time.time()
    if use_cache:
        with _lock:
            hit = _cache.get(key)
            if hit and (now - hit[0]) < _PREVIEW_CACHE_TTL_SEC:
                return hit[1]  # type: ignore[return-value]

    is_leader = False
    event: threading.Event | None = None
    holder: list[Any] | None = None
    with _lock:
        slot = _inflight.get(key)
        if slot is None:
            event = threading.Event()
            holder = [None]
            _inflight[key] = (event, holder)
            is_leader = True
        else:
            event, holder = slot

    if not is_leader:
        event.wait(timeout=30.0)
        with _lock:
            hit = _cache.get(key)
            if hit:
                return hit[1]  # type: ignore[return-value]
        if holder and holder[0] is not None:
            return holder[0]  # type: ignore[return-value]
        return fn()

    err: Exception | None = None
    result: T | None = None
    try:
        perf_bybit_inc(kind="rest", endpoint=key.split(":", 1)[0])
        result = fn()
        with _lock:
            if use_cache and result is not None:
                _cache[key] = (time.time(), result)
            if holder is not None:
                holder[0] = result
        return result
    except Exception as exc:
        err = exc
        raise
    finally:
        if event is not None:
            event.set()
        with _lock:
            if _inflight.get(key) is not None and is_leader:
                _inflight.pop(key, None)
        if err is not None:
            pass