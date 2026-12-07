"""REAL LIVE session persistence (separate from mock exec store)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DATA_SOURCE = "HLM_LIVE_REAL"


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


def load_real_session(symbol: str, live_setup_id: str, *, root: Path | None = None) -> dict[str, Any] | None:
    path = session_path(symbol, live_setup_id, root=root)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_real_session(doc: dict[str, Any], *, root: Path | None = None) -> Path:
    sym = str(doc.get("symbol") or "").upper()
    sid = str(doc.get("live_setup_id") or "")
    path = session_path(sym, sid, root=root)
    previous = load_real_session(sym, sid, root=root)
    pre_write_updated_at = previous.get("updated_at") if isinstance(previous, dict) else None
    pre_write_revision = previous.get("state_revision") if isinstance(previous, dict) else None
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    doc["updated_at"] = _utc()
    doc["data_source"] = DATA_SOURCE
    path.write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    try:
        from .hlm_execution_trace_v1 import trace_session_persist

        trace_session_persist(
            doc,
            path=path,
            previous=previous,
            pre_write_updated_at=pre_write_updated_at,
            pre_write_revision=pre_write_revision,
        )
    except Exception:
        pass
    return path