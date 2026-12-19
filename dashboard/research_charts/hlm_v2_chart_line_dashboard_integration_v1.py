"""Opt-in dashboard API → V2 chart line manager integration (isolated fake exchange)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping

from hlm.chart.dashboard_api_bridge import (
    apply_chart_lifecycle_from_worker_results,
    apply_operator_drag_via_writer,
    assess_v2_reset,
    build_trading_box_v2,
    dashboard_chart_api_integration_enabled,
    legacy_preview_line_writes_suppressed,
    reject_stale_preview_payload,
    scope_from_preview,
    signed_close_rest_offset_for_preview,
    stamp_close_rest_signed_v2_on_strategy,
)

__all__ = [
    "dashboard_chart_api_integration_enabled",
    "legacy_preview_line_writes_suppressed",
    "stamp_close_rest_signed_v2_on_strategy",
    "attach_trading_box_v2_payload",
    "attach_operator_panel_v2_payload",
    "finalize_hlm_status_dashboard_v2",
    "try_v2_operator_action_line_drag",
    "merge_v2_reset_metadata",
    "maybe_chart_lifecycle_from_worker_results",
    "reject_stale_preview_rehydrate",
]


def attach_operator_panel_v2_payload(out: dict[str, Any]) -> None:
    """Passthrough authoritative hlm_status fields — no UI-side recalculation."""
    if not dashboard_chart_api_integration_enabled():
        return
    out["operator_panel_v2"] = {
        "authority": "hlm_status",
        "mode": out.get("mode"),
        "position": out.get("position"),
        "pnl": out.get("pnl"),
        "exit_levels": out.get("exit_levels"),
        "hedge_lifecycle_p1hfg": out.get("hedge_lifecycle_p1hfg"),
        "hedge_panel_status": out.get("hedge_panel_status"),
        "combined_be": out.get("combined_be"),
    }


def finalize_hlm_status_dashboard_v2(out: dict[str, Any]) -> dict[str, Any]:
    attach_operator_panel_v2_payload(out)
    return out


def attach_trading_box_v2_payload(out: dict[str, Any], *, preview: Mapping[str, Any] | None, session_doc: Mapping[str, Any] | None = None) -> None:
    if not dashboard_chart_api_integration_enabled():
        return
    sym = str((preview or {}).get("symbol") or out.get("symbol") or "").upper()
    doc = session_doc
    if doc is None and preview is not None and sym:
        try:
            from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview

            doc = _load_real_session_doc_for_preview(dict(preview), symbol=sym)
        except Exception:
            doc = None
    close_rest_visibility = None
    if doc and doc.get("real_session_active"):
        try:
            from .hlm_live_close_rest_projection_v1 import build_close_rest_visibility

            close_rest_visibility = build_close_rest_visibility(session_doc=doc, symbol=sym or None)
        except Exception:
            close_rest_visibility = None
    out["trading_box_v2"] = build_trading_box_v2(
        preview,
        session_doc=doc,
        close_rest_visibility=close_rest_visibility,
    )
    off = signed_close_rest_offset_for_preview(preview) if preview else None
    if off is not None:
        out.setdefault("close_rest_offset", {})
        if isinstance(out["close_rest_offset"], dict):
            out["close_rest_offset"]["signed_v2_display"] = off
            out["close_rest_offset"]["semantics"] = "signed_v2"


def try_v2_operator_action_line_drag(
    *,
    preview: dict[str, Any],
    line: dict[str, Any],
    body: Mapping[str, Any],
    sym: str,
    real_active: bool,
    presubmit_serialized: bool,
) -> dict[str, Any] | None:
    if not legacy_preview_line_writes_suppressed():
        return None
    if presubmit_serialized or real_active:
        return None
    from .hlm_instrument_precision_v1 import get_instrument_meta

    meta = get_instrument_meta(sym)
    if not meta:
        return {"ok": False, "blockers": ["instrument_meta_missing"], "writer_path": "central_chart_line_manager"}
    from hlm.chart.exchange_projection import ChartPricePrecision

    precision = ChartPricePrecision(
        tick_size=Decimal(str(meta["tick_size"])),
        price_decimal_places=int(meta.get("price_scale") or 5),
    )
    return apply_operator_drag_via_writer(preview=preview, line=line, body=body, precision=precision)


def merge_v2_reset_metadata(
    response: dict[str, Any],
    *,
    preview: Mapping[str, Any] | None,
    session_doc: Mapping[str, Any] | None,
    body: Mapping[str, Any],
    gate_ok: bool,
    gate_blockers: tuple[str, ...],
) -> None:
    if not dashboard_chart_api_integration_enabled():
        return
    v2 = assess_v2_reset(
        preview=preview,
        session_doc=session_doc,
        body=body,
        gate_ok=gate_ok,
        gate_blockers=gate_blockers,
    )
    response["chart_reset_v2"] = v2


def reject_stale_preview_rehydrate(*, watermark: int, incoming: Mapping[str, Any], preview: Mapping[str, Any]) -> str | None:
    if not dashboard_chart_api_integration_enabled():
        return None
    scope = scope_from_preview(preview)
    return reject_stale_preview_payload(scope=scope, watermark=watermark, incoming=incoming)


def maybe_chart_lifecycle_from_worker_results(
    *,
    preview: dict[str, Any],
    session_doc: dict[str, Any],
    worker_results: list[dict[str, Any]],
    sym: str,
) -> dict[str, Any] | None:
    if not dashboard_chart_api_integration_enabled():
        return None
    from hlm.chart.exchange_projection import ChartPricePrecision
    from .hlm_instrument_precision_v1 import get_instrument_meta

    meta = get_instrument_meta(sym)
    if not meta:
        return None
    precision = ChartPricePrecision(
        tick_size=Decimal(str(meta["tick_size"])),
        price_decimal_places=int(meta.get("price_scale") or 5),
    )
    return apply_chart_lifecycle_from_worker_results(
        preview=preview,
        session_doc=session_doc,
        worker_results=worker_results,
        precision=precision,
    )