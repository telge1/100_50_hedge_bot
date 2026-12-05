"""REAL hedge chart overlay exclusivity — SIM assign hlines must not steal drag from hedge_open_real."""

from __future__ import annotations

from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

_HEDGE_OPEN_ACTIONS = frozenset({"hedge_open_50", "re_hedge_50"})


def _exit_kind(meta: dict[str, Any]) -> str:
    return str((meta or {}).get("hlm_exit_kind") or "")


def real_hedge_open_overlay_active(
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not session or not session.get("real_session_active"):
        return None
    live_ref: str | None = None
    mapped: dict[str, Any] | None = None
    for ref, row in (session.get("order_map") or {}).items():
        if ref == LIVE_ENTRY_REF:
            continue
        if not isinstance(row, dict):
            continue
        oid = str(row.get("order_id") or "")
        action = str(row.get("hedge_action") or "")
        kind = str(row.get("chart_kind") or "")
        if oid and (action in _HEDGE_OPEN_ACTIONS or kind == "hedge_open_real"):
            live_ref = str(ref)
            mapped = dict(row)
            break
    if not mapped or not str(mapped.get("order_id") or ""):
        lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
        hoid = str(lc.get("hedge_order_id") or "")
        if not hoid:
            return None
        mapped = {
            "order_id": hoid,
            "order_link_id": lc.get("hedge_order_link_id"),
            "confirmed_trigger_price": lc.get("hedge_trigger_price"),
        }
    sim_did = str(mapped.get("drawing_id") or "")
    live_ref = live_ref or str(mapped.get("live_line_ref") or "")
    if preview:
        for line in preview.get("action_lines") or []:
            if not isinstance(line, dict):
                continue
            ref = str(line.get("live_line_ref") or "")
            ex_oid = str(line.get("exchange_order_id") or "")
            if live_ref and ref == live_ref:
                sim_did = sim_did or str(line.get("sim_drawing_id") or "")
                break
            if ex_oid and ex_oid == str(mapped.get("order_id") or ""):
                sim_did = sim_did or str(line.get("sim_drawing_id") or "")
                live_ref = ref or live_ref
                break
        if not sim_did:
            for line in preview.get("action_lines") or []:
                if str(line.get("hedge_action") or "") == "hedge_open_50":
                    sim_did = str(line.get("sim_drawing_id") or "")
                    live_ref = live_ref or str(line.get("live_line_ref") or "")
                    break
    return {
        "live_line_ref": live_ref,
        "order_id": str(mapped.get("order_id") or ""),
        "sim_drawing_id": sim_did,
    }


def overlay_conflicts_with_real_hedge_open(
    o: dict[str, Any],
    *,
    hedge_setup_id: str,
    bind: dict[str, Any],
) -> bool:
    if not isinstance(o, dict):
        return False
    setup = str(hedge_setup_id or "").replace("-live", "")
    real_oid = overlay_id(setup, "hedge_open_real")
    oid = str(o.get("id") or "")
    meta = o.get("metadata") or {}
    kind = _exit_kind(meta)
    if kind == "hedge_open_real":
        return bool(oid and oid != real_oid)
    sim_did = str(bind.get("sim_drawing_id") or "")
    order_id = str(bind.get("order_id") or "")
    if sim_did:
        did = str(meta.get("drawing_id") or "")
        if did == sim_did or oid == f"{sim_did}:line" or oid == sim_did:
            return True
    action = str(meta.get("hedge_action") or "")
    if action == "hedge_open_50" and not kind:
        if order_id and str(meta.get("exchange_order_id") or meta.get("hlm_live_real_order_id") or "") == order_id:
            return True
        if sim_did and str(meta.get("drawing_id") or "") == sim_did:
            return True
        if sim_did:
            return False
        return True
    return False


def strip_conflicting_hedge_drawing_overlays(
    overlays: list[dict[str, Any]],
    *,
    hedge_setup_id: str,
    session: dict[str, Any] | None = None,
    preview: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    bind = real_hedge_open_overlay_active(session, preview)
    if not bind:
        return overlays
    return [
        o
        for o in overlays
        if isinstance(o, dict)
        and not overlay_conflicts_with_real_hedge_open(
            o, hedge_setup_id=hedge_setup_id, bind=bind
        )
    ]