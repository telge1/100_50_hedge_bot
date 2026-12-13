"""Authoritative position exposure for REAL order preparation (REST reconcile + confirmed snapshot)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_central_post_fill_reconcile_v1 import confirmed_snapshot, dependent_position_writes_blocked
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot


def _session_trade_generation(session_doc: dict[str, Any] | None) -> int | None:
    try:
        tg = (session_doc or {}).get("trade_generation")
        return int(tg) if tg is not None else None
    except (TypeError, ValueError):
        return None


def _dec_qty(raw: Any) -> Decimal:
    try:
        return Decimal(str(raw or "0"))
    except Exception:
        return Decimal("0")


def confirmed_snapshot_exchange_body(
    session_doc: dict[str, Any] | None,
    *,
    variant: str | None = None,
) -> dict[str, Any] | None:
    """REST-backed confirmed_position_snapshot → exchange_snapshot body for rebuild_order_preparation."""
    if not session_doc or dependent_position_writes_blocked(session_doc):
        return None
    snap = confirmed_snapshot(session_doc)
    if not snap:
        return None
    sess_tg = _session_trade_generation(session_doc)
    snap_tg = snap.get("trade_generation")
    if sess_tg is not None and snap_tg is not None:
        try:
            if int(sess_tg) != int(snap_tg):
                return None
        except (TypeError, ValueError):
            return None
    long_q = _dec_qty(snap.get("long_qty"))
    short_q = _dec_qty(snap.get("short_qty"))
    if long_q <= 0 and short_q <= 0:
        return None
    body: dict[str, Any] = {
        "data_source": "CONFIRMED_POSITION_SNAPSHOT",
        "variant": str(variant or snap.get("variant") or "B"),
        "long_qty": format(long_q, "f"),
        "short_qty": format(short_q, "f"),
        "open_orders": [],
    }
    if snap.get("long_avg") not in (None, ""):
        body["long_avg"] = str(snap.get("long_avg"))
    if snap.get("short_avg") not in (None, ""):
        body["short_avg"] = str(snap.get("short_avg"))
    return body


def merge_priority_hedge_prep_exchange_snapshot(
    rebuild_body: dict[str, Any],
    session_doc: dict[str, Any] | None,
    *,
    reconciled_snap: LiveExchangeSnapshot,
    priority_dispatch: bool,
    qty_hint: Any | None = None,
) -> dict[str, Any]:
    """When REST reconcile is stale-flat, use confirmed_position_snapshot for hedge prep only."""
    out = dict(rebuild_body or {})
    if not priority_dispatch:
        return out
    if reconciled_snap.long_qty > 0:
        return out
    confirmed_body = confirmed_snapshot_exchange_body(
        session_doc,
        variant=str(out.get("readiness_variant") or reconciled_snap.variant or "B"),
    )
    if not confirmed_body:
        return out
    hint_q = _dec_qty(qty_hint) if qty_hint is not None else None
    confirmed_long = _dec_qty(confirmed_body.get("long_qty"))
    if hint_q is not None and hint_q > 0 and confirmed_long > 0 and hint_q != confirmed_long:
        return out
    out["exchange_snapshot"] = confirmed_body
    out["readiness_variant"] = confirmed_body.get("variant") or out.get("readiness_variant")
    return out


def authoritative_long_qty_for_hedge_safety(
    reconciled_snap: LiveExchangeSnapshot,
    session_doc: dict[str, Any] | None,
    *,
    priority_dispatch: bool,
) -> Decimal:
    if reconciled_snap.long_qty > 0:
        return reconciled_snap.long_qty
    if not priority_dispatch:
        return reconciled_snap.long_qty
    confirmed_body = confirmed_snapshot_exchange_body(session_doc)
    if not confirmed_body:
        return reconciled_snap.long_qty
    return _dec_qty(confirmed_body.get("long_qty"))