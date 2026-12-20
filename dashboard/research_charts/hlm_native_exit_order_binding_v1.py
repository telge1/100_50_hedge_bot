"""Bind exchange-native position TP/SL orderIds to confirmed HLM exit_legs (TG28-C)."""

from __future__ import annotations

from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed, position_idx_for_leg
from .hlm_order_authority_v1 import TERMINAL_ORDER_STATUSES
from .hlm_setup_actions_v1 import HEDGE_FINAL_CLOSE, MAIN_LONG_CLOSE

_EXIT_LEG_ACTION = {
    "long_tp": MAIN_LONG_CLOSE,
    "short_sl": HEDGE_FINAL_CLOSE,
}

# position_idx, stop_order_type (canonical Bybit full position TP/SL)
_NATIVE_STOP_LEG: dict[tuple[int, str], str] = {
    (1, "TakeProfit"): "long_tp",
    (2, "StopLoss"): "short_sl",
}

_CREATE_TYPE_FOR_LEG = {
    "long_tp": frozenset({"CreateByTakeProfit", ""}),
    "short_sl": frozenset({"CreateByStopLoss", "CreateByTakeProfit", ""}),
}


def _trigger_matches_confirmed(symbol: str, trigger: Any, confirmed: Any) -> bool:
    if trigger in (None, "") or confirmed in (None, ""):
        return False
    sym = symbol.upper()
    try:
        t = round_trade_price(sym, trigger)
        c = round_trade_price(sym, confirmed)
        return t == c
    except Exception:
        return str(trigger) == str(confirmed)


def _session_trade_generation(session_doc: dict[str, Any]) -> int | None:
    try:
        tg = session_doc.get("trade_generation")
        return int(tg) if tg is not None else None
    except (TypeError, ValueError):
        return None


def _leg_trade_generation_matches(session_doc: dict[str, Any], leg_row: dict[str, Any]) -> bool:
    sess_tg = _session_trade_generation(session_doc)
    if sess_tg is None:
        return False
    try:
        leg_tg = leg_row.get("trade_generation")
        if leg_tg is None:
            return True
        return int(leg_tg) == int(sess_tg)
    except (TypeError, ValueError):
        return False


def resolve_native_exit_leg_from_observation(observation: dict[str, Any]) -> str | None:
    """Map a WS order observation to long_tp or short_sl when shape matches native full TP/SL."""
    link = str(observation.get("order_link_id") or "").strip()
    if link:
        return None
    try:
        idx = int(observation.get("position_idx"))
    except (TypeError, ValueError):
        return None
    stop = str(observation.get("stop_order_type") or "").strip()
    leg = _NATIVE_STOP_LEG.get((idx, stop))
    if not leg:
        return None
    side = str(observation.get("side") or "").strip().capitalize()
    if leg == "long_tp" and side != "Sell":
        return None
    if leg == "short_sl" and side != "Buy":
        return None
    ro = observation.get("reduce_only")
    if ro is False:
        return None
    cot = observation.get("close_on_trigger")
    if cot is False:
        return None
    return leg


def _prior_order_id_terminal(session_doc: dict[str, Any], *, symbol: str, order_id: str) -> bool:
    oa = (session_doc or {}).get("order_authority") or {}
    row = dict((oa.get("by_order_id") or {}).get(order_id) or {})
    status = str(row.get("order_status") or "")
    if status in TERMINAL_ORDER_STATUSES:
        return True
    return False


def _may_replace_bound_order_id(
    session_doc: dict[str, Any],
    *,
    leg_row: dict[str, Any],
    symbol: str,
    new_order_id: str,
) -> bool:
    prev = str(leg_row.get("order_id") or "").strip()
    if not prev or prev == new_order_id:
        return True
    if _prior_order_id_terminal(session_doc, symbol=symbol, order_id=prev):
        return True
    superseded = leg_row.get("superseded_order_ids") or []
    if isinstance(superseded, list) and prev in [str(x) for x in superseded]:
        return True
    return False


def maybe_bind_native_exit_order_observation(
    session_doc: dict[str, Any],
    observation: dict[str, Any],
    *,
    raw_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist exchange orderId onto a confirmed HLM exit leg when deterministically identified."""
    sym = str(session_doc.get("symbol") or observation.get("symbol") or "").upper()
    obs_sym = str(observation.get("symbol") or "").upper()
    if sym and obs_sym and sym != obs_sym:
        return {"bound": False, "reason": "symbol_mismatch"}
    live_sid = str(session_doc.get("live_setup_id") or "")
    oid = str(observation.get("order_id") or "").strip()
    if not oid:
        return {"bound": False, "reason": "order_id_missing"}
    leg_key = resolve_native_exit_leg_from_observation(observation)
    if not leg_key:
        return {"bound": False, "reason": "not_native_exit_shape"}
    legs = dict(session_doc.get("exit_legs") or {})
    leg_row = dict(legs.get(leg_key) or {})
    if not leg_is_exchange_confirmed(leg_row):
        return {"bound": False, "reason": "exit_leg_not_exchange_confirmed", "leg": leg_key}
    bound_oid = str(leg_row.get("order_id") or "").strip()
    if bound_oid and bound_oid != oid:
        if not _may_replace_bound_order_id(session_doc, leg_row=leg_row, symbol=sym, new_order_id=oid):
            return {"bound": False, "reason": "order_id_replace_blocked", "leg": leg_key, "prior_order_id": bound_oid}
    elif not bound_oid and not leg_row.get("native_exit_bind_pending"):
        return {"bound": False, "reason": "native_exit_bind_not_pending", "leg": leg_key}
    if not bound_oid:
        confirmed = leg_row.get("exchange_confirmed_price") or leg_row.get("confirmed_price")
        if not _trigger_matches_confirmed(sym, observation.get("trigger_price"), confirmed):
            return {"bound": False, "reason": "trigger_price_mismatch", "leg": leg_key}
    if not _leg_trade_generation_matches(session_doc, leg_row):
        return {"bound": False, "reason": "stale_exit_leg_trade_generation", "leg": leg_key}
    leg_setup = str(leg_row.get("live_setup_id") or "").strip()
    if leg_setup and live_sid and leg_setup != live_sid:
        return {"bound": False, "reason": "live_setup_mismatch", "leg": leg_key}
    try:
        if int(leg_row.get("position_idx") or position_idx_for_leg(leg_key)) != int(
            observation.get("position_idx") or -1
        ):
            return {"bound": False, "reason": "position_idx_mismatch", "leg": leg_key}
    except (TypeError, ValueError):
        return {"bound": False, "reason": "position_idx_mismatch", "leg": leg_key}
    raw = raw_row if isinstance(raw_row, dict) else {}
    create_type = str(raw.get("createType") or raw.get("create_type") or "")
    allowed_ct = _CREATE_TYPE_FOR_LEG.get(leg_key, frozenset())
    if create_type and create_type not in allowed_ct:
        return {"bound": False, "reason": "create_type_mismatch", "leg": leg_key}
    prev_oid = str(leg_row.get("order_id") or "").strip()
    replaced = bool(prev_oid and prev_oid != oid)
    if replaced:
        superseded = list(leg_row.get("superseded_order_ids") or [])
        if prev_oid not in superseded:
            superseded.append(prev_oid)
        leg_row["superseded_order_ids"] = superseded
    leg_row["order_id"] = oid
    leg_row["native_order_bound"] = True
    leg_row["native_exit_bind_pending"] = False
    leg_row["binding_source"] = "ws_native_position_stop"
    if observation.get("trigger_price"):
        leg_row["ws_trigger_price"] = str(observation.get("trigger_price"))
    leg_row["ws_order_status"] = observation.get("order_status")
    leg_row["ws_updated_time_ms"] = observation.get("updated_time_ms")
    legs[leg_key] = leg_row
    session_doc["exit_legs"] = legs
    return {
        "bound": True,
        "leg": leg_key,
        "order_id": oid,
        "action": _EXIT_LEG_ACTION[leg_key],
        "replaced_prior_order_id": prev_oid if replaced else None,
    }


def patch_exit_leg_from_owned_native_order(
    session_doc: dict[str, Any],
    *,
    observation: dict[str, Any],
    action: str,
) -> bool:
    """Update exit_leg WS evidence for an already-bound native exit order (amend / lifecycle)."""
    leg_key = None
    for key, act in _EXIT_LEG_ACTION.items():
        if act == action:
            leg_key = key
            break
    if not leg_key:
        return False
    oid = str(observation.get("order_id") or "").strip()
    legs = dict(session_doc.get("exit_legs") or {})
    leg_row = dict(legs.get(leg_key) or {})
    if str(leg_row.get("order_id") or "").strip() != oid:
        return False
    trig = observation.get("trigger_price")
    if trig:
        leg_row["ws_trigger_price"] = str(trig)
        prev_ms = int(leg_row.get("ws_trigger_updated_ms") or 0)
        new_ms = int(observation.get("updated_time_ms") or 0)
        if not prev_ms or not new_ms or new_ms >= prev_ms:
            leg_row["ws_trigger_updated_ms"] = new_ms
    leg_row["ws_order_status"] = observation.get("order_status")
    leg_row["ws_updated_time_ms"] = observation.get("updated_time_ms")
    legs[leg_key] = leg_row
    session_doc["exit_legs"] = legs
    return True