"""Authoritative initial_long_tp price from LIVE chart drawings (no PREPARE LONG required)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed
from .hlm_live_transfer_v1 import collect_sim_hlines
from .hlm_setup_lane_v1 import live_chart_setup_id


def _normalize_tp(symbol: str, raw: Decimal) -> str:
    px = round_trade_price(symbol.upper(), raw)
    if px <= 0:
        raise HlmHedgeValidationError("initial_long_tp_price must be positive")
    return format(px, "f")


def _format_tp(symbol: str, raw: Any) -> str:
    return _normalize_tp(symbol.upper(), Decimal(str(raw)))


def _tp_prices_equal(symbol: str, a: Any, b: Any) -> bool:
    if a in (None, "") or b in (None, ""):
        return False
    try:
        return _format_tp(symbol, a) == _format_tp(symbol, b)
    except Exception:
        return str(a) == str(b)


def _load_real_session_for_preview(preview: dict[str, Any], *, symbol: str) -> dict[str, Any] | None:
    sym = str(symbol or preview.get("symbol") or "").upper()
    sid = str(preview.get("live_setup_id") or "").strip()
    if not sym or not sid:
        return None
    try:
        from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

        return load_real_session(sym, sid, root=resolve_real_exec_dir())
    except Exception:
        return None


def _long_tp_leg(session_doc: dict[str, Any] | None) -> dict[str, Any]:
    if not session_doc:
        return {}
    return dict((session_doc.get("exit_legs") or {}).get("long_tp") or {})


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


def _apply_exchange_leg_authority_to_preview(
    preview: dict[str, Any],
    *,
    session_doc: dict[str, Any],
    symbol: str,
    hedge_setup_id: str,
    confirmed_price: str,
    persist_exit_state: bool = True,
) -> dict[str, Any]:
    from .hlm_live_terminal_order_chart_v1 import initial_long_tp_drawing_retired

    if initial_long_tp_drawing_retired(session_doc):
        return {"ok": True, "skipped": "ownership_retired", "preview": preview}

    sym = symbol.upper()
    px = _format_tp(sym, confirmed_price)
    strat = dict(preview.get("strategy") or {})
    cur = strat.get("initial_long_tp_price")
    preview_aligned = _tp_prices_equal(sym, cur, px)

    cur_exit = None
    exit_aligned = True
    if persist_exit_state and not session_doc_dynamic_armed(preview):
        from .hlm_exit_phase_v1 import load_exit_state

        state = load_exit_state(hedge_setup_id, symbol=sym)
        cur_exit = state.initial_long_tp_price if state else None
        exit_aligned = cur_exit is not None and _tp_prices_equal(sym, cur_exit, px)

    if preview_aligned and exit_aligned:
        return {
            "ok": True,
            "skipped": "already_aligned",
            "authority": "exchange_leg",
            "price": px,
            "preview": preview,
        }

    if preview_aligned and not exit_aligned:
        from .hlm_exit_phase_v1 import persist_initial_long_tp

        persist_initial_long_tp(hedge_setup_id=hedge_setup_id, symbol=sym, price=Decimal(px))
        return {
            "ok": True,
            "authority": "exchange_leg",
            "price": px,
            "preview_updated": False,
            "exit_state_persisted": True,
            "exit_state_only_alignment": True,
            "previous_exit_price": cur_exit,
            "preview": preview,
        }

    strat["initial_long_tp_price"] = px
    strat["exit_phase"] = "initial"
    preview["strategy"] = strat
    exit_persisted = False
    if persist_exit_state and not session_doc_dynamic_armed(preview):
        from .hlm_exit_phase_v1 import persist_initial_long_tp

        if cur_exit is None or not _tp_prices_equal(sym, cur_exit, px):
            persist_initial_long_tp(hedge_setup_id=hedge_setup_id, symbol=sym, price=Decimal(px))
            exit_persisted = True
    return {
        "ok": True,
        "authority": "exchange_leg",
        "price": px,
        "previous_price": cur,
        "preview_updated": True,
        "exit_state_persisted": exit_persisted,
        "preview": preview,
    }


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
    """Merge exchange-confirmed leg or chart authority into preview.strategy (+ exit-state on change only)."""
    sym = str(symbol or preview.get("symbol") or "").upper()
    base = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    session_doc = _load_real_session_for_preview(preview, symbol=sym)
    if session_doc_dynamic_armed(preview) or (
        session_doc and bool(session_doc.get("dynamic_exits_armed") or session_doc.get("setup_completed"))
    ):
        return {"ok": True, "skipped": "dynamic_exits_armed"}

    leg = _long_tp_leg(session_doc)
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
                persist_exit_state=persist_exit_state,
            )
        status = str(leg.get("confirmation_status") or "")
        if status in ("api_ack_pending_rest", "api_ack_only"):
            return {
                "ok": True,
                "skipped": "initial_tp_amend_in_flight",
                "preview": preview,
            }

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
    if _tp_prices_equal(sym, strat.get("initial_long_tp_price"), price):
        return {
            "ok": True,
            "skipped": "already_aligned",
            "authority": "chart",
            "price": price,
            "preview": preview,
        }
    old = strat.get("initial_long_tp_price")
    strat["initial_long_tp_price"] = price
    strat["exit_phase"] = "initial"
    preview["strategy"] = strat
    if persist_exit_state and not session_doc_dynamic_armed(preview):
        from .hlm_exit_phase_v1 import load_exit_state, persist_initial_long_tp

        state = load_exit_state(base, symbol=sym)
        cur_exit = state.initial_long_tp_price if state else None
        if cur_exit is None or not _tp_prices_equal(sym, cur_exit, price):
            persist_initial_long_tp(hedge_setup_id=base, symbol=sym, price=Decimal(price))
    return {
        "ok": True,
        "price": price,
        "previous_price": old,
        "drawing_id": resolved.get("drawing_id"),
        "preview": preview,
        "authority": "chart",
    }


def session_doc_dynamic_armed(preview_or_session: dict[str, Any]) -> bool:
    if preview_or_session.get("dynamic_exits_armed"):
        return True
    strat = preview_or_session.get("strategy") or {}
    if str(strat.get("exit_phase") or "") == "dynamic" and not strat.get("initial_long_tp_price"):
        return False
    return False