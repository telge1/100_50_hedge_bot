"""Resolve drawing_id for hedge assign (overlay fallback, reject optimistic ids)."""

from __future__ import annotations

from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_live_drawing_ref_v1 import drawing_id_from_overlay

_OPT_PREFIX = "d-opt-"


def is_optimistic_assign_drawing_id(drawing_id: str | None) -> bool:
    return str(drawing_id or "").startswith(_OPT_PREFIX)


def resolve_assign_drawing_id(
    session: Any,
    *,
    drawing_id: str | None,
    overlay_id: str | None,
) -> str:
    did = str(drawing_id or "").strip()
    if is_optimistic_assign_drawing_id(did):
        raise HlmHedgeValidationError(
            "drawing not persisted yet — wait for horizontal line save before assigning"
        )
    if did and did in session.drawings:
        return did
    oid = str(overlay_id or "").strip()
    if oid:
        cand = drawing_id_from_overlay(oid)
        if cand:
            if is_optimistic_assign_drawing_id(cand):
                raise HlmHedgeValidationError(
                    "drawing not persisted yet — wait for horizontal line save before assigning"
                )
            if cand in session.drawings:
                return cand
    if did:
        raise HlmHedgeValidationError("drawing not found")
    raise HlmHedgeValidationError("drawing_id required")