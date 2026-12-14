"""Canonical in-process confirmed position authority store (single owner)."""

from __future__ import annotations

import threading
import time
from typing import Any

_STORE_LOCK = threading.Lock()
_CONFIRMED_STORE: dict[str, dict[str, Any]] = {}


def confirmed_store_get(key: str) -> dict[str, Any] | None:
    with _STORE_LOCK:
        entry = _CONFIRMED_STORE.get(key)
        if not isinstance(entry, dict):
            return None
        return dict(entry)


def confirmed_store_get_bundle(key: str) -> dict[str, Any] | None:
    entry = confirmed_store_get(key)
    if not entry:
        return None
    bundle = entry.get("bundle")
    if not isinstance(bundle, dict):
        return None
    return dict(bundle)


def confirmed_store_set_bundle(key: str, bundle: dict[str, Any], *, ts: float | None = None) -> int:
    """Publish bundle; returns monotonic ``observation_seq`` for this scope key."""
    with _STORE_LOCK:
        prev = _CONFIRMED_STORE.get(key)
        prev_seq = int((prev or {}).get("observation_seq") or 0)
        seq = prev_seq + 1
        stamp = ts if ts is not None else time.time()
        stored = dict(bundle)
        stored["observation_seq"] = seq
        _CONFIRMED_STORE[key] = {
            "bundle": stored,
            "ts": stamp,
            "observation_seq": seq,
        }
        return seq


def confirmed_store_invalidate_observation(key: str, observation_seq: int) -> bool:
    """Atomically drop store entry only when it still holds ``observation_seq``."""
    if observation_seq <= 0:
        return False
    with _STORE_LOCK:
        entry = _CONFIRMED_STORE.get(key)
        if not isinstance(entry, dict):
            return False
        cur_seq = int(entry.get("observation_seq") or 0)
        if cur_seq != int(observation_seq):
            return False
        _CONFIRMED_STORE.pop(key, None)
        return True


def confirmed_store_clear() -> None:
    with _STORE_LOCK:
        _CONFIRMED_STORE.clear()


def confirmed_store_remove(key: str) -> None:
    with _STORE_LOCK:
        _CONFIRMED_STORE.pop(key, None)