"""One active hedge setup id per symbol (HLM preview)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev


def _registry_path() -> Path:
    base = hlm_dev.resolve_hlm_sim_data_dir(Path(__file__).resolve().parent / "user_data")
    base.mkdir(parents=True, exist_ok=True)
    return base / "hlm_symbol_setups.json"


def _load() -> dict[str, str]:
    path = _registry_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k).upper(): str(v) for k, v in raw.items() if k and v}


def _save(data: dict[str, str]) -> None:
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    path = _registry_path()
    assert_hlm_state_write_allowed(path)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_or_create_setup_id(symbol: str) -> str:
    sym = str(symbol or "").strip().upper()
    if not sym:
        raise ValueError("symbol required")
    data = _load()
    if sym in data and data[sym]:
        return data[sym]
    setup_id = f"hlm-{sym.lower()}-{uuid.uuid4().hex[:8]}"
    data[sym] = setup_id
    _save(data)
    return setup_id


def setup_id_for_symbol(symbol: str) -> str | None:
    sym = str(symbol or "").strip().upper()
    return _load().get(sym)


def registry_snapshot() -> dict[str, Any]:
    return {"symbol_setups": _load()}