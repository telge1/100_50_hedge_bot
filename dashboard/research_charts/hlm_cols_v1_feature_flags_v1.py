"""COLS V1 feature flags — default OFF until explicit production enable."""

from __future__ import annotations

import os


def hedge_stop_native_amend_enabled() -> bool:
    raw = os.environ.get("HLM_HEDGE_STOP_NATIVE_AMEND", "").strip().lower()
    return raw in ("1", "true", "yes", "on")