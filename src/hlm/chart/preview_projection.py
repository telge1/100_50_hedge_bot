"""Read-only projection from legacy preview / session shapes (no writes)."""

from __future__ import annotations

from typing import Any, Mapping

from .constants import KIND_BY_HEDGE_ACTION
from .contracts import is_operator_editable_hedge_action
from .models import ChartLineIdentity, ChartLineRecord, OrderMapBinding
from .price_authority import prices_from_action_line_row


def chart_lines_from_preview(preview: Mapping[str, Any] | None) -> tuple[ChartLineRecord, ...]:
    if preview is None:
        return ()
    rev = preview.get("revision")
    try:
        preview_revision = int(rev) if rev is not None else None
    except (TypeError, ValueError):
        preview_revision = None
    out: list[ChartLineRecord] = []
    for row in preview.get("action_lines") or []:
        if not isinstance(row, dict):
            continue
        hedge_action = str(row.get("hedge_action") or "").strip()
        ref = str(row.get("live_line_ref") or "").strip()
        if not ref or not hedge_action:
            continue
        ident = ChartLineIdentity(
            live_line_ref=ref,
            hedge_action=hedge_action,
            kind=KIND_BY_HEDGE_ACTION.get(hedge_action),
            sim_drawing_id=str(row.get("sim_drawing_id") or "").strip() or None,
        )
        out.append(
            ChartLineRecord(
                identity=ident,
                prices=prices_from_action_line_row(row),
                trigger_direction=str(row.get("trigger_direction") or "").strip() or None,
                preview_revision=preview_revision,
                ownership=str(row.get("ownership") or "").strip() or None,
                exchange_status=str(row.get("exchange_status") or "").strip() or None,
                operator_editable=is_operator_editable_hedge_action(hedge_action),
            )
        )
    return tuple(out)


def order_map_bindings_from_session(session_doc: Mapping[str, Any] | None) -> tuple[OrderMapBinding, ...]:
    if session_doc is None:
        return ()
    omap = session_doc.get("order_map")
    if not isinstance(omap, dict):
        return ()
    out: list[OrderMapBinding] = []
    for ref, row in omap.items():
        if not isinstance(row, dict):
            continue
        oid = str(row.get("order_id") or "").strip()
        if not oid:
            continue
        link_ref = str(row.get("live_line_ref") or ref or "").strip()
        gen_raw = row.get("generation")
        try:
            gen = int(gen_raw) if gen_raw is not None else None
        except (TypeError, ValueError):
            gen = None
        out.append(
            OrderMapBinding(
                live_line_ref=link_ref,
                order_id=oid,
                hedge_action=str(row.get("hedge_action") or "").strip() or None,
                generation=gen,
            )
        )
    return tuple(out)


def binding_for_line_ref(
    bindings: tuple[OrderMapBinding, ...],
    live_line_ref: str,
) -> OrderMapBinding | None:
    ref = str(live_line_ref or "").strip()
    for b in bindings:
        if b.live_line_ref == ref:
            return b
    return None