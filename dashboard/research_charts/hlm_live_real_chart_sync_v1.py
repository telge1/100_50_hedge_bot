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
from .hlm_live_preview_sync_v1 import sync_chart_hedge_hline_price


def _bind_initial_long_tp_chart_line_unified_on_assign(
    preview: dict[str, Any],
    *,
    drawing_id: str,
    hedge_action: str,
    line: dict[str, Any] | None,
    chart_sync: dict[str, Any] | None,
) -> bool:
    """TG22/TG26 — direction-aware initial TP chart assign must populate preview.chart_line_unified."""
    from .hlm_direction_config_v1 import initial_tp_mapping_for_preview

    mapping = initial_tp_mapping_for_preview(preview)
    tp_action = mapping["hedge_action"]
    tp_price_key = mapping["strategy_price_key"]
    ha = str(hedge_action or (line or {}).get("hedge_action") or "")
    if ha != tp_action:
        return False
    px = None
    if line:
        px = line.get("trigger_price_exchange") or line.get("trigger_price_raw")
    if not px:
        strat = preview.get("strategy") or {}
        px = strat.get(tp_price_key)
    if not px:
        return False
    px_s = str(px)
    prev_clu = preview.get("chart_line_unified") or {}
    prev_strat = preview.get("strategy") or {}
    if (
        str(prev_clu.get("hedge_action") or "") == tp_action
        and str(prev_clu.get("drawing_id") or "") == str(drawing_id)
        and str(prev_clu.get("trigger_price_exchange") or "") == px_s
        and str(prev_strat.get(tp_price_key) or "") == px_s
    ):
        return False
    strat = dict(prev_strat)
    strat[tp_price_key] = px_s
    strat["exit_phase"] = "initial"
    preview["strategy"] = strat
    clu = dict(prev_clu)
    clu["hedge_action"] = tp_action
    clu["drawing_id"] = str(drawing_id)
    clu["trigger_price_exchange"] = px_s
    if chart_sync:
        clu["chart_sync"] = chart_sync
    preview["chart_line_unified"] = clu
    preview["revision"] = int(preview.get("revision") or 0) + 1
    return True


def align_workspace_drawing_to_preview_line(
    workspace: Any,
    preview: dict[str, Any],
    *,
    drawing_id: str,
    symbol: str,
) -> dict[str, Any]:
    """Authoritative preview exchange price → workspace hedge hline (post-assign / rebind)."""
    line = _line_for_drawing(preview, drawing_id)
    if not line:
        return {"ok": False, "skipped": "no_preview_line"}
    px = round_trade_price(
        symbol.upper(),
        Decimal(str(line.get("trigger_price_exchange") or line.get("trigger_price_raw") or "0")),
    )
    old_px: str | None = None
    if drawing_id in workspace.drawings:
        d0 = workspace.drawings.get_drawing(drawing_id)
        old_px = format(Decimal(str(d0.price or "0")), "f") if d0.price is not None else None
    out = sync_chart_hedge_hline_price(
        workspace,
        drawing_id=drawing_id,
        symbol=symbol.upper(),
        price_exchange=px,
    )
    out["authoritative_preview_exchange"] = format(px, "f")
    out["previous_drawing_exchange"] = old_px
    return out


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
        chart_sync = align_workspace_drawing_to_preview_line(
            workspace, preview, drawing_id=drawing_id, symbol=sym
        )
        from .hlm_live_chart_sync_obs_v1 import obs_preview_chart_assignment, obs_preview_price_rebind

        obs_preview_chart_assignment(
            decision="ok",
            symbol=sym,
            hedge_action=hedge_action or str(existing.get("hedge_action") or ""),
            drawing_id=drawing_id,
            price_exchange=str(existing.get("trigger_price_exchange") or existing.get("trigger_price_raw") or ""),
            preview_id=str(preview.get("preview_id") or ""),
            preview_revision=int(preview.get("revision") or 0),
            setup_reset_epoch=str(preview.get("setup_reset_epoch") or ""),
            idempotent=True,
        )
        if chart_sync.get("ok"):
            obs_preview_price_rebind(
                decision="ok",
                symbol=sym,
                drawing_id=drawing_id,
                old_price_exchange=chart_sync.get("previous_drawing_exchange"),
                new_price_exchange=str(chart_sync.get("authoritative_preview_exchange") or ""),
                preview_revision=int(preview.get("revision") or 0),
            )
        bound = _bind_initial_long_tp_chart_line_unified_on_assign(
            preview,
            drawing_id=drawing_id,
            hedge_action=hedge_action,
            line=existing,
            chart_sync=chart_sync,
        )
        if bound:
            save_preview(preview, root=preview_root)
        return {
            "ok": True,
            "preview": preview,
            "idempotent": True,
            "line": existing,
            "chart_sync": chart_sync,
            "chart_line_unified": preview.get("chart_line_unified"),
        }
    if drawing_id not in workspace.drawings:
        raise HlmHedgeValidationError("drawing not found")
    d = workspace.drawings.get_drawing(drawing_id)
    meta = dict(d.metadata or {})
    if not is_hedge_hline_metadata(meta):
        raise HlmHedgeValidationError("not_hlm_line")
    from .hlm_hedge_service_v1 import assign_hedge_action

    ha = hedge_action or str(meta.get("hedge_action") or "")
    assign_hedge_action(
        workspace,
        drawing_id=drawing_id,
        hedge_action=ha,
        trigger_direction=str(trigger_direction or meta.get("trigger_direction") or "down"),
        drawing_lane="live",
    )
    d = workspace.drawings.get_drawing(drawing_id)
    meta = dict(d.metadata or {})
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

    from .hlm_live_entry_preparation_v1 import (
        is_entry_only_preview,
        resolve_preparation_mode,
    )

    registered_line = out.get("line") or _line_for_drawing(preview, drawing_id)
    if (
        is_entry_only_preview(preview)
        and registered_line
        and registered_line.get("live_line_ref")
        and registered_line.get("sim_drawing_id") == drawing_id
    ):
        preview["strategy"]["preparation_mode"] = resolve_preparation_mode(
            {},
            chart_hedge_line_count=len(preview["action_lines"]),
        )
        preview["revision"] = int(preview.get("revision") or 0) + 1

    finalize_preview_from_session(workspace, preview, {"symbol": sym}, FINALIZE_SYNC)

    def _ws() -> Any:
        return workspace

    schedule_full_validate(
        sym,
        live_setup_id=live_setup_id,
        workspace_getter=_ws,
        reason="chart_assign",
    )
    chart_sync = align_workspace_drawing_to_preview_line(
        workspace, preview, drawing_id=drawing_id, symbol=sym
    )
    out["chart_sync"] = chart_sync
    from .hlm_live_chart_sync_obs_v1 import obs_preview_chart_assignment, obs_preview_price_rebind

    line = out.get("line") or {}
    obs_preview_chart_assignment(
        decision="ok",
        symbol=sym,
        hedge_action=hedge_action,
        drawing_id=drawing_id,
        price_exchange=str(line.get("trigger_price_exchange") or ""),
        preview_id=str(preview.get("preview_id") or ""),
        preview_revision=int(preview.get("revision") or 0),
        setup_reset_epoch=str(preview.get("setup_reset_epoch") or ""),
        idempotent=bool(out.get("idempotent")),
    )
    if chart_sync.get("ok"):
        obs_preview_price_rebind(
            decision="ok",
            symbol=sym,
            drawing_id=drawing_id,
            old_price_exchange=chart_sync.get("previous_drawing_exchange"),
            new_price_exchange=str(chart_sync.get("authoritative_preview_exchange") or ""),
            preview_revision=int(preview.get("revision") or 0),
        )
    line_out = out.get("line") or _line_for_drawing(preview, drawing_id)
    _bind_initial_long_tp_chart_line_unified_on_assign(
        preview,
        drawing_id=drawing_id,
        hedge_action=hedge_action,
        line=line_out,
        chart_sync=chart_sync,
    )
    save_preview(preview, root=preview_root)
    out["preview"] = preview
    out["chart_line_unified"] = preview.get("chart_line_unified")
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
    chart_sync: dict[str, Any] = {}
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
        chart_sync = merged.get("chart_sync") or {}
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
    auth_px = None
    if line:
        auth_px = str(line.get("trigger_price_exchange") or line.get("trigger_price_raw") or "")
    from .hlm_live_chart_sync_obs_v1 import obs_chart_assign

    obs_chart_assign(
        decision="ok",
        symbol=sym,
        live_setup_id=sid,
        drawing_id=drawing_id,
        hedge_action=hedge_action or str((line or {}).get("hedge_action") or ""),
        old_price_exchange=str(chart_sync.get("previous_drawing_exchange") or "") or None,
        new_price_exchange=auth_px,
        preview_id=str((preview or {}).get("preview_id") or ""),
        preview_revision=int((preview or {}).get("revision") or 0),
        setup_reset_epoch=str(body.get("setup_reset_epoch") or (preview or {}).get("setup_reset_epoch") or ""),
        live_line_ref=str((line or {}).get("live_line_ref") or ""),
        writer="real_chart_assign",
        mutation_reason="chart_assign",
        chart_sync_ok=bool(chart_sync.get("ok")),
    )
    return {
        "ok": True,
        "preview": preview,
        "line": line,
        "real_submit": submit,
        "preview_bootstrapped": preview_bootstrapped,
        "chart_sync": chart_sync,
        "authoritative_trigger_price_exchange": auth_px,
        "chart_line_unified": (preview or {}).get("chart_line_unified"),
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