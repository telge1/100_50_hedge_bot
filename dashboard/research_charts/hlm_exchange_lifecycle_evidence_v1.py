"""Lifecycle evidence from position + order authority (no fabricated execution ledger)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_order_authority_v1 import get_order_observation, observation_lifecycle_evidence


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    return d


def assess_primary_entry_lifecycle_evidence(
    session_doc: dict[str, Any],
    *,
    position_authority: dict[str, Any] | None,
    primary_position_idx: int = 1,
) -> dict[str, Any]:
    """
    Direction-neutral: primary leg idx from direction contract (default LONG-primary idx 1).
    Does not authorize coordinator bypass — evidence only.
    """
    sym = str(session_doc.get("symbol") or "").upper()
    omap = session_doc.get("order_map") or {}
    entry = dict(omap.get(LIVE_ENTRY_REF) or {}) if isinstance(omap, dict) else {}
    oid = str(entry.get("order_id") or "")
    link = str(entry.get("order_link_id") or "")
    obs = get_order_observation(symbol=sym, order_id=oid) if oid else None
    if obs is None and isinstance(session_doc.get("order_authority"), dict):
        oa = session_doc["order_authority"].get("by_order_id") or {}
        if oid and oid in oa:
            obs = get_order_observation(symbol=sym, order_id=oid)
    lifecycle = observation_lifecycle_evidence(obs) if obs else {}
    pa = position_authority or session_doc.get("position_authority") or {}
    if primary_position_idx == 1:
        pos_qty = _dec(pa.get("current_long_qty"))
        pos_state = pa.get("long_state")
    else:
        pos_qty = _dec(pa.get("current_short_qty"))
        pos_state = pa.get("short_state")
    order_filled = lifecycle.get("is_filled") is True
    position_active = pos_qty is not None and pos_qty > 0
    evidence_ok = order_filled and position_active
    return {
        "ok": evidence_ok,
        "order_id": oid,
        "order_link_id": link,
        "order_lifecycle": lifecycle,
        "primary_position_idx": primary_position_idx,
        "primary_position_qty": format(pos_qty, "f") if pos_qty is not None else None,
        "primary_position_state": pos_state,
        "order_filled": order_filled,
        "primary_position_active": position_active,
        "ledger_required_for_economics": True,
        "coordinator_bypass": False,
    }