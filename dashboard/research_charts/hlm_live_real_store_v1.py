"""REAL LIVE session persistence (separate from mock exec store)."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

DATA_SOURCE = "HLM_LIVE_REAL"

_SETUP_LOCKS: dict[str, threading.Lock] = {}
_SETUP_LOCKS_GUARD = threading.Lock()


class HlmSessionRevisionStaleError(RuntimeError):
    """Raised when an in-memory session copy is older than the on-disk revision."""


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_real_exec_dir(default_parent: Path | None = None) -> Path:
    parent = default_parent or Path(__file__).resolve().parent / "user_data"
    raw = os.environ.get("HLM_LIVE_REAL_EXEC_DATA_DIR", "").strip()
    path = Path(raw).expanduser().resolve() if raw else parent / "hlm_live_real_exec_v1"
    path.mkdir(parents=True, exist_ok=True)
    return path


def session_path(symbol: str, live_setup_id: str, *, root: Path | None = None) -> Path:
    sym = symbol.upper().replace("/", "_")
    safe = live_setup_id.replace("/", "_")
    return (root or resolve_real_exec_dir()) / f"{sym}_{safe}_real_exec.json"


def _lock_for_path(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _SETUP_LOCKS_GUARD:
        lock = _SETUP_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _SETUP_LOCKS[key] = lock
        return lock


def _read_session_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_real_session(symbol: str, live_setup_id: str, *, root: Path | None = None) -> dict[str, Any] | None:
    path = session_path(symbol, live_setup_id, root=root)
    return _read_session_file(path)


def _revision_strict_enforced() -> bool:
    return os.environ.get("HLM_SESSION_REVISION_STRICT", "").strip() == "1"


def _prepare_revision(doc: dict[str, Any], previous: dict[str, Any] | None) -> bool:
    """Returns True when a stale in-memory revision was caught up (dual-write migration)."""
    prev_rev = int((previous or {}).get("state_revision") or 0)
    incoming = doc.get("state_revision")
    stale_catch_up = False
    if incoming is not None:
        try:
            incoming_rev = int(incoming)
        except (TypeError, ValueError) as exc:
            raise HlmSessionRevisionStaleError("invalid state_revision on session doc") from exc
        if incoming_rev < prev_rev:
            if _revision_strict_enforced():
                raise HlmSessionRevisionStaleError(
                    f"stale session revision {incoming_rev} < on_disk {prev_rev}"
                )
            doc["state_revision"] = prev_rev + 1
            doc["hlm_session_revision_stale_catch_up"] = True
            return True
        if incoming_rev == prev_rev:
            doc["state_revision"] = prev_rev + 1
        return stale_catch_up
    doc["state_revision"] = prev_rev + 1
    return stale_catch_up


def _atomic_write_json(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(doc, indent=2, sort_keys=False) + "\n"
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, path)


def _save_real_session_locked(
    doc: dict[str, Any],
    *,
    path: Path,
    previous: dict[str, Any] | None,
) -> Path:
    pre_write_updated_at = previous.get("updated_at") if isinstance(previous, dict) else None
    pre_write_revision = previous.get("state_revision") if isinstance(previous, dict) else None
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    stale_catch_up = _prepare_revision(doc, previous if isinstance(previous, dict) else None)
    try:
        from .hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write

        dual_snap = apply_central_state_snapshot_dual_write(doc)
    except Exception:
        dual_snap = None
    doc["updated_at"] = _utc()
    doc["data_source"] = DATA_SOURCE
    _atomic_write_json(path, doc)
    try:
        from .hlm_execution_trace_v1 import trace_session_persist

        trace_session_persist(
            doc,
            path=path,
            previous=previous if isinstance(previous, dict) else None,
            pre_write_updated_at=pre_write_updated_at,
            pre_write_revision=pre_write_revision,
            central_state_dual_write=dual_snap,
            session_revision_stale_catch_up=stale_catch_up,
        )
    except Exception:
        pass
    return path


def save_real_session(doc: dict[str, Any], *, root: Path | None = None) -> Path:
    sym = str(doc.get("symbol") or "").upper()
    sid = str(doc.get("live_setup_id") or "")
    path = session_path(sym, sid, root=root)
    lock = _lock_for_path(path)
    with lock:
        previous = _read_session_file(path)
        return _save_real_session_locked(doc, path=path, previous=previous if isinstance(previous, dict) else None)


def mutate_real_session(
    symbol: str,
    live_setup_id: str,
    mutator: Callable[[dict[str, Any]], None],
    *,
    root: Path | None = None,
    base_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    path = session_path(sym, sid, root=root)
    lock = _lock_for_path(path)
    with lock:
        previous = _read_session_file(path)
        if isinstance(previous, dict):
            doc = dict(previous)
        else:
            doc = dict(base_doc or {})
            doc.setdefault("symbol", sym)
            doc.setdefault("live_setup_id", sid)
        mutator(doc)
        _save_real_session_locked(doc, path=path, previous=previous if isinstance(previous, dict) else None)
    return doc