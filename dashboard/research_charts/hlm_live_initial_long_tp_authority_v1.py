"""Authoritative initial TP price from chart + exchange leg (profile-parametrized)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.core.direction.profile import DirectionProfile, LONG_PRIMARY_PROFILE, profile_for_side

from .hlm_direction_config_v1 import primary_side_from_preview
from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed
from .hlm_live_transfer_v1 import collect_sim_hlines


def _profile_for_preview(preview: dict[str, Any]) -> DirectionProfile:
    return profile_for_side(primary_side_from_preview(preview))


def _normalize_tp(symbol: str, raw: Decimal, *, strategy_price_key: str) -> str:
    px = round_trade_price(symbol.upper(), raw)
    if px <= 0:
        raise HlmHedgeValidationError(f"{strategy_price_key} must be positive")
    return format(px, "f")


def _format_tp(symbol: str, raw: Any, *, strategy_price_key: str) -> str:
    return _normalize_tp(symbol.upper(), Decimal(str(raw)), strategy_price_key=strategy_price_key)


def _tp_prices_equal(symbol: str, a: Any, b: Any, *, strategy_price_key: str) -> bool:
    if a in (None, "") or b in (None, ""):
        return False
    try:
        return _format_tp(symbol, a, strategy_price_key=strategy_price_key) == _format_tp(
            symbol, b, strategy_price_key=strategy_price_key
        )
    except Exception:
        return str(a) == str(b)


def _load_real_session_for_preview(preview: dict[str, Any], *, symbol: str) -> dict[str, Any] | None:
    from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview

    return _load_real_session_doc_for_preview(preview, symbol=symbol)


def _initial_tp_leg(session_doc: dict[str, Any] | None, leg_key: str) -> dict[str, Any]:
    if not session_doc:
        return {}
    return dict((session_doc.get("exit_legs") or {}).get(leg_key) or {})


def _session_leg_authority_eligible(
    preview: dict[str, Any],
    session_doc: dict[str, Any],
    leg: dict[str, Any],
) -> str | None:
    """Canonical generation binding (preview_drag stale_trade_generation pattern). None if eligible."""
    if not session_doc.get("real_session_active"):
        return "real_session_inactive"
    sess_tg = session_doc.get("trade_generation")
    if sess_tg is None:
        return "missing_session_trade_generation"
    prev_tg = preview.get("trade_generation")
    if prev_tg is not None and int(prev_tg) != int(sess_tg):
        return "trade_generation_mismatch"
    leg_tg = leg.get("trade_generation")
    if leg_tg is not None and int(leg_tg) != int(sess_tg):
        return "leg_trade_generation_mismatch"
    return None


def _exchange_authority_price(leg: dict[str, Any]) -> str | None:
    """REST/ws-confirmed exchange price only — never API-ack request price alone."""
    if leg_is_exchange_confirmed(leg):
        px = leg.get("exchange_confirmed_price") or leg.get("confirmed_price")
        if px not in (None, ""):
            return str(px)
    status = str(leg.get("confirmation_status") or "")
    if status in ("api_ack_pending_rest", "api_ack_only"):
        prior = leg.get("rest_confirmed_trigger_price")
        if prior not in (None, ""):
            return str(prior)
    return None


def _initial_tp_drawing_retired(session_doc: dict[str, Any], profile: DirectionProfile) -> bool:
    if profile.is_long_primary():
        from .hlm_live_terminal_order_chart_v1 import initial_long_tp_drawing_retired

        return initial_long_tp_drawing_retired(session_doc)
    short_tp = dict((session_doc.get("exit_legs") or {}).get("short_tp") or {})
    if leg_is_exchange_confirmed(short_tp) and str(short_tp.get("exit_phase_owner") or "") == "dynamic":
        return True
    status = str(short_tp.get("confirmation_status") or short_tp.get("sync_status") or "").lower()
    if status in ("cancelled", "canceled", "exchange_cancelled", "obsolete_cancelled"):
        return True
    for row in (session_doc.get("order_map") or {}).values():
        if not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != "initial_short_tp":
            continue
        row_st = str(row.get("confirmation_status") or row.get("order_status") or "").lower()
        if row_st in ("cancelled", "canceled", "deactivated"):
            return True
    return False


def _state_initial_tp_price(state: Any, profile: DirectionProfile) -> Decimal | None:
    if state is None:
        return None
    key = profile.initial_tp_strategy_price_key
    if key == "initial_long_tp_price":
        return state.initial_long_tp_price
    return state.initial_short_tp_price


def _apply_exchange_leg_authority_to_preview(
    preview: dict[str, Any],
    *,
    session_doc: dict[str, Any],
    symbol: str,
    hedge_setup_id: str,
    confirmed_price: str,
    profile: DirectionProfile,
    persist_exit_state: bool = True,
) -> dict[str, Any]:
    if _initial_tp_drawing_retired(session_doc, profile):
        return {"ok": True, "skipped": "ownership_retired", "preview": preview}

    sym = symbol.upper()
    price_key = profile.initial_tp_strategy_price_key
    px = _format_tp(sym, confirmed_price, strategy_price_key=price_key)
    strat = dict(preview.get("strategy") or {})
    cur = strat.get(price_key)
    preview_aligned = _tp_prices_equal(sym, cur, px, strategy_price_key=price_key)

    cur_exit = None
    exit_aligned = True
    if persist_exit_state and not session_doc_dynamic_armed(preview, profile=profile):
        from .hlm_exit_phase_v1 import load_exit_state

        state = load_exit_state(hedge_setup_id, symbol=sym)
        cur_exit = _state_initial_tp_price(state, profile)
        exit_aligned = cur_exit is not None and _tp_prices_equal(sym, cur_exit, px, strategy_price_key=price_key)

    if preview_aligned and exit_aligned:
        return {
            "ok": True,
            "skipped": "already_aligned",
            "authority": "exchange_leg",
            "price": px,
            "preview": preview,
            "hedge_action": profile.initial_tp_hedge_action,
        }

    if preview_aligned and not exit_aligned:
        from .hlm_exit_phase_v1 import persist_initial_tp_for_profile

        persist_initial_tp_for_profile(
            hedge_setup_id=hedge_setup_id, symbol=sym, price=Decimal(px), profile=profile
        )
        return {
            "ok": True,
            "authority": "exchange_leg",
            "price": px,
            "preview_updated": False,
            "exit_state_persisted": True,
            "exit_state_only_alignment": True,
            "previous_exit_price": cur_exit,
            "preview": preview,
            "hedge_action": profile.initial_tp_hedge_action,
        }

    strat[price_key] = px
    strat["exit_phase"] = "initial"
    preview["strategy"] = strat
    exit_persisted = False
    if persist_exit_state and not session_doc_dynamic_armed(preview, profile=profile):
        from .hlm_exit_phase_v1 import persist_initial_tp_for_profile

        if cur_exit is None or not _tp_prices_equal(sym, cur_exit, px, strategy_price_key=price_key):
            persist_initial_tp_for_profile(
                hedge_setup_id=hedge_setup_id, symbol=sym, price=Decimal(px), profile=profile
            )
            exit_persisted = True
    return {
        "ok": True,
        "authority": "exchange_leg",
        "price": px,
        "previous_price": cur,
        "preview_updated": True,
        "exit_state_persisted": exit_persisted,
        "preview": preview,
        "hedge_action": profile.initial_tp_hedge_action,
    }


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
        sess = _load_real_session_for_preview(preview, symbol=symbol)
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
    """Merge exchange-confirmed leg or chart authority into preview.strategy (+ exit-state on change only)."""
    prof = profile or _profile_for_preview(preview)
    sym = str(symbol or preview.get("symbol") or "").upper()
    base = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    price_key = prof.initial_tp_strategy_price_key
    leg_key = prof.initial_tp_exit_leg_key

    session_doc = _load_real_session_for_preview(preview, symbol=sym)
    if session_doc_dynamic_armed(preview, profile=prof) or (
        session_doc and bool(session_doc.get("dynamic_exits_armed") or session_doc.get("setup_completed"))
    ):
        return {"ok": True, "skipped": "dynamic_exits_armed"}

    leg = _initial_tp_leg(session_doc, leg_key)
    real_active = bool(session_doc and session_doc.get("real_session_active"))

    if real_active and session_doc:
        ineligible = _session_leg_authority_eligible(preview, session_doc, leg)
        if ineligible:
            return {"ok": True, "skipped": ineligible, "preview": preview}
        leg_px = _exchange_authority_price(leg)
        if leg_px:
            return _apply_exchange_leg_authority_to_preview(
                preview,
                session_doc=session_doc,
                symbol=sym,
                hedge_setup_id=base,
                confirmed_price=leg_px,
                profile=prof,
                persist_exit_state=persist_exit_state,
            )
        status = str(leg.get("confirmation_status") or "")
        if status in ("api_ack_pending_rest", "api_ack_only"):
            return {
                "ok": True,
                "skipped": "initial_tp_amend_in_flight",
                "preview": preview,
            }

    resolved = resolve_initial_tp_from_chart(
        session, symbol=sym, hedge_setup_id=base, profile=prof, preview=preview, session_doc=session_doc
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
    if _tp_prices_equal(sym, strat.get(price_key), price, strategy_price_key=price_key):
        return {
            "ok": True,
            "skipped": "already_aligned",
            "authority": "chart",
            "price": price,
            "preview": preview,
            "hedge_action": prof.initial_tp_hedge_action,
        }
    old = strat.get(price_key)
    strat[price_key] = price
    strat["exit_phase"] = "initial"
    preview["strategy"] = strat
    if persist_exit_state and not session_doc_dynamic_armed(preview, profile=prof):
        from .hlm_exit_phase_v1 import load_exit_state, persist_initial_tp_for_profile

        state = load_exit_state(base, symbol=sym)
        cur_exit = _state_initial_tp_price(state, prof)
        if cur_exit is None or not _tp_prices_equal(sym, cur_exit, price, strategy_price_key=price_key):
            persist_initial_tp_for_profile(
                hedge_setup_id=base, symbol=sym, price=Decimal(price), profile=prof
            )
    return {
        "ok": True,
        "price": price,
        "previous_price": old,
        "drawing_id": resolved.get("drawing_id"),
        "preview": preview,
        "authority": "chart",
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