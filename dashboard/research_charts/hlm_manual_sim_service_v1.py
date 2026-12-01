"""HTTP/session bridge for manual simulation lab."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT, HlmHedgeValidationError, is_hedge_hline_metadata
from .hlm_hedge_service_v1 import hlm_status
from .hlm_manual_sim_lab_v1 import (
    EXEC_SIM_FILLED,
    SimLabBundle,
    build_lab_status,
    cancel_pending_entry,
    ensure_bundle,
    estimate_entry,
    ingest_manual_sim_fill,
    prepare_entry,
    reset_bundle,
)
from .hlm_manual_sim_lab_v1 import simulate_entry_fill as lab_simulate_entry_fill
from .hlm_setup_registry_v1 import setup_id_for_symbol

_EXIT_KIND_ACTION: dict[str, str] = {
    "long_tp": "combined_tp",
}

_NON_FILLABLE_EXIT_KINDS = frozenset(
    {
        "combined_be",
        "projected_combined_be",
        "actual_long_avg",
        "actual_short_avg",
        "short_sl",
        "effective_long_be",
    }
)

_REPEAT_ACTIONS = frozenset({"hedge_close_25", "re_hedge_50"})


def _require_dev() -> None:
    from .hlm_sim_gate_v1 import require_sim_mode

    require_sim_mode()


def _bundle(symbol: str) -> SimLabBundle:
    sym = symbol.upper()
    setup = setup_id_for_symbol(sym) or f"hlm-{sym.lower()}"
    return ensure_bundle(symbol=sym, hedge_setup_id=setup)


def sim_status_payload(symbol: str) -> dict[str, Any]:
    _require_dev()
    b = _bundle(symbol)
    return build_lab_status(b)


def _rearm_sim_filled_lines(session: Any, *, symbol: str) -> int:
    """Re-arm hedge hlines after SIM reset (metadata only)."""
    from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT, is_hedge_hline_metadata

    sym = symbol.upper()
    count = 0
    trp = session._trp
    dc_replace = trp["dc_replace"]
    for d in session.drawings.get_drawings(sym, include_hidden=True):
        if d.drawing_type != "hline":
            continue
        meta = dict(d.metadata or {})
        if not is_hedge_hline_metadata(meta):
            continue
        if str(meta.get("execution_status") or "") != EXEC_SIM_FILLED:
            continue
        meta["execution_status"] = EXECUTION_STATUS_DRAFT
        meta["armed"] = True
        meta.pop("sim_fill_label", None)
        updated = dc_replace(d, metadata=meta)
        session.drawings.update_drawing(updated)
        count += 1
    if count:
        session.persist_drawings()
    return count


def sim_reset(session: Any, symbol: str, *, confirmed: bool) -> dict[str, Any]:
    _require_dev()
    if not confirmed:
        raise HlmHedgeValidationError("reset requires confirm=true")
    sym = symbol.upper()
    setup = setup_id_for_symbol(sym) or f"hlm-{sym.lower()}"
    reset_bundle(symbol=sym, hedge_setup_id=setup, mark_idle=True)
    from .hlm_exit_state_v1 import delete_exit_state

    delete_exit_state(setup, symbol=sym)
    rearmed = _rearm_sim_filled_lines(session, symbol=sym)
    snap = session.snapshot()
    snap["hlm"] = hlm_status(session, symbol=sym)
    snap["sim_lab"] = sim_status_payload(sym)
    return {
        "ok": True,
        "simulation_lab_active": False,
        "symbol": sym,
        "rearmed_lines": rearmed,
        "snapshot": snap,
    }


def sim_entry_estimate(body: dict[str, Any]) -> dict[str, Any]:
    _require_dev()
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    qty = Decimal(str(body.get("qty") or "0"))
    price = Decimal(str(body.get("price") or "0"))
    return estimate_entry(symbol=sym, qty=qty, price=price)


def sim_prepare_entry(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    _require_dev()
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    b = _bundle(sym)
    order_type = str(body.get("order_type") or "Market")
    qty = Decimal(str(body.get("qty") or "0"))
    limit_price = Decimal(str(body["limit_price"])) if body.get("limit_price") is not None else None
    assumed = body.get("assumed_fill_price")
    assumed_d = Decimal(str(assumed)) if assumed is not None else limit_price
    out = prepare_entry(
        b,
        order_type=order_type if order_type in ("Market", "Limit") else "Market",
        qty=qty,
        limit_price=limit_price,
        assumed_fill_price=assumed_d,
    )
    snap = session.snapshot() if session else {}
    snap["hlm"] = hlm_status(session, symbol=sym)
    snap["sim_lab"] = sim_status_payload(sym)
    return {**out, "snapshot": snap}


def sim_entry_fill(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    _require_dev()
    sym = str(body.get("symbol") or "").upper()
    b = _bundle(sym)
    fill = lab_simulate_entry_fill(b)
    snap = session.snapshot()
    snap["hlm"] = hlm_status(session, symbol=sym)
    snap["sim_lab"] = build_lab_status(b)
    return {**fill, "snapshot": snap}


def sim_entry_cancel(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    _require_dev()
    sym = str(body.get("symbol") or "").upper()
    b = _bundle(sym)
    cancel_pending_entry(b)
    snap = session.snapshot()
    snap["hlm"] = hlm_status(session, symbol=sym)
    return {"ok": True, "snapshot": snap}


def _visible_line_status(raw: str, *, repeat_pair: bool) -> str:
    if raw == EXECUTION_STATUS_DRAFT and repeat_pair:
        return "REARMED"
    if raw == EXEC_SIM_FILLED:
        return EXEC_SIM_FILLED
    return raw


def _update_line_meta(session: Any, drawing_id: str, execution_status: str, *, repeat_pair: bool) -> None:
    trp = session._trp
    dc_replace = trp["dc_replace"]
    if drawing_id not in session.drawings:
        return
    d = session.drawings.get_drawing(drawing_id)
    meta = dict(d.metadata or {})
    meta["execution_status"] = _visible_line_status(execution_status, repeat_pair=repeat_pair)
    meta["sim_fill_label"] = "SIMULATED"
    meta["not_live_filled"] = True
    if execution_status == EXEC_SIM_FILLED:
        meta["armed"] = False
    elif execution_status in (EXECUTION_STATUS_DRAFT, "REARMED"):
        meta["armed"] = True
    updated = dc_replace(d, metadata=meta)
    session.drawings.update_drawing(updated)
    session.persist_drawings()


def _ingest_from_context(
    session: Any,
    *,
    sym: str,
    hedge_action: str,
    fill_price: Decimal,
    drawing_id: str | None,
    line_price: Decimal | None,
    line_status: str,
    repeat_pair: bool,
    qty: Decimal | None,
    partial: bool,
) -> dict[str, Any]:
    b = _bundle(sym)
    if drawing_id and drawing_id in b.line_fills and not repeat_pair:
        raise HlmHedgeValidationError("line already filled (sim)")
    if hedge_action == "hedge_close_rest":
        raise HlmHedgeValidationError("KI-003: Close Rest priority not approved — blocked")
    result = ingest_manual_sim_fill(
        bundle=b,
        hedge_action=hedge_action,
        fill_price=fill_price,
        qty=qty,
        partial=partial,
        drawing_id=drawing_id,
        line_price=line_price,
        line_execution_status=line_status,
        repeat_pair=repeat_pair,
    )
    if drawing_id:
        _update_line_meta(
            session,
            drawing_id,
            str(result.get("next_line_status") or EXEC_SIM_FILLED),
            repeat_pair=repeat_pair,
        )
    snap = session.snapshot()
    snap["hlm"] = hlm_status(session, symbol=sym)
    snap["sim_lab"] = build_lab_status(b)
    return {**result, "snapshot": snap}


def sim_line_fill(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    """Context-menu / bridge: prepared long limit, drawings, or exit overlay targets."""
    _require_dev()
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")

    if body.get("hlm_pending_entry"):
        return sim_entry_fill(session, body)

    exit_kind = str(body.get("hlm_exit_kind") or "")
    if exit_kind == "long_limit_prepared":
        return sim_entry_fill(session, {"symbol": sym})
    if exit_kind in _NON_FILLABLE_EXIT_KINDS:
        raise HlmHedgeValidationError(f"overlay {exit_kind!r} is display-only")
    if exit_kind == "emergency_exit":
        hedge_action = "emergency_exit"
    elif exit_kind in _EXIT_KIND_ACTION:
        hedge_action = _EXIT_KIND_ACTION[exit_kind]
    else:
        hedge_action = str(body.get("hedge_action") or "")

    drawing_id = str(body.get("drawing_id") or "").strip() or None
    if drawing_id and drawing_id in session.drawings:
        d = session.drawings.get_drawing(drawing_id)
        sym = str(d.symbol or sym).upper()
        meta = dict(d.metadata or {})
        if not is_hedge_hline_metadata(meta):
            raise HlmHedgeValidationError("not a hedge action line")
        hedge_action = str(meta.get("hedge_action") or "")
        repeat = bool(meta.get("hlm_repeat_pair")) or hedge_action in _REPEAT_ACTIONS
        line_status = str(meta.get("execution_status") or EXECUTION_STATUS_DRAFT)
        fill_price = Decimal(str(body.get("fill_price") if body.get("fill_price") is not None else d.price))
        qty = Decimal(str(body["fill_qty"])) if body.get("fill_qty") is not None else None
        return _ingest_from_context(
            session,
            sym=sym,
            hedge_action=hedge_action,
            fill_price=fill_price,
            drawing_id=drawing_id,
            line_price=Decimal(str(d.price)) if d.price is not None else None,
            line_status=line_status,
            repeat_pair=repeat,
            qty=qty,
            partial=bool(body.get("partial_fill")),
        )

    if hedge_action:
        raw_px = body.get("fill_price")
        if raw_px is None:
            raise HlmHedgeValidationError("fill_price required")
        fill_price = Decimal(str(raw_px))
        repeat = hedge_action in _REPEAT_ACTIONS
        return _ingest_from_context(
            session,
            sym=sym,
            hedge_action=hedge_action,
            fill_price=fill_price,
            drawing_id=None,
            line_price=fill_price,
            line_status=EXECUTION_STATUS_DRAFT,
            repeat_pair=repeat,
            qty=Decimal(str(body["fill_qty"])) if body.get("fill_qty") is not None else None,
            partial=bool(body.get("partial_fill")),
        )

    raise HlmHedgeValidationError("no sim-fill target (drawing_id or hedge_action required)")