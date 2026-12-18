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