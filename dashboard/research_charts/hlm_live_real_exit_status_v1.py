"""REAL panel fields for combined BE and confirmed exit legs (no SIM accounting)."""

from __future__ import annotations

from typing import Any

from .hlm_live_real_be_exit_overlay_v1 import combined_be_for_real_session, confirmed_exit_price
from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed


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
    return out