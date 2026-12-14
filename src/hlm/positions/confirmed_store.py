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


def confirmed_store_set_bundle(key: str, bundle: dict[str, Any], *, ts: float | None = None) -> None:
    with _STORE_LOCK:
        _CONFIRMED_STORE[key] = {"bundle": dict(bundle), "ts": ts if ts is not None else time.time()}


def confirmed_store_clear() -> None:
    with _STORE_LOCK:
        _CONFIRMED_STORE.clear()


def confirmed_store_remove(key: str) -> None:
    with _STORE_LOCK:
        _CONFIRMED_STORE.pop(key, None)