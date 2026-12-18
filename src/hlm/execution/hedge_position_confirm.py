"""Confirm long position before P1HF-H cancel-on-flat (avoid false hedge cancels)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from hlm.reconciliation.position_authority_integration import (
    accounting_hint_from_values,
    apply_authoritative_position_authority_to_session,
    update_position_authority_from_hints,
    update_position_authority_from_reconcile,
)

from .execution_port_guard import (
    ExecutionRuntimePortMissingError,
    require_hedge_position_confirm_ports,
)
from .execution_runtime_ports import execution_runtime_ports


def _live_entry_ref() -> str:
    require_hedge_position_confirm_ports()
    return str(execution_runtime_ports().live_entry_ref)


def _plan_open_hedge_cancels(**kwargs: Any) -> dict[str, Any]:
    require_hedge_position_confirm_ports()
    plan_fn = execution_runtime_ports().plan_open_hedge_cancels
    assert plan_fn is not None
    return plan_fn(**kwargs)

CONFIRMED_LONG_ACTIVE = "CONFIRMED_LONG_ACTIVE"
CONFIRMED_LONG_FLAT = "CONFIRMED_LONG_FLAT"
CONFIRMED_SHORT_ACTIVE = "CONFIRMED_SHORT_ACTIVE"
CONFIRMED_SHORT_FLAT = "CONFIRMED_SHORT_FLAT"
POSITION_UNKNOWN = "POSITION_UNKNOWN"
POSITION_STALE = "POSITION_STALE"
POSITION_READ_FAILED = "POSITION_READ_FAILED"

SessionLongProbe = Callable[..., dict[str, Any] | None]


def _persist_rest_position_authority(
    session_doc: dict[str, Any],
    *,
    rest_norm: dict[str, Any],
    bundle: dict[str, Any] | None,
    accounting_hint: dict[str, str],
) -> None:
    if rest_norm.get("ok") and bundle:
        apply_authoritative_position_authority_to_session(
            session_doc,
            bundle,
            accounting=accounting_hint,
        )


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def session_implies_confirmed_short_fill(session_doc: dict[str, Any]) -> bool:
    status = str(session_doc.get("entry_submit_status") or "")
    if status == "ENTRY_POSITION_FLAT_RECONCILED":
        return False
    if str(session_doc.get("entry_terminal_outcome") or "") == "position_flat_externally":
        return False
    if status == "ORDER_CONFIRMED" and str(session_doc.get("primary_side") or "") == "short":
        return True
    if (
        session_doc.get("real_session_active")
        and str(session_doc.get("primary_side") or "") == "short"
        and status
        in (
            "EXCHANGE_ACCEPTED",
            "UNKNOWN_RECONCILIATION_REQUIRED",
        )
    ):
        return bool((session_doc.get("order_map") or {}).get(_live_entry_ref()))
    return False


def session_implies_confirmed_long_fill(session_doc: dict[str, Any]) -> bool:
    """Disk session still reflects an active REAL entry fill (not flat-reconciled)."""
    status = str(session_doc.get("entry_submit_status") or "")
    if status == "ENTRY_POSITION_FLAT_RECONCILED":
        return False
    if str(session_doc.get("entry_terminal_outcome") or "") == "position_flat_externally":
        return False
    if status == "ORDER_CONFIRMED":
        return True
    if session_doc.get("real_session_active") and status in (
        "EXCHANGE_ACCEPTED",
        "UNKNOWN_RECONCILIATION_REQUIRED",
    ):
        return bool((session_doc.get("order_map") or {}).get(_live_entry_ref()))
    return False


def mapped_opening_hedge_pending(session_doc: dict[str, Any], preview: dict[str, Any] | None) -> bool:
    plan = _plan_open_hedge_cancels(
        session_doc=session_doc,
        open_orders=[],
        setup_id=str(session_doc.get("live_setup_id") or "").replace("-live", ""),
        preview=preview,
        open_orders_snapshot_ok=True,
    )
    return int(plan.get("pending_count") or 0) > 0


def resolve_long_position_for_hedge_tick(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    accounting_long: Decimal,
    accounting_short: Decimal,
    fresh_positions_fn: SessionLongProbe | None,
    executor: Any | None,
) -> dict[str, Any]:
    """
    Classify long position for hedge worker / cancel decisions.
    Reuses REST reconcile normalize (fail-closed) and session fill proof.
    """
    try:
        require_hedge_position_confirm_ports()
    except ExecutionRuntimePortMissingError as exc:
        return {
            "state": POSITION_READ_FAILED,
            "long_qty": _dec(accounting_long),
            "short_qty": _dec(accounting_short),
            "sources": ["accounting"],
            "allow_hedge_open_cancel": False,
            "cancel_block_reason": exc.code,
        }
    long_qty = _dec(accounting_long)
    short_qty = _dec(accounting_short)
    sources: list[str] = ["accounting"]
    rest_reconcile_raw: dict[str, Any] | None = None
    worker_position_hint: dict[str, Any] | None = None
    position_authority_bundle: dict[str, Any] | None = None
    live_setup_id = str(session_doc.get("live_setup_id") or "")
    trade_generation = session_doc.get("trade_generation")
    sym = symbol.upper()
    accounting_hint = accounting_hint_from_values(
        long_qty=accounting_long, short_qty=accounting_short
    )

    def _hints_authority() -> dict[str, Any]:
        return update_position_authority_from_hints(
            symbol=sym,
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            accounting=accounting_hint,
            ws_position_hint=worker_position_hint,
        )

    def _finish(assessment: dict[str, Any]) -> dict[str, Any]:
        nonlocal position_authority_bundle
        if position_authority_bundle is None:
            position_authority_bundle = _hints_authority()
        assessment["position_authority"] = position_authority_bundle
        hook = execution_runtime_ports().trace_position_cancel_assessment
        if hook is not None:
            try:
                hook(
                    symbol=symbol,
                    live_setup_id=live_setup_id or None,
                    assessment=assessment,
                    inputs={
                        "accounting_long": format(accounting_long, "f"),
                        "accounting_short": format(accounting_short, "f"),
                        "sources": sources,
                        "rest_reconcile_raw": rest_reconcile_raw,
                        "worker_position_hint": worker_position_hint,
                        "fresh_positions_fn": fresh_positions_fn is not None,
                    },
                )
            except Exception:
                pass
        return assessment

    if fresh_positions_fn:
        pos = fresh_positions_fn(symbol=sym)
        if pos:
            worker_position_hint = dict(pos)
            if "long_qty" in pos:
                long_qty = _dec(pos.get("long_qty"))
            if "short_qty" in pos:
                short_qty = _dec(pos.get("short_qty"))
            src = str(pos.get("source") or "fresh_positions_fn")
            sources.append(src)

    if long_qty > 0:
        position_authority_bundle = _hints_authority()
        return _finish(
            {
                "state": CONFIRMED_LONG_ACTIVE,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
            }
        )

    if executor is not None:
        try:
            rest_reconcile_raw = executor.reconcile_positions(symbol=sym)
        except Exception as exc:
            position_authority_bundle = _hints_authority()
            return _finish(
                {
                    "state": POSITION_READ_FAILED,
                    "long_qty": long_qty,
                    "short_qty": short_qty,
                    "sources": sources,
                    "allow_hedge_open_cancel": False,
                    "cancel_block_reason": "position_reconcile_exception",
                    "error": str(exc)[:200],
                }
            )
        sources.append("rest_reconcile")
        try:
            rest_norm, position_authority_bundle = update_position_authority_from_reconcile(
                symbol=sym,
                live_setup_id=live_setup_id,
                trade_generation=trade_generation,
                reconcile=rest_reconcile_raw,
                accounting=accounting_hint,
                ws_position_hint=worker_position_hint,
            )
            _persist_rest_position_authority(
                session_doc,
                rest_norm=rest_norm,
                bundle=position_authority_bundle,
                accounting_hint=accounting_hint,
            )
        except Exception:
            position_authority_bundle = _hints_authority()
            rest_norm = {"ok": False, "reason": "authority_ingest_failed"}
        if not rest_norm.get("ok"):
            state = POSITION_UNKNOWN if mapped_opening_hedge_pending(session_doc, preview) else POSITION_READ_FAILED
            return _finish(
                {
                    "state": state,
                    "long_qty": long_qty,
                    "short_qty": short_qty,
                    "sources": sources,
                    "rest_norm_reason": rest_norm.get("reason"),
                    "allow_hedge_open_cancel": False,
                    "cancel_block_reason": "positions_snapshot_invalid",
                }
            )
        long_qty = _dec(rest_norm.get("long_qty"))
        short_qty = _dec(rest_norm.get("short_qty"))
        if long_qty > 0:
            return _finish(
                {
                    "state": CONFIRMED_LONG_ACTIVE,
                    "long_qty": long_qty,
                    "short_qty": short_qty,
                    "sources": sources,
                    "allow_hedge_open_cancel": False,
                }
            )

    pending_hedge = mapped_opening_hedge_pending(session_doc, preview)
    session_long = session_implies_confirmed_long_fill(session_doc)
    if session_long and pending_hedge:
        return _finish(
            {
                "state": POSITION_STALE,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
                "cancel_block_reason": "hedge_cancel_blocked_stale_zero_long_with_active_session",
                "session_fill_proof": True,
                "mapped_opening_hedge": True,
            }
        )

    if session_long and not pending_hedge:
        return _finish(
            {
                "state": POSITION_STALE,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
                "cancel_block_reason": "hedge_cancel_blocked_zero_long_with_confirmed_entry",
                "session_fill_proof": True,
            }
        )

    return _finish(
        {
            "state": CONFIRMED_LONG_FLAT,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "sources": sources,
            "allow_hedge_open_cancel": False,
            "cancel_block_reason": "hedge_cancel_requires_p2c_authorization",
        }
    )


def resolve_short_position_for_hedge_tick(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    accounting_long: Decimal,
    accounting_short: Decimal,
    fresh_positions_fn: SessionLongProbe | None,
    executor: Any | None,
) -> dict[str, Any]:
    """Classify short primary position for hedge worker (mirror of long resolver)."""
    try:
        require_hedge_position_confirm_ports()
    except ExecutionRuntimePortMissingError as exc:
        return {
            "state": POSITION_READ_FAILED,
            "long_qty": _dec(accounting_long),
            "short_qty": _dec(accounting_short),
            "sources": ["accounting"],
            "allow_hedge_open_cancel": False,
            "cancel_block_reason": exc.code,
            "primary_side": "short",
            "authorized_for_hedge_execution": False,
        }
    long_qty = _dec(accounting_long)
    short_qty = _dec(accounting_short)
    sources: list[str] = ["accounting"]
    rest_reconcile_raw: dict[str, Any] | None = None
    worker_position_hint: dict[str, Any] | None = None
    position_authority_bundle: dict[str, Any] | None = None
    live_setup_id = str(session_doc.get("live_setup_id") or "")
    trade_generation = session_doc.get("trade_generation")
    sym = symbol.upper()
    accounting_hint = accounting_hint_from_values(
        long_qty=accounting_long, short_qty=accounting_short
    )

    def _hints_authority() -> dict[str, Any]:
        return update_position_authority_from_hints(
            symbol=sym,
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            accounting=accounting_hint,
            ws_position_hint=worker_position_hint,
        )

    def _finish(assessment: dict[str, Any]) -> dict[str, Any]:
        nonlocal position_authority_bundle
        if position_authority_bundle is None:
            position_authority_bundle = _hints_authority()
        assessment["position_authority"] = position_authority_bundle
        assessment["primary_side"] = "short"
        assessment["authorized_for_hedge_execution"] = assessment.get("state") == CONFIRMED_SHORT_ACTIVE
        return assessment

    if fresh_positions_fn:
        pos = fresh_positions_fn(symbol=sym)
        if pos:
            worker_position_hint = dict(pos)
            if "long_qty" in pos:
                long_qty = _dec(pos.get("long_qty"))
            if "short_qty" in pos:
                short_qty = _dec(pos.get("short_qty"))
            sources.append(str(pos.get("source") or "fresh_positions_fn"))

    if short_qty > 0:
        position_authority_bundle = _hints_authority()
        return _finish(
            {
                "state": CONFIRMED_SHORT_ACTIVE,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
            }
        )

    if executor is not None:
        try:
            rest_reconcile_raw = executor.reconcile_positions(symbol=sym)
        except Exception as exc:
            position_authority_bundle = _hints_authority()
            return _finish(
                {
                    "state": POSITION_READ_FAILED,
                    "long_qty": long_qty,
                    "short_qty": short_qty,
                    "sources": sources,
                    "allow_hedge_open_cancel": False,
                    "cancel_block_reason": "position_reconcile_exception",
                    "error": str(exc)[:200],
                }
            )
        sources.append("rest_reconcile")
        try:
            rest_norm, position_authority_bundle = update_position_authority_from_reconcile(
                symbol=sym,
                live_setup_id=live_setup_id,
                trade_generation=trade_generation,
                reconcile=rest_reconcile_raw,
                accounting=accounting_hint,
                ws_position_hint=worker_position_hint,
            )
            _persist_rest_position_authority(
                session_doc,
                rest_norm=rest_norm,
                bundle=position_authority_bundle,
                accounting_hint=accounting_hint,
            )
        except Exception:
            position_authority_bundle = _hints_authority()
            rest_norm = {"ok": False, "reason": "authority_ingest_failed"}
        if not rest_norm.get("ok"):
            state = POSITION_UNKNOWN if mapped_opening_hedge_pending(session_doc, preview) else POSITION_READ_FAILED
            return _finish(
                {
                    "state": state,
                    "long_qty": long_qty,
                    "short_qty": short_qty,
                    "sources": sources,
                    "rest_norm_reason": rest_norm.get("reason"),
                    "allow_hedge_open_cancel": False,
                    "cancel_block_reason": "positions_snapshot_invalid",
                }
            )
        long_qty = _dec(rest_norm.get("long_qty"))
        short_qty = _dec(rest_norm.get("short_qty"))
        if short_qty > 0:
            return _finish(
                {
                    "state": CONFIRMED_SHORT_ACTIVE,
                    "long_qty": long_qty,
                    "short_qty": short_qty,
                    "sources": sources,
                    "allow_hedge_open_cancel": False,
                }
            )

    pending_hedge = mapped_opening_hedge_pending(session_doc, preview)
    session_short = session_implies_confirmed_short_fill(session_doc)
    if session_short and pending_hedge:
        return _finish(
            {
                "state": POSITION_STALE,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
                "cancel_block_reason": "hedge_cancel_blocked_stale_zero_short_with_active_session",
                "session_fill_proof": True,
                "mapped_opening_hedge": True,
            }
        )
    if session_short and not pending_hedge:
        return _finish(
            {
                "state": POSITION_STALE,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
                "cancel_block_reason": "hedge_cancel_blocked_zero_short_with_confirmed_entry",
                "session_fill_proof": True,
            }
        )

    return _finish(
        {
            "state": CONFIRMED_SHORT_FLAT,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "sources": sources,
            "allow_hedge_open_cancel": False,
            "cancel_block_reason": "hedge_cancel_requires_p2c_authorization",
        }
    )