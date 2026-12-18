"""Canonical in-process confirmed position authority store (single owner)."""

from __future__ import annotations

import threading
import time
from typing import Any

_STORE_LOCK = threading.Lock()
_CONFIRMED_STORE: dict[str, dict[str, Any]] = {}
_NEXT_OBSERVATION_SEQ = 0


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
    """Publish ``bundle`` in-place; returns process-lifetime monotone ``observation_seq``.

    The returned token is bound to this publication only — callers must not reread the store
    to recover identity (concurrent publishers may advance the key afterward).
    """
    global _NEXT_OBSERVATION_SEQ
    with _STORE_LOCK:
        _NEXT_OBSERVATION_SEQ += 1
        seq = _NEXT_OBSERVATION_SEQ
        stamp = ts if ts is not None else time.time()
        bundle["observation_seq"] = seq
        stored = dict(bundle)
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
        # observation_seq counter is intentionally not reset.


def confirmed_store_remove(key: str) -> None:
    with _STORE_LOCK:
        _CONFIRMED_STORE.pop(key, None)