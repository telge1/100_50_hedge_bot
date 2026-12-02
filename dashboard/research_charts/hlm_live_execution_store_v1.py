"""Isolated LIVE mock execution persistence (never sim, never production live)."""

from __future__ import annotations

import json
import os
import secrets
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

DATA_SOURCE = "HLM_LIVE_MOCK"


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_mock_exec_dir(default_parent: Path | None = None) -> Path:
    parent = default_parent or Path(__file__).resolve().parent / "user_data"
    raw = os.environ.get("HLM_LIVE_MOCK_EXEC_DATA_DIR", "").strip()
    path = Path(raw).expanduser().resolve() if raw else parent / "hlm_live_mock_exec_v1"
    path.mkdir(parents=True, exist_ok=True)
    return path


def session_path(symbol: str, live_setup_id: str, *, root: Path | None = None) -> Path:
    sym = symbol.upper().replace("/", "_")
    safe = live_setup_id.replace("/", "_")
    return (root or resolve_mock_exec_dir()) / f"{sym}_{safe}_mock_exec.json"


def load_session(symbol: str, live_setup_id: str, *, root: Path | None = None) -> dict[str, Any] | None:
    path = session_path(symbol, live_setup_id, root=root)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_session(doc: dict[str, Any], *, root: Path | None = None) -> Path:
    sym = str(doc.get("symbol") or "").upper()
    sid = str(doc.get("live_setup_id") or "")
    path = session_path(sym, sid, root=root)
    doc["updated_at"] = _utc()
    doc["data_source"] = DATA_SOURCE
    path.write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return path


def purge_mock_sessions_for_symbol(symbol: str, *, root: Path | None = None) -> int:
    """Remove persisted LIVE mock execution books for one symbol (SIM reset only)."""
    sym = str(symbol or "").upper()
    base = root or resolve_mock_exec_dir()
    removed = 0
    for path in base.glob(f"{sym}_*_mock_exec.json"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def new_order_id() -> str:
    return f"mock-ord-{secrets.token_hex(6)}"


def new_exec_id() -> str:
    return f"mock-exec-{secrets.token_hex(8)}"


def dec_sum(vals: list[str | Decimal]) -> Decimal:
    total = Decimal("0")
    for v in vals:
        total += Decimal(str(v))
    return total