"""REAL LIVE session persistence — canonical store (599d08ef parity)."""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from hlm.observability import ComponentId, log_decision

from .atomic_io import atomic_write_json, read_json
from .real_session_runtime_ports import (
    REAL_SESSION_PORT_MISSING_ASSERT_WRITE,
    REAL_SESSION_PORT_MISSING_ENRICH,
    real_session_runtime_ports,
)
from .session_patch import merge_session_doc_patch
from .session_revision import HlmSessionRevisionStaleError, RealSessionPersistError

DATA_SOURCE = "HLM_LIVE_REAL"

_SETUP_LOCKS: dict[str, threading.Lock] = {}
_SETUP_LOCKS_GUARD = threading.Lock()


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_real_exec_dir(default_parent: Path | None = None) -> Path:
    raw = os.environ.get("HLM_LIVE_REAL_EXEC_DATA_DIR", "").strip()
    if raw:
        path = Path(raw).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path
    if default_parent is None:
        raise RuntimeError("real_session_dir_requires_default_parent_or_HLM_LIVE_REAL_EXEC_DATA_DIR")
    path = default_parent / "hlm_live_real_exec_v1"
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
    return read_json(path)


def load_real_session(symbol: str, live_setup_id: str, *, root: Path | None = None) -> dict[str, Any] | None:
    path = session_path(symbol, live_setup_id, root=root)
    doc = _read_session_file(path)
    if doc:
        enrich = real_session_runtime_ports().enrich_session_direction_metadata
        if enrich is None:
            raise RuntimeError(REAL_SESSION_PORT_MISSING_ENRICH)
        enrich(doc)
    return doc


def _prepare_revision(doc: dict[str, Any], previous: dict[str, Any] | None) -> None:
    prev_rev = int((previous or {}).get("state_revision") or 0)
    incoming = doc.get("state_revision")
    if incoming is not None:
        try:
            incoming_rev = int(incoming)
        except (TypeError, ValueError) as exc:
            raise HlmSessionRevisionStaleError("invalid state_revision on session doc") from exc
        if incoming_rev < prev_rev:
            raise HlmSessionRevisionStaleError(
                f"stale session revision {incoming_rev} < on_disk {prev_rev}"
            )
        if incoming_rev == prev_rev:
            doc["state_revision"] = prev_rev + 1
        return
    doc["state_revision"] = prev_rev + 1


def _require_assert_state_write_allowed(path: Path) -> None:
    assert_write = real_session_runtime_ports().assert_hlm_state_write_allowed
    if assert_write is None:
        raise RuntimeError(REAL_SESSION_PORT_MISSING_ASSERT_WRITE)
    assert_write(path)


def _save_real_session_locked(
    doc: dict[str, Any],
    *,
    path: Path,
    previous: dict[str, Any] | None,
) -> Path:
    pre_write_updated_at = previous.get("updated_at") if isinstance(previous, dict) else None
    pre_write_revision = previous.get("state_revision") if isinstance(previous, dict) else None
    _require_assert_state_write_allowed(path)
    _prepare_revision(doc, previous if isinstance(previous, dict) else None)
    dual = real_session_runtime_ports().apply_central_state_snapshot_dual_write
    dual_snap = None
    if dual is not None:
        try:
            dual_snap = dual(doc)
        except Exception:
            dual_snap = None
    doc["updated_at"] = _utc()
    doc["data_source"] = DATA_SOURCE
    atomic_write_json(path, doc)
    trace = real_session_runtime_ports().trace_session_persist
    if trace is not None:
        try:
            trace(
                doc,
                path=path,
                previous=previous if isinstance(previous, dict) else None,
                pre_write_updated_at=pre_write_updated_at,
                pre_write_revision=pre_write_revision,
                central_state_dual_write=dual_snap,
                session_revision_stale_catch_up=False,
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


def _session_generation_matches(doc: dict[str, Any], expected_trade_generation: Any) -> bool:
    if expected_trade_generation is None:
        return True
    disk_gen = doc.get("trade_generation")
    if disk_gen is None:
        return False
    return str(disk_gen) == str(expected_trade_generation)


def persist_real_session_patch(
    symbol: str,
    live_setup_id: str,
    patch: dict[str, Any],
    *,
    root: Path | None = None,
    expected_trade_generation: int | str | None = None,
) -> dict[str, Any]:
    """Serialized read-modify-write for competing production writers."""

    def mutator(doc: dict[str, Any]) -> None:
        if not _session_generation_matches(doc, expected_trade_generation):
            raise RealSessionPersistError("position_authority_trade_generation_mismatch")
        merge_session_doc_patch(doc, patch)

    try:
        return mutate_real_session(symbol, live_setup_id, mutator, root=root)
    except Exception as exc:
        log_decision(
            ComponentId.PERSISTENCE,
            event_name="real_session_persist_failed",
            message="REAL session persist failed",
            decision="block",
            inputs={
                "symbol": symbol.upper(),
                "live_setup_id": live_setup_id,
                "error": str(exc),
            },
        )
        raise


__all__ = [
    "DATA_SOURCE",
    "HlmSessionRevisionStaleError",
    "load_real_session",
    "merge_session_doc_patch",
    "mutate_real_session",
    "persist_real_session_patch",
    "resolve_real_exec_dir",
    "save_real_session",
    "session_path",
]