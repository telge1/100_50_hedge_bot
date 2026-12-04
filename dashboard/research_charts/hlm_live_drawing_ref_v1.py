"""SIM drawing ↔ LIVE preview line refs (server-side, SIM drawings unchanged)."""

from __future__ import annotations

from typing import Any

from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER, is_hlm_sim_metadata
from .hlm_hedge_schema_v1 import HlmHedgeValidationError, is_hedge_hline_metadata


HLM_LIVE_PREVIEW_OWNERSHIP = "HLM_LIVE_PREVIEW"


def assert_sim_source_drawing(session: Any, *, drawing_id: str, symbol: str) -> dict[str, Any]:
    drawing = session.drawings.get_drawing(drawing_id)
    if drawing is None:
        raise HlmHedgeValidationError("unknown drawing_id")
    if str(drawing.symbol or "").upper() != symbol.upper():
        raise HlmHedgeValidationError("symbol mismatch on drawing")
    meta = dict(drawing.metadata or {})
    if not is_hedge_hline_metadata(meta):
        raise HlmHedgeValidationError("drawing is not a hedge action hline")
    if not is_hlm_sim_metadata(meta):
        raise HlmHedgeValidationError("drawing must remain HLM_SIM owned")
    owner = str(meta.get("owner") or "")
    if owner and owner != HLM_SIM_OWNER:
        raise HlmHedgeValidationError("invalid drawing ownership for SIM source")
    return {
        "sim_drawing_id": drawing_id,
        "hedge_action": str(meta.get("hedge_action") or ""),
        "trigger_direction": str(meta.get("trigger_direction") or ""),
        "hlm_repeat_pair": bool(meta.get("hlm_repeat_pair")),
        "hedge_setup_id": str(meta.get("hedge_setup_id") or ""),
    }


def index_preview_lines(preview: dict[str, Any]) -> dict[str, dict[str, Any]]:
    by_sim: dict[str, dict[str, Any]] = {}
    by_ref: dict[str, dict[str, Any]] = {}
    for row in preview.get("action_lines") or []:
        sid = str(row.get("sim_drawing_id") or "")
        ref = str(row.get("live_line_ref") or "")
        if sid:
            by_sim[sid] = row
        if ref:
            by_ref[ref] = row
    return {"by_sim": by_sim, "by_ref": by_ref}


def drawing_id_from_overlay(overlay_id: str) -> str:
    raw = str(overlay_id or "").strip()
    if not raw:
        return ""
    if raw.startswith("hlm-exit:"):
        return ""
    return raw.rsplit(":", 1)[0]


def resolve_preview_line(
    preview: dict[str, Any],
    *,
    live_line_ref: str | None = None,
    sim_drawing_id: str | None = None,
) -> dict[str, Any]:
    idx = index_preview_lines(preview)
    if live_line_ref:
        row = idx["by_ref"].get(str(live_line_ref))
        if row:
            return row
    if sim_drawing_id:
        row = idx["by_sim"].get(str(sim_drawing_id))
        if row:
            return row
    raise HlmHedgeValidationError("preview line not found")