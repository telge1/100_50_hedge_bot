"""Persisted floating hedge manager panel geometry (dev user_data only)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

DEFAULT_STATE = {
    "visible": False,
    "minimized": False,
    "left": 24,
    "top": 120,
    "width": 360,
    "height": 0,
}


def _state_path() -> Path:
    base = hlm_dev.resolve_user_data_dir(
        Path(__file__).resolve().parent / "user_data"
    )
    base.mkdir(parents=True, exist_ok=True)
    return base / "hlm_panel_state.json"


def load_panel_state() -> dict[str, Any]:
    path = _state_path()
    if not path.is_file():
        return dict(DEFAULT_STATE)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULT_STATE)
    if not isinstance(raw, dict):
        return dict(DEFAULT_STATE)
    state = dict(DEFAULT_STATE)
    state.update(raw)
    return state


def save_panel_state(body: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ValueError("panel state must be object")
    cur = load_panel_state()
    for key in ("visible", "minimized", "left", "top", "width", "height"):
        if key in body:
            cur[key] = body[key]
    if "visible" in cur:
        cur["visible"] = bool(cur["visible"])
    if "minimized" in cur:
        cur["minimized"] = bool(cur["minimized"])
    for key in ("left", "top", "width", "height"):
        if key in cur:
            cur[key] = max(0, int(float(cur[key])))
    _state_path().write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return cur