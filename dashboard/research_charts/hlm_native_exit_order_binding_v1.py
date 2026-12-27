"""Bind exchange-native position TP/SL orderIds to confirmed HLM exit_legs (TG28-C / C2)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed, position_idx_for_leg
from .hlm_order_authority_v1 import TERMINAL_ORDER_STATUSES
from .hlm_setup_actions_v1 import HEDGE_FINAL_CLOSE, MAIN_LONG_CLOSE, MAIN_SHORT_CLOSE

_EXIT_LEG_ACTION = {
    "long_tp": MAIN_LONG_CLOSE,
    "short_tp": MAIN_SHORT_CLOSE,
    "short_sl": HEDGE_FINAL_CLOSE,
    "long_sl": HEDGE_FINAL_CLOSE,
}

# position_idx, stop_order_type (canonical Bybit full position TP/SL)
_NATIVE_STOP_LEG: dict[tuple[int, str], str] = {
    (1, "TakeProfit"): "long_tp",
    (2, "TakeProfit"): "short_tp",
    (2, "StopLoss"): "short_sl",
    (1, "StopLoss"): "long_sl",
}

_CREATE_TYPE_FOR_LEG = {
    "long_tp": frozenset({"CreateByTakeProfit", ""}),
    "short_tp": frozenset({"CreateByTakeProfit", ""}),
    "short_sl": frozenset({"CreateByStopLoss", "CreateByTakeProfit", ""}),
    "long_sl": frozenset({"CreateByStopLoss", "CreateByTakeProfit", ""}),
}

_BIND_POLL_TIMEOUT_S = 1.5
_BIND_POLL_INTERVAL_S = 0.12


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
    if leg == "short_tp" and side != "Buy":
        return None
    if leg == "short_sl" and side != "Buy":
        return None
    if leg == "long_sl" and side != "Sell":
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


def _oid(row: dict[str, Any]) -> str:
    return str(row.get("orderId") or row.get("order_id") or "").strip()


def _truthy(val: Any) -> bool:
    return val in (True, "true", "True", 1, "1")


def _position_idx(row: dict[str, Any]) -> int | None:
    from .hlm_live_partial_tp_order_resolve_v1 import _position_idx as _ptp_idx

    return _ptp_idx(row)


def _trigger_px(symbol: str, row: dict[str, Any]) -> Decimal | None:
    from .hlm_live_partial_tp_order_resolve_v1 import _trigger_px as _ptp_trig

    return _ptp_trig(symbol, row)


def is_native_full_exit_row_candidate(
    row: dict[str, Any],
    *,
    symbol: str,
    leg: str,
    expected_trigger: Decimal,
) -> bool:
    """REST open-order row shape for HLM full position native TP/SL (not partial TP)."""
    sym = symbol.upper()
    if str(row.get("symbol") or "").upper() not in ("", sym):
        if str(row.get("symbol") or "").upper() != sym:
            return False
    if str(row.get("orderLinkId") or row.get("order_link_id") or "").strip():
        return False
    stop = str(row.get("stopOrderType") or row.get("stop_order_type") or "").strip()
    if leg == "long_tp":
        if stop != "TakeProfit":
            return False
        if _position_idx(row) != 1:
            return False
        if str(row.get("side") or "").strip().lower() != "sell":
            return False
    elif leg == "short_sl":
        if stop != "StopLoss":
            return False
        if _position_idx(row) != 2:
            return False
        if str(row.get("side") or "").strip().lower() != "buy":
            return False
    elif leg == "short_tp":
        if stop != "TakeProfit":
            return False
        if _position_idx(row) != 2:
            return False
        if str(row.get("side") or "").strip().lower() != "buy":
            return False
    elif leg == "long_sl":
        if stop != "StopLoss":
            return False
        if _position_idx(row) != 1:
            return False
        if str(row.get("side") or "").strip().lower() != "sell":
            return False
    else:
        return False
    if not _truthy(row.get("reduceOnly")) and not _truthy(row.get("reduce_only")):
        if not _truthy(row.get("closeOnTrigger")) and not _truthy(row.get("close_on_trigger")):
            return False
    st = str(row.get("orderStatus") or row.get("status") or "").lower()
    if st in ("filled", "cancelled", "rejected", "deactivated"):
        return False
    got_trig = _trigger_px(sym, row)
    want_trig = round_trade_price(sym, expected_trigger)
    if got_trig is None or got_trig != want_trig:
        return False
    return True


def resolve_native_full_exit_order_diff(
    *,
    symbol: str,
    leg: str,
    open_orders_before: list[dict[str, Any]],
    open_orders_after: list[dict[str, Any]],
    expected_trigger: Decimal,
) -> dict[str, Any]:
    """Identify a new native full TP/SL row via REST open-order diff only (no singleton fallback)."""
    before = {_oid(r) for r in (open_orders_before or []) if _oid(r)}
    new_rows = [r for r in (open_orders_after or []) if _oid(r) and _oid(r) not in before]
    matches = [
        r
        for r in new_rows
        if is_native_full_exit_row_candidate(r, symbol=symbol, leg=leg, expected_trigger=expected_trigger)
    ]
    if len(matches) == 1:
        row = matches[0]
        trig = _trigger_px(symbol.upper(), row)
        return {
            "ok": True,
            "order_id": _oid(row),
            "trigger_price": format(trig or expected_trigger, "f"),
            "order_row": row,
            "match_source": "open_orders_diff",
        }
    if len(matches) > 1:
        return {"ok": False, "reason": "native_exit_order_ambiguous", "match_count": len(matches)}
    return {"ok": False, "reason": "native_exit_order_not_found"}


def _apply_order_id_to_exit_leg(
    session_doc: dict[str, Any],
    *,
    leg_key: str,
    order_id: str,
    binding_source: str,
    trigger_price: str | None = None,
) -> dict[str, Any]:
    sym = str(session_doc.get("symbol") or "").upper()
    live_sid = str(session_doc.get("live_setup_id") or "")
    legs = dict(session_doc.get("exit_legs") or {})
    leg_row = dict(legs.get(leg_key) or {})
    if not leg_is_exchange_confirmed(leg_row):
        return {"bound": False, "reason": "exit_leg_not_exchange_confirmed", "leg": leg_key}
    if not leg_row.get("native_exit_bind_pending") and not str(leg_row.get("order_id") or "").strip():
        return {"bound": False, "reason": "native_exit_bind_not_pending", "leg": leg_key}
    bound_oid = str(leg_row.get("order_id") or "").strip()
    if bound_oid and bound_oid == order_id and leg_row.get("native_order_bound"):
        leg_row["native_exit_bind_pending"] = False
        legs[leg_key] = leg_row
        session_doc["exit_legs"] = legs
        return {
            "bound": True,
            "leg": leg_key,
            "order_id": order_id,
            "action": _EXIT_LEG_ACTION[leg_key],
            "binding_source": binding_source,
            "idempotent": True,
        }
    if bound_oid and bound_oid != order_id:
        if not _may_replace_bound_order_id(session_doc, leg_row=leg_row, symbol=sym, new_order_id=order_id):
            return {
                "bound": False,
                "reason": "order_id_replace_blocked",
                "leg": leg_key,
                "prior_order_id": bound_oid,
            }
    confirmed = leg_row.get("exchange_confirmed_price") or leg_row.get("confirmed_price")
    if trigger_price and not _trigger_matches_confirmed(sym, trigger_price, confirmed):
        return {"bound": False, "reason": "trigger_price_mismatch", "leg": leg_key}
    if not _leg_trade_generation_matches(session_doc, leg_row):
        return {"bound": False, "reason": "stale_exit_leg_trade_generation", "leg": leg_key}
    leg_setup = str(leg_row.get("live_setup_id") or "").strip()
    if leg_setup and live_sid and leg_setup != live_sid:
        return {"bound": False, "reason": "live_setup_mismatch", "leg": leg_key}
    prev_oid = bound_oid
    replaced = bool(prev_oid and prev_oid != order_id)
    if replaced:
        superseded = list(leg_row.get("superseded_order_ids") or [])
        if prev_oid not in superseded:
            superseded.append(prev_oid)
        leg_row["superseded_order_ids"] = superseded
    leg_row["order_id"] = order_id
    leg_row["native_order_bound"] = True
    leg_row["native_exit_bind_pending"] = False
    leg_row["binding_source"] = binding_source
    if trigger_price:
        leg_row["rest_confirmed_trigger_price"] = str(trigger_price)
    legs[leg_key] = leg_row
    session_doc["exit_legs"] = legs
    return {
        "bound": True,
        "leg": leg_key,
        "order_id": order_id,
        "action": _EXIT_LEG_ACTION[leg_key],
        "replaced_prior_order_id": prev_oid if replaced else None,
        "binding_source": binding_source,
    }


def _persist_authoritative_native_exit_leg(
    session_doc: dict[str, Any],
    *,
    leg_key: str,
    exec_root: Any | None = None,
) -> dict[str, Any]:
    """Durable exit_leg order_id via authoritative session mutation (single leg patch)."""
    sym = str(session_doc.get("symbol") or "").upper()
    sid = str(session_doc.get("live_setup_id") or "")
    legs = session_doc.get("exit_legs") if isinstance(session_doc.get("exit_legs"), dict) else {}
    row_snapshot = dict(legs.get(leg_key) or {})
    if not row_snapshot.get("native_order_bound") or not str(row_snapshot.get("order_id") or "").strip():
        return {"ok": False, "persisted": False, "reason": "not_bound"}
    from .hlm_live_real_store_v1 import HlmSessionRevisionStaleError, merge_session_doc_patch, mutate_real_session

    def mutator(doc: dict[str, Any]) -> None:
        merge_session_doc_patch(doc, {"exit_legs": {leg_key: row_snapshot}})

    try:
        mutate_real_session(sym, sid, mutator, root=exec_root)
    except HlmSessionRevisionStaleError as exc:
        return {
            "ok": False,
            "persisted": False,
            "reason": "session_revision_stale",
            "error": str(exc),
            "leg": leg_key,
        }
    except Exception as exc:
        return {
            "ok": False,
            "persisted": False,
            "reason": "persist_failed",
            "error": type(exc).__name__,
            "leg": leg_key,
        }
    return {"ok": True, "persisted": True, "leg": leg_key, "order_id": row_snapshot.get("order_id")}


def bind_native_exit_rest_after_trading_stop(
    session_doc: dict[str, Any],
    *,
    leg: str,
    symbol: str,
    executor: Any | None = None,
    open_orders_before: list[dict[str, Any]] | None = None,
    open_orders_after: list[dict[str, Any]] | None = None,
    poll_for_delayed_row: bool = False,
    persist: bool = False,
    exec_root: Any | None = None,
) -> dict[str, Any]:
    """REST open-order diff bind for native full TP/SL (authoritative first bind)."""
    if leg not in ("long_tp", "short_sl", "short_tp", "long_sl"):
        return {"ok": False, "bound": False, "reason": "invalid_leg"}
    sym = symbol.upper()
    legs = dict(session_doc.get("exit_legs") or {})
    leg_row = dict(legs.get(leg) or {})
    if leg_row.get("native_order_bound") and str(leg_row.get("order_id") or "").strip():
        return {
            "ok": True,
            "bound": False,
            "skipped": "native_exit_already_bound",
            "order_id": leg_row.get("order_id"),
        }
    if not leg_row.get("native_exit_bind_pending"):
        return {"ok": False, "bound": False, "reason": "native_exit_bind_not_pending"}
    confirmed = leg_row.get("exchange_confirmed_price") or leg_row.get("confirmed_price")
    if not confirmed:
        return {"ok": False, "bound": False, "reason": "missing_confirmed_trigger"}
    try:
        expected_trig = round_trade_price(sym, Decimal(str(confirmed)))
    except Exception:
        return {"ok": False, "bound": False, "reason": "invalid_confirmed_trigger"}
    before = list(open_orders_before or [])
    if not before and executor is not None and open_orders_after is None:
        from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows

        before = fetch_open_order_rows(executor, symbol=sym)

    def _after_rows() -> list[dict[str, Any]]:
        if open_orders_after is not None:
            return list(open_orders_after)
        if executor is None:
            return []
        from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows

        return fetch_open_order_rows(executor, symbol=sym)

    def _attempt() -> dict[str, Any]:
        return resolve_native_full_exit_order_diff(
            symbol=sym,
            leg=leg,
            open_orders_before=before,
            open_orders_after=_after_rows(),
            expected_trigger=expected_trig,
        )

    resolved = _attempt()
    if not resolved.get("ok") and poll_for_delayed_row and resolved.get("reason") == "native_exit_order_not_found":
        deadline = time.perf_counter() + _BIND_POLL_TIMEOUT_S
        while time.perf_counter() < deadline:
            time.sleep(_BIND_POLL_INTERVAL_S)
            resolved = _attempt()
            if resolved.get("ok") or resolved.get("reason") == "native_exit_order_ambiguous":
                break
    if not resolved.get("ok"):
        return {**resolved, "bound": False}
    bind = _apply_order_id_to_exit_leg(
        session_doc,
        leg_key=leg,
        order_id=str(resolved["order_id"]),
        binding_source="rest_open_orders_diff",
        trigger_price=str(resolved.get("trigger_price") or confirmed),
    )
    out = {**resolved, **bind}
    if bind.get("bound") and persist:
        out["authoritative_binding_persist"] = _persist_authoritative_native_exit_leg(
            session_doc, leg_key=leg, exec_root=exec_root
        )
    return out


def maybe_bind_native_exit_order_observation(
    session_doc: dict[str, Any],
    observation: dict[str, Any],
    *,
    raw_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """WS lifecycle sync only — first bind is REST-authoritative (no WS-only shortcut)."""
    sym = str(session_doc.get("symbol") or observation.get("symbol") or "").upper()
    obs_sym = str(observation.get("symbol") or "").upper()
    if sym and obs_sym and sym != obs_sym:
        return {"bound": False, "reason": "symbol_mismatch"}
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
    if not bound_oid or not leg_row.get("native_order_bound"):
        return {"bound": False, "reason": "rest_authoritative_bind_required", "leg": leg_key}
    if bound_oid != oid:
        if not _may_replace_bound_order_id(session_doc, leg_row=leg_row, symbol=sym, new_order_id=oid):
            return {"bound": False, "reason": "order_id_replace_blocked", "leg": leg_key, "prior_order_id": bound_oid}
        confirmed = leg_row.get("exchange_confirmed_price") or leg_row.get("confirmed_price")
        if not _trigger_matches_confirmed(sym, observation.get("trigger_price"), confirmed):
            return {"bound": False, "reason": "trigger_price_mismatch", "leg": leg_key}
        raw = raw_row if isinstance(raw_row, dict) else {}
        create_type = str(raw.get("createType") or raw.get("create_type") or "")
        allowed_ct = _CREATE_TYPE_FOR_LEG.get(leg_key, frozenset())
        if create_type and create_type not in allowed_ct:
            return {"bound": False, "reason": "create_type_mismatch", "leg": leg_key}
        prev_oid = bound_oid
        superseded = list(leg_row.get("superseded_order_ids") or [])
        if prev_oid not in superseded:
            superseded.append(prev_oid)
        leg_row["superseded_order_ids"] = superseded
        leg_row["order_id"] = oid
        leg_row["binding_source"] = "ws_native_position_stop_rebind"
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
        "ws_sync_only": True,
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
    if not leg_row.get("native_order_bound"):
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