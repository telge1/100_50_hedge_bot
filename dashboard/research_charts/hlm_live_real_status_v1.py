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
    from .hlm_flat_accounting_recovery_v1 import FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS, session_accounting_recovery_pending

    out["accounting_recovery_pending"] = session_accounting_recovery_pending(session)
    if out["accounting_recovery_pending"]:
        out["entry_submit_status"] = FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
        out["snapshot_status"] = "accounting_recovery_pending"
    out["lines"] = list(lines or base.get("lines") or [])

    preview = None
    if setup:
        sid = live_setup_id_from_hedge(setup)
        preview = load_preview(sym, sid, root=resolve_live_preview_dir())

    from .hlm_live_real_projection_v1 import (
        apply_projection_to_status_position,
        build_canonical_real_projection,
        resolve_session_position_authority,
    )

    authority = resolve_session_position_authority(session, symbol=sym)
    if authority and not session.get("position_authority"):
        session["position_authority"] = authority
    projection = build_canonical_real_projection(session, symbol=sym, preview=preview)
    out = apply_projection_to_status_position(out, projection)
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    pos = dict(out.get("position") or {})
    if not pos.get("long_size") and preview and not session.get("real_session_active"):
        ref = preview.get("exchange_snapshot_ref") or {}
        rd = preview.get("readiness") or {}
        try:
            planned_qty = Decimal(str(ref.get("long_qty") if ref.get("long_qty") is not None else rd.get("long_size") or "0"))
        except Exception:
            planned_qty = Decimal("0")
        if planned_qty <= 0:
            try:
                planned = (preview.get("strategy") or {}).get("planned_long_qty")
                if planned not in (None, ""):
                    planned_qty = Decimal(str(planned))
            except Exception:
                pass
        if planned_qty > 0:
            pos["long_size"] = format(planned_qty, "f")
            pos["long_entry_avg"] = pos.get("long_entry_avg") or ref.get("long_avg") or rd.get("long_avg")
    pos["current_hedge_pct"] = pos.get("current_hedge_pct")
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