"""P4 — central trade coordinator (shadow mode; no exchange writes)."""

from __future__ import annotations

import os
import uuid
from decimal import Decimal
from typing import Any

from .hlm_central_state_snapshot_v1 import (
    S10_COMPLETED,
    S3_LONG_CONFIRMED,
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
    partial_tp_ack_without_fill,
    partial_tp_fill_confirmed,
    _unresolved_pending_intent,
)
from .hlm_hedge_cancel_authorization_v1 import position_authority_usable_for_cancel
from .hlm_hedge_lifecycle_v1 import (
    REHEDGE_ACTIVE,
    REHEDGE_SUBMITTING,
    TP_ACTIVE,
    TP_SUBMITTING,
    merge_lifecycle,
)
from .hlm_position_authority_v1 import CONFLICTING, READ_FAILED, STALE, UNKNOWN

COORDINATOR_VERSION = "p4_shadow_v1"

ACTION_WAIT = "WAIT"
ACTION_MAIN_LONG_OPEN = "MAIN_LONG_OPEN"
ACTION_HEDGE_OPEN_50 = "HEDGE_OPEN_50"
ACTION_HEDGE_CLOSE_25 = "HEDGE_CLOSE_25"
ACTION_RE_HEDGE_50 = "RE_HEDGE_50"
ACTION_HEDGE_CLOSE_REST = "HEDGE_CLOSE_REST"
ACTION_OPENING_HEDGE_CANCEL = "OPENING_HEDGE_CANCEL"
ACTION_REHEDGE_QTY_AMEND = "REHEDGE_QTY_AMEND"
ACTION_CLOSE_REST_CANCEL = "CLOSE_REST_CANCEL"

_WRITE_ACTIONS = frozenset(
    {
        ACTION_MAIN_LONG_OPEN,
        ACTION_HEDGE_OPEN_50,
        ACTION_HEDGE_CLOSE_25,
        ACTION_RE_HEDGE_50,
        ACTION_HEDGE_CLOSE_REST,
        ACTION_OPENING_HEDGE_CANCEL,
        ACTION_REHEDGE_QTY_AMEND,
        ACTION_CLOSE_REST_CANCEL,
    }
)


def trade_coordinator_shadow_enabled() -> bool:
    return os.environ.get("HLM_TRADE_COORDINATOR_SHADOW", "1").strip() != "0"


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
    if status in ("completed", "discarded", "cleared"):
        return False
    pending_action = str(pi.get("action") or "")
    return pending_action == action or status == "pending"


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
    long_q = accounting_long if accounting_long is not None else _dec(
        (session_doc.get("accounting") or {}).get("long_qty")
    )
    short_q = accounting_short if accounting_short is not None else _dec(
        (session_doc.get("accounting") or {}).get("short_qty")
    )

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
            primary = ACTION_OPENING_HEDGE_CANCEL
            primary_reason = "exit_reconciliation_cancel_open_hedges"
        else:
            deny(ACTION_OPENING_HEDGE_CANCEL, pa_reason or "cancel_evidence_not_ready")
            primary_reason = pa_reason or "exit_reconcile_wait"
    elif main_state in (S0_IDLE, S1_PREPARED, S2_ENTRY_PENDING):
        if main_state == S2_ENTRY_PENDING:
            allow(ACTION_MAIN_LONG_OPEN, "entry_pending_ack_not_fill")
        primary_reason = f"entry_phase_{main_state}"
    elif main_state == S3_LONG_CONFIRMED:
        if long_q > 0 and book_ok:
            allow(ACTION_HEDGE_OPEN_50, "long_confirmed_initial_hedge")
            primary = ACTION_HEDGE_OPEN_50
            primary_reason = "place_initial_hedge_50pct"
        else:
            primary_reason = "await_long_confirmation_or_open_orders"
    elif main_state == S4_HEDGE_PENDING:
        primary = ACTION_WAIT
        primary_reason = "await_hedge_fill_not_ack"
        allow(ACTION_HEDGE_OPEN_50, "hedge_open_incomplete_optional_submit")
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
        if partial_tp_ack_without_fill(session_doc=session_doc, lifecycle=lifecycle):
            rh = str(lifecycle.get("rehedge_state") or "")
            if rh not in (REHEDGE_ACTIVE, REHEDGE_SUBMITTING) and book_ok:
                allow(ACTION_RE_HEDGE_50, "rehedge_preplace_after_tp_ack_binding")
                primary = ACTION_RE_HEDGE_50
                primary_reason = "rehedge_after_tp_ack_not_after_fill_only"
        if not lifecycle.get("first_tp_done") and not lifecycle.get("tp_ack"):
            allow(ACTION_HEDGE_CLOSE_25, "place_or_complete_partial_tp")
            if primary == ACTION_WAIT:
                primary = ACTION_HEDGE_CLOSE_25
                primary_reason = "partial_tp_submit"
    elif main_state == S7_PARTIAL_TP_COMPLETE:
        if partial_tp_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle) and book_ok:
            allow(ACTION_HEDGE_CLOSE_REST, "partial_tp_filled_place_close_rest")
            primary = ACTION_HEDGE_CLOSE_REST
            primary_reason = "close_rest_after_confirmed_partial_tp"
        else:
            deny(ACTION_HEDGE_CLOSE_REST, "partial_tp_fill_not_confirmed")
    elif main_state == S8_HEDGE_CYCLE_ACTIVE:
        allow(ACTION_HEDGE_CLOSE_REST, "hedge_cycle_close_rest_coordination")
        allow(ACTION_RE_HEDGE_50, "hedge_cycle_rehedge_coordination")
        allow(ACTION_REHEDGE_QTY_AMEND, "hedge_cycle_qty_amend")
        allow(ACTION_CLOSE_REST_CANCEL, "hedge_cycle_close_rest_cancel")
        primary = ACTION_HEDGE_CLOSE_REST
        primary_reason = "post_tp_cycle_coordination"

    s10_ok, s10_blocked = evaluate_s10_completed_eligibility(
        session_doc, lifecycle, open_orders=open_orders
    )
    if main_state == S10_COMPLETED and not s10_ok:
        primary = ACTION_WAIT
        primary_reason = "completed_snapshot_blocked:" + ",".join(s10_blocked[:3])

    allowed_actions = [a["action"] for a in allowed]
    if primary != ACTION_WAIT and primary not in allowed_actions and not auth_block:
        if primary in _WRITE_ACTIONS:
            blocked.append({"action": primary, "reason": "primary_not_in_allowed_set"})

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