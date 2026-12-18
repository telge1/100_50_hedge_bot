"""Canonical line ref generation (parity with legacy ``new_live_line_ref``)."""

from __future__ import annotations

import secrets


def new_live_line_ref() -> str:
    return f"ll-{secrets.token_hex(6)}"