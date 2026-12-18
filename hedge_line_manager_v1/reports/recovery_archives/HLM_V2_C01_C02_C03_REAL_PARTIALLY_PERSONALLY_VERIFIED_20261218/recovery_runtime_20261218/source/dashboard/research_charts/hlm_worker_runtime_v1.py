"""Singleton lock + worker process helpers."""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager

from .hlm_worker_guard_v1 import assert_worker_orders_disabled
from .hlm_worker_status_v1 import lock_path, save_worker_status, utc_now


@contextmanager
def worker_singleton_lock():
    assert_worker_orders_disabled()
    path = lock_path()
    import fcntl

    fh = path.open("w")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise RuntimeError("HLM worker already running (lock held)") from exc
    fh.write(str(os.getpid()))
    fh.flush()
    save_worker_status({"worker_online": True, "pid": os.getpid(), "started_at": utc_now()})
    try:
        yield
    finally:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        fh.close()
        save_worker_status({"worker_online": False, "pid": None})