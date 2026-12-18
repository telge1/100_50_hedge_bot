"""Partial TP native amend — default OFF until exchange compatibility is verified on REAL."""

from __future__ import annotations

import os


def partial_tp_native_amend_enabled() -> bool:
    raw = os.environ.get("HLM_PARTIAL_TP_NATIVE_AMEND", "").strip().lower()
    return raw in ("1", "true", "yes", "on")