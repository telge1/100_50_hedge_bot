"""Confirm long position before P1HF-H cancel-on-flat (avoid false hedge cancels)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

from .hlm_hedge_open_cancel_v1 import OPENING_HEDGE_ACTIONS, plan_open_hedge_cancels
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

CONFIRMED_LONG_ACTIVE = "CONFIRMED_LONG_ACTIVE"
CONFIRMED_LONG_FLAT = "CONFIRMED_LONG_FLAT"
POSITION_UNKNOWN = "POSITION_UNKNOWN"
POSITION_STALE = "POSITION_STALE"
POSITION_READ_FAILED = "POSITION_READ_FAILED"

FLAT_RECONCILE_STATUS = "ENTRY_POSITION_FLAT_RECONCILED"

SessionLongProbe = Callable[..., dict[str, Any] | None]

_OPENING_HEDGE_STATES = frozenset(
    {
        "HEDGE_PENDING_TRIGGER",
        "HEDGE_PREPARED",
        "HEDGE_SUBMITTED",
        "HEDGE_SUBMITTING",
        "HEDGE_PARTIALLY_FILLED",
    }
)


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def session_implies_confirmed_long_fill(session_doc: dict[str, Any]) -> bool:
    """Disk session still reflects an active REAL entry fill (not flat-reconciled)."""
    status = str(session_doc.get("entry_submit_status") or "")
    if status == FLAT_RECONCILE_STATUS:
        return False
    if str(session_doc.get("entry_terminal_outcome") or "") == "position_flat_externally":
        return False
    if status == "ORDER_CONFIRMED":
        return True
    if session_doc.get("real_session_active") and status in (
        "EXCHANGE_ACCEPTED",
        "UNKNOWN_RECONCILIATION_REQUIRED",
    ):
        return bool((session_doc.get("order_map") or {}).get(LIVE_ENTRY_REF))
    return False


def entry_flat_reconciled_for_hedge_cancel(session_doc: dict[str, Any]) -> bool:
    """Exchange-confirmed flat lifecycle — only path that may cancel mapped hedge on zero long."""
    return str(session_doc.get("entry_submit_status") or "") == FLAT_RECONCILE_STATUS


def recent_confirmed_long_fill_evidence(session_doc: dict[str, Any]) -> bool:
    """Fill proof beyond live session flags (hedge lifecycle / confirmed entry)."""
    if session_implies_confirmed_long_fill(session_doc):
        return True
    if str(session_doc.get("entry_submit_status") or "") != "ORDER_CONFIRMED":
        return False
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    hedge_state = str(lc.get("hedge_state") or "")
    return bool(lc.get("hedge_order_id") and hedge_state in _OPENING_HEDGE_STATES)


def mapped_opening_hedge_pending(session_doc: dict[str, Any], preview: dict[str, Any] | None) -> bool:
    plan = plan_open_hedge_cancels(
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
    acct_long = _dec(accounting_long)
    acct_short = _dec(accounting_short)
    long_qty = acct_long
    short_qty = acct_short
    ws_long: Decimal | None = None
    ws_fresh: bool | None = None
    rest_long: Decimal | None = None
    sources: list[str] = ["accounting"]
    rest_norm: dict[str, Any] | None = None

    if fresh_positions_fn:
        pos = fresh_positions_fn(symbol=symbol.upper())
        if pos:
            ws_long = _dec(pos.get("long_qty", long_qty))
            ws_fresh = bool(pos.get("fresh", True))
            long_qty = ws_long
            short_qty = _dec(pos.get("short_qty", short_qty))
            src = str(pos.get("source") or "fresh_positions_fn")
            sources.append(src)

    base = {
        "accounting_long_qty": acct_long,
        "ws_long_qty": ws_long,
        "ws_long_fresh": ws_fresh,
        "rest_long_qty": rest_long,
    }

    if long_qty > 0:
        return {
            **base,
            "state": CONFIRMED_LONG_ACTIVE,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "sources": sources,
            "allow_hedge_open_cancel": False,
        }

    if executor is not None:
        try:
            rec = executor.reconcile_positions(symbol=symbol.upper())
        except Exception as exc:
            return {
                **base,
                "state": POSITION_READ_FAILED,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
                "cancel_block_reason": "position_reconcile_exception",
                "error": str(exc)[:200],
            }
        from .hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle

        rest_norm = normalize_reconcile_positions_bundle(rec, symbol=symbol)
        sources.append("rest_reconcile")
        if not rest_norm.get("ok"):
            state = POSITION_UNKNOWN if mapped_opening_hedge_pending(session_doc, preview) else POSITION_READ_FAILED
            return {
                **base,
                "state": state,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "rest_norm_reason": rest_norm.get("reason"),
                "allow_hedge_open_cancel": False,
                "cancel_block_reason": "positions_snapshot_invalid",
            }
        rest_long = _dec(rest_norm.get("long_qty"))
        base["rest_long_qty"] = rest_long
        if ws_long is not None and ws_long > 0 and rest_long <= 0:
            return {
                **base,
                "state": POSITION_STALE,
                "long_qty": ws_long,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
                "cancel_block_reason": "hedge_cancel_blocked_conflicting_position_reads",
            }
        long_qty = rest_long
        short_qty = _dec(rest_norm.get("short_qty"))
        if long_qty > 0:
            return {
                **base,
                "state": CONFIRMED_LONG_ACTIVE,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
            }

    pending_hedge = mapped_opening_hedge_pending(session_doc, preview)
    flat_proof = entry_flat_reconciled_for_hedge_cancel(session_doc)
    fill_proof = recent_confirmed_long_fill_evidence(session_doc)

    if pending_hedge:
        if flat_proof:
            return {
                **base,
                "state": CONFIRMED_LONG_FLAT,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": True,
                "mapped_opening_hedge": True,
                "session_flat_reconciled": True,
            }
        if fill_proof:
            return {
                **base,
                "state": POSITION_STALE,
                "long_qty": long_qty,
                "short_qty": short_qty,
                "sources": sources,
                "allow_hedge_open_cancel": False,
                "cancel_block_reason": "hedge_cancel_blocked_stale_zero_long_with_active_session",
                "session_fill_proof": True,
                "mapped_opening_hedge": True,
            }
        return {
            **base,
            "state": POSITION_UNKNOWN,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "sources": sources,
            "allow_hedge_open_cancel": False,
            "cancel_block_reason": "hedge_cancel_blocked_mapped_hedge_without_confirmed_flat",
            "mapped_opening_hedge": True,
        }

    if fill_proof:
        return {
            **base,
            "state": POSITION_STALE,
            "long_qty": long_qty,
            "short_qty": short_qty,
            "sources": sources,
            "allow_hedge_open_cancel": False,
            "cancel_block_reason": "hedge_cancel_blocked_zero_long_with_confirmed_entry",
            "session_fill_proof": True,
        }

    return {
        **base,
        "state": CONFIRMED_LONG_FLAT,
        "long_qty": long_qty,
        "short_qty": short_qty,
        "sources": sources,
        "allow_hedge_open_cancel": True,
    }