"""Fail-closed guard: reject LIVE preview drags that resurrect stale chart geometry."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val))
    except Exception:
        return None


def _tick_equal(sym: str, a: Decimal, b: Decimal) -> bool:
    return round_trade_price(sym, a) == round_trade_price(sym, b)


def assess_stale_chart_drag_commit(
    *,
    symbol: str,
    authoritative_preview_exchange: Decimal,
    request_exchange: Decimal,
    workspace_drawing_exchange: Decimal | None = None,
    chart_drag_start_exchange: Decimal | None = None,
) -> dict[str, Any] | None:
    """
    Return a block payload when a drag commit would apply iframe/workspace stale geometry
    against the authoritative preview exchange price. None means proceed.
    """
    sym = symbol.upper()
    auth = round_trade_price(sym, authoritative_preview_exchange)
    req = round_trade_price(sym, request_exchange)

    if _tick_equal(sym, req, auth):
        return None

    start = chart_drag_start_exchange
    if start is not None:
        start_r = round_trade_price(sym, start)
        if _tick_equal(sym, req, start_r) and not _tick_equal(sym, auth, start_r):
            return {
                "error": "stale_chart_geometry",
                "reason": "drag_release_matches_stale_chart_start",
                "revert_price": format(auth, "f"),
                "authoritative_preview_exchange": format(auth, "f"),
                "chart_drag_start_exchange": format(start_r, "f"),
                "request_exchange": format(req, "f"),
            }

    draw = workspace_drawing_exchange
    if draw is not None:
        draw_r = round_trade_price(sym, draw)
        if _tick_equal(sym, req, draw_r) and not _tick_equal(sym, auth, draw_r):
            return {
                "error": "stale_chart_geometry",
                "reason": "drag_release_matches_stale_workspace_drawing",
                "revert_price": format(auth, "f"),
                "authoritative_preview_exchange": format(auth, "f"),
                "workspace_drawing_exchange": format(draw_r, "f"),
                "request_exchange": format(req, "f"),
            }

    return None


def workspace_drawing_exchange_price(session: Any, *, drawing_id: str, symbol: str) -> Decimal | None:
    if not drawing_id or drawing_id not in session.drawings:
        return None
    d = session.drawings.get_drawing(drawing_id)
    if str(d.symbol or "").upper() != symbol.upper():
        return None
    return _dec(d.price)