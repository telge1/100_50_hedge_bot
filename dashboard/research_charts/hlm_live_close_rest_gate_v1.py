"""Automatic Close Rest V1 — execution and native amend gates (default OFF)."""

from __future__ import annotations

import os


def close_rest_execution_enabled() -> bool:
    raw = os.environ.get("HLM_CLOSE_REST_EXECUTION_ENABLED", "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def close_rest_native_amend_enabled() -> bool:
    raw = os.environ.get("HLM_CLOSE_REST_NATIVE_AMEND", "").strip().lower()
    if raw:
        return raw in ("1", "true", "yes", "on")
    return False


CLOSE_REST_AUTO_LINE_REF = "close_rest_auto_v1"
CLOSE_REST_HEDGE_ACTION = "hedge_close_rest"