"""REAL panel fields for combined BE and confirmed exit legs (no SIM accounting)."""

from __future__ import annotations

from typing import Any

from .hlm_live_real_be_exit_overlay_v1 import combined_be_for_real_session, confirmed_exit_price
from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed


def build_initial_long_tp_chart_binding(session: dict[str, Any]) -> dict[str, Any]:
    """Chart binding for blue initial_long_tp hedge line vs canonical exit overlays."""
    dynamic = bool(session.get("dynamic_exits_armed"))
    leg = dict((session.get("exit_legs") or {}).get("long_tp") or {})
    phase = "dynamic" if dynamic else "initial"
    base: dict[str, Any] = {
        "phase": phase,
        "suppress_canonical_long_tp_overlay": not dynamic,
        "real_session_active": bool(session.get("real_session_active")),
    }
    if dynamic:
        base["initial_tp_ownership_retired"] = str(leg.get("exit_phase_owner") or "") == "initial"
        base["blue_line_exchange_draggable"] = False
        return base
    if not session.get("real_session_active"):
        base["blue_line_exchange_draggable"] = False
        return base
    status = str(leg.get("confirmation_status") or leg.get("sync_status") or "")
    confirmed_px = leg.get("exchange_confirmed_price") or leg.get("confirmed_price")
    requested_px = leg.get("requested_normalized_price")
    display_px = confirmed_px or (requested_px if status in ("api_ack_pending_rest", "api_ack_only") else None)
    base.update(
        {
            "authoritative_price": str(display_px) if display_px not in (None, "") else None,
            "confirmation_status": status or None,
            "exchange_confirmed": leg_is_exchange_confirmed(leg),
            "pending_rest": status == "api_ack_pending_rest",
            "exit_phase_owner": leg.get("exit_phase_owner") or "initial",
            "blue_line_exchange_draggable": not dynamic,
            "sync_chart_price_from_exit_legs": bool(display_px),
        }
    )
    return base


def project_initial_long_tp_chart_for_real_state(
    session: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    workspace_session: Any | None = None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Light/full REAL state projection: chart binding + session identity + drawing id."""
    _ = preview
    bind = build_initial_long_tp_chart_binding(session)
    sym = str(symbol or "").strip().upper()
    sid = str(live_setup_id or "").strip()
    bind["symbol"] = sym
    bind["live_setup_id"] = sid
    tg = session.get("trade_generation")
    if tg is not None:
        bind["trade_generation"] = tg
    if workspace_session is not None and sym:
        from .hlm_live_initial_long_tp_authority_v1 import resolve_initial_long_tp_from_chart

        base_setup = sid.replace("-live", "")
        resolved = resolve_initial_long_tp_from_chart(
            workspace_session,
            symbol=sym,
            hedge_setup_id=base_setup or None,
        )
        if resolved.get("ok") and resolved.get("drawing_id"):
            bind["authoritative_sim_drawing_id"] = str(resolved["drawing_id"])
        if resolved.get("error") == "ambiguous_initial_long_tp_drawings":
            bind["drawing_identity_ambiguous"] = True
    return bind


def enrich_real_exit_status_fields(
    base: dict[str, Any],
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
) -> dict[str, Any]:
    out = dict(base)
    sid = setup_id.replace("-live", "")
    sym = symbol.upper()
    be = combined_be_for_real_session(session, hedge_setup_id=sid, symbol=sym)
    if be and be.get("price"):
        out["combined_be"] = be
        pnl = dict(out.get("pnl") or {})
        pnl["break_even"] = be.get("price")
        out["pnl"] = pnl

    dynamic = bool(session.get("dynamic_exits_armed"))
    exit_levels = dict(out.get("exit_levels") or {})
    exit_levels.update(
        {
            "exit_status": "REAL",
            "exit_phase": "dynamic" if dynamic else "initial",
            "hedge_setup_id": sid,
            "symbol": sym,
            "trade_generation": session.get("trade_generation"),
        }
    )
    long_tp = confirmed_exit_price(session, "long_tp")
    short_tp = confirmed_exit_price(session, "short_sl")
    if long_tp:
        exit_levels["long_tp_price"] = long_tp
    if short_tp:
        exit_levels["short_sl_price"] = short_tp
    overrides = session.get("manual_exit_overrides") or {}
    if overrides.get("long_tp"):
        exit_levels["long_tp_manual_override"] = overrides.get("long_tp")
    if overrides.get("short_sl"):
        exit_levels["short_sl_manual_override"] = overrides.get("short_sl")
    out["exit_levels"] = exit_levels

    legs_panel: dict[str, Any] = {}
    for leg in ("long_tp", "short_sl"):
        row = dict((session.get("exit_legs") or {}).get(leg) or {})
        if not row:
            continue
        legs_panel[leg] = {
            "confirmed_price": row.get("exchange_confirmed_price") or row.get("confirmed_price"),
            "requested_normalized_price": row.get("requested_normalized_price"),
            "confirmation_status": row.get("confirmation_status") or row.get("sync_status"),
            "position_idx": row.get("position_idx"),
            "manual_override": overrides.get(leg),
            "exchange_confirmed": leg_is_exchange_confirmed(row),
            "last_exchange_response": row.get("last_exchange_response"),
            "applied_exit_revision": row.get("applied_exit_revision"),
        }
    out["exit_orders"] = {
        "schema": "hlm_real_exit_legs_v1",
        "safety_status": "REAL",
        "trade_generation": session.get("trade_generation"),
        "legs": legs_panel,
    }
    out["manual_exit_overrides"] = dict(overrides)
    meta = dict(session.get("manual_exit_override_meta") or {})
    if meta:
        out["manual_exit_override_meta"] = meta
    if session.get("real_session_active") or session.get("pending_entry_session_active"):
        from .hlm_live_store_v1 import live_setup_id_from_hedge

        live_sid = live_setup_id_from_hedge(sid) if sid else ""
        out["initial_long_tp_chart"] = project_initial_long_tp_chart_for_real_state(
            session,
            symbol=sym,
            live_setup_id=live_sid,
            workspace_session=None,
            preview=None,
        )
    return out