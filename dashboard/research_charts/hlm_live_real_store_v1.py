"""REAL LIVE session persistence (legacy import path; canonical body in ``hlm.persistence``)."""

from __future__ import annotations

from pathlib import Path

from hlm.persistence.real_session_store import (
    DATA_SOURCE,
    load_real_session as _load_real_session,
    merge_session_doc_patch,
    mutate_real_session,
    persist_real_session_patch,
    resolve_real_exec_dir as _resolve_real_exec_dir,
    save_real_session,
    session_path,
)
from hlm.persistence.session_patch import SESSION_PATCH_UNSET
from hlm.persistence.session_revision import HlmSessionRevisionStaleError, RealSessionPersistError

from .hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports

_wire_persistence_runtime_ports()

_DEFAULT_USER_DATA = Path(__file__).resolve().parent / "user_data"


def resolve_real_exec_dir(default_parent: Path | None = None) -> Path:
    return _resolve_real_exec_dir(default_parent=default_parent or _DEFAULT_USER_DATA)


def load_real_session(symbol: str, live_setup_id: str, *, root: Path | None = None):
    return _load_real_session(symbol, live_setup_id, root=root)


__all__ = [
    "DATA_SOURCE",
    "HlmSessionRevisionStaleError",
    "RealSessionPersistError",
    "SESSION_PATCH_UNSET",
    "load_real_session",
    "merge_session_doc_patch",
    "mutate_real_session",
    "persist_real_session_patch",
    "resolve_real_exec_dir",
    "save_real_session",
    "session_path",
]