"""SIM drawing ↔ LIVE preview line refs (server-side, SIM drawings unchanged)."""

from __future__ import annotations

from typing import Any

from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER, is_hlm_sim_metadata
from .hlm_hedge_schema_v1 import HlmHedgeValidationError, is_hedge_hline_metadata


HLM_LIVE_PREVIEW_OWNERSHIP = "HLM_LIVE_PREVIEW"


def _assert_drawing_setup_matches_preview(
    meta: dict[str, Any],
    preview: dict[str, Any],
    *,
    sim_drawing_id: str | None = None,
) -> None:
    from .hlm_setup_lane_v1 import drawing_setup_matches_preview_lane

    if not drawing_setup_matches_preview_lane(meta, preview, sim_drawing_id=sim_drawing_id):
        drawing_setup = str(meta.get("hedge_setup_id") or "")
        expected = ""
        try:
            from .hlm_setup_lane_v1 import active_setup_id_for_live_lane

            expected = active_setup_id_for_live_lane(preview, symbol=str(preview.get("symbol") or ""))
        except Exception:
            expected = str(preview.get("live_setup_id") or preview.get("hedge_setup_id") or "")
        live_sid = str(preview.get("live_setup_id") or expected or "")
        try:
            from .hlm_execution_trace_obs_v1 import emit_chart_projection

            emit_chart_projection(
                kind="stale_generation",
                symbol=str(preview.get("symbol") or "") or None,
                live_setup_id=live_sid or None,
                payload={
                    "event": "drawing_setup_mismatch",
                    "rejection_reason": "hedge setup mismatch on drawing",
                    "drawing_id": sim_drawing_id,
                    "drawing_setup_id": drawing_setup,
                    "expected_setup_id": expected,
                    "live_setup_id": live_sid,
                    "trade_generation": preview.get("trade_generation"),
                    "prepared_preview": not bool(preview.get("real_session_active")),
                    "real_routing": bool(preview.get("real_session_active")),
                    "preview_vs_real": "REAL" if preview.get("real_session_active") else "prepared_preview",
                },
            )
        except Exception:
            pass
        raise HlmHedgeValidationError("hedge setup mismatch on drawing")


def assert_sim_source_drawing(session: Any, *, drawing_id: str, symbol: str) -> dict[str, Any]:
    try:
        drawing = session.drawings.get_drawing(drawing_id)
    except KeyError:
        raise HlmHedgeValidationError("preview line not found") from None
    if drawing is None:
        raise HlmHedgeValidationError("preview line not found")
    if str(drawing.symbol or "").upper() != symbol.upper():
        raise HlmHedgeValidationError("symbol mismatch on drawing")
    meta = dict(drawing.metadata or {})
    if not is_hedge_hline_metadata(meta):
        raise HlmHedgeValidationError("drawing is not a hedge action hline")
    owner = str(meta.get("owner") or "")
    from .hlm_setup_lane_v1 import LANE_LIVE, classify_drawing_lane

    lane = classify_drawing_lane(meta)
    if lane == LANE_LIVE:
        if owner not in ("", HLM_LIVE_PREVIEW_OWNERSHIP, "HLM_LIVE_REAL", "HLM_REAL"):
            raise HlmHedgeValidationError("invalid drawing ownership for LIVE preview source")
    else:
        if not is_hlm_sim_metadata(meta):
            raise HlmHedgeValidationError("drawing must remain HLM_SIM owned")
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


def drag_request_sim_drawing_id(body: dict[str, Any]) -> str:
    sim_id = str(body.get("sim_drawing_id") or "")
    if not sim_id and body.get("overlay_id"):
        sim_id = drawing_id_from_overlay(str(body.get("overlay_id")))
    return sim_id


def _initial_tp_drag_mapping(preview: dict[str, Any]) -> dict[str, str | int]:
    from .hlm_direction_config_v1 import initial_tp_mapping_for_preview

    return initial_tp_mapping_for_preview(preview)


def _initial_tp_drag_target(
    preview: dict[str, Any],
    *,
    sim_id: str,
    meta: dict[str, Any],
    drawing: Any | None,
) -> dict[str, Any]:
    mapping = _initial_tp_drag_mapping(preview)
    hedge_action = str(mapping["hedge_action"])
    price_key = str(mapping["strategy_price_key"])
    strat = preview.get("strategy") or {}
    old_px = strat.get(price_key)
    if old_px in (None, "") and drawing is not None and drawing.price is not None:
        old_px = str(drawing.price)
    from .hlm_hedge_schema_v1 import DEFAULT_DIRECTION_BY_ACTION

    trigger_direction = str(meta.get("trigger_direction") or "")
    if not trigger_direction:
        trigger_direction = str(DEFAULT_DIRECTION_BY_ACTION.get(hedge_action) or "up")
    return {
        "kind": hedge_action,
        "sim_drawing_id": sim_id,
        "hedge_action": hedge_action,
        "trigger_direction": trigger_direction,
        "confirmed_price": old_px,
    }


def drag_revert_price_hint(
    preview: dict[str, Any],
    *,
    body: dict[str, Any] | None = None,
    session: Any | None = None,
) -> str | None:
    """Last confirmed price for preview/chart rollback after a rejected drag."""
    if not preview:
        return None
    live_line_ref = None
    sim_id = ""
    if body:
        live_line_ref = str(body.get("live_line_ref") or "") or None
        sim_id = drag_request_sim_drawing_id(body)
    try:
        line = resolve_preview_line(
            preview,
            live_line_ref=live_line_ref,
            sim_drawing_id=sim_id or None,
        )
        raw = line.get("trigger_price_exchange") or line.get("trigger_price_raw")
        return str(raw) if raw not in (None, "") else None
    except HlmHedgeValidationError:
        pass
    sym = str(preview.get("symbol") or "").upper()
    sim_ha = ""
    if sim_id and session is not None:
        d = session.drawings.get_drawing(sim_id)
        if d is not None and str(d.symbol or "").upper() == sym:
            meta = dict(d.metadata or {})
            sim_ha = str(meta.get("hedge_action") or "")
    clu = preview.get("chart_line_unified") or {}
    if sim_ha == "initial_long_tp" or str(clu.get("hedge_action") or "") == "initial_long_tp":
        try:
            from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

            sid = str(preview.get("live_setup_id") or "")
            if sid:
                doc = load_real_session(sym, sid, root=resolve_real_exec_dir()) or {}
                from .hlm_live_initial_long_tp_amend_preflight_v1 import confirmed_initial_long_tp_trigger_revert

                rev = confirmed_initial_long_tp_trigger_revert(doc, preview)
                if rev:
                    return rev
        except Exception:
            pass
        strat = preview.get("strategy") or {}
        raw = strat.get("initial_long_tp_price")
        if raw not in (None, ""):
            return str(raw)
        if sim_id and session is not None:
            d = session.drawings.get_drawing(sim_id)
            if d is not None and d.price is not None:
                return str(d.price)
    return None


def resolve_preview_drag_target(
    session: Any,
    preview: dict[str, Any],
    body: dict[str, Any],
) -> dict[str, Any]:
    """
    Resolve a preview drag to either an action_lines row or initial_long_tp (strategy field).
    """
    sym = str(preview.get("symbol") or "").upper()
    live_line_ref = str(body.get("live_line_ref") or "") or None
    sim_id = drag_request_sim_drawing_id(body)
    if live_line_ref or sim_id:
        try:
            line = resolve_preview_line(
                preview,
                live_line_ref=live_line_ref,
                sim_drawing_id=sim_id or None,
            )
            sid = str(line.get("sim_drawing_id") or sim_id)
            assert_sim_source_drawing(session, drawing_id=sid, symbol=sym)
            d0 = session.drawings.get_drawing(sid)
            meta0 = dict(d0.metadata or {}) if d0 is not None else {}
            _assert_drawing_setup_matches_preview(meta0, preview, sim_drawing_id=sid)
            ha = str(line.get("hedge_action") or meta0.get("hedge_action") or "")
            mapping = _initial_tp_drag_mapping(preview)
            if ha == str(mapping["hedge_action"]):
                return _initial_tp_drag_target(preview, sim_id=sid, meta=meta0, drawing=d0)
            return {
                "kind": "action_line",
                "line": line,
                "sim_drawing_id": sid,
                "hedge_action": ha,
                "trigger_direction": str(line.get("trigger_direction") or "down"),
            }
        except HlmHedgeValidationError:
            if not sim_id:
                raise
    if not sim_id:
        raise HlmHedgeValidationError("preview line not found")
    src = assert_sim_source_drawing(session, drawing_id=sim_id, symbol=sym)
    d = session.drawings.get_drawing(sim_id)
    meta = dict(d.metadata or {}) if d is not None else {}
    _assert_drawing_setup_matches_preview(meta or src, preview, sim_drawing_id=sim_id)
    mapping = _initial_tp_drag_mapping(preview)
    expected_ha = str(mapping["hedge_action"])
    if str(meta.get("hedge_action") or "") != expected_ha:
        raise HlmHedgeValidationError("preview line not found")
    return _initial_tp_drag_target(preview, sim_id=sim_id, meta=meta, drawing=d)


def resolve_preview_line(
    preview: dict[str, Any],
    *,
    live_line_ref: str | None = None,
    sim_drawing_id: str | None = None,
) -> dict[str, Any]:
    idx = index_preview_lines(preview)
    if sim_drawing_id:
        row = idx["by_sim"].get(str(sim_drawing_id))
        if row:
            return row
    if live_line_ref:
        row = idx["by_ref"].get(str(live_line_ref))
        if row:
            return row
    raise HlmHedgeValidationError("preview line not found")