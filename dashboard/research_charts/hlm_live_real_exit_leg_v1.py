"""REAL dynamic BE exit legs — bind API ack + REST trading-stop confirmation to session."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_real_exit_lifecycle_v1 import exit_targets_from_plan, record_applied_exit_revision
from .hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle
from .hlm_setup_ledger_v1 import HlmAccountingState


def _prep_body(prep: dict[str, Any]) -> dict[str, Any]:
    if isinstance(prep.get("replace_plan"), dict):
        place = prep["replace_plan"]
        if isinstance(place.get("body"), dict):
            return dict(place["body"])
    if isinstance(prep.get("body"), dict):
        return dict(prep["body"])
    sub = prep.get("submit") if isinstance(prep.get("submit"), dict) else {}
    rb = sub.get("request_body")
    if isinstance(rb, dict):
        return dict(rb)
    return {}


def requested_price_from_prep(prep: dict[str, Any], leg: str) -> str | None:
    body = _prep_body(prep)
    if leg == "long_tp":
        raw = body.get("takeProfit")
    else:
        raw = body.get("stopLoss")
    if raw in (None, ""):
        return None
    return str(raw)


_LEG_POSITION_IDX = {"long_tp": 1, "long_sl": 1, "short_tp": 2, "short_sl": 2}


def position_idx_for_leg(leg: str) -> int:
    return _LEG_POSITION_IDX.get(str(leg or ""), 2)


def _norm_price(symbol: str, price: str | None) -> str | None:
    if price in (None, ""):
        return None
    try:
        rounded = round_trade_price(symbol.upper(), Decimal(str(price)))
        return format(rounded, "f")
    except Exception:
        return str(price)


def trading_stop_from_position_rows(
    norm: dict[str, Any],
    *,
    leg: str,
) -> str | None:
    if not norm.get("ok"):
        return None
    if leg == "long_tp":
        rows = norm.get("long_rows")
        key = "takeProfit"
    elif leg == "short_tp":
        rows = norm.get("short_rows")
        key = "takeProfit"
    elif leg == "short_sl":
        rows = norm.get("short_rows")
        key = "stopLoss"
    elif leg == "long_sl":
        rows = norm.get("long_rows")
        key = "stopLoss"
    else:
        return None
    if not rows:
        return None
    row = rows[0]
    raw = row.get(key)
    if raw in (None, ""):
        return None
    return str(raw)


def reconcile_trading_stop_price(
    executor: Any | None,
    *,
    symbol: str,
    leg: str,
    requested: str | None,
) -> tuple[str | None, str, dict[str, Any]]:
    """Return (exchange_confirmed_price, confirmation_status, meta)."""
    sym = symbol.upper()
    req_norm = _norm_price(sym, requested)
    meta: dict[str, Any] = {"requested_normalized_price": req_norm}
    if executor is None:
        if req_norm:
            return req_norm, "api_ack_only", meta
        return None, "unresolved", meta
    try:
        rec = executor.reconcile_positions(symbol=sym)
    except Exception as exc:
        meta["reconcile_error"] = type(exc).__name__
        if req_norm:
            return req_norm, "api_ack_pending_rest", meta
        return None, "unresolved", meta
    norm = normalize_reconcile_positions_bundle(rec if isinstance(rec, dict) else None, symbol=sym)
    meta["reconcile_ok"] = bool(norm.get("ok"))
    rest_px = trading_stop_from_position_rows(norm, leg=leg)
    rest_norm = _norm_price(sym, rest_px)
    meta["rest_trading_stop_price"] = rest_norm
    if rest_norm:
        if req_norm and rest_norm != req_norm:
            meta["price_delta_vs_requested"] = rest_norm
        return rest_norm, "exchange_confirmed", meta
    if req_norm:
        return req_norm, "api_ack_pending_rest", meta
    return None, "unresolved", meta


def build_exit_leg_record(
    *,
    leg: str,
    symbol: str,
    session_doc: dict[str, Any],
    prep: dict[str, Any] | None,
    submit: dict[str, Any] | None,
    existing: dict[str, Any] | None,
    want_price: str | None,
    exit_revision: str | None = None,
    executor: Any | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    prev = dict(existing or {})
    requested = want_price or requested_price_from_prep(prep or {}) or prev.get("requested_normalized_price")
    requested = _norm_price(sym, requested)
    exchange_success = bool((submit or {}).get("exchange_success") or (submit or {}).get("ok"))
    ack_only = exchange_success and requested and not (submit or {}).get("confirm", {}).get("ok")
    rest_px: str | None = None
    status = "unresolved"
    reconcile_meta: dict[str, Any] = {}
    if exchange_success and requested:
        rest_px, status, reconcile_meta = reconcile_trading_stop_price(
            executor, symbol=sym, leg=leg, requested=requested
        )
    elif prev.get("exchange_confirmed_price") or prev.get("confirmed_price"):
        override_px = (session_doc.get("manual_exit_overrides") or {}).get(leg)
        if override_px and requested and str(override_px) == str(requested):
            rest_px = requested
            status = "exchange_confirmed"
        else:
            rest_px = str(prev.get("exchange_confirmed_price") or prev.get("confirmed_price"))
            status = str(prev.get("confirmation_status") or prev.get("sync_status") or "exchange_confirmed")
    phase_owner = "dynamic"
    if leg in ("long_tp", "short_tp") and not session_doc.get("dynamic_exits_armed"):
        from .hlm_exit_phase_v1 import initial_phase_active
        from .hlm_exit_state_v1 import load_exit_state
        from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

        profile = direction_profile_for_real(session_doc, None)
        if leg == profile.initial_tp_exit_leg_key:
            base = str(session_doc.get("live_setup_id") or "").replace("-live", "")
            st = load_exit_state(base, symbol=sym)
            if initial_phase_active(
                st,
                strategy={"primary_side": profile.primary_position_side},
                dynamic_armed=False,
            ):
                phase_owner = "initial"
    pending_native_bind = False
    if leg in ("long_tp", "short_sl", "short_tp", "long_sl"):
        if prev.get("native_order_bound") and str(prev.get("order_id") or "").strip():
            pending_native_bind = False
        elif exchange_success and requested:
            pending_native_bind = True
        elif prev.get("native_exit_bind_pending") and not str(prev.get("order_id") or "").strip():
            pending_native_bind = True
    row: dict[str, Any] = {
        "leg": leg,
        "exit_kind": leg,
        "symbol": sym,
        "position_idx": position_idx_for_leg(leg),
        "exit_phase_owner": phase_owner,
        "trade_generation": session_doc.get("trade_generation"),
        "live_setup_id": session_doc.get("live_setup_id"),
        "requested_normalized_price": requested,
        "exchange_confirmed_price": rest_px,
        "confirmed_price": rest_px,
        "confirmation_status": status,
        "sync_status": "Active" if status == "exchange_confirmed" and rest_px else prev.get("sync_status") or "Pending",
        "ws_confirmed": status == "exchange_confirmed" and bool(rest_px),
        "native_exit_bind_pending": pending_native_bind,
        "applied_exit_revision": exit_revision or prev.get("applied_exit_revision"),
        "confirmed_at": time.time() if rest_px and status == "exchange_confirmed" else prev.get("confirmed_at"),
        "api_ack_only": ack_only,
        "last_exchange_response": {
            "ok": (submit or {}).get("ok"),
            "exchange_success": (submit or {}).get("exchange_success"),
            "ret_code": (submit or {}).get("ret_code"),
            "ret_msg": (submit or {}).get("ret_msg"),
            "central_ops": (submit or {}).get("central_ops"),
        }
        if submit
        else prev.get("last_exchange_response"),
        "reconcile": reconcile_meta or None,
    }
    if (submit or {}).get("confirm"):
        row["api_confirm"] = submit.get("confirm")
    manual = (session_doc.get("manual_exit_overrides") or {}).get(leg)
    if manual:
        row["manual_override_price"] = str(manual)
    if leg in ("long_tp", "short_sl", "short_tp", "long_sl") and prev.get("native_order_bound") and str(prev.get("order_id") or "").strip():
        for key in (
            "order_id",
            "native_order_bound",
            "binding_source",
            "superseded_order_ids",
            "rest_confirmed_trigger_price",
            "ws_trigger_price",
            "ws_trigger_updated_ms",
        ):
            if key in prev and key not in row:
                row[key] = prev[key]
    return row


def leg_is_exchange_confirmed(row: dict[str, Any] | None) -> bool:
    if not row:
        return False
    if str(row.get("confirmation_status") or "") == "exchange_confirmed":
        return bool(row.get("exchange_confirmed_price") or row.get("confirmed_price"))
    return bool(row.get("ws_confirmed")) and bool(row.get("confirmed_price"))


def merge_exit_leg_into_store(
    store: dict[str, Any],
    leg: str,
    row: dict[str, Any] | None,
    *,
    cancel_obsolete: bool = False,
) -> None:
    if cancel_obsolete:
        store.pop(leg, None)
        return
    if not row:
        return
    if not (row.get("confirmed_price") or row.get("exchange_confirmed_price") or row.get("requested_normalized_price")):
        return
    prev = dict(store.get(leg) or {})
    merged = {**prev, **row}
    if not merged.get("confirmed_price") and merged.get("exchange_confirmed_price"):
        merged["confirmed_price"] = merged["exchange_confirmed_price"]
    store[leg] = merged


def required_exit_legs(
    *,
    accounting: HlmAccountingState,
    exit_phase: str | None,
) -> tuple[str, ...]:
    legs: list[str] = []
    if accounting.long_qty > 0:
        legs.append("long_tp")
    if accounting.short_qty > 0 and str(exit_phase or "") != "initial":
        legs.append("short_sl")
    return tuple(legs)


def all_required_legs_confirmed(
    *,
    legs: dict[str, Any],
    accounting: HlmAccountingState,
    exit_phase: str | None,
) -> bool:
    for leg in required_exit_legs(accounting=accounting, exit_phase=exit_phase):
        if not leg_is_exchange_confirmed(legs.get(leg)):
            return False
    return True


def maybe_record_applied_exit_revision(
    session_doc: dict[str, Any],
    *,
    revision: str,
    accounting: HlmAccountingState,
    exit_levels: dict[str, Any] | None,
    legs: dict[str, Any],
) -> bool:
    phase = str((exit_levels or {}).get("exit_phase") or "")
    if not all_required_legs_confirmed(legs=legs, accounting=accounting, exit_phase=phase):
        return False
    record_applied_exit_revision(session_doc, revision)
    return True


def apply_sync_leg_result(
    out_legs: dict[str, Any],
    *,
    leg: str,
    symbol: str,
    session_doc: dict[str, Any],
    prep: dict[str, Any],
    submit: dict[str, Any] | None,
    existing_legs: dict[str, Any] | None,
    want_price: str | None,
    exit_revision: str | None,
    executor: Any | None,
    unchanged: bool = False,
) -> dict[str, Any]:
    if unchanged and want_price:
        prev = dict((existing_legs or {}).get(leg) or {})
        override_px = (session_doc.get("manual_exit_overrides") or {}).get(leg)
        prev_conf = prev.get("exchange_confirmed_price") or prev.get("confirmed_price")
        if override_px and prev_conf and str(override_px) == str(prev_conf):
            existing_row = prev
        else:
            existing_row = {**prev, "confirmed_price": want_price, "exchange_confirmed_price": want_price}
        row = build_exit_leg_record(
            leg=leg,
            symbol=symbol,
            session_doc=session_doc,
            prep=prep,
            submit=None,
            existing=existing_row,
            want_price=want_price,
            exit_revision=exit_revision,
            executor=executor,
        )
        row["unchanged"] = True
        out_legs[leg] = row
        return row
    if submit:
        row = build_exit_leg_record(
            leg=leg,
            symbol=symbol,
            session_doc=session_doc,
            prep=prep,
            submit=submit,
            existing=(existing_legs or {}).get(leg),
            want_price=want_price,
            exit_revision=exit_revision,
            executor=executor,
        )
        out_legs[leg] = row
        return row
    return {}


def leg_target_from_plan(sync: dict[str, Any], leg: str, exit_levels: dict[str, Any] | None) -> str | None:
    targets = exit_targets_from_plan(sync, exit_levels or {})
    val = targets.get(leg)
    return str(val) if val not in (None, "") else None


def merge_worker_exit_legs(
    existing: dict[str, Any],
    exit_sync: dict[str, Any] | None,
    *,
    symbol: str,
    session_doc: dict[str, Any],
    accounting: HlmAccountingState | None,
    exit_levels: dict[str, Any] | None,
    composite_exit_revision: str | None,
    executor: Any | None,
) -> dict[str, Any]:
    legs = dict(existing or {})
    if not exit_sync or exit_sync.get("skipped"):
        return legs
    sync_plan = exit_sync.get("sync_plan") or {}
    for leg, row in (exit_sync.get("legs") or {}).items():
        if not isinstance(row, dict):
            continue
        if row.get("cancel_obsolete"):
            legs.pop(leg, None)
            continue
        if row.get("confirmation_status") or row.get("exchange_confirmed_price") or (
            row.get("confirmed_price") and row.get("leg")
        ):
            merge_exit_leg_into_store(legs, leg, row)
            continue
        sub = row.get("submit") or {}
        prep = row.get("prepare") or row
        want = row.get("confirmed_price") or leg_target_from_plan(sync_plan, leg, exit_levels)
        if row.get("unchanged") and want:
            built = apply_sync_leg_result(
                {},
                leg=leg,
                symbol=symbol,
                session_doc=session_doc,
                prep=prep if isinstance(prep, dict) else {},
                submit=None,
                existing_legs=legs,
                want_price=want,
                exit_revision=composite_exit_revision,
                executor=executor,
                unchanged=True,
            )
            merge_exit_leg_into_store(legs, leg, built)
            continue
        if sub:
            built = apply_sync_leg_result(
                {},
                leg=leg,
                symbol=symbol,
                session_doc=session_doc,
                prep=prep if isinstance(prep, dict) else {},
                submit=sub,
                existing_legs=legs,
                want_price=want,
                exit_revision=composite_exit_revision,
                executor=executor,
            )
            merge_exit_leg_into_store(legs, leg, built)
    if accounting and composite_exit_revision and session_doc is not None:
        maybe_record_applied_exit_revision(
            session_doc,
            revision=composite_exit_revision,
            accounting=accounting,
            exit_levels=exit_levels,
            legs=legs,
        )
    return legs