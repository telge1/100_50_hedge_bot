"""Prepared-local drawing price persistence vs exchange trigger placeability (HLM)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE, EXECUTION_STATUS_DRAFT, EXECUTION_STATUS_RECOVERY, EXECUTION_STATUS_REPLACING
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price

_IN_FLIGHT_LINE_STATUSES = frozenset(
    {
        EXECUTION_STATUS_ACTIVE,
        EXECUTION_STATUS_REPLACING,
        "PENDING",
        "SUBMITTING",
        EXECUTION_STATUS_RECOVERY,
    }
)


def assess_exchange_trigger_placeability(
    *,
    trigger_price: Decimal,
    trigger_direction: str,
    symbol: str,
    preview: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fresh LastPrice placeability diagnostic — does not mutate preview."""
    sym = symbol.upper()
    snap = exchange_snapshot_for_preview(preview or {}, body)
    prices = fetch_live_price_snapshot(sym)
    if snap.last_price is not None:
        prices.last_price = snap.last_price
    if snap.mark_price is not None:
        prices.mark_price = snap.mark_price
    block = trigger_block_for_last_price(
        trigger_price=trigger_price,
        trigger_direction=trigger_direction,
        trigger_by="LastPrice",
        prices=prices,
    )
    if block:
        err = str(block.get("error") or "trigger_blocked")
        return {
            "placeable": False,
            "exchange_placeable": False,
            "placeability_error": err,
            "blocked": True,
            "error": err,
            "safety": block.get("safety"),
            "price_snapshot": block.get("price_snapshot"),
        }
    return {"placeable": True, "exchange_placeable": True, "placeability_error": None}


def assess_exchange_trigger_placeability_for_line(
    *,
    line: dict[str, Any],
    preview: dict[str, Any],
    snap: LiveExchangeSnapshot | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sym = str(preview.get("symbol") or (snap.symbol if snap else "") or "").upper()
    direction = str(line.get("trigger_direction") or "down")
    try:
        trigger = Decimal(str(line.get("trigger_price_exchange") or "0"))
    except Exception:
        return {
            "placeable": False,
            "exchange_placeable": False,
            "placeability_error": "missing_trigger",
        }
    if trigger <= 0:
        return {
            "placeable": False,
            "exchange_placeable": False,
            "placeability_error": "missing_trigger",
        }
    trigger = round_trade_price(sym, trigger)
    return assess_exchange_trigger_placeability(
        trigger_price=trigger,
        trigger_direction=direction,
        symbol=sym,
        preview=preview,
        body=body,
    )


def _session_doc_for_symbol(symbol: str, live_setup_id: str) -> dict[str, Any]:
    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

    return load_real_session(symbol.upper(), live_setup_id, root=resolve_real_exec_dir()) or {}


def _prepared_local_configured_price_session_eligible(
    *,
    symbol: str,
    live_setup_id: str,
    preview: dict[str, Any],
    session_doc: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Session gates for preview configured-price authority (arming alone does not disable)."""
    blockers: list[str] = []
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    doc = session_doc

    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_session_v1 import real_session_active

    if real_session_active(sym, sid):
        blockers.append("session:real_session_active")
    if pending_entry_session_active(doc):
        blockers.append("session:pending_entry_active")

    try:
        from .hlm_live_gate_v1 import assert_live_execution_locked

        assert_live_execution_locked()
    except Exception:
        blockers.append("policy:execution_not_locked")

    from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending

    if session_accounting_recovery_pending(doc):
        blockers.append("session:accounting_recovery_pending")
    if doc.get("hlm_exit_reconciliation_active"):
        blockers.append("session:exit_reconciliation_active")
    if doc.get("entry_submit_inflight") or doc.get("entry_amend_inflight"):
        blockers.append("session:entry_coordination_inflight")

    cr = doc.get("cr_state") if isinstance(doc.get("cr_state"), dict) else {}
    if cr.get("in_flight"):
        blockers.append("session:cr_in_flight")

    if str(doc.get("flat_reconcile_status") or "").upper() == "UNKNOWN":
        blockers.append("session:unknown_flat_reconcile")

    omap = doc.get("order_map") if isinstance(doc.get("order_map"), dict) else {}
    if omap:
        blockers.append("session:order_map_non_empty")

    for row in preview.get("action_lines") or []:
        st = str(row.get("exchange_status") or "").upper()
        if st in ("REPLACING", "ACTIVE", "PENDING", "SUBMITTING"):
            blockers.append("preview:in_flight_action_line")
            break

    return (not blockers, blockers)


def prepared_local_configured_price_authority_active(
    preview: dict[str, Any],
    *,
    session_doc: dict[str, Any] | None = None,
) -> bool:
    """Prepared-local: persisted preview JSON is the configured trigger-price authority."""
    sym = str(preview.get("symbol") or "").upper()
    sid = str(preview.get("live_setup_id") or "")
    if not sym or not sid:
        return False
    lines = [r for r in (preview.get("action_lines") or []) if str(r.get("sim_drawing_id") or "").strip()]
    strat = preview.get("strategy") or {}
    has_itp = bool(str(strat.get("initial_long_tp_price") or "").strip())
    if not lines and not has_itp:
        return False
    doc = session_doc if session_doc is not None else _session_doc_for_symbol(sym, sid)
    eligible, _ = _prepared_local_configured_price_session_eligible(
        symbol=sym,
        live_setup_id=sid,
        preview=preview,
        session_doc=doc,
    )
    return eligible


def prepared_local_price_persistence_eligible(
    *,
    symbol: str,
    live_setup_id: str,
    preview: dict[str, Any],
    line: dict[str, Any] | None,
    kind: str,
    hedge_action: str,
    session_doc: dict[str, Any] | None = None,
    workspace: Any | None = None,
) -> tuple[bool, list[str]]:
    """Authoritative prepared-local classification — fail closed on ambiguous lifecycle."""
    blockers: list[str] = []
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    doc = session_doc if session_doc is not None else _session_doc_for_symbol(sym, sid)

    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_session_v1 import real_session_active

    if real_session_active(sym, sid):
        blockers.append("session:real_session_active")

    if pending_entry_session_active(doc):
        blockers.append("session:pending_entry_active")

    try:
        from .hlm_live_gate_v1 import assert_live_execution_locked

        assert_live_execution_locked()
    except Exception:
        blockers.append("policy:execution_not_locked")

    from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending

    if session_accounting_recovery_pending(doc):
        blockers.append("session:accounting_recovery_pending")
    if doc.get("hlm_exit_reconciliation_active"):
        blockers.append("session:exit_reconciliation_active")
    if doc.get("entry_submit_inflight") or doc.get("entry_amend_inflight"):
        blockers.append("session:entry_coordination_inflight")

    cr = doc.get("cr_state") if isinstance(doc.get("cr_state"), dict) else {}
    if cr.get("in_flight"):
        blockers.append("session:cr_in_flight")

    if str(doc.get("flat_reconcile_status") or "").upper() == "UNKNOWN":
        blockers.append("session:unknown_flat_reconcile")

    omap = doc.get("order_map") if isinstance(doc.get("order_map"), dict) else {}
    if omap:
        blockers.append("session:order_map_non_empty")

    for row in preview.get("action_lines") or []:
        st = str(row.get("exchange_status") or "").upper()
        if st in ("REPLACING", "ACTIVE", "PENDING", "SUBMITTING"):
            blockers.append("preview:in_flight_action_line")
            break

    if line is not None:
        st = str(line.get("exchange_status") or EXECUTION_STATUS_DRAFT).upper()
        if st in _IN_FLIGHT_LINE_STATUSES:
            blockers.append(f"line:exchange_status_{st}")
        if str(line.get("order_id") or line.get("exchange_order_id") or "").strip():
            blockers.append("line:bound_order_id")
        ref = str(line.get("live_line_ref") or "")
        if ref:
            mapped = omap.get(ref) if isinstance(omap, dict) else None
            if isinstance(mapped, dict) and str(mapped.get("order_id") or "").strip():
                blockers.append("line:order_map_binding")

    if kind == "initial_long_tp":
        if doc.get("dynamic_exits_armed") or doc.get("setup_completed"):
            blockers.append("initial_long_tp:ownership_retired")
        if str(doc.get("initial_long_tp_order_id") or "").strip():
            blockers.append("initial_long_tp:bound_order_id")

    if workspace is not None:
        from .hlm_safe_reset_setup_v1 import _append_drawing_exchange_binding_blockers

        binding_gate = {
            "ok": True,
            "real_session_active": bool(doc.get("real_session_active")),
            "open_orders_count": 0,
        }
        blockers.extend(
            _append_drawing_exchange_binding_blockers(
                workspace_session=workspace,
                symbol=sym,
                flat_gate_for_binding=binding_gate,
            )
        )

    return (not blockers, blockers)


def preview_drag_requires_exchange_trigger_guard(
    *,
    workspace: Any,
    preview: dict[str, Any],
    body: dict[str, Any],
    target: dict[str, Any],
    session_doc: dict[str, Any] | None = None,
) -> bool:
    """True when preview/drag must apply trigger_block_for_last_price before persist."""
    sym = str(preview.get("symbol") or "").upper()
    sid = str(preview.get("live_setup_id") or "")
    kind = str(target.get("kind") or "action_line")
    hedge_action = str(target.get("hedge_action") or "")
    line = target.get("line") if kind != "initial_long_tp" else None
    eligible, _ = prepared_local_price_persistence_eligible(
        symbol=sym,
        live_setup_id=sid,
        preview=preview,
        line=line if isinstance(line, dict) else None,
        kind=kind,
        hedge_action=hedge_action,
        session_doc=session_doc,
        workspace=workspace,
    )
    return not eligible