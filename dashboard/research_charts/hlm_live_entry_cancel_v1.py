"""REAL entry limit cancel — terminal-gated session updates (ACK ≠ cancelled)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_dedup_v1 import matching_setup_open_orders
from .hlm_live_entry_terminal_reconcile_v1 import (
    atomic_release_mapped_entry,
    classify_entry_terminal,
    fetch_entry_history_row,
    _maybe_release_symbol_guard,
    _parse_hist_info,
)
from .hlm_cancel_outcome_v1 import enrich_cancel_response
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_store_v1 import save_real_session
from .hlm_live_store_v1 import save_preview


def _finalize_cancel_out(
    out: dict[str, Any],
    cancel_exchange_result: dict[str, Any],
    *,
    open_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if out.get("partial_fill_retained"):
        out["partial_fill_open_retained"] = bool(open_row)
    return enrich_cancel_response(
        out,
        cancel_exchange_result=cancel_exchange_result,
        terminal_outcome=out.get("terminal_outcome"),
        terminal_meta=out.get("terminal_meta"),
        open_row_present=bool(open_row),
    )


def _position_qtys(executor: Any, symbol: str) -> tuple[Decimal, Decimal]:
    long_qty = Decimal("0")
    short_qty = Decimal("0")
    try:
        rec = executor.reconcile_positions(symbol=symbol)
        positions = rec.get("positions")
        rows: list[dict[str, Any]] = []
        if isinstance(positions, dict) and positions.get("ok"):
            rows = list(positions.get("long") or []) + list(positions.get("short") or [])
        for r in rows:
            idx = int(r.get("positionIdx") or 0)
            sz = Decimal(str(r.get("size") or r.get("qty") or "0"))
            if idx == 1:
                long_qty = sz
            if idx == 2:
                short_qty = sz
    except Exception:
        pass
    return long_qty, short_qty


def apply_entry_cancel_terminal_outcome(
    *,
    symbol: str,
    live_setup_id: str,
    live_line_ref: str,
    session: dict[str, Any],
    preview: dict[str, Any] | None,
    preview_root: Any,
    exec_root: Any,
    executor: Any,
    cancel_exchange_result: dict[str, Any],
    operator: str = "hlm_entry_cancel",
) -> dict[str, Any]:
    """Update session only after terminal confirmation; never drop order_map on UNKNOWN."""
    sym = symbol.upper()
    out: dict[str, Any] = {
        "ok": False,
        "symbol": sym,
        "live_setup_id": live_setup_id,
        "live_line_ref": live_line_ref,
        "actual_exchange_writes": int(cancel_exchange_result.get("actual_exchange_writes") or 0),
        "cancel_ack": bool(cancel_exchange_result.get("cancel_ack")),
        "terminal": cancel_exchange_result.get("terminal"),
    }
    terminal = dict(cancel_exchange_result.get("terminal") or {})
    terminal_confirmed = bool(
        cancel_exchange_result.get("terminal_confirmed") or terminal.get("terminal_confirmed")
    )
    out["terminal_confirmed"] = terminal_confirmed

    session["entry_cancel_inflight"] = False

    if not terminal_confirmed:
        session["entry_cancel_reconcile_required"] = True
        save_real_session(session, root=exec_root)
        out["blocked"] = True
        out["reason"] = terminal.get("reason") or "cancel_terminal_unconfirmed"
        out["ownership_preserved"] = True
        append_audit_event(
            symbol=sym,
            live_setup_id=live_setup_id,
            event_type="entry_cancel_terminal_unknown",
            payload={"operator": operator, "cancel": cancel_exchange_result, "terminal": terminal},
        )
        return _finalize_cancel_out(out, cancel_exchange_result)

    omap = dict(session.get("order_map") or {})
    mapping = dict(omap.get(live_line_ref) or omap.get(LIVE_ENTRY_REF) or {})
    oid = str(mapping.get("order_id") or "").strip() or None
    link = str(mapping.get("order_link_id") or "").strip() or None

    om = executor._om_or_load() if hasattr(executor, "_om_or_load") else executor
    long_qty, short_qty = _position_qtys(executor, sym)
    open_rows: list[dict[str, Any]] = []
    try:
        open_rows = list(om.fetch_open_orders(sym, category="linear") or [])
    except Exception:
        pass
    open_norm = [_parse_hist_info(x) or x for x in open_rows]
    open_norm = [x for x in open_norm if isinstance(x, dict)]
    matched = matching_setup_open_orders(open_norm, setup_id=live_setup_id, entry_row=mapping)
    open_row = matched[0] if matched else None

    hist = fetch_entry_history_row(om, symbol=sym, order_id=oid, order_link_id=link)
    outcome, meta = classify_entry_terminal(
        history_row=hist,
        terminal_probe=terminal,
        open_row=open_row,
        long_qty=long_qty,
    )
    out["terminal_outcome"] = outcome
    out["terminal_meta"] = meta

    if outcome == "unknown" or outcome == "open":
        session["entry_cancel_reconcile_required"] = True
        save_real_session(session, root=exec_root)
        out["blocked"] = True
        out["reason"] = "cancel_outcome_not_terminal"
        out["ownership_preserved"] = True
        return _finalize_cancel_out(out, cancel_exchange_result, open_row=open_row)

    if outcome in ("filled",) or (outcome == "cancelled_after_partial" and long_qty > 0):
        session["entry_submit_status"] = "ORDER_CONFIRMED"
        session["real_session_active"] = True
        session["pending_entry_session_active"] = False
        session["entry_cancelled"] = False
        omap.pop(live_line_ref, None)
        omap.pop(LIVE_ENTRY_REF, None)
        session["order_map"] = omap
        refs = list(session.get("disabled_line_refs") or [])
        if live_line_ref not in refs:
            refs.append(live_line_ref)
        session["disabled_line_refs"] = refs
        session.pop("entry_cancel_reconcile_required", None)
        save_real_session(session, root=exec_root)
        if preview is not None:
            preview["real_session_active"] = True
            preview["pending_entry_session_active"] = False
            if preview_root is not None:
                save_preview(preview, root=preview_root)
        out["ok"] = True
        out["position_retained"] = True
        out["released_pending_entry"] = False
        append_audit_event(
            symbol=sym,
            live_setup_id=live_setup_id,
            event_type="entry_cancel_aborted_due_to_fill",
            payload={"operator": operator, "outcome": outcome, "meta": meta},
        )
        return _finalize_cancel_out(out, cancel_exchange_result, open_row=open_row)

    if outcome in ("cancelled_no_fill", "rejected") and long_qty <= 0 and short_qty <= 0 and not open_row:
        atomic_release_mapped_entry(
            session,
            preview=preview,
            outcome=outcome,
            meta=meta,
            mapping=mapping,
            persist_preview=preview is not None and preview_root is not None,
            preview_root=preview_root,
            exec_root=exec_root,
        )
        _maybe_release_symbol_guard(session, symbol=sym, live_setup_id=live_setup_id)
        refs = list(session.get("disabled_line_refs") or [])
        if live_line_ref not in refs:
            refs.append(live_line_ref)
        session["disabled_line_refs"] = refs
        session.pop("entry_cancel_reconcile_required", None)
        save_real_session(session, root=exec_root)
        out["ok"] = True
        out["released"] = True
        append_audit_event(
            symbol=sym,
            live_setup_id=live_setup_id,
            event_type="entry_cancel_terminal_released",
            payload={"operator": operator, "outcome": outcome, "meta": meta},
        )
        return _finalize_cancel_out(out, cancel_exchange_result, open_row=open_row)

    if outcome == "cancelled_after_partial" and long_qty > 0:
        omap.pop(live_line_ref, None)
        omap.pop(LIVE_ENTRY_REF, None)
        session["order_map"] = omap
        session["entry_submit_status"] = "ORDER_CONFIRMED"
        session["real_session_active"] = True
        session["pending_entry_session_active"] = False
        session.pop("entry_cancel_reconcile_required", None)
        save_real_session(session, root=exec_root)
        if preview is not None:
            preview["real_session_active"] = True
            preview["pending_entry_session_active"] = False
            if preview_root is not None:
                save_preview(preview, root=preview_root)
        out["ok"] = True
        out["partial_fill_retained"] = True
        return _finalize_cancel_out(out, cancel_exchange_result, open_row=open_row)

    session["entry_cancel_reconcile_required"] = True
    save_real_session(session, root=exec_root)
    out["blocked"] = True
    out["reason"] = "cancel_outcome_unhandled"
    out["ownership_preserved"] = True
    return _finalize_cancel_out(out, cancel_exchange_result, open_row=open_row)