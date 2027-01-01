"""Structured observability for LIVE chart ↔ preview synchronization (fail-soft)."""

from __future__ import annotations

from typing import Any, Mapping

from hlm.observability import ComponentId, log_decision


def _emit(
    component: ComponentId,
    *,
    event_name: str,
    decision: str,
    message: str,
    rejection_reason: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    result: Mapping[str, Any] | None = None,
    level: str = "INFO",
) -> None:
    try:
        log_decision(
            component,
            event_name=event_name,
            message=message,
            decision=decision,
            rejection_reason=rejection_reason,
            inputs=inputs,
            result=result,
            level=level,
        )
    except Exception:
        pass


def obs_chart_assign(
    *,
    decision: str,
    symbol: str,
    live_setup_id: str,
    drawing_id: str,
    hedge_action: str,
    old_price_exchange: str | None = None,
    new_price_exchange: str | None = None,
    preview_id: str | None = None,
    preview_revision: int | None = None,
    setup_reset_epoch: str | None = None,
    live_line_ref: str | None = None,
    writer: str | None = None,
    mutation_reason: str | None = None,
    **extra: Any,
) -> None:
    inputs = {
        "symbol": symbol,
        "live_setup_id": live_setup_id,
        "drawing_id": drawing_id,
        "hedge_action": hedge_action,
        "old_price_exchange": old_price_exchange,
        "new_price_exchange": new_price_exchange,
        "preview_id": preview_id,
        "preview_revision": preview_revision,
        "setup_reset_epoch": setup_reset_epoch,
        "live_line_ref": live_line_ref,
        "writer": writer,
        "mutation_reason": mutation_reason,
    }
    inputs.update(extra)
    _emit(
        ComponentId.CHART,
        event_name="live_chart_assign",
        decision=decision,
        message="LIVE chart assign chart/preview alignment",
        rejection_reason=None if decision != "blocked" else str(extra.get("reason") or ""),
        inputs=inputs,
        level="WARNING" if decision == "blocked" else "INFO",
    )


def obs_preview_chart_assignment(
    *,
    decision: str,
    symbol: str,
    hedge_action: str,
    drawing_id: str,
    price_exchange: str,
    preview_id: str | None = None,
    preview_revision: int | None = None,
    setup_reset_epoch: str | None = None,
    idempotent: bool = False,
    **extra: Any,
) -> None:
    _emit(
        ComponentId.PREVIEW,
        event_name="preview_chart_assign",
        decision=decision,
        message="Preview line bound from chart assign",
        inputs={
            "symbol": symbol,
            "hedge_action": hedge_action,
            "sim_drawing_id": drawing_id,
            "trigger_price_exchange": price_exchange,
            "preview_id": preview_id,
            "preview_revision": preview_revision,
            "setup_reset_epoch": setup_reset_epoch,
            "idempotent": idempotent,
            **extra,
        },
    )


def obs_preview_price_rebind(
    *,
    decision: str,
    symbol: str,
    drawing_id: str,
    old_price_exchange: str | None,
    new_price_exchange: str,
    preview_revision: int | None = None,
    **extra: Any,
) -> None:
    _emit(
        ComponentId.PREVIEW,
        event_name="preview_chart_price_rebind",
        decision=decision,
        message="Preview/chart price rebind after assign",
        inputs={
            "symbol": symbol,
            "sim_drawing_id": drawing_id,
            "old_price_exchange": old_price_exchange,
            "new_price_exchange": new_price_exchange,
            "preview_revision": preview_revision,
            **extra,
        },
    )


def obs_preview_save(*, decision: str, symbol: str, live_setup_id: str, preview_id: str | None, preview_revision: int | None, line_count: int, path: str, reason: str | None = None) -> None:
    _emit(
        ComponentId.PERSISTENCE,
        event_name="live_preview_save",
        decision=decision,
        message="LIVE preview persistence",
        rejection_reason=reason if decision == "failed" else None,
        inputs={
            "symbol": symbol,
            "live_setup_id": live_setup_id,
            "preview_id": preview_id,
            "preview_revision": preview_revision,
            "line_count": line_count,
            "path": path,
        },
        level="ERROR" if decision == "failed" else "INFO",
    )


def obs_stale_chart_drag_blocked(**fields: Any) -> None:
    _emit(
        ComponentId.CHART,
        event_name="stale_chart_drag_blocked",
        decision="block",
        message="Stale chart geometry drag commit rejected",
        rejection_reason=str(fields.get("reason") or fields.get("error") or ""),
        inputs=fields,
        level="WARNING",
    )


_CHART_FRONTEND_MIRROR_EVENT_TYPES = frozenset(
    {
        "hlm_pointer_drag_blocked",
        "hlm_preview_drag_http_response",
        "drag_release",
    }
)

_FRONTEND_MIRROR_EVENT_NAMES = {
    "hlm_pointer_drag_blocked": "chart_frontend_pointer_drag_blocked",
    "hlm_preview_drag_http_response": "chart_frontend_preview_drag_http",
    "drag_release": "chart_frontend_drag_release",
}


def mirror_chart_frontend_trace_event(
    *,
    event_type: str,
    payload: Mapping[str, Any] | None = None,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    trace_id: str | None = None,
) -> None:
    """Mirror allowlisted FULL trace chart events into chart.log (frontend observations only)."""
    # P284C_BEGIN
    if (
        event_type == "hlm_overlay_sync_operation"
        and isinstance(payload, Mapping)
        and payload.get("diagnostic") == "P28.3"
    ):
        try:
            pl = dict(payload)

            fields = (
                "p283_stage", "symbol", "pane_id",
                "trade_generation", "live_setup_id",
                "fetch_generation", "state_push_seq",
                "state_revision", "delivery", "observed_at_ms",
                "overlay_id", "drawing_id", "order_id",
                "response_order_id", "live_line_ref",
                "hedge_setup_id", "owner", "hedge_action",
                "hlm_exit_kind", "execution_status", "price",
                "requested_price", "confirmed_price",
                "revert_price", "response_ok",
                "needs_reconcile", "rollback",
                "native_price_line_present",
                "registry_contains_overlay",
                "partial_tp_count",
                "previous_partial_tp_count", "truncated",
            )

            row_fields = (
                "overlay_id", "symbol", "drawing_id",
                "order_id", "live_line_ref", "hedge_setup_id",
                "owner", "hedge_action", "hlm_exit_kind",
                "execution_status", "price", "locked",
                "draggable", "visible",
            )

            def scalar(value):
                if isinstance(value, str):
                    return value[:256]
                if isinstance(value, (int, float, bool, type(None))):
                    return value
                return None

            inputs = {
                key: scalar(pl[key])
                for key in fields if key in pl
            }

            inputs.update({
                "observation_authority": "frontend_observed",
                "diagnostic": "P28.3",
                "trace_id": scalar(trace_id),
                "trace_symbol": scalar(symbol),
                "trace_live_setup_id": scalar(live_setup_id),
            })

            result = {}

            for key in (
                "partial_tp_rows",
                "previous_partial_tp_rows",
            ):
                raw = pl.get(key)
                if isinstance(raw, list):
                    result[key] = [
                        {
                            field: scalar(row[field])
                            for field in row_fields
                            if field in row
                        }
                        for row in raw[:64]
                        if isinstance(row, dict)
                    ]

            _emit(
                ComponentId.CHART,
                event_name="partial_tp_e2e_frontend_diagnostic",
                decision="observe",
                message="P28.3 frontend partial TP observation",
                inputs=inputs,
                result=result,
            )
        except Exception:
            pass  # Passive diagnostics only.
        return
    # P284C_END
    if event_type not in _CHART_FRONTEND_MIRROR_EVENT_TYPES:
        return
    pl = dict(payload or {})
    if str(pl.get("observation_phase") or "") == "payload_construction":
        return
    if event_type == "hlm_preview_drag_payload":
        return
    reason = str(pl.get("block_reason") or pl.get("rejection_error") or pl.get("rollback_cause") or "")
    decision = "block" if event_type == "hlm_pointer_drag_blocked" else "observe"
    if event_type == "hlm_preview_drag_http_response":
        decision = "rejected" if pl.get("response_rejected") else "accepted"
    elif event_type == "drag_release":
        if pl.get("rollback"):
            decision = "rollback"
        elif pl.get("api_response", {}).get("ok") if isinstance(pl.get("api_response"), dict) else pl.get("ok"):
            decision = "accepted"
        elif pl.get("api_response"):
            decision = "rejected"
    inputs: dict[str, Any] = {
        "observation_authority": "frontend_observed",
        "symbol": symbol or pl.get("symbol"),
        "live_setup_id": live_setup_id,
        "trace_id": trace_id or pl.get("trace_id"),
        "drawing_id": pl.get("drawing_id") or pl.get("sim_drawing_id"),
        "overlay_id": pl.get("overlay_id"),
        "hedge_action": pl.get("hedge_action") or pl.get("action_line_role") or pl.get("drag_role"),
        "requested_trigger_price": pl.get("trigger_price")
        or pl.get("requested_trigger_price")
        or pl.get("new_price"),
        "requested_revision": pl.get("requested_revision")
        or pl.get("payload_revision")
        or pl.get("revision"),
        "http_status": pl.get("http_status"),
        "frontend_confirmed_price": pl.get("returned_authoritative_line_price") or pl.get("confirmed_price"),
        "frontend_event_type": event_type,
    }
    if event_type == "drag_release" and isinstance(pl.get("api_response"), dict):
        api_resp = pl["api_response"]
        inputs["api_error"] = api_resp.get("error")
        inputs["api_message"] = api_resp.get("message")
        inputs["returned_preview_revision"] = api_resp.get("preview_revision")
    _emit(
        ComponentId.CHART,
        event_name=_FRONTEND_MIRROR_EVENT_NAMES[event_type],
        decision=decision,
        message="Chart drag frontend observation (non-authoritative)",
        rejection_reason=reason or None,
        inputs=inputs,
        level="WARNING" if decision in ("block", "rejected", "rollback") else "INFO",
    )


def _trading_box_card_snapshot(
    trading_box: Mapping[str, Any] | None, hedge_action: str | None
) -> Mapping[str, Any] | None:
    if not trading_box or not hedge_action:
        return None
    cards = trading_box.get("cards") if isinstance(trading_box.get("cards"), dict) else {}
    card = cards.get(hedge_action)
    if not isinstance(card, dict):
        return None
    return {
        "hedge_action": hedge_action,
        "trigger_price": card.get("trigger_price"),
        "status": card.get("status"),
        "live_line_ref": card.get("live_line_ref"),
        "remaining_qty": card.get("remaining_qty"),
        "preview_revision": trading_box.get("preview_revision"),
    }


def obs_chart_preview_drag_server_outcome(
    *,
    body: Mapping[str, Any] | None = None,
    result: Mapping[str, Any] | None = None,
    validation_detail: Mapping[str, Any] | None = None,
    http_status: int | None = None,
) -> None:
    """One line per completed server preview-drag handling (authoritative backend)."""
    b = dict(body or {})
    r = dict(result or {})
    v = dict(validation_detail or {})
    sym = str(b.get("symbol") or r.get("symbol") or "").upper()
    drawing_id = (
        b.get("sim_drawing_id")
        or r.get("sim_drawing_id")
        or v.get("sim_drawing_id")
        or b.get("drawing_id")
    )
    requested_px = b.get("trigger_price") or b.get("price")
    requested_rev = b.get("revision")
    preview_doc = r.get("preview") if isinstance(r.get("preview"), dict) else None
    hedge_action = str(b.get("hedge_action") or "")
    line = r.get("updated_line") if isinstance(r.get("updated_line"), dict) else None
    if not hedge_action and line:
        hedge_action = str(line.get("hedge_action") or "")
    unified = r.get("chart_line_unified") if isinstance(r.get("chart_line_unified"), dict) else {}
    if not hedge_action:
        hedge_action = str(unified.get("hedge_action") or "")

    ok = bool(r.get("ok")) if r else False
    if v:
        ok = False
    decision = "accepted"
    rejection_reason: str | None = None
    if v:
        decision = "rejected"
        rejection_reason = str(v.get("message") or v.get("error") or "")
    elif r.get("chart_rollback") or r.get("error"):
        decision = "rollback" if r.get("chart_rollback") else "blocked"
        rejection_reason = str(r.get("reason") or r.get("error") or r.get("message") or "")
    elif not ok:
        decision = "blocked"
        rejection_reason = str(r.get("error") or "")

    confirmed_px = None
    exchange_confirmed_px = None
    if line:
        confirmed_px = line.get("trigger_price_exchange") or line.get("trigger_price_raw")
    elif unified:
        confirmed_px = unified.get("trigger_price_exchange")
    if v.get("revert_price") is not None:
        confirmed_px = v.get("revert_price")
    prev_rev = None
    if preview_doc:
        prev_rev = preview_doc.get("revision")
    elif v.get("preview_revision") is not None:
        prev_rev = v.get("preview_revision")
    elif r.get("preview_revision") is not None:
        prev_rev = r.get("preview_revision")

    live_sid = str(preview_doc.get("live_setup_id") or "") if preview_doc else ""
    trading_box = r.get("trading_box_v2") if isinstance(r.get("trading_box_v2"), dict) else None
    card_snap = _trading_box_card_snapshot(trading_box, hedge_action or None)

    lifecycle = "update"
    if decision == "accepted":
        lifecycle = "update"
    elif decision in ("blocked", "rejected", "rollback"):
        lifecycle = "suppressed"

    inputs: dict[str, Any] = {
        "observation_authority": "server_authoritative",
        "symbol": sym or None,
        "live_setup_id": live_sid or None,
        "sim_drawing_id": drawing_id,
        "overlay_id": b.get("overlay_id"),
        "hedge_action": hedge_action or None,
        "requested_trigger_price": requested_px,
        "requested_preview_revision": requested_rev,
        "confirmed_preview_price": confirmed_px,
        "preview_revision": prev_rev,
        "chart_line_lifecycle": lifecycle,
        "http_status": http_status,
        "exchange_status": line.get("exchange_status") if line else None,
        "sync_state": (preview_doc or {}).get("sync_state") if preview_doc else unified.get("sync_state"),
        "chart_line_unified": unified or None,
        "trading_box_card": card_snap,
        "trace_id": b.get("trace_id"),
    }
    if r.get("actual_exchange_writes") is not None:
        inputs["actual_exchange_writes"] = r.get("actual_exchange_writes")
        if int(r.get("actual_exchange_writes") or 0) > 0:
            inputs["observation_authority"] = "server_authoritative_with_exchange_intent"
    cr = r.get("cancel_replace_plan") if isinstance(r.get("cancel_replace_plan"), dict) else {}
    if cr.get("confirmed_trigger_price"):
        exchange_confirmed_px = cr.get("confirmed_trigger_price")
        inputs["exchange_confirmed_trigger_price"] = exchange_confirmed_px

    _emit(
        ComponentId.CHART,
        event_name="chart_preview_drag_server_outcome",
        decision=decision,
        message="LIVE preview drag server outcome",
        rejection_reason=rejection_reason,
        inputs=inputs,
        result={
            "ok": ok and decision == "accepted",
            "chart_rollback": bool(r.get("chart_rollback") or v.get("chart_rollback")),
        },
        level="INFO" if decision == "accepted" else "WARNING",
    )