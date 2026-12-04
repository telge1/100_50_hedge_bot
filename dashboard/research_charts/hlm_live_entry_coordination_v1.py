"""Generation-bound entry coordination payload for chart + HLM panel sync."""

from __future__ import annotations

from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_pending_entry_v1 import pending_entry_session_active


def entry_coordination_revision(session: dict[str, Any] | None) -> str:
    if not session:
        return "none"
    gen = int(session.get("entry_order_link_generation") or 0)
    status = str(session.get("entry_submit_status") or "")
    omap = (session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    oid = str(omap.get("order_id") or "")
    link = str(omap.get("order_link_id") or "")
    updated = str(session.get("updated_at") or "")
    inflight = (
        "1"
        if session.get("entry_amend_inflight")
        or session.get("entry_submit_inflight")
        or session.get("entry_cancel_inflight")
        else "0"
    )
    return f"g{gen}|{status}|{oid}|{link}|{inflight}|{updated}"


def build_entry_coordination_state(session: dict[str, Any] | None) -> dict[str, Any]:
    pending = pending_entry_session_active(session)
    real_active = bool(session and session.get("real_session_active"))
    coordination_active = bool(
        session
        and (
            pending
            or real_active
            or session.get("entry_amend_inflight")
            or session.get("entry_submit_inflight")
            or session.get("entry_cancel_inflight")
        )
    )
    omap = (session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {} if session else {}
    return {
        "entry_order_link_generation": int((session or {}).get("entry_order_link_generation") or 0),
        "entry_submit_status": str((session or {}).get("entry_submit_status") or ""),
        "pending_entry_session_active": pending,
        "real_session_active": real_active,
        "entry_coordination_active": coordination_active,
        "entry_amend_inflight": bool((session or {}).get("entry_amend_inflight")),
        "entry_submit_inflight": bool((session or {}).get("entry_submit_inflight")),
        "entry_cancel_inflight": bool((session or {}).get("entry_cancel_inflight")),
        "entry_coordination_revision": entry_coordination_revision(session),
        "live_entry_order_id": str(omap.get("order_id") or ""),
        "live_entry_order_link_id": str(omap.get("order_link_id") or ""),
        "confirmed_limit_price": str(omap.get("confirmed_limit_price") or (session or {}).get("entry_limit_price_exchange") or ""),
    }


def coordination_stale(client_revision: str | None, session: dict[str, Any] | None) -> bool:
    if not client_revision:
        return False
    return str(client_revision) != entry_coordination_revision(session)