"""State-aware entry START deduplication and failed-submit mapping lifecycle."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_submit_v1 import EntrySubmitStatus
from .hlm_live_pending_entry_v1 import pending_entry_session_active

_FLAT_RECONCILE_STATUS = "ENTRY_POSITION_FLAT_RECONCILED"
from .hlm_order_ownership_v1 import filter_setup_orders, order_belongs_to_setup

LOCAL_FAILED_STATUSES: frozenset[EntrySubmitStatus] = frozenset({"DEFINITIVELY_REJECTED"})


def _entry_row(session: dict[str, Any] | None) -> dict[str, Any]:
    if not session:
        return {}
    return dict((session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})


def _oid(link_row: dict[str, Any]) -> str:
    return str(link_row.get("order_id") or "").strip()


def _link(link_row: dict[str, Any]) -> str:
    return str(link_row.get("order_link_id") or "").strip()


def matching_setup_open_orders(
    open_orders: list[dict[str, Any]] | None,
    *,
    setup_id: str,
    entry_row: dict[str, Any],
) -> list[dict[str, Any]]:
    all_rows = list(open_orders or [])
    oid = _oid(entry_row)
    link = _link(entry_row)
    out: list[dict[str, Any]] = []
    for row in all_rows:
        if oid and str(row.get("orderId") or "") == oid:
            out.append(row)
            continue
        if link and str(row.get("orderLinkId") or "") == link:
            out.append(row)
    if out:
        return out
    rows = filter_setup_orders(all_rows, setup_id.replace("-live", ""))
    for row in rows:
        if link and order_belongs_to_setup(str(row.get("orderLinkId") or ""), setup_id):
            if resolve_tag_matches_entry(link, row.get("orderLinkId")):
                out.append(row)
    return out


def resolve_tag_matches_entry(entry_link: str, candidate_link: Any) -> bool:
    return bool(entry_link) and str(candidate_link or "").strip() == entry_link


def is_orphan_local_entry_mapping(session: dict[str, Any] | None) -> bool:
    """Local mapping with no exchange-backed entry ownership."""
    if not session or session.get("entry_cancelled"):
        return False
    if pending_entry_session_active(session) or session.get("real_session_active"):
        return False
    row = _entry_row(session)
    if not row:
        return False
    status = session.get("entry_submit_status")
    writes = int(session.get("last_entry_actual_exchange_writes") or 0)
    if status in LOCAL_FAILED_STATUSES and writes <= 0 and not _oid(row):
        return True
    if not status and not _oid(row) and writes <= 0:
        return True
    return False


def prune_failed_entry_mapping(order_map: dict[str, Any], *, entry_submit_status: str | None, writes: int) -> bool:
    """Remove live-entry mapping after definitively local failed submit."""
    if LIVE_ENTRY_REF not in order_map:
        return False
    if writes > 0:
        return False
    if entry_submit_status in LOCAL_FAILED_STATUSES:
        order_map.pop(LIVE_ENTRY_REF, None)
        return True
    if entry_submit_status not in ("EXCHANGE_ACCEPTED", "ORDER_CONFIRMED", "UNKNOWN_RECONCILIATION_REQUIRED"):
        row = order_map.get(LIVE_ENTRY_REF) or {}
        if not _oid(row):
            order_map.pop(LIVE_ENTRY_REF, None)
            return True
    return False


def assess_entry_start_dedup(
    session: dict[str, Any] | None,
    *,
    setup_id: str,
    open_orders: list[dict[str, Any]] | None,
    long_qty: Decimal | int | float = 0,
) -> dict[str, Any]:
    """
    Decide whether START must block before exchange submit.
    Returns blocked payload or {"blocked": False, "prune_orphan_mapping": bool}.
    """
    sym_block = {
        "blocked": True,
        "ok": False,
        "actual_exchange_writes": 0,
    }
    if not session:
        return {"blocked": False, "prune_orphan_mapping": False}

    if session.get("real_session_active"):
        return {
            **sym_block,
            "reason": "real_session_already_active",
            "execution_stage": "session_dedup",
        }

    if pending_entry_session_active(session):
        return {
            **sym_block,
            "reason": "pending_entry_session_active",
            "execution_stage": "session_dedup",
            "entry_submit_status": session.get("entry_submit_status"),
        }

    if session.get("entry_submit_inflight"):
        return {
            **sym_block,
            "reason": "entry_submit_inflight",
            "execution_stage": "session_dedup",
        }

    if str(session.get("entry_submit_status") or "") == _FLAT_RECONCILE_STATUS:
        row_flat = _entry_row(session)
        return {
            "blocked": False,
            "prune_orphan_mapping": bool(row_flat),
            "flat_reconciled_new_trade": True,
        }

    from .hlm_flat_accounting_recovery_v1 import FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS

    if str(session.get("entry_submit_status") or "") == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS:
        blocked = {
            **sym_block,
            "reason": "accounting_recovery_pending",
            "execution_stage": "session_dedup",
            "entry_submit_status": FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
            "accounting_recovery_pending": session.get("accounting_recovery_pending"),
        }
        try:
            from .hlm_execution_trace_obs_v1 import emit_flat_accounting_lifecycle

            emit_flat_accounting_lifecycle(
                phase="start_blocked",
                symbol=str(session.get("symbol") or "") or None,
                live_setup_id=str(session.get("live_setup_id") or "") or None,
                payload={
                    "reason": "accounting_recovery_pending",
                    "trade_generation": session.get("trade_generation"),
                    "order_map_retained": bool(session.get("order_map")),
                },
            )
        except Exception:
            pass
        return blocked

    row = _entry_row(session)
    if not row or session.get("entry_cancelled"):
        return {"blocked": False, "prune_orphan_mapping": False}

    status = session.get("entry_submit_status")
    writes = int(session.get("last_entry_actual_exchange_writes") or 0)
    open_match = matching_setup_open_orders(open_orders, setup_id=setup_id, entry_row=row)

    if open_match:
        return {
            **sym_block,
            "reason": "exchange_entry_order_open",
            "execution_stage": "session_dedup",
            "open_order_count": len(open_match),
            "entry_submit_status": status,
        }

    if status == "UNKNOWN_RECONCILIATION_REQUIRED":
        return {
            **sym_block,
            "reason": "entry_reconciliation_required",
            "execution_stage": "session_dedup",
            "entry_submit_status": status,
        }

    if _oid(row) and status not in LOCAL_FAILED_STATUSES and not pending_entry_session_active(session):
        if status not in ("ORDER_CONFIRMED",) and writes > 0:
            return {
                **sym_block,
                "reason": "entry_reconciliation_required",
                "execution_stage": "session_dedup",
                "entry_submit_status": status,
            }

    if writes > 0 and status not in ("ORDER_CONFIRMED", "EXCHANGE_ACCEPTED") and status not in LOCAL_FAILED_STATUSES:
        return {
            **sym_block,
            "reason": "entry_reconciliation_required",
            "execution_stage": "session_dedup",
            "entry_submit_status": status,
        }

    try:
        lq = Decimal(str(long_qty or "0"))
    except Exception:
        lq = Decimal("0")
    if lq > 0 and status not in ("ORDER_CONFIRMED",) and writes <= 0:
        return {
            **sym_block,
            "reason": "entry_reconciliation_required",
            "execution_stage": "session_dedup",
            "entry_submit_status": status,
        }

    if is_orphan_local_entry_mapping(session):
        return {
            "blocked": False,
            "prune_orphan_mapping": True,
            "recovered_orphan": True,
        }

    if row and not session.get("entry_cancelled"):
        if status in ("EXCHANGE_ACCEPTED",) or (_oid(row) and status not in LOCAL_FAILED_STATUSES):
            if status != "ORDER_CONFIRMED" or _oid(row):
                return {
                    **sym_block,
                    "reason": "entry_order_already_mapped",
                    "execution_stage": "session_dedup",
                    "entry_submit_status": status,
                }

    return {"blocked": False, "prune_orphan_mapping": False}


def start_block_audit_payload(block: dict[str, Any]) -> dict[str, Any]:
    return {
        "reason": block.get("reason"),
        "execution_stage": block.get("execution_stage", "session_dedup"),
        "actual_exchange_writes": int(block.get("actual_exchange_writes") or 0),
        "entry_submit_status": block.get("entry_submit_status"),
        "open_order_count": block.get("open_order_count"),
    }