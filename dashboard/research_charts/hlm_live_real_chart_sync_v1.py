"""Chart → LIVE preview line sync + optional REAL submit."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError, is_hedge_hline_metadata
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_preview_line_lifecycle_v1 import add_preview_line_from_chart, _line_for_drawing
from .hlm_live_order_prepare_v1 import rebuild_order_preparation
from .hlm_live_deferred_submit_v1 import plan_deferred_submissions
from .hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active
from .hlm_live_store_v1 import load_preview, save_preview
from .hlm_live_drawing_ref_v1 import drawing_id_from_overlay


def ensure_live_preview_for_chart_assign(
    workspace: Any,
    body: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    preview_root,
) -> dict[str, Any]:
    """Idempotent preview bootstrap for pre-START chart assign (uses canonical live_prepare)."""
    from .hlm_live_setup_reset_state_v1 import (
        assert_chart_assign_reset_epoch,
        prepare_body_for_chart_assign_bootstrap,
    )

    sym = symbol.upper()
    sid = live_setup_id
    assert_chart_assign_reset_epoch(body, symbol=sym, live_setup_id=sid)
    existing = load_preview(sym, sid, root=preview_root)
    if existing:
        return existing
    from .hlm_live_gate_v1 import assert_live_execution_locked, require_live_preview_enabled
    from .hlm_live_service_v1 import live_prepare

    require_live_preview_enabled()
    assert_live_execution_locked()
    prep_body = prepare_body_for_chart_assign_bootstrap(body, symbol=sym, live_setup_id=sid)
    live_prepare(workspace, prep_body)
    preview = load_preview(sym, sid, root=preview_root)
    if not preview:
        raise HlmHedgeValidationError("no live preview")
    return preview


def merge_drawing_assign_into_preview(
    workspace: Any,
    *,
    symbol: str,
    live_setup_id: str,
    drawing_id: str,
    hedge_action: str,
    trigger_direction: str | None,
    preview_root,
) -> dict[str, Any]:
    sym = symbol.upper()
    preview = load_preview(sym, live_setup_id, root=preview_root)
    if not preview:
        raise HlmHedgeValidationError("no live preview")
    existing = _line_for_drawing(preview, drawing_id)
    if existing:
        return {"ok": True, "preview": preview, "idempotent": True, "line": existing}
    if drawing_id not in workspace.drawings:
        raise HlmHedgeValidationError("drawing not found")
    d = workspace.drawings.get_drawing(drawing_id)
    meta = dict(d.metadata or {})
    if not is_hedge_hline_metadata(meta):
        raise HlmHedgeValidationError("not_hlm_line")
    px = round_trade_price(sym, Decimal(str(d.price or meta.get("price") or "0")))
    out = add_preview_line_from_chart(
        preview,
        sim_drawing_id=drawing_id,
        hedge_action=hedge_action or str(meta.get("hedge_action") or ""),
        trigger_price=format(px, "f"),
        trigger_direction=str(trigger_direction or meta.get("trigger_direction") or "down"),
    )
    from .hlm_live_finalize_v1 import FINALIZE_SYNC, finalize_preview_from_session
    from .hlm_live_sync_coordinator_v1 import schedule_full_validate

    finalize_preview_from_session(workspace, preview, {"symbol": sym}, FINALIZE_SYNC)
    save_preview(preview, root=preview_root)

    def _ws() -> Any:
        return workspace

    schedule_full_validate(
        sym,
        live_setup_id=live_setup_id,
        workspace_getter=_ws,
        reason="chart_assign",
    )
    return out


def real_chart_assign(
    workspace: Any,
    body: dict[str, Any],
    *,
    preview_root,
) -> dict[str, Any]:
    from .hlm_live_service_v1 import resolve_live_setup_id
    from .hlm_live_worker_queue_v1 import serialized_setup

    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    drawing_id = str(body.get("drawing_id") or "")
    if not drawing_id and body.get("overlay_id"):
        drawing_id = drawing_id_from_overlay(str(body["overlay_id"]))
    if not drawing_id:
        raise HlmHedgeValidationError("drawing_id required")
    hedge_action = str(body.get("hedge_action") or "")
    direction = body.get("trigger_direction")
    preview_bootstrapped = False
    with serialized_setup(sym, sid, blocking=True) as lock_acquired:
        if not lock_acquired:
            raise HlmHedgeValidationError("chart assign blocked: setup:serialization_busy")
        if not load_preview(sym, sid, root=preview_root):
            preview_bootstrapped = True
        preview = ensure_live_preview_for_chart_assign(
            workspace,
            body,
            symbol=sym,
            live_setup_id=sid,
            preview_root=preview_root,
        )
        merged = merge_drawing_assign_into_preview(
            workspace,
            symbol=sym,
            live_setup_id=sid,
            drawing_id=drawing_id,
            hedge_action=hedge_action,
            trigger_direction=str(direction) if direction else None,
            preview_root=preview_root,
        )
        preview = merged.get("preview") or preview
    line = merged.get("line") or _line_for_drawing(preview or {}, drawing_id)
    submit = None
    if real_session_active(sym, sid) and line:
        sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root)
        ref = str(line.get("live_line_ref") or "")
        plan = plan_deferred_submissions(
            preview=sess.preview,
            rebuild_body=sess._rebuild_body(body),
            order_map=sess._order_map,
            disabled_refs=set(),
            entry_cancelled=False,
        )
        eligible = any(str(p.get("live_line_ref") or "") == ref for p in (plan.get("pending") or []))
        if eligible:
            submit = sess.submit_line_order(live_line_ref=ref, body=body)
        else:
            submit = {"ok": True, "deferred": True, "reason": "not_yet_eligible", "plan": plan}
    return {
        "ok": True,
        "preview": preview,
        "line": line,
        "real_submit": submit,
        "preview_bootstrapped": preview_bootstrapped,
    }


def real_chart_clear(body: dict[str, Any], *, preview_root) -> dict[str, Any]:
    from .hlm_live_service_v1 import resolve_live_setup_id

    sym = str(body.get("symbol") or "").upper()
    sid = resolve_live_setup_id(body, sym)
    drawing_id = str(body.get("drawing_id") or "")
    preview = load_preview(sym, sid, root=preview_root)
    if not preview:
        return {"ok": True, "skipped": "no_preview"}
    line = _line_for_drawing(preview, drawing_id)
    cancel = None
    if line and real_session_active(sym, sid):
        sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root)
        cancel = sess.cancel_line_order(live_line_ref=str(line.get("live_line_ref") or ""))
    if line:
        lines = [r for r in (preview.get("action_lines") or []) if r.get("live_line_ref") != line.get("live_line_ref")]
        preview["action_lines"] = lines
        preview["revision"] = int(preview.get("revision") or 0) + 1
        rebuild_order_preparation(preview, body={})
        save_preview(preview, root=preview_root)
    return {"ok": True, "cancel": cancel, "removed_line": line}