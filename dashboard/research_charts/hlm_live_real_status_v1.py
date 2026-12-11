"""HLM panel status when REAL session is active — REAL SSOT over manual-sim prepared."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def enrich_hlm_status_from_real_session(
    base: dict[str, Any],
    symbol: str,
    session: dict[str, Any],
    *,
    lines: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_store_v1 import load_preview, live_setup_id_from_hedge, resolve_live_preview_dir
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    sym = symbol.upper()
    setup = setup_id_for_symbol(sym)
    out = dict(base)
    out["mode"] = "REAL_ACTIVE"
    out["simulation"] = False
    out["simulation_lab"] = False
    out["data_source"] = "HLM_LIVE_REAL"
    out["snapshot_status"] = "active"
    out["not_live_filled"] = False
    out["real_session_active"] = bool(session.get("real_session_active"))
    out["pending_entry_session_active"] = pending_entry_session_active(session)
    out["lines"] = list(lines or base.get("lines") or [])

    preview = None
    if setup:
        sid = live_setup_id_from_hedge(setup)
        preview = load_preview(sym, sid, root=resolve_live_preview_dir())

    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    long_qty = Decimal("0")
    long_avg = None
    if preview:
        ref = preview.get("exchange_snapshot_ref") or {}
        rd = preview.get("readiness") or {}
        try:
            long_qty = Decimal(str(ref.get("long_qty") if ref.get("long_qty") is not None else rd.get("long_size") or "0"))
        except Exception:
            long_qty = Decimal("0")
        long_avg = ref.get("long_avg") or rd.get("long_avg")
        if long_qty <= 0:
            try:
                planned = (preview.get("strategy") or {}).get("planned_long_qty")
                if planned not in (None, ""):
                    long_qty = Decimal(str(planned))
            except Exception:
                pass
    try:
        hedge_short = Decimal(str(lc.get("hedge_cum_filled_qty") or "0"))
    except Exception:
        hedge_short = Decimal("0")
    from .hlm_live_entry_fill_authority_v1 import (
        authoritative_long_entry_fill_price,
        authoritative_short_entry_fill_price,
    )

    long_fill_px = authoritative_long_entry_fill_price(session)
    short_fill_px = authoritative_short_entry_fill_price(session)
    if long_fill_px and long_qty > 0:
        long_avg = long_fill_px
    snap_short = short_fill_px
    pos = dict(out.get("position") or {})
    pos.update(
        {
            "long_size": format(long_qty, "f") if long_qty > 0 else "0",
            "long_entry_avg": long_avg,
            "short_size": format(hedge_short, "f") if hedge_short > 0 else (pos.get("short_size") or "0"),
            "short_entry_avg": snap_short or pos.get("short_entry_avg"),
            "current_hedge_pct": pos.get("current_hedge_pct"),
            "mark_price": pos.get("mark_price"),
        }
    )
    out["position"] = pos
    lab = dict(out.get("manual_sim_lab") or {})
    lab["simulation_lab_active"] = False
    lab["real_session_supersedes"] = True
    out["manual_sim_lab"] = lab
    if lc.get("hedge_state"):
        out["hedge_lifecycle_p1hfg"] = lc
    from .hlm_live_real_open_pnl_v1 import enrich_real_open_pnl_status_fields

    out = enrich_real_open_pnl_status_fields(out, symbol=sym, session=session)
    if setup:
        from .hlm_live_real_exit_status_v1 import enrich_real_exit_status_fields

        out = enrich_real_exit_status_fields(out, symbol=sym, setup_id=setup, session=session)
    return out