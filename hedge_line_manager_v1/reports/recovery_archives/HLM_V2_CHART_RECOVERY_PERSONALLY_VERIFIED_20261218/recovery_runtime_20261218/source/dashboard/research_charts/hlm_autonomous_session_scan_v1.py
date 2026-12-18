"""Scan persisted REAL exec sessions owned by HLM (pending or active)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

from .hlm_live_pending_entry_v1 import hlm_symbol_session_owned, pending_entry_session_active
from .hlm_live_real_store_v1 import resolve_real_exec_dir


def _parse_session_path(path: Path) -> tuple[str, str] | None:
    name = path.name
    if not name.endswith("_real_exec.json"):
        return None
    stem = name[: -len("_real_exec.json")]
    if "_" not in stem:
        return None
    sym, sid = stem.split("_", 1)
    return sym.upper(), sid


def load_session_doc(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def iter_owned_real_sessions(*, root: Path | None = None) -> Iterator[tuple[str, str, dict[str, Any]]]:
    exec_dir = root or resolve_real_exec_dir()
    if not exec_dir.is_dir():
        return
    for path in sorted(exec_dir.glob("*_real_exec.json")):
        parsed = _parse_session_path(path)
        if not parsed:
            continue
        sym, sid = parsed
        doc = load_session_doc(path)
        if not doc or not hlm_symbol_session_owned(doc):
            continue
        doc.setdefault("symbol", sym)
        doc.setdefault("live_setup_id", sid)
        yield sym, sid, doc


def count_owned_sessions(*, root: Path | None = None) -> dict[str, int]:
    pending = active = 0
    for _sym, _sid, doc in iter_owned_real_sessions(root=root):
        if doc.get("real_session_active"):
            active += 1
        elif pending_entry_session_active(doc):
            pending += 1
    return {"pending_sessions": pending, "active_sessions": active}