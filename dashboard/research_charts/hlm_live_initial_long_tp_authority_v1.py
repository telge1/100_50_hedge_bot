"""Authoritative initial TP price from LIVE chart drawings (profile-parametrized)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.core.direction.profile import DirectionProfile, LONG_PRIMARY_PROFILE, profile_for_side

from .hlm_direction_config_v1 import initial_tp_mapping_for_preview, primary_side_from_preview
from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_transfer_v1 import collect_sim_hlines


def _profile_for_preview(preview: dict[str, Any]) -> DirectionProfile:
    return profile_for_side(primary_side_from_preview(preview))


def _normalize_tp(symbol: str, raw: Decimal, *, strategy_price_key: str) -> str:
    px = round_trade_price(symbol.upper(), raw)
    if px <= 0:
        raise HlmHedgeValidationError(f"{strategy_price_key} must be positive")
    return format(px, "f")


def _live_lane_setup_filter(
    base: str,
    *,
    symbol: str,
    preview: dict[str, Any] | None,
) -> str:
    from .hlm_setup_lane_v1 import active_setup_id_for_live_lane, live_chart_setup_id

    live_id = active_setup_id_for_live_lane(preview, symbol=symbol)
    return live_id or live_chart_setup_id(base)


def _initial_tp_chart_setup_filter(
    base: str,
    *,
    symbol: str,
    preview: dict[str, Any] | None,
    session_doc: dict[str, Any] | None = None,
) -> str | None:
    from .hlm_setup_lane_v1 import sim_chart_setup_id

    if not base:
        return None
    sess = session_doc
    if sess is None and preview is not None:
        try:
            from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview

            sess = _load_real_session_doc_for_preview(preview, symbol=symbol)
        except Exception:
            sess = None
    if sess and bool(sess.get("real_session_active")):
        return _live_lane_setup_filter(base, symbol=symbol, preview=preview)
    if preview is not None and str(preview.get("live_setup_id") or "").strip().endswith("-live"):
        return _live_lane_setup_filter(base, symbol=symbol, preview=preview)
    if preview is None and session_doc is not None:
        return _live_lane_setup_filter(base, symbol=symbol, preview=preview)
    return sim_chart_setup_id(base)


def resolve_initial_tp_from_chart(
    session: Any,
    *,
    symbol: str,
    hedge_setup_id: str | None = None,
    profile: DirectionProfile | None = None,
    hedge_action: str | None = None,
    preview: dict[str, Any] | None = None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Scan chart hedge hlines for profile initial TP hedge_action (SIM lane pre-REAL; LIVE when REAL active)."""
    prof = profile or LONG_PRIMARY_PROFILE
    action = str(hedge_action or prof.initial_tp_hedge_action)
    sym = symbol.upper()
    base = str(hedge_setup_id or "").strip()
    if not base:
        from .hlm_setup_registry_v1 import setup_id_for_symbol

        base = setup_id_for_symbol(sym) or ""
    setup_filter = _initial_tp_chart_setup_filter(
        base, symbol=sym, preview=preview, session_doc=session_doc
    )
    rows = collect_sim_hlines(session, sym, active_setup_id=setup_filter)
    price_key = prof.initial_tp_strategy_price_key
    matches = [
        r
        for r in rows
        if str(r.get("hedge_action") or "") == action and r.get("price") is not None
    ]
    if not matches:
        return {"ok": True, "price": None, "drawing_ids": []}
    if len(matches) > 1:
        prices = {
            _normalize_tp(sym, Decimal(str(r["price"])), strategy_price_key=price_key) for r in matches
        }
        if len(prices) > 1:
            err = f"ambiguous_{action}_drawings"
            if action == "initial_long_tp":
                err = "ambiguous_initial_long_tp_drawings"
            return {
                "ok": False,
                "error": err,
                "drawing_ids": [str(r.get("drawing_id") or "") for r in matches],
                "prices": sorted(prices),
            }
    row = matches[0]
    price = _normalize_tp(sym, Decimal(str(row["price"])), strategy_price_key=price_key)
    return {
        "ok": True,
        "price": price,
        "drawing_id": str(row.get("drawing_id") or ""),
        "drawing_ids": [str(r.get("drawing_id") or "") for r in matches],
        "hedge_action": action,
    }


def resolve_initial_long_tp_from_chart(
    session: Any,
    *,
    symbol: str,
    hedge_setup_id: str | None = None,
    preview: dict[str, Any] | None = None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return resolve_initial_tp_from_chart(
        session,
        symbol=symbol,
        hedge_setup_id=hedge_setup_id,
        profile=LONG_PRIMARY_PROFILE,
        hedge_action="initial_long_tp",
        preview=preview,
        session_doc=session_doc,
    )


def resolve_initial_short_tp_from_chart(
    session: Any,
    *,
    symbol: str,
    hedge_setup_id: str | None = None,
    preview: dict[str, Any] | None = None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from hlm.core.direction.profile import SHORT_PRIMARY_PROFILE

    return resolve_initial_tp_from_chart(
        session,
        symbol=symbol,
        hedge_setup_id=hedge_setup_id,
        profile=SHORT_PRIMARY_PROFILE,
        hedge_action="initial_short_tp",
        preview=preview,
        session_doc=session_doc,
    )


def apply_authoritative_initial_tp_to_preview(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str | None = None,
    persist_exit_state: bool = True,
    profile: DirectionProfile | None = None,
) -> dict[str, Any]:
    """Merge chart authority into preview.strategy (+ exit-state on change only)."""
    prof = profile or _profile_for_preview(preview)
    sym = str(symbol or preview.get("symbol") or "").upper()
    base = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    price_key = prof.initial_tp_strategy_price_key
    if session_doc_dynamic_armed(preview, profile=prof):
        return {"ok": True, "skipped": "dynamic_exits_armed"}
    resolved = resolve_initial_tp_from_chart(
        session, symbol=sym, hedge_setup_id=base, profile=prof, preview=preview
    )
    if not resolved.get("ok"):
        return resolved
    price = resolved.get("price")
    strat = dict(preview.get("strategy") or {})
    if price is None:
        if not strat.get(price_key):
            strat["exit_phase"] = strat.get("exit_phase") or "dynamic"
        preview["strategy"] = strat
        skip = "no_initial_long_tp_on_chart"
        if prof.initial_tp_hedge_action == "initial_short_tp":
            skip = "no_initial_short_tp_on_chart"
        return {"ok": True, "skipped": skip, "preview": preview}
    old = strat.get(price_key)
    strat[price_key] = price
    strat["exit_phase"] = "initial"
    preview["strategy"] = strat
    if persist_exit_state and not session_doc_dynamic_armed(preview, profile=prof):
        from .hlm_exit_phase_v1 import persist_initial_tp_for_profile

        persist_initial_tp_for_profile(
            hedge_setup_id=base,
            symbol=sym,
            price=Decimal(price),
            profile=prof,
        )
    return {
        "ok": True,
        "price": price,
        "previous_price": old,
        "drawing_id": resolved.get("drawing_id"),
        "preview": preview,
        "hedge_action": prof.initial_tp_hedge_action,
    }


def apply_authoritative_initial_long_tp_to_preview(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str | None = None,
    persist_exit_state: bool = True,
) -> dict[str, Any]:
    return apply_authoritative_initial_tp_to_preview(
        session,
        preview,
        symbol=symbol,
        persist_exit_state=persist_exit_state,
        profile=LONG_PRIMARY_PROFILE,
    )


def apply_authoritative_initial_short_tp_to_preview(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str | None = None,
    persist_exit_state: bool = True,
) -> dict[str, Any]:
    from hlm.core.direction.profile import SHORT_PRIMARY_PROFILE

    return apply_authoritative_initial_tp_to_preview(
        session,
        preview,
        symbol=symbol,
        persist_exit_state=persist_exit_state,
        profile=SHORT_PRIMARY_PROFILE,
    )


def session_doc_dynamic_armed(
    preview_or_session: dict[str, Any],
    *,
    profile: DirectionProfile | None = None,
) -> bool:
    if preview_or_session.get("dynamic_exits_armed"):
        return True
    prof = profile or _profile_for_preview(preview_or_session)
    strat = preview_or_session.get("strategy") or {}
    price_key = prof.initial_tp_strategy_price_key
    if str(strat.get("exit_phase") or "") == "dynamic" and not strat.get(price_key):
        return False
    return False