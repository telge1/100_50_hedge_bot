"""Read/write HLM worker status snapshot (dev user_data only)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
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


def load_worker_status() -> dict[str, Any]:
    path = status_path()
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


def save_worker_status(patch: dict[str, Any]) -> dict[str, Any]:
    path = status_path()
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    cur = load_worker_status()
    cur.pop("success", None)

    def _deep_merge(a: dict, b: dict) -> dict:
        out = dict(a)
        for k, v in b.items():
            if isinstance(v, dict) and isinstance(out.get(k), dict):
                out[k] = _deep_merge(out[k], v)
            else:
                out[k] = v
        return out

    merged = _deep_merge(cur, patch)
    merged["heartbeat_at"] = patch.get("heartbeat_at") or utc_now()
    merged["order_execution_disabled"] = order_execution_disabled_flag()
    path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged