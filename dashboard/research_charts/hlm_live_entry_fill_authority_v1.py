"""Authoritative REAL entry fill prices for chart overlays (current trade generation only)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_central_post_fill_reconcile_v1 import confirmed_snapshot
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def _trade_generation(session: dict[str, Any]) -> int | None:
    raw = session.get("trade_generation")
    if raw in (None, ""):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _generation_matches(session: dict[str, Any], other: Any) -> bool:
    tg = _trade_generation(session)
    if tg is None or other in (None, ""):
        return True
    try:
        return int(other) == tg
    except (TypeError, ValueError):
        return False


def clear_obsolete_real_entry_fill_fields(session: dict[str, Any]) -> bool:
    """Drop top-level entry-fill fields that do not belong to the current trade_generation."""
    changed = False
    for key in ("entry_fill_price_exchange", "confirmed_entry_fill_price"):
        if key in session:
            session.pop(key, None)
            changed = True
    omap = dict(session.get("order_map") or {})
    row = dict(omap.get(LIVE_ENTRY_REF) or {})
    if row:
        om_tg = row.get("trade_generation") or row.get("entry_trade_generation")
        if om_tg is not None and not _generation_matches(session, om_tg):
            omap.pop(LIVE_ENTRY_REF, None)
            session["order_map"] = omap
            changed = True
    return changed


def authoritative_long_entry_fill_price(session: dict[str, Any]) -> str | None:
    """
    Current-generation long entry average for REAL market-entry overlay.
    Prefers Position Authority, then confirmed REST snapshot, then order_map.
    """
    from .hlm_live_real_projection_v1 import resolve_session_position_authority

    pa = resolve_session_position_authority(session, symbol=str(session.get("symbol") or ""))
    if pa:
        avg = pa.get("long_avg_price")
        qty = pa.get("current_long_qty")
        try:
            if avg not in (None, "") and Decimal(str(qty or "0")) > 0:
                return str(avg)
        except Exception:
            pass
    snap = confirmed_snapshot(session)
    tg = _trade_generation(session)
    if snap:
        snap_tg = snap.get("trade_generation")
        if snap_tg is not None and tg is not None and int(snap_tg) != tg:
            try:
                from .hlm_execution_trace_obs_v1 import emit_chart_projection

                emit_chart_projection(
                    kind="stale_generation",
                    symbol=str(session.get("symbol") or "") or None,
                    live_setup_id=str(session.get("live_setup_id") or "") or None,
                    payload={
                        "source": "confirmed_snapshot",
                        "session_trade_generation": tg,
                        "snapshot_trade_generation": snap_tg,
                        "overlay": "long_entry_fill",
                    },
                )
            except Exception:
                pass
            snap = None
        if snap and _dec(snap.get("long_qty")) > 0:
            long_avg = snap.get("long_avg")
            if long_avg not in (None, ""):
                return str(long_avg)
    omap = (session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    om_px = omap.get("confirmed_limit_price")
    if om_px not in (None, "") and _generation_matches(
        session, omap.get("trade_generation") or omap.get("entry_trade_generation")
    ):
        return str(om_px)
    for src in (
        session.get("confirmed_entry_fill_price"),
        session.get("entry_fill_price_exchange"),
    ):
        if src not in (None, ""):
            return str(src)
    return None


def authoritative_short_entry_fill_price(session: dict[str, Any]) -> str | None:
    """Confirmed short position average for the active trade generation (hedge entry overlay)."""
    snap = confirmed_snapshot(session)
    tg = _trade_generation(session)
    if not snap:
        return None
    snap_tg = snap.get("trade_generation")
    if snap_tg is not None and tg is not None and int(snap_tg) != tg:
        try:
            from .hlm_execution_trace_obs_v1 import emit_chart_projection

            emit_chart_projection(
                kind="stale_generation",
                symbol=str(session.get("symbol") or "") or None,
                live_setup_id=str(session.get("live_setup_id") or "") or None,
                payload={
                    "source": "confirmed_snapshot",
                    "session_trade_generation": tg,
                    "snapshot_trade_generation": snap_tg,
                    "overlay": "short_entry_fill",
                },
            )
        except Exception:
            pass
        return None
    if _dec(snap.get("short_qty")) <= 0:
        return None
    short_avg = snap.get("short_avg")
    return str(short_avg) if short_avg not in (None, "") else None