"""Read/write HLM worker status snapshot (dev user_data only)."""

from __future__ import annotations

import json
import os
import fcntl
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Callable
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_worker_guard_v1 import order_execution_disabled_flag


def worker_data_dir() -> Path:
    base = hlm_dev.resolve_user_data_dir(Path(__file__).resolve().parent / "user_data")
    path = base / "hlm_worker"
    path.mkdir(parents=True, exist_ok=True)
    return path


def status_path() -> Path:
    return worker_data_dir() / "status.json"


def lock_path() -> Path:
    return worker_data_dir() / "hlm_worker.lock"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_status() -> dict[str, Any]:
    return {
        "worker_online": False,
        "pid": None,
        "started_at": None,
        "heartbeat_at": None,
        "order_execution_disabled": order_execution_disabled_flag(),
        "ws": {
            "connected": False,
            "authenticated": False,
            "subscriptions": {
                "execution.fast.linear": False,
                "execution.linear": False,
                "position.linear": False,
                "order.linear": False,
            },
            "last_event_at": None,
            "reconnect_count": 0,
        },
        "streams": {
            "fast_execution": "offline",
            "full_execution": "offline",
            "position": "offline",
            "order": "offline",
        },
        "last_reconciliation_at": None,
        "setup_state": {},
        "accounting_state": {},
        "quarantine_count": 0,
        "verification": {
            "ws_connection": "NOT_STARTED",
            "ws_subscription": "NOT_STARTED",
            "local_event_processing": "NOT_STARTED",
            "live_fill_processing": "LIVE_FILL_PROCESSING_PENDING",
        },
    }




def _read_status_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        out = default_status()
        out["success"] = True
        return out
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = default_status()
    data.setdefault("order_execution_disabled", order_execution_disabled_flag())
    data["success"] = True
    return data


def _deep_merge_status(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge_status(out[k], v)
        else:
            out[k] = v
    return out


def _write_worker_status_under_lock(
    path: Path,
    *,
    patch: dict[str, Any] | None = None,
    patch_builder: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    lock_file = lock_path()
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_file, "a", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        try:
            cur = _read_status_file(path)
            cur.pop("success", None)
            if patch_builder is not None:
                patch = patch_builder(cur)
            assert patch is not None
            merged = _deep_merge_status(cur, patch)
            merged["heartbeat_at"] = patch.get("heartbeat_at") or utc_now()
            merged["order_execution_disabled"] = order_execution_disabled_flag()
            payload = json.dumps(merged, indent=2) + "\n"
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, path)
            return merged
        finally:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


def save_worker_status(patch: dict[str, Any]) -> dict[str, Any]:
    path = status_path()
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    return _write_worker_status_under_lock(path, patch=patch)


def save_worker_status_under_lock(
    patch_builder: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Apply patch_builder to the current on-disk snapshot under the worker file lock."""
    path = status_path()
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    return _write_worker_status_under_lock(path, patch_builder=patch_builder)


def load_worker_status() -> dict[str, Any]:
    path = status_path()
    return _read_status_file(path)
