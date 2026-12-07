"""P3 — central HLM state snapshot (S0–S10) derived from existing session sources."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    CLOSE_REST_SUBMITTING,
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    HEDGE_PENDING_TRIGGER,
    HEDGE_SUBMITTING,
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    REHEDGE_SUBMITTING,
    TP_ACTIVE,
    TP_FILLED,
    TP_PARTIALLY_FILLED,
    TP_SUBMITTING,
    TERMINAL_HEDGE,
    TERMINAL_CLOSE_REST,
    TERMINAL_TP,
    merge_lifecycle,
)
from .hlm_hedge_targets_v1 import initial_hedge_qty
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT

SCHEMA_VERSION = "p3_central_snapshot_v1"

S0_IDLE = "S0_IDLE"
S1_PREPARED = "S1_PREPARED"
S2_ENTRY_PENDING = "S2_ENTRY_PENDING"
S3_LONG_CONFIRMED = "S3_LONG_CONFIRMED"
S4_HEDGE_PENDING = "S4_HEDGE_PENDING"
S5_HEDGE_CONFIRMED = "S5_HEDGE_CONFIRMED"
S6_PARTIAL_TP_PENDING = "S6_PARTIAL_TP_PENDING"
S7_PARTIAL_TP_COMPLETE = "S7_PARTIAL_TP_COMPLETE"
S8_HEDGE_CYCLE_ACTIVE = "S8_HEDGE_CYCLE_ACTIVE"
S9_EXIT_RECONCILIATION = "S9_EXIT_RECONCILIATION"
S10_COMPLETED = "S10_COMPLETED"

ALL_MAIN_STATES = (
    S0_IDLE,
    S1_PREPARED,
    S2_ENTRY_PENDING,
    S3_LONG_CONFIRMED,
    S4_HEDGE_PENDING,
    S5_HEDGE_CONFIRMED,
    S6_PARTIAL_TP_PENDING,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
    S9_EXIT_RECONCILIATION,
    S10_COMPLETED,
)

LONG_CONFIRMED_FLAT = "LONG_CONFIRMED_FLAT"
SHORT_CONFIRMED_FLAT = "SHORT_CONFIRMED_FLAT"
ALL_POSITIONS_CONFIRMED_FLAT = "ALL_POSITIONS_CONFIRMED_FLAT"

PENDING_INTENT_SCHEMA = "p3_pending_intent_v1"
TERMINAL_PENDING_INTENT_STATUSES = frozenset({"completed", "discarded", "cleared"})

_ENTRY_ACK_ONLY = frozenset({"EXCHANGE_ACCEPTED", "SUBMIT_PENDING", "UNKNOWN_RECONCILIATION_REQUIRED"})
_ENTRY_TERMINAL = frozenset(
    {
        "ORDER_CONFIRMED",
        "DEFINITIVELY_REJECTED",
        "ENTRY_TERMINAL_CANCELLED",
        "ENTRY_POSITION_FLAT_RECONCILED",
    }
)


def _dec(val: Any) -> Decimal:
    if val is None or val == "":
        return Decimal("0")
    try:
        d = Decimal(str(val))
    except Exception:
        return Decimal("0")
    if not d.is_finite():
        return Decimal("0")
    return d


def _position_qtys(session_doc: dict[str, Any] | None) -> tuple[Decimal, Decimal, str | None, str | None]:
    doc = session_doc or {}
    pa = doc.get("position_authority") if isinstance(doc.get("position_authority"), dict) else {}
    long_state = pa.get("long_state")
    short_state = pa.get("short_state")
    long_q = _dec(pa.get("observed_rest_long_qty") if pa.get("observed_rest_long_qty") is not None else pa.get("long_qty"))
    short_q = _dec(pa.get("observed_rest_short_qty") if pa.get("observed_rest_short_qty") is not None else pa.get("short_qty"))
    if long_q == 0 and short_q == 0 and not pa:
        acct = doc.get("accounting") if isinstance(doc.get("accounting"), dict) else {}
        long_q = _dec(acct.get("long_qty"))
        short_q = _dec(acct.get("short_qty"))
    return long_q, short_q, long_state, short_state


def _long_confirmed_active(session_doc: dict[str, Any]) -> bool:
    _, _, long_state, _ = _position_qtys(session_doc)
    if long_state == CONFIRMED_ACTIVE:
        return True
    long_q, _, ls, _ = _position_qtys(session_doc)
    if ls in (None, "") and long_q > 0:
        return True
    if str(session_doc.get("entry_submit_status") or "") == "ORDER_CONFIRMED" and long_q > 0:
        return True
    return False


def partial_tp_fill_confirmed(*, session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    if session_doc.get("hedge_close_25_fill_confirmed"):
        return True
    return str(lifecycle.get("tp_state") or "") == TP_FILLED


def partial_tp_ack_without_fill(*, session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    if partial_tp_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle):
        return False
    return bool(lifecycle.get("first_tp_done") or lifecycle.get("tp_ack"))


def classify_flat_evidence(session_doc: dict[str, Any]) -> dict[str, Any]:
    long_q, short_q, long_state, short_state = _position_qtys(session_doc)
    out: dict[str, Any] = {
        "long_qty": format(long_q, "f"),
        "short_qty": format(short_q, "f"),
        "long_state": long_state,
        "short_state": short_state,
    }
    long_flat = long_state == CONFIRMED_FLAT or (long_state in (None, "") and long_q == 0 and session_doc.get("real_session_active"))
    short_flat = short_state == CONFIRMED_FLAT or (short_state in (None, "") and short_q == 0)
    if long_flat and long_q == 0:
        out["long_confirmed_flat"] = True
    if short_flat and short_q == 0:
        out["short_confirmed_flat"] = True
    if out.get("long_confirmed_flat") and out.get("short_confirmed_flat") and long_q == 0 and short_q == 0:
        out["all_positions_confirmed_flat"] = True
    return out


def _unresolved_pending_intent(session_doc: dict[str, Any]) -> bool:
    pi = session_doc.get("pending_intent")
    if not isinstance(pi, dict) or not pi.get("action_id"):
        return False
    status = str(pi.get("status") or "pending").lower()
    return status not in TERMINAL_PENDING_INTENT_STATUSES


def _relevant_orders_terminal(session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    hedge_state = str(lifecycle.get("hedge_state") or "")
    if hedge_state and hedge_state not in TERMINAL_HEDGE and session_doc.get("real_session_active"):
        if hedge_state not in (None, "HEDGE_PREPARED"):
            return False
    tp_state = str(lifecycle.get("tp_state") or "")
    if tp_state and tp_state not in TERMINAL_TP:
        return False
    cr = str(lifecycle.get("close_rest_state") or "")
    if cr and cr not in TERMINAL_CLOSE_REST:
        return False
    rh = str(lifecycle.get("rehedge_state") or "")
    if rh in (REHEDGE_SUBMITTING, REHEDGE_ACTIVE, "REHEDGE_QTY_AMEND_SUBMITTING"):
        return False
    entry_status = str(session_doc.get("entry_submit_status") or "")
    if entry_status and entry_status not in _ENTRY_TERMINAL and session_doc.get("real_session_active"):
        if entry_status in _ENTRY_ACK_ONLY:
            return False
    return True


def _exit_reconciliation_active(session_doc: dict[str, Any], flat: dict[str, Any]) -> bool:
    if session_doc.get("hlm_exit_reconciliation_active"):
        return True
    if str(session_doc.get("entry_submit_status") or "") == "ENTRY_POSITION_FLAT_RECONCILED":
        return True
    try:
        from .hlm_long_exit_evidence_v1 import get_long_exit_evidence

        ev = get_long_exit_evidence(
            symbol=str(session_doc.get("symbol") or ""),
            live_setup_id=str(session_doc.get("live_setup_id") or ""),
            trade_generation=session_doc.get("trade_generation"),
        )
        if ev and (ev.get("full_exit_confirmed") or ev.get("latest_observation_timestamp")):
            if not flat.get("all_positions_confirmed_flat"):
                return True
    except Exception:
        pass
    long_q = _dec(flat.get("long_qty"))
    short_q = _dec(flat.get("short_qty"))
    if session_doc.get("real_session_active") and long_q == 0 and short_q > 0:
        return True
    if flat.get("long_confirmed_flat") and short_q > 0:
        return True
    return False


def _hedge_target_qty(session_doc: dict[str, Any], long_q: Decimal) -> Decimal:
    if long_q <= 0:
        return Decimal("0")
    return initial_hedge_qty(long_q, step=None)


def _hedge_cum_filled(lifecycle: dict[str, Any]) -> Decimal:
    return _dec(lifecycle.get("hedge_cum_filled_qty"))


def _tp_mechanism_active(lifecycle: dict[str, Any]) -> bool:
    tp_state = str(lifecycle.get("tp_state") or "")
    if tp_state in (TP_SUBMITTING, TP_ACTIVE, TP_PARTIALLY_FILLED, TP_FILLED):
        return True
    return bool(lifecycle.get("tp_ack") or lifecycle.get("tp_submitted_qty"))


def _rehedge_preplace_active(lifecycle: dict[str, Any]) -> bool:
    rh = str(lifecycle.get("rehedge_state") or "")
    return rh in (REHEDGE_SUBMITTING, REHEDGE_ACTIVE)


def _post_tp_cycle_active(lifecycle: dict[str, Any]) -> bool:
    cr = str(lifecycle.get("close_rest_state") or "")
    rh = str(lifecycle.get("rehedge_state") or "")
    if cr in (CLOSE_REST_SUBMITTING, CLOSE_REST_ACTIVE):
        return True
    if rh in (REHEDGE_SUBMITTING, REHEDGE_ACTIVE, REHEDGE_FILLED):
        return True
    if lifecycle.get("close_rest_done"):
        return True
    return False


def build_order_substates(session_doc: dict[str, Any] | None) -> dict[str, Any]:
    doc = session_doc or {}
    lifecycle = merge_lifecycle(doc)
    order_map = doc.get("order_map") if isinstance(doc.get("order_map"), dict) else {}
    entry_row = order_map.get("entry") or order_map.get("main-long") or {}
    entry_status = str(doc.get("entry_submit_status") or "")
    entry_substate = "NONE"
    if pending_entry_session_active(doc):
        entry_substate = "PENDING_LIMIT_SESSION"
    elif entry_status in _ENTRY_ACK_ONLY:
        entry_substate = "ACK_NOT_FILL"
    elif entry_status == "ORDER_CONFIRMED":
        entry_substate = "ENTRY_CONFIRMED"
    elif entry_status in _ENTRY_TERMINAL:
        entry_substate = entry_status
    substates: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "entry": {
            "submit_status": entry_status or None,
            "substate": entry_substate,
            "order_id": entry_row.get("order_id"),
            "order_link_id": entry_row.get("order_link_id"),
        },
        "hedge_open": {
            "lifecycle_state": lifecycle.get("hedge_state"),
            "cum_filled_qty": lifecycle.get("hedge_cum_filled_qty"),
        },
        "partial_tp": {
            "lifecycle_state": lifecycle.get("tp_state"),
            "ack_only": partial_tp_ack_without_fill(session_doc=doc, lifecycle=lifecycle),
            "fill_confirmed": partial_tp_fill_confirmed(session_doc=doc, lifecycle=lifecycle),
            "first_tp_done_flag": bool(lifecycle.get("first_tp_done")),
        },
        "close_rest": {
            "lifecycle_state": lifecycle.get("close_rest_state"),
            "done": bool(lifecycle.get("close_rest_done")),
        },
        "rehedge": {
            "lifecycle_state": lifecycle.get("rehedge_state"),
            "qty_amend_state": lifecycle.get("rehedge_qty_amend_state"),
            "cycle_gen": lifecycle.get("rehedge_cycle_gen"),
        },
    }
    return substates


def derive_hlm_main_state(
    session_doc: dict[str, Any] | None,
    *,
    open_orders: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    doc = session_doc or {}
    lifecycle = merge_lifecycle(doc)
    flat = classify_flat_evidence(doc)
    long_q = _dec(flat.get("long_qty"))
    short_q = _dec(flat.get("short_qty"))
    reasons: list[str] = []
    real_active = bool(doc.get("real_session_active"))
    pending_entry = pending_entry_session_active(doc)

    if not real_active and not pending_entry:
        reasons.append("no_real_or_pending_entry_session")
        return {"main_state": S0_IDLE, "flat": flat, "reasons": reasons}

    if not real_active and pending_entry:
        reasons.append("pending_entry_prepared")
        return {"main_state": S1_PREPARED, "flat": flat, "reasons": reasons}

    s10_blocked_reasons: list[str] = []
    if _unresolved_pending_intent(doc):
        s10_blocked_reasons.append("unresolved_pending_intent")
    if not _relevant_orders_terminal(doc, lifecycle):
        s10_blocked_reasons.append("non_terminal_orders")
    if open_orders:
        for row in open_orders:
            status = str(row.get("orderStatus") or row.get("status") or "").lower()
            if status and status not in ("filled", "cancelled", "rejected", "deactivated"):
                s10_blocked_reasons.append("open_orders_snapshot_non_terminal")
                break

    exit_active = _exit_reconciliation_active(doc, flat)
    if exit_active:
        all_flat = bool(flat.get("all_positions_confirmed_flat"))
        if all_flat and not s10_blocked_reasons:
            reasons.append("exit_reconcile_complete_all_flat")
            return {"main_state": S10_COMPLETED, "flat": flat, "reasons": reasons}
        reasons.append("exit_reconciliation_active")
        if long_q == 0 and short_q > 0:
            reasons.append("long_flat_short_open_not_s10")
        return {"main_state": S9_EXIT_RECONCILIATION, "flat": flat, "reasons": reasons}

    if flat.get("all_positions_confirmed_flat") and not s10_blocked_reasons:
        reasons.append("all_positions_confirmed_flat")
        return {"main_state": S10_COMPLETED, "flat": flat, "reasons": reasons}

    if long_q == 0 and short_q > 0:
        reasons.append("long_zero_short_positive_never_s10")
        return {"main_state": S9_EXIT_RECONCILIATION, "flat": flat, "reasons": reasons}

    partial_tp_done = partial_tp_fill_confirmed(session_doc=doc, lifecycle=lifecycle)
    tp_active = _tp_mechanism_active(lifecycle)

    if partial_tp_done and _post_tp_cycle_active(lifecycle):
        reasons.append("partial_tp_complete_cycle_active")
        return {"main_state": S8_HEDGE_CYCLE_ACTIVE, "flat": flat, "reasons": reasons}

    if partial_tp_done:
        reasons.append("partial_tp_complete")
        return {"main_state": S7_PARTIAL_TP_COMPLETE, "flat": flat, "reasons": reasons}

    if tp_active or partial_tp_ack_without_fill(session_doc=doc, lifecycle=lifecycle):
        reasons.append("partial_tp_pending_includes_ack_or_active_tp")
        if _rehedge_preplace_active(lifecycle):
            reasons.append("rehedge_preplace_allowed_in_s6")
        return {"main_state": S6_PARTIAL_TP_PENDING, "flat": flat, "reasons": reasons}

    hedge_target = _hedge_target_qty(doc, long_q)
    hedge_cum = _hedge_cum_filled(lifecycle)
    hedge_state = str(lifecycle.get("hedge_state") or "")

    if hedge_target > 0 and hedge_cum >= hedge_target and hedge_state in (HEDGE_FILLED, HEDGE_PENDING_TRIGGER):
        reasons.append("hedge_target_filled")
        return {"main_state": S5_HEDGE_CONFIRMED, "flat": flat, "reasons": reasons}

    hedge_started = hedge_state not in (None, "", "HEDGE_PREPARED") or hedge_cum > 0
    if real_active and hedge_started and (
        hedge_state
        in (
            HEDGE_SUBMITTING,
            HEDGE_PENDING_TRIGGER,
            HEDGE_PARTIALLY_FILLED,
            HEDGE_FILLED,
        )
        or (hedge_target > 0 and hedge_cum < hedge_target)
    ):
        if hedge_cum >= hedge_target and hedge_state == HEDGE_FILLED:
            reasons.append("hedge_filled_at_target")
            return {"main_state": S5_HEDGE_CONFIRMED, "flat": flat, "reasons": reasons}
        reasons.append("hedge_open_incomplete")
        return {"main_state": S4_HEDGE_PENDING, "flat": flat, "reasons": reasons}

    if _long_confirmed_active(doc):
        reasons.append("long_confirmed_active")
        return {"main_state": S3_LONG_CONFIRMED, "flat": flat, "reasons": reasons}

    entry_status = str(doc.get("entry_submit_status") or "")
    if entry_status in _ENTRY_ACK_ONLY or (
        entry_status and entry_status not in _ENTRY_TERMINAL and not _long_confirmed_active(doc)
    ):
        reasons.append("entry_ack_or_pending_not_position_confirmed")
        return {"main_state": S2_ENTRY_PENDING, "flat": flat, "reasons": reasons}

    if real_active:
        reasons.append("real_session_fallback_long_path")
        return {"main_state": S3_LONG_CONFIRMED if long_q > 0 else S2_ENTRY_PENDING, "flat": flat, "reasons": reasons}

    reasons.append("prepared_fallback")
    return {"main_state": S1_PREPARED, "flat": flat, "reasons": reasons}


def derive_legacy_main_state_hint(session_doc: dict[str, Any] | None) -> str:
    """Coarse legacy-phase hint from existing lifecycle flags (dual-write comparison only)."""
    doc = session_doc or {}
    if not doc.get("real_session_active"):
        return S0_IDLE if not pending_entry_session_active(doc) else S1_PREPARED
    lifecycle = merge_lifecycle(doc)
    long_q, short_q, _, _ = _position_qtys(doc)
    if long_q == 0 and short_q == 0 and lifecycle.get("close_rest_done"):
        return S10_COMPLETED
    if long_q == 0 and short_q > 0:
        return S9_EXIT_RECONCILIATION
    if lifecycle.get("first_tp_done"):
        return S7_PARTIAL_TP_COMPLETE
    if lifecycle.get("tp_state"):
        return S6_PARTIAL_TP_PENDING
    if str(lifecycle.get("hedge_state") or "") == HEDGE_FILLED:
        return S5_HEDGE_CONFIRMED
    if lifecycle.get("hedge_state"):
        return S4_HEDGE_PENDING
    if long_q > 0:
        return S3_LONG_CONFIRMED
    return S2_ENTRY_PENDING


def build_central_state_snapshot(
    session_doc: dict[str, Any] | None,
    *,
    open_orders: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    derived = derive_hlm_main_state(session_doc, open_orders=open_orders)
    substates = build_order_substates(session_doc)
    legacy_hint = derive_legacy_main_state_hint(session_doc)
    main_state = derived["main_state"]
    return {
        "schema": SCHEMA_VERSION,
        "main_state": main_state,
        "order_substates": substates,
        "flat_evidence": derived.get("flat") or {},
        "derivation_reasons": list(derived.get("reasons") or []),
        "legacy_main_state_hint": legacy_hint,
        "dual_write_mismatch": legacy_hint != main_state,
    }


def normalize_pending_intent(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        return None
    if not raw.get("action_id"):
        return None
    out = dict(raw)
    out.setdefault("schema", PENDING_INTENT_SCHEMA)
    out.setdefault("status", "pending")
    return out


def apply_central_state_snapshot_dual_write(session_doc: dict[str, Any]) -> dict[str, Any]:
    snap = build_central_state_snapshot(session_doc)
    session_doc["hlm_main_state"] = snap["main_state"]
    session_doc["hlm_order_substates"] = snap["order_substates"]
    session_doc.setdefault("trade_generation", 1)
    pi = normalize_pending_intent(session_doc.get("pending_intent"))
    session_doc["pending_intent"] = pi
    session_doc["hlm_legacy_main_state_hint"] = snap["legacy_main_state_hint"]
    session_doc["hlm_state_snapshot_meta"] = {
        "schema": SCHEMA_VERSION,
        "derivation_reasons": snap["derivation_reasons"],
        "dual_write_mismatch": snap["dual_write_mismatch"],
        "flat_evidence": snap["flat_evidence"],
    }
    return snap


def dual_write_trace_payload(session_doc: dict[str, Any]) -> dict[str, Any]:
    snap = build_central_state_snapshot(session_doc)
    return {
        "hlm_main_state": snap["main_state"],
        "legacy_main_state_hint": snap["legacy_main_state_hint"],
        "dual_write_mismatch": snap["dual_write_mismatch"],
        "derivation_reasons": snap["derivation_reasons"],
        "order_substates": snap["order_substates"],
        "flat_evidence": snap["flat_evidence"],
    }