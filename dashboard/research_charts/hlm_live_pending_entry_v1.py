"""Pending Limit entry session — ownership vs hedge-ready `real_session_active`."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_submit_v1 import EntrySubmitStatus, entry_allows_live_session

PENDING_ENTRY_STATUSES: frozenset[EntrySubmitStatus] = frozenset(
    {"SUBMIT_PENDING", "EXCHANGE_ACCEPTED", "UNKNOWN_RECONCILIATION_REQUIRED"}
)


def pending_entry_session_active(doc: dict[str, Any] | None) -> bool:
    if not doc or doc.get("entry_cancelled"):
        return False
    status = doc.get("entry_submit_status")
    if status not in PENDING_ENTRY_STATUSES:
        return False
    omap = doc.get("order_map") or {}
    entry = omap.get(LIVE_ENTRY_REF) or {}
    return bool(entry.get("order_id") or entry.get("order_link_id"))


def hlm_symbol_session_owned(doc: dict[str, Any] | None) -> bool:
    """HLM owns symbol coordination while pending entry or full REAL session."""
    if not doc:
        return False
    if doc.get("real_session_active"):
        return True
    return pending_entry_session_active(doc)


def limit_entry_exchange_accepted(
    *,
    entry_submit_status: EntrySubmitStatus | None,
    adopt: bool,
    entry_type: str,
    actual_exchange_writes: int,
) -> bool:
    if adopt or actual_exchange_writes <= 0:
        return False
    if str(entry_type or "").strip().lower() != "limit":
        return False
    return entry_submit_status in ("EXCHANGE_ACCEPTED", "UNKNOWN_RECONCILIATION_REQUIRED")


def reconcile_pending_entry_session(
    *,
    symbol: str,
    live_setup_id: str,
    doc: dict[str, Any],
    executor: Any,
    preview: dict[str, Any] | None = None,
    preview_root: Any = None,
    persist_preview: bool = False,
) -> dict[str, Any]:
    """Read-only exchange poll; may persist session/preview when fill promotes session."""
    from .hlm_live_order_terminal_v1 import resolve_order_terminal, _norm_status
    from .hlm_live_real_store_v1 import save_real_session
    from .hlm_live_store_v1 import save_preview
    from .hlm_exit_state_v1 import init_real_exit_state_from_preview

    sym = symbol.upper()
    out: dict[str, Any] = {
        "ok": True,
        "pending_before": pending_entry_session_active(doc),
        "actual_exchange_writes": 0,
        "promoted_to_real_session": False,
    }
    if not pending_entry_session_active(doc):
        out["skipped"] = "no_pending_entry"
        return out

    mapped = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    om = executor._om_or_load() if hasattr(executor, "_om_or_load") else executor
    terminal = resolve_order_terminal(
        om,
        symbol=sym,
        order_id=mapped.get("order_id") or None,
        order_link_id=mapped.get("order_link_id") or None,
        timeout=4.0,
        poll_sec=0.25,
    )
    out["terminal_probe"] = {
        "terminal_confirmed": terminal.get("terminal_confirmed"),
        "status": terminal.get("status"),
        "via": terminal.get("via"),
    }

    long_qty = Decimal("0")
    try:
        rec = executor.reconcile_positions(symbol=sym)
        positions = rec.get("positions")
        rows: list[dict[str, Any]] = []
        if isinstance(positions, dict) and positions.get("ok"):
            rows = list(positions.get("long") or [])
        elif isinstance(positions, list):
            rows = [r for r in positions if int(r.get("positionIdx") or 0) == 1]
        for row in rows:
            long_qty = Decimal(str(row.get("size") or row.get("qty") or "0"))
            if long_qty > 0:
                break
    except Exception as exc:
        out["position_probe_error"] = str(exc)[:120]

    new_status: EntrySubmitStatus | None = doc.get("entry_submit_status")
    if long_qty > 0:
        new_status = "ORDER_CONFIRMED"
    elif terminal.get("terminal_confirmed"):
        st = _norm_status(str(terminal.get("status") or ""))
        if st == "filled":
            new_status = "ORDER_CONFIRMED"
        elif st in ("cancelled", "deactivated", "rejected", "partiallyfilledcanceled"):
            new_status = "DEFINITIVELY_REJECTED"

    if new_status != doc.get("entry_submit_status"):
        doc["entry_submit_status"] = new_status

    entry_type = str((preview or {}).get("strategy", {}).get("entry_type") or "Limit")
    session_live = entry_allows_live_session(new_status, adopt=False, entry_type=entry_type)
    if session_live and not doc.get("real_session_active"):
        doc["real_session_active"] = True
        doc["pending_entry_session_active"] = False
        out["promoted_to_real_session"] = True
        if preview is not None:
            init_real_exit_state_from_preview(preview)
            preview["real_session_active"] = True
            if preview_root is not None and persist_preview:
                save_preview(preview, root=preview_root)
        from .hlm_live_real_worker_bridge_v1 import get_engine

        get_engine(symbol=sym, setup_id=live_setup_id)
    else:
        doc["pending_entry_session_active"] = pending_entry_session_active(doc)

    save_real_session(doc)
    out["entry_submit_status"] = new_status
    out["real_session_active"] = bool(doc.get("real_session_active"))
    out["pending_entry_session_active"] = pending_entry_session_active(doc)
    return out