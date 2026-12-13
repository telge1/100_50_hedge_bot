"""Orchestrate full preview order preparation (prepare_only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_conditional_prepare_v1 import prepare_line_order
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot, fixture_snapshot, snapshot_from_dict
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_live_order_plan_v1 import build_order_plan_rows
from .hlm_live_order_state_matrix_v1 import build_start_plan, classify_line_state
from .hlm_live_readiness_v1 import build_readiness


def _planned_qty(preview: dict[str, Any]) -> Decimal:
    return Decimal(str((preview.get("strategy") or {}).get("planned_long_qty") or "0"))


def exchange_snapshot_for_preview(preview: dict[str, Any], body: dict[str, Any] | None) -> LiveExchangeSnapshot:
    sym = str(preview.get("symbol") or "").upper()
    q0 = _planned_qty(preview)
    payload = body or {}
    variant = str(payload.get("readiness_variant") or (preview.get("readiness") or {}).get("variant") or "B")
    adopt = payload.get("adopt_existing_long_confirmed")
    adopt_ok = adopt is True or str(adopt).lower() in ("true", "1", "yes")
    if payload.get("exchange_snapshot"):
        snap = snapshot_from_dict(payload["exchange_snapshot"], symbol=sym, planned_q0=q0)
        snap.variant = variant
        snap.adopt_existing_long = adopt_ok
        return snap
    ref = preview.get("exchange_snapshot_ref")
    if isinstance(ref, dict) and ref.get("long_qty") is not None:
        snap = snapshot_from_dict(
            {**ref, "data_source": ref.get("data_source") or "EXCHANGE"},
            symbol=sym,
            planned_q0=q0,
        )
        snap.variant = variant if variant else snap.variant
        snap.adopt_existing_long = adopt_ok
        return snap
    long_q = payload.get("mock_long_qty")
    short_q = payload.get("mock_short_qty")
    c25 = payload.get("mock_close_25_confirmed")
    snap = fixture_snapshot(
        symbol=sym,
        planned_q0=q0,
        variant=variant,
        long_qty=Decimal(str(long_q)) if long_q is not None else None,
        short_qty=Decimal(str(short_q)) if short_q is not None else None,
        open_orders=list(payload.get("mock_open_orders") or []),
        hedge_close_25_fill_confirmed=c25 is True or str(c25).lower() == "true" or c25 == 1,
    )
    snap.adopt_existing_long = adopt_ok
    from .hlm_direction_config_v1 import primary_side_from_preview

    if primary_side_from_preview(preview) == "short":
        if long_q is None:
            snap.long_qty = Decimal("0")
        if variant.upper() == "B" and short_q is None:
            snap.short_qty = q0
    return snap


def rebuild_order_preparation(
    preview: dict[str, Any],
    *,
    body: dict[str, Any] | None = None,
    reuse_readiness: bool = False,
) -> dict[str, Any]:
    assert_live_execution_locked()
    sym = str(preview.get("symbol") or "").upper()
    q0 = _planned_qty(preview)
    if q0 <= 0:
        return {"ok": False, "error": "invalid_planned_long_qty"}

    snap = exchange_snapshot_for_preview(preview, body)
    if reuse_readiness and isinstance(preview.get("readiness"), dict):
        readiness = preview["readiness"]
    else:
        readiness = build_readiness(symbol=sym, planned_long_qty=q0, variant=snap.variant)

    session_doc = (body or {}).get("_session_doc_for_order_links")
    if session_doc is not None and not isinstance(session_doc, dict):
        session_doc = None
    prepared: list[dict[str, Any]] = []
    matrix: list[dict[str, Any]] = []
    from .hlm_prepared_local_drawing_mutation_v1 import assess_exchange_trigger_placeability_for_line

    for line in preview.get("action_lines") or []:
        prep = prepare_line_order(line=line, preview=preview, snap=snap, session_doc=session_doc)
        place = assess_exchange_trigger_placeability_for_line(
            line=line,
            preview=preview,
            snap=snap,
            body=body,
        )
        prep["exchange_placeable"] = bool(place.get("exchange_placeable"))
        prep["placeability_error"] = place.get("placeability_error")
        prep["live_line_ref"] = line.get("live_line_ref")
        prep["sim_drawing_id"] = line.get("sim_drawing_id")
        prepared.append(prep)
        matrix.append(
            classify_line_state(line=line, preview=preview, snap=snap, prepare_result=prep)
        )

    preview["order_plan"] = build_order_plan_rows(action_lines=list(preview.get("action_lines") or []), planned_long_qty=q0)
    preview["prepared_orders"] = prepared
    preview["order_state_matrix"] = matrix
    preview["start_plan"] = build_start_plan(matrix_rows=matrix, snap=snap)
    preview["readiness"] = readiness
    preview["exchange_snapshot_ref"] = snap.to_dict()
    preview["exchange_writes"] = 0
    preview["preparation_only"] = True

    return {
        "ok": True,
        "prepared_orders": prepared,
        "order_state_matrix": matrix,
        "start_plan": preview["start_plan"],
        "exchange_writes": 0,
    }


def patch_preview_limit_price_after_amend(preview: dict[str, Any], *, limit_price: str) -> dict[str, Any]:
    """Hot-path limit amend: persist confirmed entry price without full order-prep rebuild."""
    assert_live_execution_locked()
    strat = dict(preview.get("strategy") or {})
    strat["limit_price"] = str(limit_price)
    preview["strategy"] = strat
    preview["revision"] = int(preview.get("revision") or 0) + 1
    for row in preview.get("action_lines") or []:
        if str(row.get("live_line_ref") or "") == "live-entry" or str(row.get("hedge_action") or "") == "main_long_open":
            row["limit_price"] = str(limit_price)
    ref = preview.get("exchange_snapshot_ref")
    if isinstance(ref, dict):
        preview["exchange_snapshot_ref"] = dict(ref)
    return {"ok": True, "patched": True, "limit_price": str(limit_price), "exchange_writes": 0}