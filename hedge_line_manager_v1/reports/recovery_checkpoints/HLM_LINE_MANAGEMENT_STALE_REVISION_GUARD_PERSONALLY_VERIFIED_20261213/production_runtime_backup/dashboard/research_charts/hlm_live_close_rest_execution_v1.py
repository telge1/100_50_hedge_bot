"""Automatic Close Rest V1 — after confirmed partial TP fill (gated)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    CLOSE_REST_REJECTED,
    CLOSE_REST_SUBMITTING,
    CLOSE_REST_TRIGGER_ALREADY_CROSSED,
    CLOSE_REST_UNKNOWN,
    TP_FILLED,
    merge_lifecycle,
    persist_lifecycle,
)
from .hlm_hedge_targets_v1 import initial_hedge_qty, round_qty
from .hlm_live_close_rest_bind_v1 import bind_close_rest_after_create
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF, close_rest_execution_enabled
from .hlm_live_close_rest_prepare_v1 import prepare_automatic_close_rest
from .hlm_live_close_rest_trigger_v1 import initial_close_rest_trigger
from .hlm_live_exchange_snapshot_v1 import qty_step
from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price
from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    return Decimal(str(val))


def _trace_close_rest_decision(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    lifecycle: dict[str, Any],
    trigger: Decimal,
    qty: Decimal,
    decision: str,
    price_block: dict[str, Any] | None = None,
    submit_out: dict[str, Any] | None = None,
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        last_dec = str(lifecycle.get("_close_rest_last_trace_decision") or "")
        if last_dec == decision and not submit_out:
            return
        lifecycle["_close_rest_last_trace_decision"] = decision
        trace_emit(
            stage="close_rest_automatic",
            event_type="close_rest_lifecycle_decision",
            symbol=symbol,
            live_setup_id=str(session_doc.get("live_setup_id") or ""),
            trade_generation=int(session_doc.get("trade_generation") or 0) or None,
            payload={
                "decision": decision,
                "close_rest_state": lifecycle.get("close_rest_state"),
                "desired_trigger": format(trigger, "f"),
                "remaining_qty": format(qty, "f"),
                "confirmed_trigger": lifecycle.get("close_rest_submitted_trigger"),
                "price_block": price_block,
                "submit": (
                    {
                        "order_id": (submit_out.get("confirm") or {}).get("order_id") or submit_out.get("order_id"),
                        "writes": submit_out.get("actual_exchange_writes"),
                    }
                    if submit_out
                    else None
                ),
            },
        )
    except Exception:
        pass


_CLOSE_REST_SUBMISSION_TERMINAL = frozenset(
    {
        CLOSE_REST_FILLED,
        CLOSE_REST_SUBMITTING,
        CLOSE_REST_ACTIVE,
        CLOSE_REST_REJECTED,
    }
)


def _close_rest_deferred_state(lifecycle: dict[str, Any]) -> bool:
    return str(lifecycle.get("close_rest_state") or "") == CLOSE_REST_TRIGGER_ALREADY_CROSSED


def _abort_close_rest_deferred(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    reason: str,
) -> None:
    lifecycle.pop("close_rest_state", None)
    blockers = lifecycle.get("blockers")
    if isinstance(blockers, list):
        lifecycle["blockers"] = [b for b in blockers if b != CLOSE_REST_TRIGGER_ALREADY_CROSSED]
    session_doc.pop("close_rest_deferred_at_ms", None)
    lifecycle["close_rest_deferred_abort_reason"] = reason


def _confirmed_partial_tp_fill(*, session_doc: dict[str, Any], lifecycle: dict[str, Any], partial_tp_fill_confirmed: bool) -> bool:
    if partial_tp_fill_confirmed and lifecycle.get("first_tp_done"):
        return True
    if session_doc.get("hedge_close_25_fill_confirmed"):
        return bool(lifecycle.get("first_tp_done") or lifecycle.get("tp_ack"))
    return str(lifecycle.get("tp_state") or "") == TP_FILLED


def process_automatic_close_rest_v1(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    accounting: Any | None,
    executor: Any | None,
    submit_close_rest_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    partial_tp_fill_confirmed: bool = False,
    last_price: Decimal | None = None,
    mark_price: Decimal | None = None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    if not close_rest_execution_enabled() or not hedge_execution_writes_allowed():
        out["reason"] = "close_rest_execution_gate_off"
        return out

    lifecycle = merge_lifecycle(session_doc)
    close_rest_state = str(lifecycle.get("close_rest_state") or "")
    if lifecycle.get("close_rest_done") or close_rest_state in _CLOSE_REST_SUBMISSION_TERMINAL:
        out["reason"] = "close_rest_already_handled"
        if str(lifecycle.get("close_rest_state") or "") == CLOSE_REST_ACTIVE and accounting is not None:
            from .hlm_direction_config_v1 import is_short_primary_doc as _is_sp

            _sp = _is_sp({**(session_doc or {}), **(preview or {})})
            hedge_flat = _dec(accounting.long_qty) <= 0 if _sp else _dec(accounting.short_qty) <= 0
            if hedge_flat:
                out["close_rest_sibling_reconcile_required"] = True
                out["hint"] = "hedge_flat_with_active_close_rest_requires_exit_coordination"
        return out

    if not _confirmed_partial_tp_fill(
        session_doc=session_doc,
        lifecycle=lifecycle,
        partial_tp_fill_confirmed=partial_tp_fill_confirmed,
    ):
        out["reason"] = "partial_tp_fill_not_confirmed"
        return out

    if partial_tp_fill_confirmed or session_doc.get("hedge_close_25_fill_confirmed"):
        lifecycle["tp_state"] = TP_FILLED

    from .hlm_direction_config_v1 import is_short_primary_doc

    acct_long = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    acct_short = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    from .hlm_coordinator_action_evidence_v1 import coordinator_exposure_qtys

    long_qty, short_qty = coordinator_exposure_qtys(
        session_doc, accounting_long=acct_long, accounting_short=acct_short
    )
    short_primary = is_short_primary_doc({**(session_doc or {}), **(preview or {})})

    sess_gen = session_doc.get("trade_generation")
    hedge_entry_gen = lifecycle.get("confirmed_hedge_entry_trade_generation")
    if _close_rest_deferred_state(lifecycle) and sess_gen is not None and hedge_entry_gen is not None:
        try:
            if int(hedge_entry_gen) != int(sess_gen):
                _abort_close_rest_deferred(
                    session_doc=session_doc,
                    lifecycle=lifecycle,
                    reason="obsolete_trade_generation",
                )
                persist_lifecycle(session_doc, lifecycle)
                out["reason"] = "close_rest_deferred_obsolete_generation"
                return out
        except (TypeError, ValueError):
            pass

    sym = symbol.upper()
    step = qty_step(sym)
    if short_primary:
        if short_qty <= 0:
            out["reason"] = "no_confirmed_short_primary"
            persist_lifecycle(session_doc, lifecycle)
            return out
        if long_qty <= 0:
            out["reason"] = "no_remaining_long_hedge"
            persist_lifecycle(session_doc, lifecycle)
            return out
        half = initial_hedge_qty(short_qty, step=step)
        if long_qty >= half:
            out["reason"] = "close_rest_requires_partial_tp_first"
            persist_lifecycle(session_doc, lifecycle)
            return out
    else:
        if long_qty <= 0 or short_qty <= 0:
            if _close_rest_deferred_state(lifecycle):
                _abort_close_rest_deferred(
                    session_doc=session_doc,
                    lifecycle=lifecycle,
                    reason="hedge_leg_flat",
                )
            out["reason"] = "no_remaining_short_leg"
            persist_lifecycle(session_doc, lifecycle)
            return out
        half = initial_hedge_qty(long_qty, step=step)
        if short_qty >= half:
            out["reason"] = "close_rest_requires_partial_tp_first"
            persist_lifecycle(session_doc, lifecycle)
            return out

    omap = dict(session_doc.get("order_map") or {})
    if omap.get(CLOSE_REST_AUTO_LINE_REF, {}).get("order_id"):
        lifecycle["close_rest_state"] = CLOSE_REST_ACTIVE
        lifecycle["close_rest_done"] = False
        persist_lifecycle(session_doc, lifecycle)
        out["reason"] = "close_rest_already_bound"
        return out

    if session_doc.get("close_rest_create_locked"):
        out["reason"] = "close_rest_create_inflight"
        return out

    from .hlm_live_close_rest_hedge_fill_ref_v1 import resolve_confirmed_hedge_fill_for_close_rest

    fill_ref = resolve_confirmed_hedge_fill_for_close_rest(
        session_doc=session_doc,
        lifecycle=lifecycle,
        executor=executor,
        symbol=sym,
    )
    if not fill_ref.get("ok"):
        out["reason"] = fill_ref.get("reason") or fill_ref.get("error") or "missing_confirmed_hedge_fill"
        out["hedge_fill_ref"] = fill_ref
        persist_lifecycle(session_doc, lifecycle)
        return out
    entry_raw = lifecycle.get("confirmed_hedge_entry_price")
    if not entry_raw:
        out["reason"] = "missing_confirmed_hedge_entry"
        persist_lifecycle(session_doc, lifecycle)
        return out

    close_leg_qty = long_qty if short_primary else short_qty
    qty = round_qty(close_leg_qty, step=step)
    if qty <= 0:
        out["reason"] = "close_rest_qty_below_step"
        persist_lifecycle(session_doc, lifecycle)
        return out

    existing_trig = str(lifecycle.get("close_rest_submitted_trigger") or "").strip()
    if lifecycle.get("close_rest_manual_trigger"):
        trigger_s = existing_trig
        if not trigger_s:
            out["reason"] = "close_rest_manual_trigger_missing_price"
            persist_lifecycle(session_doc, lifecycle)
            return out
    elif existing_trig:
        trigger_s = existing_trig
    else:
        strat = (preview.get("strategy") or {}) if preview and isinstance(preview.get("strategy"), dict) else {}
        trigger_s = initial_close_rest_trigger(
            symbol=sym,
            confirmed_hedge_entry_price=Decimal(str(entry_raw)),
            offset_pct_raw=None,
            strategy=strat if strat else None,
        )
        lifecycle["close_rest_submitted_trigger"] = trigger_s

    trigger = Decimal(str(trigger_s))
    import time as _time_cr

    prices = fetch_live_price_snapshot(sym)
    if last_price is not None:
        from dataclasses import replace

        prices = replace(
            prices,
            last_price=last_price,
            mark_price=mark_price if mark_price is not None else prices.mark_price,
            fetched_at=_time_cr.time(),
            source="worker_tick",
        )
    elif mark_price is not None:
        from dataclasses import replace

        prices = replace(prices, mark_price=mark_price, fetched_at=_time_cr.time(), source="worker_tick")
    fresh_lp = prices.fresh_last_price()
    lp = fresh_lp if fresh_lp is not None else last_price
    rest_trig_dir = DIRECTION_DOWN if short_primary else DIRECTION_UP
    price_block = trigger_block_for_last_price(
        trigger_price=trigger,
        trigger_direction=rest_trig_dir,
        trigger_by="LastPrice",
        prices=prices,
    )
    if price_block and str(price_block.get("error") or "") == "stale_or_missing_last_price":
        _trace_close_rest_decision(
            session_doc=session_doc,
            symbol=sym,
            lifecycle=lifecycle,
            trigger=trigger,
            qty=qty,
            decision="skipped_last_price_unavailable",
            price_block=price_block,
        )
        out.update(
            {
                "reason": "close_rest_last_price_unavailable",
                "price_snapshot": price_block.get("price_snapshot"),
                "actual_exchange_writes": 0,
            }
        )
        persist_lifecycle(session_doc, lifecycle)
        return out
    crossed = None
    if price_block and str(price_block.get("error") or "") == "trigger_already_crossed":
        from .hlm_hedge_lifecycle_v1 import HEDGE_TRIGGER_ALREADY_CROSSED

        crossed = {
            "ok": False,
            "blocked": True,
            "error": HEDGE_TRIGGER_ALREADY_CROSSED,
            "state": HEDGE_TRIGGER_ALREADY_CROSSED,
            "safety": price_block.get("safety"),
            "price_snapshot": price_block.get("price_snapshot"),
        }
    if crossed:
        import time as _time_defer

        _trace_close_rest_decision(
            session_doc=session_doc,
            symbol=sym,
            lifecycle=lifecycle,
            trigger=trigger,
            qty=qty,
            decision="deferred_trigger_crossed",
            price_block=crossed,
        )
        lifecycle["close_rest_state"] = CLOSE_REST_TRIGGER_ALREADY_CROSSED
        lifecycle["close_rest_done"] = False
        lifecycle["close_rest_submitted_qty"] = format(qty, "f")
        blockers = lifecycle.setdefault("blockers", [])
        if CLOSE_REST_TRIGGER_ALREADY_CROSSED not in blockers:
            blockers.append(CLOSE_REST_TRIGGER_ALREADY_CROSSED)
        session_doc["close_rest_deferred_at_ms"] = int(_time_defer.time() * 1000)
        persist_lifecycle(session_doc, lifecycle)
        return {
            **crossed,
            "ok": True,
            "skipped": True,
            "reason": "close_rest_trigger_deferred",
            "deferred": True,
            "actual_exchange_writes": 0,
            "close_rest_events": [crossed],
            "trigger_price": format(trigger, "f"),
            "last_price": format(lp, "f") if lp is not None else None,
        }

    if _close_rest_deferred_state(lifecycle):
        lifecycle.pop("close_rest_state", None)
        blockers = lifecycle.get("blockers")
        if isinstance(blockers, list):
            lifecycle["blockers"] = [b for b in blockers if b != CLOSE_REST_TRIGGER_ALREADY_CROSSED]
        session_doc.pop("close_rest_deferred_at_ms", None)
        _trace_close_rest_decision(
            session_doc=session_doc,
            symbol=sym,
            lifecycle=lifecycle,
            trigger=trigger,
            qty=qty,
            decision="deferred_cleared_eligible",
            price_block={"last_price": format(lp, "f") if lp is not None else None},
        )

    if submit_close_rest_fn is None:
        out["reason"] = "missing_submit_fn"
        persist_lifecycle(session_doc, lifecycle)
        return out

    revision = int(session_doc.get("preview_revision") or session_doc.get("revision") or 1)
    if short_primary:
        from .hlm_live_conditional_prepare_v1 import prepare_long_hedge_sell_stop_close

        prep = prepare_long_hedge_sell_stop_close(
            symbol=sym,
            live_setup_id=live_setup_id,
            live_line_ref=CLOSE_REST_AUTO_LINE_REF,
            revision=revision,
            hedge_action="hedge_close_rest",
            trigger_direction=rest_trig_dir,
            trigger_price=trigger,
            qty=qty,
        )
    else:
        prep = prepare_automatic_close_rest(
            symbol=sym,
            live_setup_id=live_setup_id,
            live_line_ref=CLOSE_REST_AUTO_LINE_REF,
            revision=revision,
            trigger_price=trigger_s,
            qty=qty,
        )
    if not prep.get("ok"):
        out["reason"] = prep.get("error") or "close_rest_prepare_failed"
        persist_lifecycle(session_doc, lifecycle)
        return out

    long_qty = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    short_qty = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    from .hlm_trade_coordinator_v1 import (
        ACTION_HEDGE_CLOSE_REST,
        finalize_pending_intent_from_submit_out,
        pending_intent_action_id,
        require_coordinator_write_authorization,
    )

    gate = require_coordinator_write_authorization(
        session_doc=session_doc,
        symbol=sym,
        live_setup_id=live_setup_id,
        action=ACTION_HEDGE_CLOSE_REST,
        accounting_long=long_qty,
        accounting_short=short_qty,
        open_orders=None,
        open_orders_snapshot_ok=bool(session_doc.get("open_orders_snapshot_ok", True)),
        preview=preview,
        source_path="automatic_close_rest_submit",
    )
    if not gate.get("authorized"):
        out["reason"] = gate.get("reason") or "coordinator_denied"
        out["trade_coordinator_enforcement"] = gate
        persist_lifecycle(session_doc, lifecycle)
        return out

    session_doc["close_rest_create_locked"] = True
    lifecycle["close_rest_state"] = CLOSE_REST_SUBMITTING
    open_before = fetch_open_order_rows(executor, symbol=sym) if executor is not None else []
    submit_out = submit_close_rest_fn(prep)
    finalize_pending_intent_from_submit_out(
        session_doc=session_doc,
        symbol=sym,
        live_setup_id=live_setup_id,
        action=ACTION_HEDGE_CLOSE_REST,
        submit_out=submit_out if isinstance(submit_out, dict) else None,
        action_id=pending_intent_action_id(session_doc, ACTION_HEDGE_CLOSE_REST),
    )
    writes = int(submit_out.get("actual_exchange_writes") or 0)
    session_doc.pop("close_rest_create_locked", None)

    if submit_out.get("ok") or (submit_out.get("confirm") or {}).get("conditional_confirmed"):
        lifecycle["close_rest_state"] = CLOSE_REST_ACTIVE
        lifecycle["close_rest_submitted_qty"] = format(qty, "f")
        oid = (submit_out.get("confirm") or {}).get("order_id") or submit_out.get("order_id")
        if oid:
            lifecycle["close_rest_order_id"] = str(oid)
        if executor is not None:
            bind_out = bind_close_rest_after_create(
                session_doc=session_doc,
                live_line_ref=CLOSE_REST_AUTO_LINE_REF,
                expected_qty=qty,
                expected_trigger=trigger,
                executor=executor,
                symbol=sym,
                open_orders_before=open_before,
            )
            submit_out["close_rest_bind"] = bind_out
    elif submit_out.get("exchange_status_unknown"):
        lifecycle["close_rest_state"] = CLOSE_REST_UNKNOWN
    else:
        lifecycle["close_rest_state"] = CLOSE_REST_REJECTED

    _trace_close_rest_decision(
        session_doc=session_doc,
        symbol=sym,
        lifecycle=lifecycle,
        trigger=trigger,
        qty=qty,
        decision="submitted" if writes else "submit_rejected",
        submit_out=submit_out if isinstance(submit_out, dict) else None,
    )
    persist_lifecycle(session_doc, lifecycle)
    return {
        "ok": bool(submit_out.get("ok")),
        "skipped": False,
        "actual_exchange_writes": writes,
        "close_rest_events": [submit_out],
        "lifecycle": lifecycle,
    }