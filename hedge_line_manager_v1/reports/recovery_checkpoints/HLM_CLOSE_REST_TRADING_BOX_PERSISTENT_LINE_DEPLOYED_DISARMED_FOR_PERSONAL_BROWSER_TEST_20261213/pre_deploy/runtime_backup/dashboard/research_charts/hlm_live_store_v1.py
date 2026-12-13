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


def save_preview(
    doc: dict[str, Any],
    *,
    root: Path | None = None,
    expected_revision: int | None = None,
    allow_unchanged_revision: bool = False,
) -> Path:
    sym = str(doc.get("symbol") or "").upper()
    sid = str(doc.get("live_setup_id") or "")
    if not sym or not sid:
        raise ValueError("symbol and live_setup_id required")
    path = preview_path(sym, sid, root=root)
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    new_rev = int(doc.get("revision") or 0)
    if expected_revision is not None:
        from .hlm_hedge_schema_v1 import HlmHedgeValidationError

        on_disk = load_preview(sym, sid, root=root)
        disk_rev = int((on_disk or {}).get("revision") or 0)
        if disk_rev != int(expected_revision):
            raise HlmHedgeValidationError("stale preview revision on persist")
        if new_rev < disk_rev:
            raise HlmHedgeValidationError("preview revision regressed on persist")
        if new_rev == disk_rev and not allow_unchanged_revision:
            raise HlmHedgeValidationError("preview revision must advance on persist")
    payload = json.dumps(doc, indent=2, sort_keys=False) + "\n"
    tmp = path.with_name(f"{path.name}.{secrets.token_hex(8)}.{os.getpid()}.tmp")
    try:
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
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