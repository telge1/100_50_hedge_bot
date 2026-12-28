"""Immediate initial LONG TP operator amend — coordinator INITIAL_LONG_TP_SYNC on chart release."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_central_post_fill_reconcile_v1 import accounting_for_order_functions
from .hlm_exit_phase_v1 import persist_initial_long_tp, persist_initial_short_tp
from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price
from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_real_exit_lifecycle_v1 import plan_real_initial_long_tp_sync
from .hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from .hlm_live_real_session_v1 import HlmLiveRealSession
from .hlm_live_real_store_v1 import (
    HlmSessionRevisionStaleError,
    load_real_session,
    mutate_real_session,
    resolve_real_exec_dir,
)
from .hlm_setup_ledger_v1 import HlmAccountingState
from .hlm_trade_coordinator_v1 import ACTION_INITIAL_LONG_TP_SYNC


def _trace(event_type: str, payload: dict[str, Any], *, symbol: str) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(stage="operator", event_type=event_type, payload=payload, symbol=symbol)
    except Exception:
        pass


_SKIP_OK_REASONS = frozenset({"initial_tp_revision_current"})
_BLOCK_SKIP_REASONS = frozenset(
    {
        "initial_tp_submit_in_flight_or_pending_rest",
        "no_long_position",
        "no_short_position",
        "no_target_price",
    }
)


def _persist_operator_initial_primary_tp_session(
    symbol: str,
    live_setup_id: str,
    *,
    exit_leg_key: str,
    leg_row: dict[str, Any],
    applied_exit_revision: str | None,
    confirmed_price: str,
    exec_root: Any,
) -> dict[str, Any]:
    """Read-modify-write exit leg authority after exchange confirm (Partial TP bind pattern)."""
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    if not leg_row:
        return {"ok": False, "persisted": False, "reason": f"missing_{exit_leg_key}_leg"}
    leg_snapshot = dict(leg_row)
    applied_rev = str(applied_exit_revision or "").strip() or None

    def mutator(doc: dict[str, Any]) -> None:
        from .hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta
        from .hlm_live_real_store_v1 import merge_session_doc_patch

        patch: dict[str, Any] = {"exit_legs": {exit_leg_key: leg_snapshot}}
        if applied_rev:
            patch["applied_exit_revision"] = applied_rev
        merge_session_doc_patch(doc, patch)
        bind_manual_override_meta(doc, leg=exit_leg_key, price=confirmed_price)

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


def _operator_submit_succeeded(init_sync: dict[str, Any]) -> bool:
    writes = int(init_sync.get("actual_exchange_writes") or 0)
    legs_out = dict(init_sync.get("legs") or {})
    leg: dict[str, Any] = {}
    for row in legs_out.values():
        if isinstance(row, dict) and (row.get("submit") or row.get("unchanged") or row.get("confirmation_status")):
            leg = row
            break
    if not leg:
        leg = legs_out.get("long_tp") or legs_out.get("short_tp") or {}
    sub = leg.get("submit") or {}
    if not sub and isinstance(leg.get("last_exchange_response"), dict):
        sub = leg["last_exchange_response"]
    if sub:
        if not bool(sub.get("exchange_success") or sub.get("ok")):
            return False
        return writes > 0 or bool(leg.get("unchanged"))
    if leg.get("unchanged"):
        return True
    if writes > 0 and str(leg.get("confirmation_status") or "") == "exchange_confirmed":
        return bool(leg.get("exchange_confirmed_price") or leg.get("confirmed_price"))
    return False


def execute_initial_long_tp_operator_amend(
    *,
    symbol: str,
    live_setup_id: str,
    operator_price: Decimal,
    preview: dict[str, Any],
    body: dict[str, Any] | None = None,
    timing: Any | None = None,
    preview_root: Any | None = None,
) -> dict[str, Any]:
    """Dispatch canonical INITIAL_LONG_TP_SYNC without waiting for the periodic worker."""
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    base = sid.replace("-live", "")
    px = round_trade_price(sym, operator_price)
    px_s = format_trade_price(sym, px)

    if timing is not None:
        timing.mark("operator_amend_enter")

    if not real_execution_armed():
        out = {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        _trace("initial_long_tp_operator_blocked", {"reason": out["reason"]}, symbol=sym)
        return out

    from .hlm_setup_cooperative_yield_v1 import personal_amend_lock

    with personal_amend_lock(sym, sid, kind="initial_long_tp_operator") as amend_req:
        if not amend_req.acquired:
            out = {
                "ok": False,
                "blocked": True,
                "reason": amend_req.blocked_reason,
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
            }
            _trace("initial_long_tp_operator_blocked", {"reason": out["reason"]}, symbol=sym)
            return out
        if timing is not None:
            timing.mark("personal_amend_lock_acquired")
            timing.mark("serialized_setup_acquired")

        exec_root = resolve_real_exec_dir()
        sess_doc = load_real_session(sym, sid, root=exec_root) or {}
        from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

        profile = direction_profile_for_real(sess_doc, preview)
        exit_leg_key = profile.initial_tp_exit_leg_key
        if not sess_doc.get("real_session_active"):
            return {
                "ok": False,
                "reason": "no_real_session",
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
            }

        req = body or {}
        req_gen = req.get("trade_generation")
        sess_gen = sess_doc.get("trade_generation")
        if req_gen is not None and sess_gen is not None and int(req_gen) != int(sess_gen):
            return {
                "ok": False,
                "blocked": True,
                "reason": "stale_trade_generation",
                "chart_rollback": True,
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
            }
        if str(sess_doc.get("live_setup_id") or "") != sid:
            return {
                "ok": False,
                "blocked": True,
                "reason": "setup_mismatch",
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
            }
        if sess_doc.get("dynamic_exits_armed") or sess_doc.get("setup_completed"):
            return {
                "ok": False,
                "blocked": True,
                "reason": "initial_tp_ownership_retired",
                "chart_rollback": True,
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
            }
        if sess_doc.get("entry_amend_inflight") or sess_doc.get("entry_cancel_inflight"):
            return {
                "ok": False,
                "blocked": True,
                "reason": "entry_coordination_inflight",
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
            }

        accounting: HlmAccountingState | None = accounting_for_order_functions(sess_doc, None)
        primary_qty = accounting.short_qty if profile.is_short_primary() else accounting.long_qty
        if accounting is None or primary_qty <= 0:
            return {
                "ok": False,
                "blocked": True,
                "reason": "no_confirmed_short_position" if profile.is_short_primary() else "no_confirmed_long_position",
                "chart_rollback": True,
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
            }

        legs = dict(sess_doc.get("exit_legs") or {})
        prev_tp = (
            (legs.get(exit_leg_key) or {}).get("exchange_confirmed_price")
            or (legs.get(exit_leg_key) or {}).get("confirmed_price")
        )
        if prev_tp and str(prev_tp) == str(px_s):
            _trace(
                "initial_long_tp_operator_skipped",
                {"reason": "trigger_unchanged", "price": px_s},
                symbol=sym,
            )
            return {
                "ok": True,
                "skipped": True,
                "reason": "trigger_unchanged",
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
                "coordinator_action": ACTION_INITIAL_LONG_TP_SYNC,
            }

        _trace(
            "initial_long_tp_operator_scheduled",
            {"price": px_s, "trade_generation": sess_gen},
            symbol=sym,
        )
        if timing is not None:
            timing.mark("coordinator_plan_start")

        prep = plan_real_initial_long_tp_sync(
            symbol=sym,
            setup_id=base,
            session_doc=sess_doc,
            preview=preview,
            ledger=accounting,
            position_snapshot=None,
            existing_legs=legs,
            operator_target_price=px,
        )
        if not prep.get("ok") and not prep.get("skipped"):
            reason = prep.get("reason") or "initial_long_tp_plan_failed"
            return {
                "ok": False,
                "blocked": bool(prep.get("blocked")),
                "reason": reason,
                "chart_rollback": True,
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
                "plan": prep,
            }

        skip = bool(prep.get("skip_automatic_sync"))
        skip_reason = str(prep.get("skip_reason") or "")
        if skip:
            if skip_reason in _SKIP_OK_REASONS:
                return {
                    "ok": True,
                    "skipped": True,
                    "reason": skip_reason,
                    "actual_exchange_writes": 0,
                    "adapter": "initial_long_tp_operator",
                    "coordinator_action": ACTION_INITIAL_LONG_TP_SYNC,
                }
            blocked = skip_reason in _BLOCK_SKIP_REASONS or bool(skip_reason)
            return {
                "ok": False,
                "blocked": blocked,
                "reason": skip_reason or "initial_long_tp_sync_skipped",
                "chart_rollback": blocked,
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
                "plan": prep,
            }

        if preview_root is None:
            from .hlm_live_store_v1 import resolve_live_preview_dir

            preview_root = resolve_live_preview_dir()
        sess = HlmLiveRealSession.open(sym, sid, preview_root=preview_root)
        from .hlm_hedge_worker_snapshot_v1 import fetch_worker_open_orders

        open_snapshot = fetch_worker_open_orders(sym, sess.executor)
        if timing is not None:
            timing.note_rest_read(1)
            timing.mark("open_orders_snapshot")

        if timing is not None:
            timing.mark("exchange_dispatch_start")

        init_sync = sync_dynamic_exits_to_real_exchange(
            symbol=sym,
            setup_id=base,
            accounting=prep["accounting"],
            position_snapshot=None,
            existing_legs=legs,
            live_setup_id=sid,
            executor=sess.executor,
            exit_levels=prep.get("exit_levels"),
            sync_plan=prep.get("sync_plan"),
            composite_exit_revision=prep.get("composite_exit_revision"),
            session_doc=sess_doc,
            open_orders=open_snapshot.as_list(),
            open_orders_snapshot_ok=bool(open_snapshot.ok),
            preview=preview,
            manual_drag_leg=exit_leg_key,
            manual_drag_price=px,
        )

        if timing is not None:
            timing.note_rest_write(int(init_sync.get("actual_exchange_writes") or 0))
            timing.mark("exchange_dispatch_complete")

        if init_sync.get("blocked"):
            return {
                "ok": False,
                "blocked": True,
                "reason": init_sync.get("reason") or "coordinator_denied",
                "chart_rollback": True,
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
                "initial_long_tp_sync": init_sync,
                "trade_coordinator_enforcement": init_sync.get("trade_coordinator_enforcement"),
            }

        if init_sync.get("skipped"):
            return {
                "ok": True,
                "skipped": True,
                "reason": init_sync.get("skip_reason") or init_sync.get("reason"),
                "actual_exchange_writes": 0,
                "adapter": "initial_long_tp_operator",
                "initial_long_tp_sync": init_sync,
            }

        submit_ok = _operator_submit_succeeded(init_sync)
        if not submit_ok:
            _trace(
                "initial_long_tp_operator_rejected",
                {"price": px_s, "sync": init_sync},
                symbol=sym,
            )
            return {
                "ok": False,
                "reason": "exchange_rejected",
                "chart_rollback": True,
                "actual_exchange_writes": int(init_sync.get("actual_exchange_writes") or 0),
                "adapter": "initial_long_tp_operator",
                "initial_long_tp_sync": init_sync,
            }

        from .hlm_live_real_exit_leg_v1 import merge_worker_exit_legs

        legs_merged = merge_worker_exit_legs(
            legs,
            init_sync,
            symbol=sym,
            session_doc=sess_doc,
            accounting=accounting,
            exit_levels=prep.get("exit_levels"),
            composite_exit_revision=prep.get("composite_exit_revision"),
            executor=sess.executor,
        )
        sess_doc["exit_legs"] = legs_merged
        leg_row = dict(legs_merged.get(exit_leg_key) or {})
        applied_rev = (
            sess_doc.get("applied_exit_revision")
            or prep.get("composite_exit_revision")
            or (init_sync or {}).get("composite_exit_revision")
        )
        if profile.is_short_primary():
            persist_initial_short_tp(hedge_setup_id=base, symbol=sym, price=px)
        else:
            persist_initial_long_tp(hedge_setup_id=base, symbol=sym, price=px)
        session_persist = _persist_operator_initial_primary_tp_session(
            sym,
            sid,
            exit_leg_key=exit_leg_key,
            leg_row=leg_row,
            applied_exit_revision=str(applied_rev) if applied_rev else None,
            confirmed_price=px_s,
            exec_root=exec_root,
        )
        session_doc_after = (
            load_real_session(sym, sid, root=exec_root) or {}
            if session_persist.get("ok")
            else sess_doc
        )
        if session_persist.get("ok"):
            leg_row = dict((session_doc_after.get("exit_legs") or {}).get(exit_leg_key) or leg_row)

        from .hlm_live_preview_sync_v1 import persist_confirmed_initial_long_tp_to_preview_and_chart

        projection: dict[str, Any]
        try:
            from .workspace_session import get_workspace

            try:
                ws = get_workspace()
            except Exception:
                ws = None
            projection = persist_confirmed_initial_long_tp_to_preview_and_chart(
                session_doc=session_doc_after,
                preview=preview,
                workspace=ws,
                preview_root=preview_root,
                confirmed_price=px_s,
            )
        except Exception as exc:
            projection = {"ok": False, "reason": type(exc).__name__, "error": str(exc)[:300]}

        if not isinstance(projection, dict):
            projection = {"ok": False, "reason": "invalid_projection_result"}
        if projection.get("ok") is False and projection.get("skipped"):
            projection = {**projection, "ok": True, "skipped": True}

        if timing is not None and leg_row.get("confirmation_status") == "exchange_confirmed":
            timing.note_price_confirmed()

        _trace(
            "initial_long_tp_operator_complete",
            {
                "price": px_s,
                "actual_exchange_writes": int(init_sync.get("actual_exchange_writes") or 0),
                "confirmation_status": leg_row.get("confirmation_status"),
                "applied_exit_revision": sess_doc.get("applied_exit_revision"),
            },
            symbol=sym,
        )

        if timing is not None:
            timing.mark("confirmed_projection_persisted")

        exchange_ok = True
        projection_ok = bool(projection.get("ok"))
        response_ok = exchange_ok
        out: dict[str, Any] = {
            "ok": response_ok,
            "exchange_succeeded": exchange_ok,
            "projection_ok": projection_ok,
            "actual_exchange_writes": int(init_sync.get("actual_exchange_writes") or 0),
            "adapter": "initial_long_tp_operator",
            "coordinator_action": ACTION_INITIAL_LONG_TP_SYNC,
            "initial_long_tp_sync": init_sync,
            "exit_legs": session_doc_after.get("exit_legs") if session_persist.get("ok") else legs_merged,
            "confirmed_price": leg_row.get("exchange_confirmed_price") or leg_row.get("confirmed_price"),
            "session_persist": session_persist,
            "projection": projection,
            "state_revision": session_persist.get("state_revision") or session_doc_after.get("state_revision"),
            "preview_revision": preview.get("revision"),
        }
        if not session_persist.get("ok"):
            out["session_persist_warning"] = session_persist.get("reason") or "session_persist_failed"
        if not projection_ok:
            out["projection_warning"] = projection.get("reason") or "projection_failed"
            out["chart_rollback"] = False
        return out
