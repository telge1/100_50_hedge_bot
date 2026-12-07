"""Mandatory audit rows for P1HF-H hedge-open cancel gate decisions."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_open_cancel_v1 import plan_open_hedge_cancels
from .hlm_live_real_audit_v1 import append_audit_event


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def _fmt_qty(val: Any) -> str | None:
    if val is None:
        return None
    try:
        return format(_dec(val), "f")
    except Exception:
        return str(val)


def last_confirmed_long_fill_evidence(session_doc: dict[str, Any]) -> dict[str, Any]:
    """Compact fill proof for cancel audit (disk session only)."""
    out: dict[str, Any] = {
        "entry_submit_status": session_doc.get("entry_submit_status"),
        "entry_terminal_outcome": session_doc.get("entry_terminal_outcome"),
        "real_session_active": session_doc.get("real_session_active"),
    }
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    if lc:
        out["hedge_lifecycle"] = {
            "hedge_state": lc.get("hedge_state"),
            "hedge_order_id": lc.get("hedge_order_id"),
            "hedge_cancel_state": lc.get("hedge_cancel_state"),
        }
    hist = session_doc.get("last_entry_actual_exchange_writes")
    if hist:
        out["last_entry_actual_exchange_writes"] = hist
    return out


def hedge_order_ids_from_plan(cancel_plan: dict[str, Any] | None) -> list[str]:
    ids: list[str] = []
    for row in (cancel_plan or {}).get("pending_cancels") or []:
        oid = str(row.get("order_id") or "").strip()
        if oid:
            ids.append(oid)
    return ids


def build_hedge_cancel_audit_payload(
    *,
    cancel_path: str,
    cancel_reason: str | None,
    live_setup_id: str,
    session_doc: dict[str, Any],
    position_assess: dict[str, Any],
    cancel_plan: dict[str, Any] | None = None,
    hedge_cancel_out: dict[str, Any] | None = None,
    worker_run_reason: str | None = None,
    exchange_write_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    assess = dict(position_assess or {})
    hc = dict(hedge_cancel_out or {})
    plan = cancel_plan or {}
    payload: dict[str, Any] = {
        "cancel_path": cancel_path,
        "cancel_reason": cancel_reason,
        "session_id": live_setup_id,
        "hedge_order_ids": hedge_order_ids_from_plan(plan)
        or hedge_order_ids_from_plan({"pending_cancels": hc.get("pending_cancels")}),
        "long_fill_evidence": last_confirmed_long_fill_evidence(session_doc),
        "accounting_long_qty": _fmt_qty(assess.get("accounting_long_qty")),
        "rest_long_qty": _fmt_qty(assess.get("rest_long_qty")),
        "ws_long_qty": _fmt_qty(assess.get("ws_long_qty")),
        "ws_long_fresh": assess.get("ws_long_fresh"),
        "position_confirmation_status": assess.get("state"),
        "allow_hedge_open_cancel": assess.get("allow_hedge_open_cancel"),
        "cancel_block_reason": assess.get("cancel_block_reason"),
        "position_sources": assess.get("sources"),
        "rest_norm_reason": assess.get("rest_norm_reason"),
        "hedge_cancel_blocked": bool(hc.get("blocked")),
        "hedge_cancel_skipped_writes": bool(hc.get("skipped_writes")),
        "hedge_cancel_pending_count": plan.get("pending_count") if plan else hc.get("pending_count"),
        "tick_reason": cancel_reason,
        "actual_exchange_writes": int((hc.get("actual_exchange_writes") if hc else 0) or 0),
    }
    if worker_run_reason:
        payload["worker_run_reason"] = worker_run_reason
    if exchange_write_result is not None:
        payload["exchange_write_result"] = exchange_write_result
    return payload


def persist_hedge_cancel_position_decision(
    *,
    symbol: str,
    live_setup_id: str,
    cancel_path: str,
    cancel_reason: str | None,
    session_doc: dict[str, Any],
    position_assess: dict[str, Any],
    cancel_plan: dict[str, Any] | None = None,
    hedge_cancel_out: dict[str, Any] | None = None,
    worker_run_reason: str | None = None,
    exchange_write_result: dict[str, Any] | None = None,
    audit_root: Any | None = None,
) -> dict[str, Any]:
    payload = build_hedge_cancel_audit_payload(
        cancel_path=cancel_path,
        cancel_reason=cancel_reason,
        live_setup_id=live_setup_id,
        session_doc=session_doc,
        position_assess=position_assess,
        cancel_plan=cancel_plan,
        hedge_cancel_out=hedge_cancel_out,
        worker_run_reason=worker_run_reason,
        exchange_write_result=exchange_write_result,
    )
    return append_audit_event(
        symbol=symbol,
        live_setup_id=live_setup_id,
        event_type="hedge_cancel_position_decision",
        payload=payload,
        root=audit_root,
    )


def audit_payload_for_tick(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    pos_assess: dict[str, Any],
    out: dict[str, Any],
    cancel_plan: dict[str, Any] | None,
    worker_run_reason: str | None = None,
) -> None:
    """Persist cancel decision for P1HF-H tick (blocked or executed)."""
    if _dec(pos_assess.get("long_qty")) > 0:
        return
    hc = out.get("hedge_cancel")
    if hc is None and not cancel_plan:
        return
    write_result = None
    if isinstance(hc, dict):
        results = hc.get("cancel_results") or []
        if results and isinstance(results[0], dict):
            write_result = results[0].get("cancel")
    persist_hedge_cancel_position_decision(
        symbol=symbol,
        live_setup_id=live_setup_id,
        cancel_path="p1hfh_process_tick",
        cancel_reason=str(out.get("reason") or ""),
        session_doc=session_doc,
        position_assess=pos_assess,
        cancel_plan=cancel_plan,
        hedge_cancel_out=hc if isinstance(hc, dict) else None,
        worker_run_reason=worker_run_reason,
        exchange_write_result=write_result if isinstance(write_result, dict) else None,
    )