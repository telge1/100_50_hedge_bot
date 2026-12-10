"""Full-trade BE exit closure — long TP first, short SL first, both flat (confirmed snapshot)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_central_post_fill_reconcile_v1 import accounting_for_order_functions, confirmed_snapshot
from .hlm_exit_decisions_v1 import plan_dl007_remainder_close
from .hlm_setup_ledger_v1 import HlmAccountingState
from .hlm_trade_coordinator_v1 import (
    ACTION_DL007_SHORT_REMAINDER,
    ACTION_TRADE_EXIT_ORDER_CLEANUP,
    evaluate_trade_coordinator,
    require_coordinator_write_authorization,
    trade_coordinator_enforcement_enabled,
)


def _trace(event_type: str, payload: dict[str, Any], *, symbol: str | None = None) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(stage="worker", event_type=event_type, payload=payload, symbol=symbol)
    except Exception:
        pass


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def _closure_scenario(
    *,
    accounting: HlmAccountingState,
    session_doc: dict[str, Any],
) -> str:
    snap = confirmed_snapshot(session_doc)
    long_q = accounting.long_qty
    short_q = accounting.short_qty
    if snap:
        long_q = _dec(snap.get("long_qty"))
        short_q = _dec(snap.get("short_qty"))
    if long_q <= 0 and short_q <= 0:
        return "both_flat"
    if long_q <= 0 and short_q > 0:
        return "long_exit_short_remainder"
    if short_q <= 0 and long_q > 0:
        return "short_exit_long_remainder"
    return "hedged_active"


def _coordinator_allows(session_doc: dict[str, Any], action: str, *, long_q: Decimal, short_q: Decimal) -> bool:
    coord = evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol=str(session_doc.get("symbol") or ""),
        live_setup_id=str(session_doc.get("live_setup_id") or ""),
        accounting_long=long_q,
        accounting_short=short_q,
        open_orders_snapshot_ok=True,
        source_path="full_trade_closure",
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    return action in allowed


def process_full_trade_be_closure_tick(
    *,
    symbol: str,
    live_setup_id: str,
    setup_id: str,
    session_doc: dict[str, Any],
    ledger: HlmAccountingState | None,
    executor: Any | None,
    preview: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    applied_execution_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Coordinate remainder recovery and terminal cleanup after BE leg fills."""
    out: dict[str, Any] = {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    accounting = accounting_for_order_functions(session_doc, ledger) if ledger else None
    if accounting is None:
        out["reason"] = "no_accounting"
        return out

    scenario = _closure_scenario(accounting=accounting, session_doc=session_doc)
    out["closure_scenario"] = scenario
    _trace(
        "full_trade_closure_tick",
        {
            "scenario": scenario,
            "long_qty": format(accounting.long_qty, "f"),
            "short_qty": format(accounting.short_qty, "f"),
            "applied_execution_ids": applied_execution_ids or [],
        },
        symbol=symbol.upper(),
    )

    if scenario == "hedged_active":
        out["reason"] = "hedged_no_closure"
        return out

    out["skipped"] = False
    sym = symbol.upper()
    base = setup_id.replace("-live", "")
    long_q = accounting.long_qty
    short_q = accounting.short_qty

    if scenario == "long_exit_short_remainder":
        session_doc["opening_writes_blocked"] = True
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc["opening_writes_blocked"] = True
        session_doc["hedge_lifecycle_p1hfg"] = lc
        if _coordinator_allows(session_doc, ACTION_DL007_SHORT_REMAINDER, long_q=long_q, short_q=short_q):
            if trade_coordinator_enforcement_enabled():
                gate = require_coordinator_write_authorization(
                    session_doc=session_doc,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    action=ACTION_DL007_SHORT_REMAINDER,
                    accounting_long=long_q,
                    accounting_short=short_q,
                    open_orders=open_orders,
                    open_orders_snapshot_ok=open_orders_snapshot_ok,
                    preview=preview,
                    source_path="dl007_remainder",
                    stage_pending=False,
                )
                if not gate.get("authorized"):
                    out["dl007_blocked"] = gate.get("reason")
                    return out
            plan = plan_dl007_remainder_close(
                symbol=sym,
                setup_id=base,
                closed_leg="long_tp",
                remaining_leg="short",
                remaining_qty=short_q,
                last_fill_action="long_tp",
                ws_confirmed_final=bool(applied_execution_ids),
            )
            out["dl007_plan"] = plan
            if plan.get("status") == "ARMED" and executor is not None and hasattr(executor, "submit_dl007_remainder_close"):
                sub = executor.submit_dl007_remainder_close(plan, symbol=sym, setup_id=base)
                out["dl007_submit"] = sub
                out["actual_exchange_writes"] += int(sub.get("actual_exchange_writes") or 0)
        from .hlm_hedge_open_cancel_v1 import process_long_exit_order_cleanup_tick

        cleanup = process_long_exit_order_cleanup_tick(
            symbol=sym,
            live_setup_id=live_setup_id,
            setup_id=base,
            session_doc=session_doc,
            preview=preview,
            executor=executor,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            long_qty=long_q,
            short_qty=short_q,
            position_authority=session_doc.get("position_authority"),
            allow_exchange_writes=True,
        )
        out["long_exit_cleanup"] = cleanup
        out["actual_exchange_writes"] += int(cleanup.get("actual_exchange_writes") or 0)
        out["setup_completed"] = False
        return out

    if scenario == "short_exit_long_remainder":
        legs = dict(session_doc.get("exit_legs") or {})
        legs.pop("short_sl", None)
        session_doc["exit_legs"] = legs
        session_doc["opening_writes_blocked"] = True
        out["short_sl_cleared"] = True
        out["reason"] = "short_sl_filled_long_tp_preserved"
        return out

    if scenario == "both_flat":
        if _coordinator_allows(session_doc, ACTION_TRADE_EXIT_ORDER_CLEANUP, long_q=long_q, short_q=short_q):
            from .hlm_hedge_open_cancel_v1 import process_long_exit_order_cleanup_tick

            cleanup = process_long_exit_order_cleanup_tick(
                symbol=sym,
                live_setup_id=live_setup_id,
                setup_id=base,
                session_doc=session_doc,
                preview=preview,
                executor=executor,
                open_orders=open_orders,
                open_orders_snapshot_ok=open_orders_snapshot_ok,
                long_qty=long_q,
                short_qty=short_q,
                position_authority=session_doc.get("position_authority"),
                allow_exchange_writes=True,
            )
            out["terminal_cleanup"] = cleanup
            out["actual_exchange_writes"] += int(cleanup.get("actual_exchange_writes") or 0)
        session_doc.pop("exit_legs", None)
        session_doc.pop("manual_exit_overrides", None)
        session_doc.pop("manual_exit_override_meta", None)
        session_doc.pop("applied_exit_revision", None)
        session_doc["opening_writes_blocked"] = True
        out["exit_bindings_cleared"] = True
        if preview is not None:
            from .hlm_live_real_start_state_v1 import complete_pre_start_trade_lifecycle

            if complete_pre_start_trade_lifecycle(preview, session_doc, symbol=sym):
                out["preview_trade_lifecycle_reset"] = True
        return out

    return out