"""Central HLM state snapshot derivation (S0–S10) — authoritative V2 implementation."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.positions.constants import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    CONFLICTING,
    READ_FAILED,
    STALE,
    UNKNOWN,
)
from hlm.strategy.hedge.calculator import initial_hedge_qty

from .constants import (
    CENTRAL_SNAPSHOT_SCHEMA as SCHEMA_VERSION,
    S0_IDLE,
    S10_COMPLETED,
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
)
from .lifecycle_merge import (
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
    TERMINAL_CLOSE_REST,
    TERMINAL_HEDGE,
    TERMINAL_TP,
    TP_ACTIVE,
    TP_FILLED,
    TP_PARTIALLY_FILLED,
    TP_SUBMITTING,
    merge_lifecycle,
)
from .pending_entry_gate import pending_entry_session_active
from .session_primary_side import primary_side_from_session_doc

LONG_CONFIRMED_FLAT = "LONG_CONFIRMED_FLAT"
SHORT_CONFIRMED_FLAT = "SHORT_CONFIRMED_FLAT"
ALL_POSITIONS_CONFIRMED_FLAT = "ALL_POSITIONS_CONFIRMED_FLAT"

PENDING_INTENT_SCHEMA = "p3_pending_intent_v1"
TERMINAL_PENDING_INTENT_STATUSES = frozenset({"completed", "discarded", "cleared"})

_ENTRY_ACK_ONLY = frozenset({"EXCHANGE_ACCEPTED", "SUBMIT_PENDING", "UNKNOWN_RECONCILIATION_REQUIRED"})
_TERMINAL_OPEN_ORDER_STATUSES = frozenset({"filled", "cancelled", "rejected", "deactivated"})
_NON_TERMINAL_LIFECYCLE_UNKNOWN = frozenset(
    {"HEDGE_UNKNOWN", "TP_UNKNOWN", "CLOSE_REST_UNKNOWN", "REHEDGE_UNKNOWN"}
)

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


def _position_authority_bundle(session_doc: dict[str, Any] | None) -> dict[str, Any]:
    doc = session_doc or {}
    pa = doc.get("position_authority")
    return pa if isinstance(pa, dict) else {}


def _position_qtys(session_doc: dict[str, Any] | None) -> tuple[Decimal, Decimal, str | None, str | None, bool]:
    doc = session_doc or {}
    pa = _position_authority_bundle(doc)
    long_state = pa.get("long_state")
    short_state = pa.get("short_state")
    long_known = (
        pa.get("observed_rest_long_qty") is not None
        or pa.get("long_qty") is not None
        or pa.get("current_long_qty") is not None
    )
    short_known = (
        pa.get("observed_rest_short_qty") is not None
        or pa.get("short_qty") is not None
        or pa.get("current_short_qty") is not None
    )
    long_q = _dec(
        pa.get("observed_rest_long_qty")
        if pa.get("observed_rest_long_qty") is not None
        else pa.get("current_long_qty")
        if pa.get("current_long_qty") is not None
        else None
    )
    short_q = _dec(
        pa.get("observed_rest_short_qty")
        if pa.get("observed_rest_short_qty") is not None
        else pa.get("current_short_qty")
        if pa.get("current_short_qty") is not None
        else None
    )
    qty_known = long_known and short_known
    if not qty_known:
        acct = doc.get("accounting") if isinstance(doc.get("accounting"), dict) else {}
        if not long_known and acct.get("long_qty") is not None:
            long_q = _dec(acct.get("long_qty"))
            long_known = True
        if not short_known and acct.get("short_qty") is not None:
            short_q = _dec(acct.get("short_qty"))
            short_known = True
        qty_known = long_known and short_known
    return long_q, short_q, long_state, short_state, qty_known


def _leg_state_confirmed_flat(state: Any) -> bool:
    return str(state or "") == CONFIRMED_FLAT


def _leg_state_blocks_flat(state: Any) -> bool:
    return str(state or "") in (UNKNOWN, READ_FAILED, STALE, CONFLICTING)


def _long_confirmed_active(session_doc: dict[str, Any]) -> bool:
    long_q, _, long_state, ls, _ = _position_qtys(session_doc)
    if long_state == CONFIRMED_ACTIVE:
        return True
    if ls in (None, "") and long_q > 0:
        return True
    if str(session_doc.get("entry_submit_status") or "") == "ORDER_CONFIRMED" and long_q > 0:
        return True
    return False


def _short_confirmed_active(session_doc: dict[str, Any]) -> bool:
    _, short_q, _, short_state, ss = _position_qtys(session_doc)
    if short_state == CONFIRMED_ACTIVE:
        return True
    if ss in (None, "") and short_q > 0:
        return True
    if (
        str(session_doc.get("entry_submit_status") or "") == "ORDER_CONFIRMED"
        and short_q > 0
        and str(session_doc.get("primary_side") or "") == "short"
    ):
        return True
    return False


def _hedge_cycle_established(lifecycle: dict[str, Any]) -> bool:
    hedge_cum = Decimal(str(lifecycle.get("hedge_cum_filled_qty") or "0"))
    hedge_state = str(lifecycle.get("hedge_state") or "")
    if hedge_cum > 0:
        return True
    return hedge_state in (HEDGE_FILLED, HEDGE_PARTIALLY_FILLED, HEDGE_PENDING_TRIGGER)


def _session_trade_generation(session_doc: dict[str, Any]) -> int | None:
    raw = session_doc.get("trade_generation")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _confirmation_matches_trade_generation(
    row: dict[str, Any] | None, session_doc: dict[str, Any]
) -> bool:
    if not isinstance(row, dict):
        return False
    tg = _session_trade_generation(session_doc)
    row_tg = row.get("trade_generation")
    if row_tg is None or tg is None:
        return True
    try:
        return int(row_tg) == tg
    except (TypeError, ValueError):
        return False


def partial_tp_accounting_complete(session_doc: dict[str, Any]) -> bool:
    """Exact execution ledger completion for partial TP (hedge_close_25)."""
    if not session_doc.get("hedge_close_25_fill_confirmed"):
        return False
    flag_gen = session_doc.get("hedge_close_25_fill_confirmed_generation")
    tg = _session_trade_generation(session_doc)
    if flag_gen is not None and tg is not None and int(flag_gen) != tg:
        return False
    lifecycle = merge_lifecycle(session_doc)
    return _hedge_cycle_established(lifecycle)


def partial_tp_exchange_fill_confirmed(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> bool:
    """Exchange-confirmed owned partial TP fill (Order Authority / lifecycle), not ledger completion."""
    elc = (session_doc.get("exchange_lifecycle_confirmations") or {}).get("hedge_close_25") or {}
    if elc.get("exchange_fill_confirmed") and _confirmation_matches_trade_generation(elc, session_doc):
        if _hedge_cycle_established(lifecycle):
            return True
    if str(lifecycle.get("tp_state") or "") == TP_FILLED and _hedge_cycle_established(lifecycle):
        return True
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    for mapped in omap.values():
        if not isinstance(mapped, dict):
            continue
        if str(mapped.get("hedge_action") or "") != "hedge_close_25":
            continue
        gen = mapped.get("generation")
        tg = _session_trade_generation(session_doc)
        if gen is not None and tg is not None:
            try:
                if int(gen) != tg:
                    continue
            except (TypeError, ValueError):
                pass
        if str(mapped.get("exchange_status") or "") == "Filled":
            if _hedge_cycle_established(lifecycle):
                return True
    oa = session_doc.get("order_authority") if isinstance(session_doc.get("order_authority"), dict) else {}
    for row in (oa.get("by_order_id") or {}).values():
        if not isinstance(row, dict):
            continue
        if row.get("action") == "HEDGE_CLOSE_25" and row.get("is_filled"):
            return True
    return False


def partial_tp_fill_confirmed(*, session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    """Coordinator/lifecycle gate: exchange fill confirmed OR exact accounting complete."""
    if partial_tp_accounting_complete(session_doc):
        return True
    return partial_tp_exchange_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle)


def rehedge_exchange_fill_confirmed(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> bool:
    """Exchange-confirmed owned re-hedge fill (Order Authority / lifecycle), not ledger or ACK alone."""
    if not _hedge_cycle_established(lifecycle):
        return False
    elc = (session_doc.get("exchange_lifecycle_confirmations") or {}).get("re_hedge_50") or {}
    if elc.get("exchange_fill_confirmed") and _confirmation_matches_trade_generation(elc, session_doc):
        return True
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    tg = _session_trade_generation(session_doc)
    for mapped in omap.values():
        if not isinstance(mapped, dict):
            continue
        if str(mapped.get("hedge_action") or "") != "re_hedge_50":
            continue
        gen = mapped.get("generation")
        if gen is not None and tg is not None:
            try:
                if int(gen) != tg:
                    continue
            except (TypeError, ValueError):
                pass
        if str(mapped.get("exchange_status") or "") == "Filled":
            return True
        if mapped.get("is_filled") is True:
            return True
    oa = session_doc.get("order_authority") if isinstance(session_doc.get("order_authority"), dict) else {}
    for row in (oa.get("by_order_id") or {}).values():
        if not isinstance(row, dict):
            continue
        action = str(row.get("action") or "")
        if action in ("RE_HEDGE_50", "re_hedge_50") and row.get("is_filled"):
            return True
    return False


def partial_tp_ack_without_fill(*, session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    if partial_tp_fill_confirmed(session_doc=session_doc, lifecycle=lifecycle):
        return False
    return bool(lifecycle.get("first_tp_done") or lifecycle.get("tp_ack"))


def partial_tp_order_bound(
    session_doc: dict[str, Any],
    *,
    preview: dict[str, Any] | None = None,
) -> bool:
    lifecycle = merge_lifecycle(session_doc)
    if str(lifecycle.get("tp_state") or "") == TP_FILLED:
        return False
    if lifecycle.get("tp_order_id") or lifecycle.get("tp_order_link_id"):
        return True
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    refs: list[str] = []
    for row in (preview or {}).get("action_lines") or []:
        if str(row.get("hedge_action") or "") == "hedge_close_25" and row.get("live_line_ref"):
            refs.append(str(row["live_line_ref"]))
    if not refs:
        refs = [k for k, v in omap.items() if str((v or {}).get("hedge_action") or "") == "hedge_close_25"]
    for ref in refs:
        mapped = omap.get(ref)
        if isinstance(mapped, dict) and mapped.get("order_id"):
            return True
    return False


def classify_flat_evidence(session_doc: dict[str, Any]) -> dict[str, Any]:
    pa = _position_authority_bundle(session_doc)
    long_q, short_q, long_state, short_state, qty_known = _position_qtys(session_doc)
    out: dict[str, Any] = {
        "long_qty": format(long_q, "f") if qty_known or pa else None,
        "short_qty": format(short_q, "f") if qty_known or pa else None,
        "long_state": long_state,
        "short_state": short_state,
        "position_authority_present": bool(pa),
        "qty_known": qty_known,
    }
    if _leg_state_blocks_flat(long_state) or _leg_state_blocks_flat(short_state):
        out["authority_blocks_flat"] = True
        return out
    if _leg_state_confirmed_flat(long_state) and long_q == 0:
        out["long_confirmed_flat"] = True
    if _leg_state_confirmed_flat(short_state) and short_q == 0:
        out["short_confirmed_flat"] = True
    if out.get("long_confirmed_flat") and out.get("short_confirmed_flat"):
        out["all_positions_confirmed_flat"] = True
    return out


def _unresolved_pending_intent(session_doc: dict[str, Any]) -> bool:
    pi = session_doc.get("pending_intent")
    if not isinstance(pi, dict) or not pi.get("action_id"):
        return False
    status = str(pi.get("status") or "pending").lower()
    return status not in TERMINAL_PENDING_INTENT_STATUSES


def _order_status_terminal(raw: Any) -> bool:
    status = str(raw or "").lower()
    if not status:
        return False
    return status in _TERMINAL_OPEN_ORDER_STATUSES


def _open_orders_book_confirmed(session_doc: dict[str, Any], open_orders: list[dict[str, Any]] | None) -> bool:
    if open_orders is None:
        return False
    if not session_doc.get("open_orders_snapshot_ok", True):
        return False
    for row in open_orders:
        status = str(row.get("orderStatus") or row.get("status") or "").lower()
        if not status:
            return False
        if status not in _TERMINAL_OPEN_ORDER_STATUSES:
            return False
    return True


def _relevant_orders_terminal(session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    for state_key, terminal in (
        ("hedge_state", TERMINAL_HEDGE),
        ("tp_state", TERMINAL_TP),
        ("close_rest_state", TERMINAL_CLOSE_REST),
    ):
        st = str(lifecycle.get(state_key) or "")
        if st in _NON_TERMINAL_LIFECYCLE_UNKNOWN:
            return False
        if st and st not in terminal and session_doc.get("real_session_active"):
            if state_key == "hedge_state" and st in (None, "HEDGE_PREPARED"):
                continue
            if st not in (None, "HEDGE_PREPARED"):
                return False
    rh = str(lifecycle.get("rehedge_state") or "")
    if rh in _NON_TERMINAL_LIFECYCLE_UNKNOWN:
        return False
    if rh in (REHEDGE_SUBMITTING, REHEDGE_ACTIVE, "REHEDGE_QTY_AMEND_SUBMITTING"):
        return False
    entry_status = str(session_doc.get("entry_submit_status") or "")
    if entry_status and entry_status not in _ENTRY_TERMINAL and session_doc.get("real_session_active"):
        if entry_status in _ENTRY_ACK_ONLY:
            return False
    return True


def _completed_trade_lifecycle(session_doc: dict[str, Any], lifecycle: dict[str, Any]) -> bool:
    if session_doc.get("setup_completed"):
        return True
    if lifecycle.get("close_rest_done") and str(lifecycle.get("close_rest_state") or "") in (
        CLOSE_REST_FILLED,
        "CLOSE_REST_REJECTED",
    ):
        return True
    if str(session_doc.get("hlm_main_state") or "") == S10_COMPLETED:
        return True
    return False


def evaluate_s10_completed_eligibility(
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    *,
    flat: dict[str, Any] | None = None,
    open_orders: list[dict[str, Any]] | None = None,
) -> tuple[bool, list[str]]:
    flat = flat or classify_flat_evidence(session_doc)
    blocked: list[str] = []
    pa = _position_authority_bundle(session_doc)
    if not pa:
        blocked.append("position_authority_missing")
    if not flat.get("qty_known"):
        blocked.append("position_qty_unknown")
    if flat.get("authority_blocks_flat"):
        blocked.append("position_authority_not_valid_for_flat")
    if not flat.get("long_confirmed_flat"):
        blocked.append("long_not_confirmed_flat")
    if not flat.get("short_confirmed_flat"):
        blocked.append("short_not_confirmed_flat")
    if not flat.get("all_positions_confirmed_flat"):
        blocked.append("not_all_positions_confirmed_flat")
    if _unresolved_pending_intent(session_doc):
        blocked.append("unresolved_pending_intent")
    if not _relevant_orders_terminal(session_doc, lifecycle):
        blocked.append("non_terminal_lifecycle_orders")
    if not _open_orders_book_confirmed(session_doc, open_orders):
        blocked.append("open_orders_book_not_confirmed")
    if not _completed_trade_lifecycle(session_doc, lifecycle):
        blocked.append("trade_lifecycle_not_completed")
    return (not blocked, blocked)


def _exit_reconciliation_active(session_doc: dict[str, Any], flat: dict[str, Any]) -> bool:
    if session_doc.get("hlm_exit_reconciliation_active"):
        return True
    if str(session_doc.get("entry_submit_status") or "") == "ENTRY_POSITION_FLAT_RECONCILED":
        return True
    try:
        from .long_exit_evidence import get_long_exit_evidence

        ev = get_long_exit_evidence(
            symbol=str(session_doc.get("symbol") or ""),
            live_setup_id=str(session_doc.get("live_setup_id") or ""),
            trade_generation=session_doc.get("trade_generation"),
        )
        if ev and ev.get("full_exit_confirmed"):
            if not flat.get("all_positions_confirmed_flat"):
                return True
    except Exception:
        pass
    long_q = _dec(flat.get("long_qty"))
    short_q = _dec(flat.get("short_qty"))
    primary_side = primary_side_from_session_doc(session_doc)
    if session_doc.get("real_session_active") and long_q == 0 and short_q > 0:
        if primary_side == "short":
            return False
        return True
    if flat.get("long_confirmed_flat") and short_q > 0:
        if primary_side == "short":
            return False
        return True
    return False


def _hedge_target_qty(session_doc: dict[str, Any], long_q: Decimal, *, short_q: Decimal | None = None) -> Decimal:
    if primary_side_from_session_doc(session_doc) == "short":
        sq = short_q if short_q is not None else _dec(_position_qtys(session_doc)[1])
        if sq <= 0:
            return Decimal("0")
        return initial_hedge_qty(sq, step=None)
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
    long_q = _dec(flat.get("long_qty") or "0")
    short_q = _dec(flat.get("short_qty") or "0")
    reasons: list[str] = []
    real_active = bool(doc.get("real_session_active"))
    pending_entry = pending_entry_session_active(doc)

    s10_ok, s10_blocked = evaluate_s10_completed_eligibility(
        doc, lifecycle, flat=flat, open_orders=open_orders
    )
    if s10_ok:
        reasons.append("s10_eligibility_confirmed")
        return {"main_state": S10_COMPLETED, "flat": flat, "reasons": reasons}

    retained_completed = (
        not real_active
        and not pending_entry
        and (
            str(doc.get("hlm_main_state") or "") == S10_COMPLETED
            or doc.get("setup_completed")
        )
        and flat.get("long_confirmed_flat")
        and flat.get("short_confirmed_flat")
        and _completed_trade_lifecycle(doc, lifecycle)
    )
    if retained_completed:
        reasons.append("completed_trade_retained_until_operator_reset")
        reasons.extend(f"s10_blocked:{r}" for r in s10_blocked)
        return {"main_state": S10_COMPLETED, "flat": flat, "reasons": reasons}

    if not real_active and not pending_entry:
        reasons.append("no_real_or_pending_entry_session")
        return {"main_state": S0_IDLE, "flat": flat, "reasons": reasons}

    if not real_active and pending_entry:
        reasons.append("pending_entry_prepared")
        return {"main_state": S1_PREPARED, "flat": flat, "reasons": reasons}

    exit_active = _exit_reconciliation_active(doc, flat)
    if exit_active:
        reasons.append("exit_reconciliation_active")
        if long_q == 0 and short_q > 0:
            reasons.append("long_flat_short_open_not_s10")
        reasons.extend(f"s10_blocked:{r}" for r in s10_blocked)
        return {"main_state": S9_EXIT_RECONCILIATION, "flat": flat, "reasons": reasons}

    primary_side = primary_side_from_session_doc(doc)
    if primary_side != "short" and long_q == 0 and short_q > 0:
        reasons.append("long_zero_short_positive_never_s10")
        return {"main_state": S9_EXIT_RECONCILIATION, "flat": flat, "reasons": reasons}
    if primary_side == "short" and short_q == 0 and long_q > 0:
        reasons.append("short_zero_long_positive_exit_reconcile")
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

    hedge_target = _hedge_target_qty(doc, long_q, short_q=short_q)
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

    if primary_side == "short" and _short_confirmed_active(doc):
        reasons.append("short_confirmed_active")
        return {"main_state": S3_SHORT_CONFIRMED, "flat": flat, "reasons": reasons}

    if primary_side != "short" and _long_confirmed_active(doc):
        reasons.append("long_confirmed_active")
        return {"main_state": S3_LONG_CONFIRMED, "flat": flat, "reasons": reasons}

    entry_status = str(doc.get("entry_submit_status") or "")
    if entry_status in _ENTRY_ACK_ONLY or (
        entry_status and entry_status not in _ENTRY_TERMINAL and not _long_confirmed_active(doc)
    ):
        reasons.append("entry_ack_or_pending_not_position_confirmed")
        return {"main_state": S2_ENTRY_PENDING, "flat": flat, "reasons": reasons}

    if real_active:
        if primary_side == "short":
            reasons.append("real_session_fallback_short_path")
            return {"main_state": S3_SHORT_CONFIRMED if short_q > 0 else S2_ENTRY_PENDING, "flat": flat, "reasons": reasons}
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
    long_q, short_q, _, _, _ = _position_qtys(doc)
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
    prior_main = session_doc.get("hlm_main_state")
    prior_sub = session_doc.get("hlm_order_substates")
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
    if prior_main != snap["main_state"] or prior_sub != snap["order_substates"]:
        try:
            from hlm.observability import ComponentId, log_decision

            log_decision(
                ComponentId.STATE_MACHINE,
                event_name="central_state_dual_write_transition",
                message="Central state snapshot dual-write transition",
                decision="transition",
                inputs={
                    "symbol": session_doc.get("symbol"),
                    "live_setup_id": session_doc.get("live_setup_id"),
                    "trade_generation": session_doc.get("trade_generation"),
                    "prior_main_state": prior_main,
                },
                result={
                    "main_state": snap["main_state"],
                    "prior_order_substates": prior_sub,
                    "order_substates": snap["order_substates"],
                    "derivation_reasons": list(snap["derivation_reasons"] or [])[:16],
                    "dual_write_mismatch": snap["dual_write_mismatch"],
                },
            )
        except Exception:
            pass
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


