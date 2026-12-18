"""Persistent exec dedupe + setup recovery (H1/H3 partial, local)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev


def _recovery_dir() -> Path:
    base = hlm_dev.resolve_user_data_dir(Path("/tmp/hlm_unused"))
    path = base / "hlm_recovery"
    path.mkdir(parents=True, exist_ok=True)
    return path


def dedupe_path(setup_id: str) -> Path:
    safe = setup_id.replace("/", "_")
    return _recovery_dir() / f"exec_dedupe_{safe}.json"


class PersistedExecDedupe:
    def __init__(self, setup_id: str) -> None:
        self.setup_id = setup_id
        self.path = dedupe_path(setup_id)
        self._seen: set[str] = set()
        self.load()

    def load(self) -> None:
        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            ids = data.get("exec_ids") or []
            self._seen = {str(x) for x in ids}
        except (json.JSONDecodeError, OSError):
            self._seen = set()

    def save(self) -> None:
        payload = {"setup_id": self.setup_id, "exec_ids": sorted(self._seen)}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def seen(self, exec_id: str) -> bool:
        return str(exec_id or "") in self._seen

    def mark(self, exec_id: str) -> bool:
        eid = str(exec_id or "").strip()
        if not eid or eid in self._seen:
            return False
        self._seen.add(eid)
        return True

    def merge_book_seen(self) -> set[str]:
        return set(self._seen)


def recovery_snapshot(setup_id: str) -> dict[str, Any]:
    store = PersistedExecDedupe(setup_id)
    return {
        "setup_id": setup_id,
        "dedupe_count": len(store._seen),
        "path": str(store.path),
        "order_execution_disabled": True,
    }