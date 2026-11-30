"""Dev-only ledger fixture pointer (filesystem, not HTTP). For isolated browser tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

_FIXTURE_NAME = "hlm_dev_ledger_fixture.json"


def fixture_path() -> Path:
    base = hlm_dev.resolve_user_data_dir(Path("/tmp/hlm_ud_fallback"))
    return base / _FIXTURE_NAME


def load_dev_ledger_fixture(symbol: str) -> dict[str, Any] | None:
    if not hlm_dev.dev_mode_enabled():
        return None
    path = fixture_path()
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if str(raw.get("symbol") or "").upper() != symbol.upper():
        return None
    return raw


def write_dev_ledger_fixture(
    *,
    symbol: str,
    fixture: str,
    step: int | None = None,
) -> Path:
    if not hlm_dev.dev_mode_enabled():
        raise RuntimeError("dev mode required")
    path = fixture_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "symbol": symbol.upper(),
        "fixture": fixture,
    }
    if step is not None:
        payload["step"] = int(step)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def clear_dev_ledger_fixture() -> None:
    if not hlm_dev.dev_mode_enabled():
        return
    path = fixture_path()
    if path.is_file():
        path.unlink()