"""Isolated read-only overlay bundle for manual long-box V1 (DOGE)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

BUNDLE_PATH = Path(__file__).resolve().parent / "user_data/manual_long_box_v1_doge.json"


def load_bundle() -> dict[str, Any] | None:
    if not BUNDLE_PATH.is_file():
        return None
    try:
        return json.loads(BUNDLE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None
