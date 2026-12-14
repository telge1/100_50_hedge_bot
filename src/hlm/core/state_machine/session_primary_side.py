"""Resolve effective primary side from session/preview-shaped documents."""

from __future__ import annotations

from typing import Any

_DEFAULT_PRIMARY_SIDE = "long"
_VALID_SIDES = frozenset({"long", "short"})


def _normalize_primary_side(raw: Any) -> str:
    if raw is None or str(raw).strip() == "":
        return _DEFAULT_PRIMARY_SIDE
    side = str(raw).strip().lower()
    if side in _VALID_SIDES:
        return side
    return _DEFAULT_PRIMARY_SIDE


def primary_side_from_session_doc(doc: dict[str, Any] | None) -> str:
    """Match legacy ``primary_side_from_preview`` for session derivation inputs."""
    if not doc:
        return _DEFAULT_PRIMARY_SIDE
    raw = doc.get("primary_side")
    if raw is None or str(raw).strip() == "":
        raw = (doc.get("strategy") or {}).get("primary_side")
    if raw is None or str(raw).strip() == "":
        bias = str(doc.get("bias") or "").strip().upper()
        if bias == "LONG":
            return "long"
        if bias == "SHORT":
            return "short"
        return _DEFAULT_PRIMARY_SIDE
    return _normalize_primary_side(raw)