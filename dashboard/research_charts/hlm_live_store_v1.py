"""HLM LIVE preview persistence — isolated from SIM ledger."""

from __future__ import annotations

import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

PREVIEW_VERSION = 1


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_live_preview_dir(default_parent: Path | None = None) -> Path:
    parent = default_parent or Path(__file__).resolve().parent / "user_data"
    raw = os.environ.get("HLM_LIVE_PREVIEW_DATA_DIR", "").strip()
    if raw:
        path = Path(raw).expanduser().resolve()
    else:
        path = parent / "hlm_live_preview_v1"
    path.mkdir(parents=True, exist_ok=True)
    return path


def live_setup_id_from_hedge(hedge_setup_id: str) -> str:
    base = str(hedge_setup_id or "").strip()
    if not base:
        raise ValueError("hedge_setup_id required")
    if base.endswith("-live"):
        return base
    return f"{base}-live"


def preview_path(symbol: str, live_setup_id: str, *, root: Path | None = None) -> Path:
    root = root or resolve_live_preview_dir()
    sym = symbol.upper().replace("/", "_")
    safe = live_setup_id.replace("/", "_")
    return root / f"{sym}_{safe}_preview.json"


def load_preview(symbol: str, live_setup_id: str, *, root: Path | None = None) -> dict[str, Any] | None:
    path = preview_path(symbol, live_setup_id, root=root)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


_WORKER_PREVIEW_MERGE_KEYS: tuple[str, ...] = (
    "strategy",
    "action_lines",
    "prepared_orders",
    "order_plan",
    "pending_entry",
    "sync_state",
    "readiness",
    "exchange_snapshot_ref",
    "close_rest_offset",
    "chart_line_unified",
    "execution_locked",
    "last_drag_at",
    "last_drag_cr_plan",
)


def save_worker_preview_persist(doc: dict[str, Any], *, root: Path | None = None) -> Path:
    """Worker tick preview persist — never regress disk revision; merge stale in-memory snapshots."""
    sym = str(doc.get("symbol") or "").upper()
    sid = str(doc.get("live_setup_id") or "")
    if not sym or not sid:
        raise ValueError("symbol and live_setup_id required")
    existing = load_preview(sym, sid, root=root)
    if not existing:
        return save_preview(doc, root=root)
    disk_rev = int(existing.get("revision") or 0)
    cand_rev = int(doc.get("revision") or 0)
    disk_pid = str(existing.get("preview_id") or "")
    cand_pid = str(doc.get("preview_id") or "")
    if disk_pid and cand_pid and disk_pid != cand_pid and cand_rev <= disk_rev:
        return preview_path(sym, sid, root=root)
    if cand_rev < disk_rev or cand_rev == disk_rev:
        merged = dict(existing)
        chart_owned_at_equal_rev = cand_rev == disk_rev
        for key in _WORKER_PREVIEW_MERGE_KEYS:
            if chart_owned_at_equal_rev and key in ("action_lines", "order_plan", "chart_line_unified"):
                continue
            if key in doc:
                merged[key] = doc[key]
        merged["revision"] = disk_rev
        if disk_pid:
            merged["preview_id"] = disk_pid
        return save_preview(merged, root=root)
    return save_preview(doc, root=root)


def save_preview(doc: dict[str, Any], *, root: Path | None = None) -> Path:
    sym = str(doc.get("symbol") or "").upper()
    sid = str(doc.get("live_setup_id") or "")
    if not sym or not sid:
        raise ValueError("symbol and live_setup_id required")
    path = preview_path(sym, sid, root=root)
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    try:
        path.write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    except OSError as exc:
        from .hlm_live_chart_sync_obs_v1 import obs_preview_save

        obs_preview_save(
            decision="failed",
            symbol=sym,
            live_setup_id=sid,
            preview_id=str(doc.get("preview_id") or ""),
            preview_revision=int(doc.get("revision") or 0),
            line_count=len(doc.get("action_lines") or []),
            path=str(path),
            reason=str(exc),
        )
        raise
    from .hlm_live_chart_sync_obs_v1 import obs_preview_save

    obs_preview_save(
        decision="ok",
        symbol=sym,
        live_setup_id=sid,
        preview_id=str(doc.get("preview_id") or ""),
        preview_revision=int(doc.get("revision") or 0),
        line_count=len(doc.get("action_lines") or []),
        path=str(path),
    )
    return path


def delete_preview(symbol: str, live_setup_id: str, *, root: Path | None = None) -> bool:
    path = preview_path(symbol, live_setup_id, root=root)
    if not path.is_file():
        return False
    path.unlink()
    return True


def new_preview_id() -> str:
    return f"hlm-prev-{secrets.token_hex(8)}"


def new_live_line_ref() -> str:
    return f"ll-{secrets.token_hex(6)}"


def sim_ledger_path(sim_setup_id: str, symbol: str) -> Path:
    """Read-only path into SIM store for integrity checks (no writes)."""
    root = hlm_dev.resolve_hlm_sim_data_dir(Path(__file__).resolve().parent / "user_data")
    lab = root / "sim_lab"
    return lab / f"{symbol.upper()}_{sim_setup_id}.json"