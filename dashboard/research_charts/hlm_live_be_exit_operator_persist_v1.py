"""TG28-B2 — operator BE exit leg session persist via mutate_real_session."""

from __future__ import annotations

from typing import Any

from .hlm_live_real_store_v1 import HlmSessionRevisionStaleError, mutate_real_session

_DYNAMIC_BE_EXIT_LEGS = frozenset({"long_tp", "short_sl", "short_tp", "long_sl"})


def _persist_operator_exit_leg_session(
    symbol: str,
    live_setup_id: str,
    *,
    leg: str,
    leg_row: dict[str, Any],
    confirmed_price: str,
    applied_exit_revision: str | None,
    exec_root: Any,
    out_submit: dict[str, Any],
    executor: Any,
    open_orders_before: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Read-modify-write a single confirmed BE exit leg (profile dynamic legs)."""
    if leg not in _DYNAMIC_BE_EXIT_LEGS:
        return {"ok": False, "persisted": False, "reason": "invalid_leg"}
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    applied_rev = str(applied_exit_revision or "").strip() or None
    prep = out_submit.get("cancel_replace_plan") if isinstance(out_submit.get("cancel_replace_plan"), dict) else {}
    want_price = confirmed_price
    ex = executor

    def mutator(doc: dict[str, Any]) -> None:
        from .hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta
        from .hlm_live_real_exit_leg_v1 import build_exit_leg_record, merge_exit_leg_into_store
        from .hlm_live_real_store_v1 import merge_session_doc_patch

        legs = dict(doc.get("exit_legs") or {})
        row = build_exit_leg_record(
            leg=leg,
            symbol=sym,
            session_doc=doc,
            prep=prep,
            submit=out_submit,
            existing=legs.get(leg),
            want_price=want_price,
            exit_revision=doc.get("applied_exit_revision"),
            executor=ex,
        )
        merge_exit_leg_into_store(legs, leg, row)
        doc["exit_legs"] = legs
        from .hlm_native_exit_order_binding_v1 import bind_native_exit_rest_after_trading_stop

        bind_native_exit_rest_after_trading_stop(
            doc,
            leg=leg,
            symbol=sym,
            executor=ex,
            open_orders_before=list(open_orders_before or []),
            poll_for_delayed_row=bool(out_submit.get("exchange_success")),
        )
        legs = dict(doc.get("exit_legs") or {})
        patch: dict[str, Any] = {"exit_legs": legs}
        if applied_rev:
            patch["applied_exit_revision"] = applied_rev
        merge_session_doc_patch(doc, patch)
        bind_manual_override_meta(doc, leg=leg, price=confirmed_price)

    try:
        persisted = mutate_real_session(sym, sid, mutator, root=exec_root)
    except HlmSessionRevisionStaleError as exc:
        return {
            "ok": False,
            "persisted": False,
            "reason": "session_revision_stale",
            "error": str(exc),
        }
    except Exception as exc:
        return {
            "ok": False,
            "persisted": False,
            "reason": "persist_failed",
            "error": type(exc).__name__,
        }
    return {
        "ok": True,
        "persisted": True,
        "state_revision": persisted.get("state_revision"),
        "exit_legs": persisted.get("exit_legs"),
    }


def project_confirmed_be_exit_leg_to_exit_state(
    *,
    hedge_setup_id: str,
    symbol: str,
    leg: str,
    confirmed_price: str,
    session_doc: dict[str, Any],
) -> dict[str, Any]:
    """Align persisted exit_state with confirmed REAL BE leg (reuse save_exit_state path)."""
    if leg not in _DYNAMIC_BE_EXIT_LEGS:
        return {"ok": False, "skipped": "invalid_leg"}
    if not session_doc.get("dynamic_exits_armed"):
        return {"ok": False, "skipped": "initial_phase"}
    from decimal import Decimal

    from .hlm_exit_state_v1 import HlmExitLevelState, load_exit_state, save_exit_state
    from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price

    sym = symbol.upper()
    base = str(hedge_setup_id or "").replace("-live", "").strip()
    state = load_exit_state(base, symbol=sym)
    if state is None:
        return {"ok": False, "skipped": "no_exit_state"}
    px = round_trade_price(sym, Decimal(str(confirmed_price)))
    px_s = format_trade_price(sym, px)

    def _cur(leg_name: str):
        if leg_name == "long_tp":
            return state.long_tp_price
        if leg_name == "short_sl":
            return state.short_sl_price
        if leg_name == "short_tp":
            return state.short_tp_price
        if leg_name == "long_sl":
            return state.long_sl_price
        return None

    cur = _cur(leg)
    if cur is not None and format_trade_price(sym, cur) == px_s:
        return {"ok": True, "skipped": "already_aligned", "leg": leg, "confirmed_price": px_s}

    long_tp = px if leg == "long_tp" else state.long_tp_price
    short_sl = px if leg == "short_sl" else state.short_sl_price
    short_tp = px if leg == "short_tp" else state.short_tp_price
    long_sl = px if leg == "long_sl" else state.long_sl_price
    new_state = HlmExitLevelState(
        hedge_setup_id=base,
        symbol=sym,
        long_tp_price=long_tp,
        short_sl_price=short_sl,
        long_sl_price=long_sl,
        applied_revision=state.applied_revision,
        selected_exit=leg,
        initial_long_tp_price=state.initial_long_tp_price,
        short_tp_price=short_tp,
        initial_short_tp_price=state.initial_short_tp_price,
        dynamic_exits_armed=state.dynamic_exits_armed,
        setup_completed=state.setup_completed,
        deferred_disabled=state.deferred_disabled,
    )
    save_exit_state(new_state)
    return {"ok": True, "leg": leg, "confirmed_price": px_s}