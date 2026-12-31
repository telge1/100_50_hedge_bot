"""Central trade coordinator evaluation (S0–S10 action set, no writes)."""

from __future__ import annotations

import os
import time
import uuid
from decimal import Decimal
from typing import Any

from hlm.core.state_machine.constants import (
    S0_IDLE,
    S1_PREPARED,
    S2_ENTRY_PENDING,
    S3_LONG_CONFIRMED,
    S3_SHORT_CONFIRMED,
    S4_HEDGE_PENDING,
    S5_HEDGE_CONFIRMED,
    S6_PARTIAL_TP_PENDING,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
    S9_EXIT_RECONCILIATION,
    S10_COMPLETED,
)
from hlm.core.state_machine.lifecycle_merge import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    CLOSE_REST_SUBMITTING,
    HEDGE_PREPARED,
    HEDGE_REJECTED,
    HEDGE_SUBMITTING,
    HEDGE_PENDING_TRIGGER,
    HEDGE_PARTIALLY_FILLED,
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    REHEDGE_SUBMITTING,
    TP_ACTIVE,
    TP_SUBMITTING,
    merge_lifecycle,
)
from hlm.core.state_machine.pending_entry_gate import pending_entry_session_active
from hlm.core.state_machine.snapshot_derive import (
    PENDING_INTENT_SCHEMA,
    TERMINAL_PENDING_INTENT_STATUSES,
    build_central_state_snapshot,
    evaluate_s10_completed_eligibility,
    partial_tp_ack_without_fill,
    partial_tp_fill_confirmed,
    partial_tp_order_bound,
    rehedge_exchange_fill_confirmed,
)
from hlm.positions.constants import CONFLICTING, READ_FAILED, STALE, UNKNOWN
from hlm.strategy.hedge.calculator import initial_hedge_qty

from .coordinator_action_evidence import coordinator_exposure_qtys, economics_action_blocked
from .coordinator_direction import is_short_primary_doc
from .exit_level_phase import initial_phase_active
from .exit_level_state import load_exit_state
from .opening_hedge_cancel_authority import position_authority_usable_for_cancel
from .partial_tp_reuse import (
    partial_tp_in_flight,
    partial_tp_manual_reuse_eligible,
    secondary_partial_tp_assignment_eligible,
)

COORDINATOR_VERSION = "p6_acceptance_v1"

ACTION_WAIT = "WAIT"
ACTION_MAIN_LONG_OPEN = "MAIN_LONG_OPEN"
ACTION_MAIN_SHORT_OPEN = "MAIN_SHORT_OPEN"
ACTION_HEDGE_OPEN_50 = "HEDGE_OPEN_50"
ACTION_HEDGE_CLOSE_25 = "HEDGE_CLOSE_25"
ACTION_RE_HEDGE_50 = "RE_HEDGE_50"
ACTION_HEDGE_CLOSE_REST = "HEDGE_CLOSE_REST"
ACTION_OPENING_HEDGE_CANCEL = "OPENING_HEDGE_CANCEL"
ACTION_REHEDGE_QTY_AMEND = "REHEDGE_QTY_AMEND"
ACTION_CLOSE_REST_CANCEL = "CLOSE_REST_CANCEL"
ACTION_ENTRY_LIMIT_AMEND = "ENTRY_LIMIT_AMEND"
ACTION_ORDER_TRIGGER_AMEND = "ORDER_TRIGGER_AMEND"
ACTION_DYNAMIC_BE_EXIT_SYNC = "DYNAMIC_BE_EXIT_SYNC"
ACTION_INITIAL_LONG_TP_SYNC = "INITIAL_LONG_TP_SYNC"
ACTION_INITIAL_LONG_TP_SETUP_COMPLETION = "INITIAL_LONG_TP_SETUP_COMPLETION"
ACTION_TRADE_EXIT_ORDER_CLEANUP = "TRADE_EXIT_ORDER_CLEANUP"
ACTION_DL007_SHORT_REMAINDER = "DL007_SHORT_REMAINDER"
ACTION_CLOSE_REST_QTY_AMEND = "CLOSE_REST_QTY_AMEND"

_WRITE_ACTIONS = frozenset(
    {
        ACTION_MAIN_LONG_OPEN,
        ACTION_MAIN_SHORT_OPEN,
        ACTION_HEDGE_OPEN_50,
        ACTION_HEDGE_CLOSE_25,
        ACTION_RE_HEDGE_50,
        ACTION_HEDGE_CLOSE_REST,
        ACTION_OPENING_HEDGE_CANCEL,
        ACTION_REHEDGE_QTY_AMEND,
        ACTION_CLOSE_REST_CANCEL,
        ACTION_ENTRY_LIMIT_AMEND,
        ACTION_ORDER_TRIGGER_AMEND,
        ACTION_DYNAMIC_BE_EXIT_SYNC,
        ACTION_INITIAL_LONG_TP_SYNC,
        ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
        ACTION_TRADE_EXIT_ORDER_CLEANUP,
        ACTION_DL007_SHORT_REMAINDER,
        ACTION_CLOSE_REST_QTY_AMEND,
    }
)

_AMEND_WRITE_ACTIONS = frozenset(
    {
        ACTION_ENTRY_LIMIT_AMEND,
        ACTION_ORDER_TRIGGER_AMEND,
        ACTION_REHEDGE_QTY_AMEND,
        ACTION_CLOSE_REST_QTY_AMEND,
    }
)


def _maybe_allow_initial_long_tp_sync(
    *,
    session_doc: dict[str, Any],
    long_q: Decimal,
    short_q: Decimal,
    preview: dict[str, Any] | None,
    book_ok: bool,
    auth_block: bool,
    allow: Any,
) -> None:
    short_primary = is_short_primary_doc({**session_doc, **(preview or {})})
    primary_q = short_q if short_primary else long_q
    hedge_q = long_q if short_primary else short_q
    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and primary_q > 0
        and hedge_q <= 0
        and _initial_long_tp_sync_eligible(session_doc, long_q=long_q, short_q=short_q, preview=preview)
    ):
        reason = (
            "short_confirmed_initial_full_short_tp"
            if short_primary
            else "long_confirmed_initial_full_long_tp"
        )
        allow(ACTION_INITIAL_LONG_TP_SYNC, reason)


def _initial_long_tp_sync_eligible(
    session_doc: dict[str, Any],
    *,
    long_q: Decimal,
    short_q: Decimal,
    preview: dict[str, Any] | None,
) -> bool:
    short_primary = is_short_primary_doc({**session_doc, **(preview or {})})
    if short_primary:
        if short_q <= 0 or long_q > 0:
            return False
    elif long_q <= 0 or short_q > 0:
        return False
    if session_doc.get("dynamic_exits_armed") or session_doc.get("setup_completed"):
        return False
    sym = str(session_doc.get("symbol") or (preview or {}).get("symbol") or "").upper()
    base = str(session_doc.get("live_setup_id") or (preview or {}).get("live_setup_id") or "").replace("-live", "")
    state = load_exit_state(base, symbol=sym) if base and sym else None
    strat = dict((preview or {}).get("strategy") or {})
    return initial_phase_active(
        state,
        strategy=strat,
        dynamic_armed=bool(session_doc.get("dynamic_exits_armed")),
    )


def _initial_long_tp_setup_completion_eligible(
    session_doc: dict[str, Any],
    *,
    long_q: Decimal,
    short_q: Decimal,
    preview: dict[str, Any] | None,
) -> bool:
    short_primary = is_short_primary_doc({**session_doc, **(preview or {})})
    if short_primary:
        if short_q > 0:
            return False
        snap = session_doc.get("confirmed_position_snapshot")
        if isinstance(snap, dict):
            snap_tg = snap.get("trade_generation")
            sess_tg = session_doc.get("trade_generation")
            if snap_tg is not None and sess_tg is not None and int(snap_tg) == int(sess_tg):
                if _dec(snap.get("short_qty")) > 0:
                    return False
        pa = dict(session_doc.get("position_authority") or {})
        if str(pa.get("short_state") or "") == "CONFIRMED_ACTIVE":
            for key in ("observed_rest_short_qty", "current_short_qty", "last_confirmed_short_qty"):
                if _dec(pa.get(key)) > 0:
                    return False
        if session_doc.get("dynamic_exits_armed") or session_doc.get("setup_completed"):
            return False
        sym = str(session_doc.get("symbol") or (preview or {}).get("symbol") or "").upper()
        base = str(session_doc.get("live_setup_id") or (preview or {}).get("live_setup_id") or "").replace("-live", "")
        state = load_exit_state(base, symbol=sym) if base and sym else None
        init_short = getattr(state, "initial_short_tp_price", None) if state else None
        if init_short:
            return not state.setup_completed
        strat = dict((preview or {}).get("strategy") or {})
        return bool(strat.get("initial_short_tp_price"))
    if long_q > 0:
        return False
    snap = session_doc.get("confirmed_position_snapshot")
    if isinstance(snap, dict):
        snap_tg = snap.get("trade_generation")
        sess_tg = session_doc.get("trade_generation")
        if snap_tg is not None and sess_tg is not None and int(snap_tg) == int(sess_tg):
            if _dec(snap.get("long_qty")) > 0:
                return False
    pa = dict(session_doc.get("position_authority") or {})
    if str(pa.get("long_state") or "") == "CONFIRMED_ACTIVE":
        for key in ("observed_rest_long_qty", "current_long_qty", "last_confirmed_long_qty"):
            if _dec(pa.get(key)) > 0:
                return False
    if session_doc.get("dynamic_exits_armed") or session_doc.get("setup_completed"):
        return False
    sym = str(session_doc.get("symbol") or (preview or {}).get("symbol") or "").upper()
    base = str(session_doc.get("live_setup_id") or (preview or {}).get("live_setup_id") or "").replace("-live", "")
    state = load_exit_state(base, symbol=sym) if base and sym else None
    if state and state.initial_long_tp_price:
        return not state.setup_completed
    strat = dict((preview or {}).get("strategy") or {})
    return bool(strat.get("initial_long_tp_price"))


def _dynamic_be_exit_eligible(
    session_doc: dict[str, Any],
    *,
    long_q: Decimal,
    short_q: Decimal,
) -> bool:
    if long_q <= 0 and short_q <= 0:
        return False
    if session_doc.get("setup_completed") and short_q <= 0:
        return False
    if session_doc.get("dynamic_exits_armed"):
        return True
    return long_q > 0 and short_q > 0


class HlmPendingIntentPersistError(RuntimeError):
    """Coordinator could not persist pending_intent before authorizing a write."""


class HlmPendingIntentConflictError(RuntimeError):
    """Competing or unknown pending_intent blocks a new reservation."""


def trade_coordinator_shadow_enabled() -> bool:
    return os.environ.get("HLM_TRADE_COORDINATOR_SHADOW", "1").strip() != "0"


def trade_coordinator_enforcement_enabled() -> bool:
    return os.environ.get("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0").strip() == "1"


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        d = Decimal(str(val))
    except Exception:
        return Decimal("0")
    return d


def _new_action_id(action: str) -> str:
    return f"tc-{action}-{uuid.uuid4().hex[:12]}"


def _authority_blocks_writes(session_doc: dict[str, Any]) -> tuple[bool, str]:
    pa = session_doc.get("position_authority") if isinstance(session_doc.get("position_authority"), dict) else {}
    for leg, state in (("long", pa.get("long_state")), ("short", pa.get("short_state"))):
        if str(state or "") in (UNKNOWN, READ_FAILED, STALE, CONFLICTING):
            return True, f"{leg}_authority_{state}"
    return False, ""


def _pending_blocks_action(session_doc: dict[str, Any], action: str) -> bool:
    pi = session_doc.get("pending_intent")
    if not isinstance(pi, dict) or not pi.get("action_id"):
        return False
    status = str(pi.get("status") or "pending").lower()
    if status in ("completed", "discarded", "cleared", "acked"):
        return False
    pending_action = str(pi.get("action") or "")
    if status == "unknown":
        return pending_action == action
    return pending_action == action


def _entry_submit_in_flight(session_doc: dict[str, Any]) -> bool:
    if pending_entry_session_active(session_doc):
        return True
    status = str(session_doc.get("entry_submit_status") or "")
    if status in ("EXCHANGE_ACCEPTED", "SUBMIT_PENDING", "UNKNOWN_RECONCILIATION_REQUIRED"):
        return True
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    entry_row = omap.get("entry") or omap.get("main-long") or {}
    if entry_row.get("order_id") and status not in (
        "ORDER_CONFIRMED",
        "DEFINITIVELY_REJECTED",
        "ENTRY_TERMINAL_CANCELLED",
        "ENTRY_POSITION_FLAT_RECONCILED",
    ):
        return True
    return False


def _hedge_open_in_flight(lifecycle: dict[str, Any]) -> bool:
    st = str(lifecycle.get("hedge_state") or "")
    return st in (
        HEDGE_SUBMITTING,
        HEDGE_PENDING_TRIGGER,
        HEDGE_PARTIALLY_FILLED,
    ) or bool(lifecycle.get("hedge_order_id"))


def _allowed_action_entry(coord: dict[str, Any], action: str) -> dict[str, Any] | None:
    for row in coord.get("allowed_actions") or []:
        if row.get("action") == action:
            return row
    return None


def _hedge_leg_at_or_above_target_coordinator(
    *,
    long_q: Decimal,
    short_q: Decimal,
    short_primary: bool,
) -> bool:
    """Same contract as productive ``hedge_leg_at_or_above_target`` (step=None coordinator parity)."""
    if short_primary:
        if short_q <= 0:
            return False
        target = initial_hedge_qty(short_q, step=None)
        return long_q >= target
    if long_q <= 0:
        return False
    target = initial_hedge_qty(long_q, step=None)
    return short_q >= target


def _snapshot_open_orders_ok(open_orders: list[dict[str, Any]] | None, snapshot_ok: bool) -> bool:
    if open_orders is None and not snapshot_ok:
        return False
    if open_orders is None:
        return snapshot_ok
    for row in open_orders:
        status = str(row.get("orderStatus") or row.get("status") or "").lower()
        if status in ("unknown", ""):
            return False
    return True


def evaluate_trade_coordinator(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting_long: Decimal | None = None,
    accounting_short: Decimal | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    open_orders_snapshot_ok: bool = True,
    preview: dict[str, Any] | None = None,
    source_path: str = "coordinator",
    requested_partial_tp_ref: str | None = None,
) -> dict[str, Any]:
    """Return allowed primary action and action set from S0–S10 + evidence (no writes)."""
    sym = symbol.upper()
    lifecycle = merge_lifecycle(session_doc)
    snap = build_central_state_snapshot(session_doc, open_orders=open_orders)
    main_state = snap["main_state"]
    long_q, short_q = coordinator_exposure_qtys(
        session_doc, accounting_long=accounting_long, accounting_short=accounting_short
    )
    _short_primary_coord = is_short_primary_doc({**session_doc, **(preview or {})})
    _hedge_leg_coord_qty = long_q if _short_primary_coord else short_q

    blocked: list[dict[str, Any]] = []
    allowed: list[dict[str, Any]] = []
    auth_block, auth_reason = _authority_blocks_writes(session_doc)
    if auth_block:
        blocked.append({"action": "*", "reason": auth_reason})

    book_ok = _snapshot_open_orders_ok(open_orders, open_orders_snapshot_ok)

    def allow(action: str, reason: str) -> None:
        if auth_block and action in _WRITE_ACTIONS:
            blocked.append({"action": action, "reason": auth_reason})
            return
        econ_block, econ_reason = economics_action_blocked(session_doc, action)
        if econ_block and action in _WRITE_ACTIONS:
            blocked.append({"action": action, "reason": econ_reason})
            return
        if _pending_blocks_action(session_doc, action):
            blocked.append({"action": action, "reason": "pending_intent_in_flight"})
            return
        allowed.append({"action": action, "action_id": _new_action_id(action), "reason": reason})

    def deny(action: str, reason: str) -> None:
        blocked.append({"action": action, "reason": reason})

    primary = ACTION_WAIT
    primary_reason = "no_action_required"

    if main_state == S10_COMPLETED:
        deny(ACTION_HEDGE_OPEN_50, "completed_no_new_orders")
        deny(ACTION_HEDGE_CLOSE_25, "completed_no_new_orders")
        deny(ACTION_RE_HEDGE_50, "completed_no_new_orders")
        deny(ACTION_HEDGE_CLOSE_REST, "completed_no_new_orders")
        deny(ACTION_DYNAMIC_BE_EXIT_SYNC, "completed_no_new_orders")
        deny(ACTION_INITIAL_LONG_TP_SYNC, "completed_no_new_orders")
        deny(ACTION_INITIAL_LONG_TP_SETUP_COMPLETION, "completed_no_new_orders")
        primary_reason = "trade_completed"
    elif main_state == S9_EXIT_RECONCILIATION:
        usable, pa_reason = position_authority_usable_for_cancel(
            session_doc.get("position_authority"),
            symbol=sym,
            live_setup_id=live_setup_id,
            trade_generation=session_doc.get("trade_generation"),
        )
        if usable and book_ok:
            allow(ACTION_OPENING_HEDGE_CANCEL, "long_flat_hedge_cancel_policy")
            allow(ACTION_TRADE_EXIT_ORDER_CLEANUP, "exit_reconciliation_order_cleanup")
            if short_q > 0 and long_q <= 0:
                allow(ACTION_DL007_SHORT_REMAINDER, "long_flat_short_remainder_recovery")
            if _initial_long_tp_setup_completion_eligible(
                session_doc, long_q=long_q, short_q=short_q, preview=preview
            ):
                allow(ACTION_INITIAL_LONG_TP_SETUP_COMPLETION, "initial_tp_long_flat_setup_completion")
            primary = ACTION_OPENING_HEDGE_CANCEL
            primary_reason = "exit_reconciliation_cancel_open_hedges"
        else:
            deny(ACTION_TRADE_EXIT_ORDER_CLEANUP, pa_reason or "exit_cleanup_not_ready")
            deny(ACTION_DL007_SHORT_REMAINDER, pa_reason or "remainder_not_ready")
            deny(ACTION_OPENING_HEDGE_CANCEL, pa_reason or "cancel_evidence_not_ready")
            primary_reason = pa_reason or "exit_reconcile_wait"
    elif main_state in (S0_IDLE, S1_PREPARED, S2_ENTRY_PENDING):
        short_primary = is_short_primary_doc({**session_doc, **(preview or {})})
        if main_state in (S0_IDLE, S1_PREPARED) and not _entry_submit_in_flight(session_doc) and book_ok:
            if not pending_entry_session_active(session_doc):
                if short_primary:
                    allow(ACTION_MAIN_SHORT_OPEN, "prepared_first_short_entry_submit")
                    primary = ACTION_MAIN_SHORT_OPEN
                    primary_reason = "prepared_short_entry_submit"
                else:
                    allow(ACTION_MAIN_LONG_OPEN, "prepared_first_entry_submit")
                    primary = ACTION_MAIN_LONG_OPEN
                    primary_reason = "prepared_entry_submit"
        elif main_state == S2_ENTRY_PENDING:
            deny(ACTION_MAIN_LONG_OPEN, "entry_pending_no_duplicate_submit")
            deny(ACTION_MAIN_SHORT_OPEN, "entry_pending_no_duplicate_submit")
            if _entry_submit_in_flight(session_doc):
                primary_reason = "entry_ack_in_flight_wait"
            else:
                primary_reason = "entry_phase_s2_wait"
        else:
            primary_reason = f"entry_phase_{main_state}"
        if pending_entry_session_active(session_doc) and book_ok:
            allow(ACTION_ENTRY_LIMIT_AMEND, "pending_entry_chart_amend")
    elif main_state == S3_SHORT_CONFIRMED:
        hs = str(lifecycle.get("hedge_state") or HEDGE_PREPARED)
        if short_q > 0 and book_ok and hs in (HEDGE_PREPARED, HEDGE_REJECTED, "", None) and not _hedge_open_in_flight(lifecycle):
            allow(ACTION_HEDGE_OPEN_50, "short_confirmed_initial_long_hedge")
            primary = ACTION_HEDGE_OPEN_50
            primary_reason = "place_initial_long_hedge_50pct"
        else:
            deny(ACTION_HEDGE_OPEN_50, "hedge_open_not_ready_or_already_started")
            primary_reason = "await_short_confirmation_or_open_orders"
        _maybe_allow_initial_long_tp_sync(
            session_doc=session_doc,
            long_q=long_q,
            short_q=short_q,
            preview=preview,
            book_ok=book_ok,
            auth_block=auth_block,
            allow=allow,
        )
    elif main_state == S3_LONG_CONFIRMED:
        hs = str(lifecycle.get("hedge_state") or HEDGE_PREPARED)
        if long_q > 0 and book_ok and hs in (HEDGE_PREPARED, HEDGE_REJECTED, "", None) and not _hedge_open_in_flight(lifecycle):
            allow(ACTION_HEDGE_OPEN_50, "long_confirmed_initial_hedge")
            primary = ACTION_HEDGE_OPEN_50
            primary_reason = "place_initial_hedge_50pct"
        else:
            deny(ACTION_HEDGE_OPEN_50, "hedge_open_not_ready_or_already_started")
            primary_reason = "await_long_confirmation_or_open_orders"
        _maybe_allow_initial_long_tp_sync(
            session_doc=session_doc,
            long_q=long_q,
            short_q=short_q,
            preview=preview,
            book_ok=book_ok,
            auth_block=auth_block,
            allow=allow,
        )
    elif main_state == S4_HEDGE_PENDING:
        hs = str(lifecycle.get("hedge_state") or "")
        _maybe_allow_initial_long_tp_sync(
            session_doc=session_doc,
            long_q=long_q,
            short_q=short_q,
            preview=preview,
            book_ok=book_ok,
            auth_block=auth_block,
            allow=allow,
        )
        if hs == HEDGE_REJECTED and long_q > 0 and book_ok and not _hedge_open_in_flight(lifecycle):
            allow(ACTION_HEDGE_OPEN_50, "hedge_rejected_retry_allowed")
            primary = ACTION_HEDGE_OPEN_50
            primary_reason = "retry_hedge_after_exchange_reject"
        elif hs in (HEDGE_REJECTED,):
            primary_reason = "hedge_rejected_await_recovery"
        else:
            primary = ACTION_WAIT
            primary_reason = "await_hedge_fill_not_ack"
            deny(ACTION_HEDGE_OPEN_50, "hedge_already_pending_no_duplicate")
    elif main_state == S5_HEDGE_CONFIRMED:
        tp_state = str(lifecycle.get("tp_state") or "")
        if tp_state not in (TP_ACTIVE, TP_SUBMITTING) and not lifecycle.get("first_tp_done"):
            allow(ACTION_HEDGE_CLOSE_25, "hedge_filled_place_partial_tp")
            primary = ACTION_HEDGE_CLOSE_25
            primary_reason = "partial_tp_after_hedge_fill"
        else:
            primary_reason = "partial_tp_already_in_flight"
    elif main_state == S6_PARTIAL_TP_PENDING:
        deny(ACTION_HEDGE_CLOSE_REST, "close_rest_requires_full_partial_tp_fill")
        tp_bound = partial_tp_order_bound(session_doc, preview=preview)
        ack_ready = partial_tp_ack_without_fill(session_doc=session_doc, lifecycle=lifecycle) and tp_bound
        if ack_ready:
            rh = str(lifecycle.get("rehedge_state") or "")
            if rh not in (REHEDGE_ACTIVE, REHEDGE_SUBMITTING) and book_ok:
                allow(ACTION_RE_HEDGE_50, "rehedge_preplace_after_tp_ack_binding")
                primary = ACTION_RE_HEDGE_50
                primary_reason = "rehedge_after_tp_ack_and_binding"
            elif not tp_bound:
                deny(ACTION_RE_HEDGE_50, "partial_tp_ack_without_order_binding")
        elif partial_tp_ack_without_fill(session_doc=session_doc, lifecycle=lifecycle) and not tp_bound:
            deny(ACTION_RE_HEDGE_50, "rehedge_requires_partial_tp_order_binding")
        tp_state = str(lifecycle.get("tp_state") or "")
        if tp_state not in (TP_ACTIVE, TP_SUBMITTING) and not lifecycle.get("first_tp_done"):
            if book_ok:
                allow(ACTION_HEDGE_CLOSE_25, "place_or_complete_partial_tp")
                if primary == ACTION_WAIT:
                    primary = ACTION_HEDGE_CLOSE_25
                    primary_reason = "partial_tp_submit"
        else:
            deny(ACTION_HEDGE_CLOSE_25, "partial_tp_already_in_flight")
    elif main_state == S7_PARTIAL_TP_COMPLETE:
        if partial_tp_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle) and book_ok:
            allow(ACTION_HEDGE_CLOSE_REST, "partial_tp_filled_place_close_rest")
            primary = ACTION_HEDGE_CLOSE_REST
            primary_reason = "close_rest_after_confirmed_partial_tp"
        else:
            deny(ACTION_HEDGE_CLOSE_REST, "partial_tp_fill_not_confirmed")
        if partial_tp_in_flight(lifecycle):
            deny(ACTION_HEDGE_CLOSE_25, "partial_tp_already_in_flight")
        elif partial_tp_manual_reuse_eligible(
            session_doc=session_doc, lifecycle=lifecycle, short_qty=_hedge_leg_coord_qty
        ) and book_ok:
            allow(ACTION_HEDGE_CLOSE_25, "manual_partial_tp_reuse_after_fill")
    elif main_state == S8_HEDGE_CYCLE_ACTIVE:
        cr = str(lifecycle.get("close_rest_state") or "")
        rh = str(lifecycle.get("rehedge_state") or "")
        if _short_primary_coord:
            close_rest_filled = cr == CLOSE_REST_FILLED or (
                lifecycle.get("close_rest_done") and long_q <= 0
            )
        else:
            close_rest_filled = cr == CLOSE_REST_FILLED or (
                lifecycle.get("close_rest_done") and short_q <= 0
            )
        rehedge_fill_obsoletes_close_rest = (
            rehedge_exchange_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle)
            and _hedge_leg_at_or_above_target_coordinator(
                long_q=long_q,
                short_q=short_q,
                short_primary=_short_primary_coord,
            )
        )
        hedge_leg_for_reuse = _hedge_leg_coord_qty
        if (
            cr == CLOSE_REST_ACTIVE
            and rehedge_fill_obsoletes_close_rest
            and rh in (REHEDGE_ACTIVE, REHEDGE_FILLED)
            and book_ok
        ):
            allow(ACTION_CLOSE_REST_CANCEL, "rehedge_fill_obsoletes_close_rest")
            primary = ACTION_CLOSE_REST_CANCEL
            primary_reason = "scenario_a_close_rest_cancel"
        elif close_rest_filled and rh == REHEDGE_ACTIVE and book_ok:
            allow(ACTION_REHEDGE_QTY_AMEND, "close_rest_filled_amend_rehedge_qty")
            primary = ACTION_REHEDGE_QTY_AMEND
            primary_reason = "scenario_b_rehedge_qty_amend"
        else:
            if (
                partial_tp_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle)
                and book_ok
                and cr not in (CLOSE_REST_ACTIVE, CLOSE_REST_SUBMITTING, CLOSE_REST_FILLED)
                and not lifecycle.get("close_rest_done")
            ):
                allow(ACTION_HEDGE_CLOSE_REST, "place_close_rest_when_cycle_open")
                if primary == ACTION_WAIT:
                    primary = ACTION_HEDGE_CLOSE_REST
                    primary_reason = "close_rest_placement"
            rh_idle = rh not in (REHEDGE_ACTIVE, REHEDGE_SUBMITTING, REHEDGE_FILLED)
            rehedge_evidence = partial_tp_fill_confirmed(
                session_doc=session_doc, lifecycle=lifecycle
            ) or (
                partial_tp_order_bound(session_doc, preview=preview)
                and partial_tp_ack_without_fill(session_doc=session_doc, lifecycle=lifecycle)
            )
            if rh_idle and book_ok and rehedge_evidence:
                allow(ACTION_RE_HEDGE_50, "rehedge_when_cycle_incomplete")
                if primary == ACTION_WAIT:
                    primary = ACTION_RE_HEDGE_50
                    primary_reason = "rehedge_placement"
        if partial_tp_in_flight(lifecycle):
            deny(ACTION_HEDGE_CLOSE_25, "partial_tp_already_in_flight")
        elif partial_tp_manual_reuse_eligible(
            session_doc=session_doc, lifecycle=lifecycle, short_qty=hedge_leg_for_reuse
        ) and book_ok:
            allow(ACTION_HEDGE_CLOSE_25, "manual_partial_tp_reuse_after_fill")
        if primary == ACTION_WAIT:
            primary_reason = primary_reason if primary_reason != "no_action_required" else "hedge_cycle_wait"

    if requested_partial_tp_ref is not None:
        # An explicit secondary request never inherits legacy first-TP permission.
        allowed[:] = [
            row for row in allowed
            if row["action"] != ACTION_HEDGE_CLOSE_25
        ]
        blocked[:] = [
            row for row in blocked
            if row["action"] != ACTION_HEDGE_CLOSE_25
        ]

        if (
            session_doc.get("real_session_active")
            and book_ok
            and main_state in (
                S6_PARTIAL_TP_PENDING,
                S7_PARTIAL_TP_COMPLETE,
                S8_HEDGE_CYCLE_ACTIVE,
            )
            and secondary_partial_tp_assignment_eligible(
                session_doc=session_doc,
                preview=preview,
                live_line_ref=requested_partial_tp_ref,
                hedge_qty=_hedge_leg_coord_qty,
            )
        ):
            allow(
                ACTION_HEDGE_CLOSE_25,
                "explicit_secondary_partial_tp_assignment",
            )
        else:
            deny(
                ACTION_HEDGE_CLOSE_25,
                "secondary_partial_tp_assignment_not_ready",
            )

    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and main_state
        in (
            S3_LONG_CONFIRMED,
            S3_SHORT_CONFIRMED,
            S4_HEDGE_PENDING,
            S5_HEDGE_CONFIRMED,
            S6_PARTIAL_TP_PENDING,
            S7_PARTIAL_TP_COMPLETE,
            S8_HEDGE_CYCLE_ACTIVE,
        )
    ):
        allow(ACTION_ORDER_TRIGGER_AMEND, "chart_trigger_amend_on_mapped_order")

    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and main_state
        in (
            S5_HEDGE_CONFIRMED,
            S6_PARTIAL_TP_PENDING,
            S7_PARTIAL_TP_COMPLETE,
            S8_HEDGE_CYCLE_ACTIVE,
        )
        and _dynamic_be_exit_eligible(session_doc, long_q=long_q, short_q=short_q)
    ):
        allow(ACTION_DYNAMIC_BE_EXIT_SYNC, "dynamic_be_exits_after_hedge_confirmed")

    _short_primary_tail = is_short_primary_doc({**session_doc, **(preview or {})})
    _primary_flat = short_q <= 0 if _short_primary_tail else long_q <= 0
    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and _primary_flat
        and _initial_long_tp_setup_completion_eligible(
            session_doc, long_q=long_q, short_q=short_q, preview=preview
        )
        and main_state
        in (
            S2_ENTRY_PENDING,
            S3_LONG_CONFIRMED,
            S3_SHORT_CONFIRMED,
            S4_HEDGE_PENDING,
            S5_HEDGE_CONFIRMED,
            S6_PARTIAL_TP_PENDING,
            S7_PARTIAL_TP_COMPLETE,
            S8_HEDGE_CYCLE_ACTIVE,
            S9_EXIT_RECONCILIATION,
        )
    ):
        allow(ACTION_INITIAL_LONG_TP_SETUP_COMPLETION, "initial_tp_setup_completion_primary_flat")

    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and long_q <= 0
        and short_q <= 0
        and main_state != S10_COMPLETED
    ):
        allow(ACTION_TRADE_EXIT_ORDER_CLEANUP, "both_flat_terminal_cleanup")

    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and not _short_primary_tail
        and long_q <= 0
        and short_q > 0
        and main_state in (S8_HEDGE_CYCLE_ACTIVE, S9_EXIT_RECONCILIATION, S7_PARTIAL_TP_COMPLETE, S6_PARTIAL_TP_PENDING)
    ):
        allow(ACTION_DL007_SHORT_REMAINDER, "short_remainder_after_long_exit")

    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and _short_primary_tail
        and short_q <= 0
        and long_q > 0
        and main_state in (S8_HEDGE_CYCLE_ACTIVE, S9_EXIT_RECONCILIATION, S7_PARTIAL_TP_COMPLETE, S6_PARTIAL_TP_PENDING)
    ):
        allow(ACTION_DL007_SHORT_REMAINDER, "long_remainder_after_short_primary_exit")

    if (
        main_state == S8_HEDGE_CYCLE_ACTIVE
        and book_ok
        and not auth_block
        and str(lifecycle.get("close_rest_state") or "") == CLOSE_REST_ACTIVE
    ):
        allow(ACTION_CLOSE_REST_QTY_AMEND, "resize_close_rest_to_short_exposure")

    s10_ok, s10_blocked = evaluate_s10_completed_eligibility(
        session_doc, lifecycle, open_orders=open_orders
    )
    if main_state == S10_COMPLETED and not s10_ok:
        primary = ACTION_WAIT
        primary_reason = "completed_snapshot_blocked:" + ",".join(s10_blocked[:3])

    allowed_actions = [a["action"] for a in allowed]
    if primary != ACTION_WAIT and primary not in allowed_actions:
        blocked.append({"action": primary, "reason": "primary_not_authorized"})
        primary = ACTION_WAIT
        primary_reason = "primary_demoted_not_in_allowed_set"

    return {
        "version": COORDINATOR_VERSION,
        "source_path": source_path,
        "main_state": main_state,
        "snapshot": snap,
        "primary_next_action": primary,
        "primary_reason": primary_reason,
        "allowed_actions": allowed,
        "blocked_actions": blocked,
        "authority_blocked": auth_block,
        "open_orders_book_ok": book_ok,
        "long_qty": format(long_q, "f"),
        "short_qty": format(short_q, "f"),
        "writes_performed_by_coordinator": 0,
    }
