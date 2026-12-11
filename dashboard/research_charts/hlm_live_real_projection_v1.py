"""Canonical REAL chart/panel projection from Position + Order Authority (P6-WS-5)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_direction_ws_contract_v1 import (
    PHYSICAL_LONG_POSITION_IDX,
    PHYSICAL_SHORT_POSITION_IDX,
    resolve_direction_ws_contract,
)
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_order_authority_v1 import get_order_observation, observation_lifecycle_evidence
from .hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    CONFLICTING,
    READ_FAILED,
    STALE,
    UNKNOWN,
    read_position_authority_bundle,
)


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def _leg_projection(
    *,
    leg: str,
    authority: dict[str, Any],
) -> dict[str, Any]:
    idx = PHYSICAL_LONG_POSITION_IDX if leg == "long" else PHYSICAL_SHORT_POSITION_IDX
    state = str(authority.get(f"{leg}_state") or UNKNOWN)
    qty = _dec(authority.get(f"current_{leg}_qty"))
    avg = authority.get(f"{leg}_avg_price")
    tp = authority.get(f"{leg}_take_profit")
    sl = authority.get(f"{leg}_stop_loss")
    upnl = authority.get(f"{leg}_unrealised_pnl")
    if qty is None and state == CONFIRMED_FLAT:
        qty = Decimal("0")
    resolved = "confirmed" if state == CONFIRMED_ACTIVE and qty and qty > 0 else None
    if state in (UNKNOWN, STALE, READ_FAILED, CONFLICTING):
        resolved = "unresolved"
    elif state == CONFIRMED_FLAT:
        resolved = "confirmed_flat"
    elif qty is not None and qty > 0:
        resolved = "confirmed"
    return {
        "position_idx": idx,
        "leg": leg,
        "state": state,
        "quantity": format(qty, "f") if qty is not None else None,
        "avg_entry_price": str(avg) if avg not in (None, "") else None,
        "take_profit": str(tp) if tp not in (None, "") else None,
        "stop_loss": str(sl) if sl not in (None, "") else None,
        "unrealised_pnl": str(upnl) if upnl not in (None, "") else None,
        "resolution": resolved,
    }


def resolve_session_position_authority(session: dict[str, Any], *, symbol: str) -> dict[str, Any] | None:
    pa = session.get("position_authority")
    if isinstance(pa, dict) and pa:
        sym = str(symbol or "").upper()
        if str(pa.get("symbol") or sym).upper() == sym:
            return pa
    sid = str(session.get("live_setup_id") or "")
    if not sid:
        return None
    return read_position_authority_bundle(
        symbol=symbol,
        live_setup_id=sid,
        trade_generation=session.get("trade_generation"),
    )


def project_owned_order_display(
    *,
    session: dict[str, Any],
    symbol: str,
    order_id: str,
    mapped: dict[str, Any] | None = None,
) -> dict[str, Any]:
    obs = get_order_observation(symbol=symbol, order_id=order_id)
    lc = observation_lifecycle_evidence(obs) if obs else {}
    mapped = mapped or {}
    order_qty = lc.get("original_qty") or obs.get("qty") if obs else mapped.get("hedge_qty") or mapped.get("qty")
    cum = lc.get("cum_exec_qty") or mapped.get("ws_cum_exec_qty")
    leaves = lc.get("leaves_qty") or mapped.get("ws_leaves_qty")
    status = lc.get("order_status") or mapped.get("exchange_status")
    trig = mapped.get("confirmed_trigger_price") or (obs or {}).get("trigger_price")
    if obs and obs.get("trigger_price"):
        trig = obs.get("trigger_price") or trig
    pending_qty = order_qty
    if status == "Untriggered" and cum in ("0", None, "") and order_qty not in (None, ""):
        pending_qty = order_qty
    return {
        "order_id": order_id,
        "order_status": status,
        "order_qty": str(order_qty) if order_qty not in (None, "") else None,
        "cum_exec_qty": str(cum) if cum not in (None, "") else "0",
        "leaves_qty": str(leaves) if leaves not in (None, "") else None,
        "pending_order_qty": str(pending_qty) if pending_qty not in (None, "") else None,
        "confirmed_trigger_price": str(trig) if trig not in (None, "") else None,
        "is_terminal": lc.get("is_terminal"),
        "resolution": "confirmed" if lc.get("is_filled") else ("pending" if status in ("Untriggered", "Triggered", "New") else "unresolved"),
    }


def project_hedge_order_for_session(session: dict[str, Any], *, symbol: str) -> dict[str, Any] | None:
    sym = symbol.upper()
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    oid = str(lc.get("hedge_order_id") or "").strip()
    mapped: dict[str, Any] | None = None
    for ref, row in (session.get("order_map") or {}).items():
        if ref == LIVE_ENTRY_REF:
            continue
        if isinstance(row, dict) and (row.get("order_id") or oid):
            if oid and str(row.get("order_id")) != oid:
                continue
            mapped = dict(row)
            if not oid:
                oid = str(row.get("order_id") or "")
            break
    if not oid:
        return None
    display = project_owned_order_display(session=session, symbol=sym, order_id=oid, mapped=mapped)
    authority = resolve_session_position_authority(session, symbol=sym)
    short_leg = _leg_projection(leg="short", authority=authority) if authority else {}
    display["hedge_position_qty"] = short_leg.get("quantity")
    display["hedge_position_state"] = short_leg.get("state")
    return display


def build_canonical_real_projection(
    session: dict[str, Any],
    *,
    symbol: str,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Single contract for panel + chart enrichment (no extra REST)."""
    _ = preview
    sym = symbol.upper()
    direction = resolve_direction_ws_contract(session)
    authority = resolve_session_position_authority(session, symbol=sym)
    long_leg = _leg_projection(leg="long", authority=authority) if authority else {"resolution": "unresolved"}
    short_leg = _leg_projection(leg="short", authority=authority) if authority else {"resolution": "unresolved"}
    primary_leg = long_leg if direction.primary_position_idx == PHYSICAL_LONG_POSITION_IDX else short_leg
    hedge_leg = short_leg if direction.hedge_position_idx == PHYSICAL_SHORT_POSITION_IDX else long_leg
    entry_map = dict((session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})
    entry_oid = str(entry_map.get("order_id") or "").strip()
    entry_row = (
        project_owned_order_display(session=session, symbol=sym, order_id=entry_oid, mapped=entry_map)
        if entry_oid
        else None
    )
    out = {
        "schema": "hlm_real_canonical_projection_v1",
        "symbol": sym,
        "live_setup_id": session.get("live_setup_id"),
        "trade_generation": session.get("trade_generation"),
        "direction": direction.name,
        "primary_position_idx": direction.primary_position_idx,
        "hedge_position_idx": direction.hedge_position_idx,
        "position_authority": authority,
        "physical_long": long_leg,
        "physical_short": short_leg,
        "primary_entry": {
            "quantity": primary_leg.get("quantity"),
            "avg_entry_price": primary_leg.get("avg_entry_price"),
            "resolution": primary_leg.get("resolution"),
            "position_idx": direction.primary_position_idx,
        },
        "hedge_position": {
            "quantity": hedge_leg.get("quantity"),
            "avg_entry_price": hedge_leg.get("avg_entry_price"),
            "resolution": hedge_leg.get("resolution"),
            "position_idx": direction.hedge_position_idx,
        },
        "entry_order": entry_row,
        "hedge_order": project_hedge_order_for_session(session, symbol=sym),
        "mark_price": authority.get("mark_price") if authority else None,
    }
    try:
        from .hlm_execution_trace_obs_v1 import emit_chart_projection

        emit_chart_projection(
            kind="backend",
            symbol=sym,
            live_setup_id=str(session.get("live_setup_id") or "") or None,
            payload={
                "trade_generation": session.get("trade_generation"),
                "primary_entry_avg": out["primary_entry"].get("avg_entry_price"),
                "primary_entry_qty": out["primary_entry"].get("quantity"),
                "primary_resolution": out["primary_entry"].get("resolution"),
                "hedge_qty": out["hedge_position"].get("quantity"),
                "hedge_order_trigger": (out.get("hedge_order") or {}).get("confirmed_trigger_price"),
                "physical_long_qty": (out.get("physical_long") or {}).get("quantity"),
                "physical_short_qty": (out.get("physical_short") or {}).get("quantity"),
                "direction": direction.name,
            },
        )
    except Exception:
        pass
    return out


def apply_projection_to_status_position(
    status: dict[str, Any],
    projection: dict[str, Any],
) -> dict[str, Any]:
    """Map canonical projection into legacy HLM panel `position` fields."""
    out = dict(status)
    pos = dict(out.get("position") or {})
    phys_long = projection.get("physical_long") or {}
    phys_short = projection.get("physical_short") or {}
    primary = projection.get("primary_entry") or {}
    if phys_long.get("quantity") is not None:
        pos["long_size"] = phys_long["quantity"] if phys_long.get("resolution") != "unresolved" else "—"
    if phys_short.get("quantity") is not None:
        pos["short_size"] = phys_short["quantity"] if phys_short.get("resolution") != "unresolved" else "—"
    if phys_long.get("avg_entry_price"):
        pos["long_entry_avg"] = phys_long["avg_entry_price"]
    if phys_short.get("avg_entry_price"):
        pos["short_entry_avg"] = phys_short["avg_entry_price"]
    pos["primary_entry_resolution"] = primary.get("resolution")
    if primary.get("avg_entry_price") and primary.get("resolution") == "confirmed":
        pos["primary_entry_avg"] = primary["avg_entry_price"]
        pos["primary_entry_qty"] = primary.get("quantity")
        if projection.get("primary_position_idx") == PHYSICAL_LONG_POSITION_IDX:
            pos["long_entry_avg"] = primary["avg_entry_price"]
            if primary.get("quantity"):
                pos["long_size"] = primary["quantity"]
        else:
            pos["short_entry_avg"] = primary["avg_entry_price"]
            if primary.get("quantity"):
                pos["short_size"] = primary["quantity"]
    mp = projection.get("mark_price")
    if mp not in (None, ""):
        pos["mark_price"] = str(mp)
    out["position"] = pos
    out["canonical_projection"] = projection
    hedge = projection.get("hedge_order")
    if hedge:
        out["hedge_order_projection"] = hedge
    try:
        from .hlm_execution_trace_obs_v1 import emit_chart_projection

        emit_chart_projection(
            kind="panel",
            symbol=str(projection.get("symbol") or "") or None,
            live_setup_id=str(projection.get("live_setup_id") or "") or None,
            payload={
                "trade_generation": projection.get("trade_generation"),
                "panel_long_entry_avg": pos.get("long_entry_avg"),
                "panel_short_entry_avg": pos.get("short_entry_avg"),
                "panel_primary_entry_avg": pos.get("primary_entry_avg"),
                "panel_long_size": pos.get("long_size"),
                "panel_short_size": pos.get("short_size"),
                "backend_primary_avg": (projection.get("primary_entry") or {}).get("avg_entry_price"),
            },
        )
        backend_avg = (projection.get("primary_entry") or {}).get("avg_entry_price")
        panel_avg = pos.get("primary_entry_avg") or pos.get("long_entry_avg")
        if backend_avg and panel_avg and str(backend_avg) != str(panel_avg):
            emit_chart_projection(
                kind="price_mismatch",
                symbol=str(projection.get("symbol") or "") or None,
                live_setup_id=str(projection.get("live_setup_id") or "") or None,
                payload={
                    "lost_at": "panel_projection",
                    "backend_confirmed_avg": backend_avg,
                    "panel_value": panel_avg,
                    "trade_generation": projection.get("trade_generation"),
                },
            )
    except Exception:
        pass
    return out