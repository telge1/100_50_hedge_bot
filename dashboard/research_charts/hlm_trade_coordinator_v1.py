"""P6 — central trade coordinator (shadow + enforcement gate + intent reservation)."""

from __future__ import annotations

import os
import time
import uuid
from decimal import Decimal
from typing import Any

from .hlm_central_state_snapshot_v1 import (
    PENDING_INTENT_SCHEMA,
    S10_COMPLETED,
    S3_LONG_CONFIRMED,
    S3_SHORT_CONFIRMED,
    S4_HEDGE_PENDING,
    S5_HEDGE_CONFIRMED,
    S6_PARTIAL_TP_PENDING,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
    S9_EXIT_RECONCILIATION,
    S0_IDLE,
    S1_PREPARED,
    S2_ENTRY_PENDING,
    build_central_state_snapshot,
    evaluate_s10_completed_eligibility,
    normalize_pending_intent,
    TERMINAL_PENDING_INTENT_STATUSES,
    partial_tp_ack_without_fill,
    partial_tp_fill_confirmed,
    partial_tp_order_bound,
    _unresolved_pending_intent,
)
from .hlm_hedge_cancel_authorization_v1 import position_authority_usable_for_cancel
from .hlm_live_partial_tp_reuse_v1 import partial_tp_in_flight, partial_tp_manual_reuse_eligible
from .hlm_hedge_lifecycle_v1 import (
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
from .hlm_hedge_targets_v1 import initial_hedge_qty
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_position_authority_v1 import CONFLICTING, READ_FAILED, STALE, UNKNOWN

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
    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and long_q > 0
        and _initial_long_tp_sync_eligible(session_doc, long_q=long_q, short_q=short_q, preview=preview)
    ):
        allow(ACTION_INITIAL_LONG_TP_SYNC, "long_confirmed_initial_full_long_tp")


def _initial_long_tp_sync_eligible(
    session_doc: dict[str, Any],
    *,
    long_q: Decimal,
    short_q: Decimal,
    preview: dict[str, Any] | None,
) -> bool:
    if long_q <= 0 or short_q > 0:
        return False
    if session_doc.get("dynamic_exits_armed") or session_doc.get("setup_completed"):
        return False
    from .hlm_exit_phase_v1 import initial_phase_active
    from .hlm_exit_state_v1 import load_exit_state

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
    preview: dict[str, Any] | None,
) -> bool:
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
    from .hlm_exit_state_v1 import load_exit_state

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
) -> dict[str, Any]:
    """Return allowed primary action and action set from S0–S10 + evidence (no writes)."""
    sym = symbol.upper()
    lifecycle = merge_lifecycle(session_doc)
    snap = build_central_state_snapshot(session_doc, open_orders=open_orders)
    main_state = snap["main_state"]
    from .hlm_coordinator_action_evidence_v1 import (
        coordinator_exposure_qtys,
        economics_action_blocked,
    )

    long_q, short_q = coordinator_exposure_qtys(
        session_doc, accounting_long=accounting_long, accounting_short=accounting_short
    )
    from .hlm_direction_config_v1 import is_short_primary_doc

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
            if _initial_long_tp_setup_completion_eligible(session_doc, long_q=long_q, preview=preview):
                allow(ACTION_INITIAL_LONG_TP_SETUP_COMPLETION, "initial_tp_long_flat_setup_completion")
            primary = ACTION_OPENING_HEDGE_CANCEL
            primary_reason = "exit_reconciliation_cancel_open_hedges"
        else:
            deny(ACTION_TRADE_EXIT_ORDER_CLEANUP, pa_reason or "exit_cleanup_not_ready")
            deny(ACTION_DL007_SHORT_REMAINDER, pa_reason or "remainder_not_ready")
            deny(ACTION_OPENING_HEDGE_CANCEL, pa_reason or "cancel_evidence_not_ready")
            primary_reason = pa_reason or "exit_reconcile_wait"
    elif main_state in (S0_IDLE, S1_PREPARED, S2_ENTRY_PENDING):
        from .hlm_direction_config_v1 import is_short_primary_doc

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
        from .hlm_direction_config_v1 import is_short_primary_doc

        if is_short_primary_doc({**session_doc, **(preview or {})}):
            deny(ACTION_DYNAMIC_BE_EXIT_SYNC, "SHORT_PRIMARY_UNSUPPORTED_PHASE")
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
            target_hedge = initial_hedge_qty(short_q, step=None) if short_q > 0 else Decimal("0")
            rehedge_full = target_hedge > 0 and long_q >= target_hedge
            close_rest_filled = cr == CLOSE_REST_FILLED or (
                lifecycle.get("close_rest_done") and long_q <= 0
            )
        else:
            target_short = initial_hedge_qty(long_q, step=None) if long_q > 0 else Decimal("0")
            rehedge_full = target_short > 0 and short_q >= target_short
            close_rest_filled = cr == CLOSE_REST_FILLED or (
                lifecycle.get("close_rest_done") and short_q <= 0
            )
        hedge_leg_for_reuse = _hedge_leg_coord_qty
        if cr == CLOSE_REST_ACTIVE and rehedge_full and rh in (REHEDGE_ACTIVE, REHEDGE_FILLED) and book_ok:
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

    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and main_state
        in (
            S3_LONG_CONFIRMED,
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

    if (
        session_doc.get("real_session_active")
        and book_ok
        and not auth_block
        and long_q <= 0
        and _initial_long_tp_setup_completion_eligible(session_doc, long_q=long_q, preview=preview)
        and main_state
        in (
            S2_ENTRY_PENDING,
            S3_LONG_CONFIRMED,
            S4_HEDGE_PENDING,
            S5_HEDGE_CONFIRMED,
            S6_PARTIAL_TP_PENDING,
            S7_PARTIAL_TP_COMPLETE,
            S8_HEDGE_CYCLE_ACTIVE,
            S9_EXIT_RECONCILIATION,
        )
    ):
        allow(ACTION_INITIAL_LONG_TP_SETUP_COMPLETION, "initial_tp_setup_completion_long_flat")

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
        and long_q <= 0
        and short_q > 0
        and main_state in (S8_HEDGE_CYCLE_ACTIVE, S9_EXIT_RECONCILIATION, S7_PARTIAL_TP_COMPLETE, S6_PARTIAL_TP_PENDING)
    ):
        allow(ACTION_DL007_SHORT_REMAINDER, "short_remainder_after_long_exit")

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


_evaluate_trade_coordinator_canonical = evaluate_trade_coordinator


def evaluate_trade_coordinator(  # type: ignore[no-redef]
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
) -> dict[str, Any]:
    result = _evaluate_trade_coordinator_canonical(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting_long=accounting_long,
        accounting_short=accounting_short,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        source_path=source_path,
    )
    try:
        from .hlm_execution_trace_obs_v1 import emit_coordinator_evaluation

        emit_coordinator_evaluation(
            symbol=symbol,
            live_setup_id=live_setup_id,
            result=result,
            session_doc=session_doc,
        )
    except Exception:
        pass
    return result


def infer_legacy_primary_action_from_p1hfg_out(out: dict[str, Any]) -> str:
    if not out:
        return ACTION_WAIT
    hc = out.get("hedge_cancel") or {}
    if hc.get("pending_count") and out.get("reason") == "no_confirmed_long":
        if not hc.get("blocked"):
            return ACTION_OPENING_HEDGE_CANCEL
    if int((hc or {}).get("actual_exchange_writes") or 0) > 0:
        return ACTION_OPENING_HEDGE_CANCEL
    if out.get("hedge_events"):
        return ACTION_HEDGE_OPEN_50
    for ev in out.get("tp_events") or []:
        if isinstance(ev, dict) and (ev.get("rehedge_state") or "rehedge" in str(ev.get("reason") or "").lower()):
            return ACTION_RE_HEDGE_50
    if out.get("tp_events"):
        return ACTION_HEDGE_CLOSE_25
    cr = out.get("close_rest") or {}
    if cr and not cr.get("skipped") and int(cr.get("actual_exchange_writes") or 0) > 0:
        return ACTION_HEDGE_CLOSE_REST
    rc = out.get("rehedge_coordination") or {}
    if int(rc.get("actual_exchange_writes") or 0) > 0:
        if rc.get("close_rest_cancel"):
            return ACTION_CLOSE_REST_CANCEL
        if rc.get("rehedge_qty_amend"):
            return ACTION_REHEDGE_QTY_AMEND
        return ACTION_RE_HEDGE_50
    if out.get("reason") == "no_confirmed_long":
        return ACTION_OPENING_HEDGE_CANCEL
    return ACTION_WAIT


def _trace_pending_intent(**kwargs: Any) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_pending_intent_transition

        trace_pending_intent_transition(**kwargs)
    except Exception:
        pass


def _trace_coordinator_gate(**kwargs: Any) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_coordinator_write_gate

        trace_coordinator_write_gate(**kwargs)
    except Exception:
        pass


def _assert_no_conflicting_pending(doc: dict[str, Any], *, action: str, action_id: str) -> None:
    existing = normalize_pending_intent(doc.get("pending_intent"))
    if not existing or not existing.get("action_id"):
        return
    status = str(existing.get("status") or "pending").lower()
    if status in TERMINAL_PENDING_INTENT_STATUSES:
        return
    existing_id = str(existing.get("action_id"))
    if existing_id == action_id:
        return
    if status == "acked" and str(existing.get("action") or "") != action:
        # ACK-complete for another leg (e.g. partial TP) must not block parallel re-hedge preplace.
        return
    if status == "unknown":
        _trace_pending_intent(
            transition="intent_conflict",
            symbol=str(doc.get("symbol") or ""),
            live_setup_id=str(doc.get("live_setup_id") or ""),
            action=action,
            action_id=action_id,
            from_status=status,
            reason=f"unknown_pending_intent:{existing_id}",
            trade_generation=doc.get("trade_generation"),
        )
        raise HlmPendingIntentConflictError(f"unknown_pending_intent:{existing_id}")
    _trace_pending_intent(
        transition="intent_conflict",
        symbol=str(doc.get("symbol") or ""),
        live_setup_id=str(doc.get("live_setup_id") or ""),
        action=action,
        action_id=action_id,
        from_status=status,
        reason=f"pending_intent_in_flight:{existing_id}",
        trade_generation=doc.get("trade_generation"),
    )
    raise HlmPendingIntentConflictError(f"pending_intent_in_flight:{existing_id}")


def stage_pending_intent_for_write(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action: str,
    action_id: str,
) -> dict[str, Any]:
    pi = normalize_pending_intent(
        {
            "schema": PENDING_INTENT_SCHEMA,
            "action_id": action_id,
            "action": action,
            "status": "pending",
            "started_at": time.time(),
        }
    )
    assert pi is not None
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    enforcement = trade_coordinator_enforcement_enabled()

    from .hlm_live_real_store_v1 import HlmSessionRevisionStaleError, mutate_real_session

    def mutator(doc: dict[str, Any]) -> None:
        _assert_no_conflicting_pending(doc, action=action, action_id=action_id)
        doc["pending_intent"] = dict(pi)

    try:
        updated = mutate_real_session(sym, sid, mutator, base_doc=session_doc)
        session_doc.clear()
        session_doc.update(updated)
    except (HlmPendingIntentConflictError,):
        raise
    except HlmSessionRevisionStaleError as exc:
        if enforcement:
            raise HlmPendingIntentPersistError(str(exc)) from exc
        session_doc["pending_intent"] = pi
    except Exception as exc:
        if enforcement:
            raise HlmPendingIntentPersistError(str(exc)) from exc
        session_doc["pending_intent"] = pi
    else:
        session_doc["pending_intent"] = pi
    _trace_pending_intent(
        transition="reserved",
        symbol=sym,
        live_setup_id=sid,
        action=action,
        action_id=action_id,
        to_status="pending",
        persist_ok=True,
        trade_generation=session_doc.get("trade_generation"),
    )
    return pi


def pending_intent_action_id(session_doc: dict[str, Any], action: str) -> str | None:
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != action:
        return None
    aid = pi.get("action_id")
    return str(aid) if aid else None


def _submit_out_amend_exchange_confirmed(action: str, out: dict[str, Any]) -> bool:
    """True only when amend confirm path succeeded — not REST ack alone."""
    confirm = out.get("confirm") if isinstance(out.get("confirm"), dict) else {}
    if action == ACTION_ENTRY_LIMIT_AMEND:
        return bool(out.get("price_confirmed") or confirm.get("price_confirmed"))
    if action == ACTION_ORDER_TRIGGER_AMEND:
        return bool(confirm.get("confirmed"))
    if action == ACTION_REHEDGE_QTY_AMEND:
        return bool(confirm.get("confirmed"))
    if action == ACTION_CLOSE_REST_QTY_AMEND:
        return bool(out.get("ok") and confirm.get("confirmed"))
    return False


def finalize_pending_intent_from_submit_out(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action: str,
    submit_out: dict[str, Any] | None,
    action_id: str | None = None,
) -> dict[str, Any] | None:
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != action:
        return pi
    if action_id and str(pi.get("action_id") or "") != str(action_id):
        return pi
    tg_doc = session_doc.get("trade_generation")
    tg_pi = pi.get("trade_generation")
    if tg_pi is not None and tg_doc is not None and int(tg_pi) != int(tg_doc):
        return pi
    out = submit_out or {}
    out_oid = str(out.get("order_id") or "").strip()
    pi_oid = str(pi.get("order_id") or "").strip()
    if pi_oid and out_oid and pi_oid != out_oid:
        return pi
    prior_status = str(pi.get("status") or "pending")
    unknown = bool(
        out.get("exchange_status_unknown")
        or str((out.get("confirm") or {}).get("status") or "") == "UNKNOWN_RECONCILIATION_REQUIRED"
    )
    if unknown:
        pi["status"] = "unknown"
        pi["outcome"] = "unknown_reconciliation_required"
    elif action in _AMEND_WRITE_ACTIONS and _submit_out_amend_exchange_confirmed(action, out):
        pi["status"] = "completed"
        pi["outcome"] = "amend_confirmed"
    elif action in _AMEND_WRITE_ACTIONS:
        if out.get("ok"):
            pi["status"] = "unknown"
            pi["outcome"] = "amend_unconfirmed"
        else:
            pi["status"] = "discarded"
            pi["outcome"] = "rejected_or_skipped"
    elif out.get("ok") or (out.get("confirm") or {}).get("conditional_confirmed"):
        pi["status"] = "acked"
        pi["outcome"] = "exchange_ack"
    elif out.get("terminal_confirmed") or out.get("fill_confirmed"):
        pi["status"] = "completed"
        pi["outcome"] = "fill_confirmed"
    else:
        pi["status"] = "discarded"
        pi["outcome"] = "rejected_or_skipped"
    pi["finished_at"] = time.time()
    persist_ok = True
    try:
        from .hlm_live_real_store_v1 import persist_real_session_patch

        persist_real_session_patch(symbol.upper(), live_setup_id, {"pending_intent": pi})
    except Exception as exc:
        persist_ok = False
        _trace_pending_intent(
            transition="finalized",
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            action=action,
            action_id=str(pi.get("action_id") or action_id or ""),
            from_status=prior_status,
            to_status=str(pi.get("status") or ""),
            outcome=str(pi.get("outcome") or ""),
            persist_ok=False,
            reason=str(exc),
            order_id=str(pi.get("order_id") or "") or None,
            order_link_id=str(pi.get("order_link_id") or "") or None,
            trade_generation=session_doc.get("trade_generation"),
        )
        if trade_coordinator_enforcement_enabled():
            raise HlmPendingIntentPersistError(str(exc)) from exc
    session_doc["pending_intent"] = pi
    _trace_pending_intent(
        transition="finalized",
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        action=action,
        action_id=str(pi.get("action_id") or action_id or ""),
        from_status=prior_status,
        to_status=str(pi.get("status") or ""),
        outcome=str(pi.get("outcome") or ""),
        persist_ok=persist_ok,
        order_id=str(pi.get("order_id") or "") or None,
        order_link_id=str(pi.get("order_link_id") or "") or None,
        trade_generation=session_doc.get("trade_generation"),
    )
    return pi


def finalize_pending_intent_on_fill_confirmed(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action: str,
    order_id: str | None = None,
    order_link_id: str | None = None,
) -> dict[str, Any] | None:
    """Complete matching pending_intent after productive fill confirmation (not exchange ack-only)."""
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != action:
        return None
    status = str(pi.get("status") or "pending").lower()
    if status in TERMINAL_PENDING_INTENT_STATUSES:
        return pi

    tg_doc = session_doc.get("trade_generation")
    tg_pi = pi.get("trade_generation")
    if tg_pi is not None and tg_doc is not None and int(tg_pi) != int(tg_doc):
        return pi
    if pi.get("order_id") and order_id and str(pi.get("order_id")) != str(order_id):
        return pi
    if pi.get("order_link_id") and order_link_id and str(pi.get("order_link_id")) != str(order_link_id):
        return pi

    action_id = str(pi.get("action_id") or "")
    return finalize_pending_intent_from_submit_out(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=action,
        submit_out={"fill_confirmed": True},
        action_id=action_id or None,
    )


def finalize_main_long_open_pending_intent_on_entry_confirmed(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    entry_order_id: str | None = None,
    entry_order_link_id: str | None = None,
) -> dict[str, Any] | None:
    """Complete MAIN_LONG_OPEN pending_intent after productive entry fill confirmation (not ack-only)."""
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != ACTION_MAIN_LONG_OPEN:
        return None
    if entry_order_link_id:
        from .hlm_live_entry_terminal_reconcile_v1 import resolve_entry_order_link_generation
        from .hlm_order_ownership_v1 import setup_order_link_id

        setup = str(live_setup_id or "").replace("-live", "")
        gen = resolve_entry_order_link_generation(session_doc)
        expected = setup_order_link_id(setup, "live-entry", generation=gen)
        if str(entry_order_link_id) != str(expected):
            return pi
    return finalize_pending_intent_on_fill_confirmed(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=ACTION_MAIN_LONG_OPEN,
        order_id=entry_order_id,
        order_link_id=entry_order_link_id,
    )


def finalize_main_short_open_pending_intent_on_entry_confirmed(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    entry_order_id: str | None = None,
    entry_order_link_id: str | None = None,
) -> dict[str, Any] | None:
    """Complete MAIN_SHORT_OPEN pending_intent after productive SHORT entry fill confirmation."""
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    if not pi or str(pi.get("action") or "") != ACTION_MAIN_SHORT_OPEN:
        return None
    if entry_order_link_id:
        from .hlm_live_entry_terminal_reconcile_v1 import resolve_entry_order_link_generation
        from .hlm_order_ownership_v1 import setup_order_link_id

        setup = str(live_setup_id or "").replace("-live", "")
        gen = resolve_entry_order_link_generation(session_doc)
        expected = setup_order_link_id(setup, "live-entry", generation=gen)
        if str(entry_order_link_id) != str(expected):
            return pi
    return finalize_pending_intent_on_fill_confirmed(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=ACTION_MAIN_SHORT_OPEN,
        order_id=entry_order_id,
        order_link_id=entry_order_link_id,
    )


def finalize_hedge_open_pending_intent_on_hedge_filled(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    lifecycle: dict[str, Any],
    hedge_line_ref: str,
    order_map: dict[str, Any],
    short_qty: Decimal,
    hedge_target_qty: Decimal,
) -> dict[str, Any] | None:
    """Complete HEDGE_OPEN_50 pending_intent after confirmed full hedge fill (not ack-only)."""
    from .hlm_hedge_lifecycle_v1 import HEDGE_FILLED

    if str(lifecycle.get("hedge_state") or "") != HEDGE_FILLED:
        return None
    if hedge_target_qty > 0 and short_qty < hedge_target_qty:
        return None
    mapped = (order_map or {}).get(hedge_line_ref) or {}
    oid = lifecycle.get("hedge_order_id") or mapped.get("order_id")
    link = lifecycle.get("hedge_order_link_id") or mapped.get("order_link_id")
    return finalize_pending_intent_on_fill_confirmed(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        action=ACTION_HEDGE_OPEN_50,
        order_id=str(oid) if oid else None,
        order_link_id=str(link) if link else None,
    )


def require_coordinator_write_authorization(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    action: str,
    accounting_long: Decimal | None = None,
    accounting_short: Decimal | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    open_orders_snapshot_ok: bool = True,
    preview: dict[str, Any] | None = None,
    source_path: str = "enforcement_gate",
    stage_pending: bool = True,
) -> dict[str, Any]:
    """Fail-closed gate before legacy exchange writes (no writes when enforcement disabled)."""
    sym_u = symbol.upper()
    sid_s = str(live_setup_id or "")
    from .hlm_direction_config_v1 import is_short_primary_doc, short_primary_unsupported_coordinator_action

    if preview and is_short_primary_doc({**(session_doc or {}), **(preview or {})}) and short_primary_unsupported_coordinator_action(action):
        return {
            "authorized": False,
            "enforcement": "on",
            "action": action,
            "reason": "SHORT_PRIMARY_UNSUPPORTED_PHASE",
        }
    if not trade_coordinator_enforcement_enabled():
        _trace_coordinator_gate(
            authorized=True,
            enforcement="off",
            requested_action=action,
            reason=None,
            symbol=sym_u,
            live_setup_id=sid_s,
            session_doc=session_doc,
            source_path=source_path,
        )
        return {"authorized": True, "enforcement": "off", "action": action}
    coord = evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting_long=accounting_long,
        accounting_short=accounting_short,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        source_path=source_path,
    )
    row = _allowed_action_entry(coord, action)
    if row is None:
        blocked = [b for b in coord.get("blocked_actions") or [] if b.get("action") in (action, "*")]
        reason = blocked[0].get("reason") if blocked else "coordinator_action_not_allowed"
        _trace_coordinator_gate(
            authorized=False,
            enforcement="on",
            requested_action=action,
            reason=str(reason),
            symbol=sym_u,
            live_setup_id=sid_s,
            session_doc=session_doc,
            source_path=source_path,
            main_state=coord.get("main_state"),
        )
        return {
            "authorized": False,
            "enforcement": "on",
            "action": action,
            "reason": reason,
            "coordinator": coord,
        }
    action_id = str(row.get("action_id") or _new_action_id(action))
    pending: dict[str, Any] | None = None
    if stage_pending:
        try:
            pending = stage_pending_intent_for_write(
                session_doc=session_doc,
                symbol=symbol,
                live_setup_id=live_setup_id,
                action=action,
                action_id=action_id,
            )
        except (HlmPendingIntentPersistError, HlmPendingIntentConflictError) as exc:
            _trace_coordinator_gate(
                authorized=False,
                enforcement="on",
                requested_action=action,
                reason=str(exc),
                symbol=sym_u,
                live_setup_id=sid_s,
                session_doc=session_doc,
                action_id=action_id,
                source_path=source_path,
                main_state=coord.get("main_state"),
            )
            return {
                "authorized": False,
                "enforcement": "on",
                "action": action,
                "reason": str(exc),
                "coordinator": coord,
            }
    try:
        from .hlm_execution_trace_v1 import bind_trace_context

        bind_trace_context(
            symbol=sym_u,
            live_setup_id=sid_s or None,
            trade_generation=int(session_doc.get("trade_generation"))
            if session_doc.get("trade_generation") is not None
            else None,
            action_id=action_id,
        )
    except Exception:
        pass
    _trace_coordinator_gate(
        authorized=True,
        enforcement="on",
        requested_action=action,
        reason=None,
        symbol=sym_u,
        live_setup_id=sid_s,
        session_doc=session_doc,
        action_id=action_id,
        source_path=source_path,
        main_state=coord.get("main_state"),
    )
    return {
        "authorized": True,
        "enforcement": "on",
        "action": action,
        "action_id": action_id,
        "pending_intent": pending,
        "coordinator": coord,
    }


def compare_coordinator_shadow(
    *,
    coordinator: dict[str, Any],
    legacy_primary_action: str,
) -> dict[str, Any]:
    primary = coordinator.get("primary_next_action") or ACTION_WAIT
    allowed = {row.get("action") for row in coordinator.get("allowed_actions") or []}
    mismatch = False
    reasons: list[str] = []
    if legacy_primary_action == ACTION_WAIT and primary == ACTION_WAIT:
        aligned = True
    elif legacy_primary_action == primary:
        aligned = True
    elif legacy_primary_action in allowed:
        aligned = True
        reasons.append("legacy_allowed_but_not_primary")
    else:
        aligned = False
        mismatch = True
        reasons.append(f"legacy={legacy_primary_action}_coordinator_primary={primary}")
    return {
        "aligned": aligned,
        "mismatch": mismatch,
        "legacy_primary_action": legacy_primary_action,
        "coordinator_primary_action": primary,
        "coordinator_allowed": sorted(allowed),
        "reasons": reasons,
    }


def run_trade_coordinator_shadow_for_p1hfg(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting: Any | None,
    open_orders: list[dict[str, Any]] | None,
    open_orders_snapshot_ok: bool,
    preview: dict[str, Any] | None,
    legacy_out: dict[str, Any],
) -> dict[str, Any] | None:
    if not trade_coordinator_shadow_enabled():
        return None
    long_q = _dec(getattr(accounting, "long_qty", None) if accounting else None)
    short_q = _dec(getattr(accounting, "short_qty", None) if accounting else None)
    coord = evaluate_trade_coordinator(
        session_doc=session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
        accounting_long=long_q,
        accounting_short=short_q,
        open_orders=open_orders,
        open_orders_snapshot_ok=open_orders_snapshot_ok,
        preview=preview,
        source_path="process_p1hfg_tick",
    )
    legacy_action = infer_legacy_primary_action_from_p1hfg_out(legacy_out)
    comparison = compare_coordinator_shadow(coordinator=coord, legacy_primary_action=legacy_action)
    payload = {**coord, "shadow_comparison": comparison, "legacy_out_reason": legacy_out.get("reason")}
    try:
        from .hlm_execution_trace_v1 import trace_trade_coordinator_shadow

        trace_trade_coordinator_shadow(
            symbol=symbol,
            live_setup_id=live_setup_id,
            payload=payload,
        )
    except Exception:
        pass
    legacy_out["trade_coordinator_shadow"] = payload
    return payload