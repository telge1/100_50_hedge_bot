"""Authoritative initial_long_tp price from LIVE chart drawings (no PREPARE LONG required)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_transfer_v1 import collect_sim_hlines
from .hlm_setup_lane_v1 import live_chart_setup_id


def _normalize_tp(symbol: str, raw: Decimal) -> str:
    px = round_trade_price(symbol.upper(), raw)
    if px <= 0:
        raise HlmHedgeValidationError("initial_long_tp_price must be positive")
    return format(px, "f")


def resolve_initial_long_tp_from_chart(
    session: Any,
    *,
    symbol: str,
    hedge_setup_id: str | None = None,
) -> dict[str, Any]:
    """
  Scan active LIVE-lane hlines for hedge_action initial_long_tp.
  Returns price + drawing_id or validation error on ambiguity.
    """
    sym = symbol.upper()
    base = str(hedge_setup_id or "").strip()
    if not base:
        from .hlm_setup_registry_v1 import setup_id_for_symbol

        base = setup_id_for_symbol(sym) or ""
    setup_filter = live_chart_setup_id(base) if base else None
    rows = collect_sim_hlines(session, sym, active_setup_id=setup_filter)
    matches = [
        r
        for r in rows
        if str(r.get("hedge_action") or "") == "initial_long_tp" and r.get("price") is not None
    ]
    if not matches:
        return {"ok": True, "price": None, "drawing_ids": []}
    if len(matches) > 1:
        prices = {_normalize_tp(sym, Decimal(str(r["price"]))) for r in matches}
        if len(prices) > 1:
            return {
                "ok": False,
                "error": "ambiguous_initial_long_tp_drawings",
                "drawing_ids": [str(r.get("drawing_id") or "") for r in matches],
                "prices": sorted(prices),
            }
    row = matches[0]
    price = _normalize_tp(sym, Decimal(str(row["price"])))
    return {
        "ok": True,
        "price": price,
        "drawing_id": str(row.get("drawing_id") or ""),
        "drawing_ids": [str(r.get("drawing_id") or "") for r in matches],
    }


def apply_authoritative_initial_long_tp_to_preview(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str | None = None,
    persist_exit_state: bool = True,
) -> dict[str, Any]:
    """Merge chart authority into preview.strategy and optionally hlm_exit_levels."""
    sym = str(symbol or preview.get("symbol") or "").upper()
    base = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    if session_doc_dynamic_armed(preview):
        return {"ok": True, "skipped": "dynamic_exits_armed"}
    resolved = resolve_initial_long_tp_from_chart(session, symbol=sym, hedge_setup_id=base)
    if not resolved.get("ok"):
        return resolved
    price = resolved.get("price")
    strat = dict(preview.get("strategy") or {})
    if price is None:
        if not strat.get("initial_long_tp_price"):
            strat["exit_phase"] = strat.get("exit_phase") or "dynamic"
        preview["strategy"] = strat
        return {"ok": True, "skipped": "no_initial_long_tp_on_chart", "preview": preview}
    old = strat.get("initial_long_tp_price")
    strat["initial_long_tp_price"] = price
    strat["exit_phase"] = "initial"
    preview["strategy"] = strat
    if persist_exit_state and not session_doc_dynamic_armed(preview):
        from .hlm_exit_phase_v1 import persist_initial_long_tp

        persist_initial_long_tp(hedge_setup_id=base, symbol=sym, price=Decimal(price))
    return {
        "ok": True,
        "price": price,
        "previous_price": old,
        "drawing_id": resolved.get("drawing_id"),
        "preview": preview,
    }


def session_doc_dynamic_armed(preview_or_session: dict[str, Any]) -> bool:
    if preview_or_session.get("dynamic_exits_armed"):
        return True
    strat = preview_or_session.get("strategy") or {}
    if str(strat.get("exit_phase") or "") == "dynamic" and not strat.get("initial_long_tp_price"):
        return False
    return False