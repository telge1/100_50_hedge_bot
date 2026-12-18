"""Exactly one draggable entry overlay (prepared XOR real pending)."""

from __future__ import annotations

from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_amend_v1 import resolve_entry_open_order
from .hlm_live_order_terminal_v1 import _norm_status
from .hlm_live_pending_entry_v1 import pending_entry_session_active


def _exit_kind(meta: dict[str, Any]) -> str:
    return str((meta or {}).get("hlm_exit_kind") or "")


def entry_coordination_active(
    session: dict[str, Any] | None,
    *,
    status: dict[str, Any] | None = None,
) -> bool:
    if status and (status.get("pending_entry_session_active") or status.get("real_entry_coordination_active")):
        return True
    if (status or {}).get("real_pending_entry", {}).get("active"):
        return True
    if not session:
        return False
    if session.get("entry_submit_inflight") or session.get("entry_amend_inflight"):
        return True
    if pending_entry_session_active(session):
        return True
    if session.get("real_session_active"):
        return True
    return False


def real_entry_overlay_should_render(session: dict[str, Any] | None, *, open_orders: list[dict[str, Any]] | None = None) -> bool:
    if not session or session.get("entry_cancelled"):
        return False
    if pending_entry_session_active(session):
        return True
    if session.get("entry_submit_inflight"):
        return True
    row = (session.get("order_map") or {}).get(LIVE_ENTRY_REF)
    if not row:
        return False
    open_row = resolve_entry_open_order(
        symbol=str(session.get("symbol") or ""),
        setup_id=str(session.get("live_setup_id") or ""),
        session=session,
        open_orders=open_orders,
    )
    if open_row:
        st = _norm_status(str(open_row.get("orderStatus") or ""))
        leaves = str(open_row.get("leavesQty") or open_row.get("qty") or "0")
        try:
            leaves_f = float(leaves)
        except (TypeError, ValueError):
            leaves_f = 0.0
        return st not in ("filled", "cancelled", "deactivated", "rejected") and leaves_f > 0
    if session.get("entry_submit_status") == "ORDER_CONFIRMED":
        return False
    return bool(row.get("order_id") or row.get("order_link_id"))


def strip_conflicting_entry_overlays(
    overlays: list[dict[str, Any]],
    *,
    hedge_setup_id: str,
    session: dict[str, Any] | None = None,
    status: dict[str, Any] | None = None,
    open_orders: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    setup = str(hedge_setup_id or "").replace("-live", "")
    prepared_id = overlay_id(setup, "long_limit_prepared")
    real_id = overlay_id(setup, "long_limit_real")
    coord = entry_coordination_active(session, status=status)
    show_real = real_entry_overlay_should_render(session, open_orders=open_orders)

    out: list[dict[str, Any]] = []
    for o in overlays:
        if not isinstance(o, dict):
            continue
        oid = str(o.get("id") or "")
        kind = _exit_kind(o.get("metadata") or {})
        if kind == "long_limit_prepared":
            if coord:
                continue
        if kind == "long_limit_real":
            if not show_real and coord:
                continue
            if oid and oid != real_id and kind == "long_limit_real":
                continue
        if oid in (prepared_id, real_id):
            meta = dict(o.get("metadata") or {})
            if oid == prepared_id and coord:
                continue
            if oid == real_id and not show_real:
                continue
        out.append(o)
    return out


def overlay_response_revision(status: dict[str, Any] | None, session: dict[str, Any] | None) -> str:
    parts: list[str] = []
    if session:
        parts.append(f"gen{session.get('entry_order_link_generation') or 0}")
        omap = (session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
        parts.append(str(omap.get("order_link_id") or ""))
        parts.append(str(session.get("updated_at") or ""))
    if status:
        parts.append(str(status.get("mode") or ""))
        parts.append("1" if status.get("pending_entry_session_active") else "0")
    return "|".join(parts)