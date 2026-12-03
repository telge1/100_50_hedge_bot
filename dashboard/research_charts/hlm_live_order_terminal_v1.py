"""Order terminal resolution — REST open book + history; ACK ≠ terminal."""

from __future__ import annotations

import time
from typing import Any

TERMINAL_STATUSES = frozenset(
    {
        "filled",
        "cancelled",
        "deactivated",
        "rejected",
        "partiallyfilledcanceled",
    }
)
OPEN_STATUSES = frozenset({"new", "untriggered", "active", "created", "partiallyfilled"})


def _norm_status(raw: str | None) -> str:
    return (raw or "").strip().lower().replace(" ", "")


def _parse_hist_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "order_id": str(row.get("orderId") or ""),
        "order_link_id": row.get("orderLinkId"),
        "order_status": str(row.get("orderStatus") or ""),
        "cum_exec_qty": row.get("cumExecQty"),
        "leaves_qty": row.get("leavesQty"),
        "raw": row,
    }


def resolve_order_terminal(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
    timeout: float = 12.0,
    poll_sec: float = 0.35,
) -> dict[str, Any]:
    """Poll until terminal status or timeout. Missing from open book alone is not cancel proof."""
    sym = symbol.upper()
    oid = str(order_id or "").strip() or None
    link = str(order_link_id or "").strip() or None
    if not oid and not link:
        return {"ok": False, "terminal_confirmed": False, "reason": "no_order_ref", "status": "Unknown"}

    deadline = time.time() + timeout
    last_seen_open: dict[str, Any] | None = None
    with_ctx = False
    try:
        from . import hlm_dev_runtime_v1 as hlm_dev

        with_ctx = True
        with hlm_dev.canonical_research_import_scope():
            from research.manual_long_box_live_sync_v1.order_settings.reconcile import find_limit_order
    except Exception:
        find_limit_order = None  # type: ignore[assignment]

    while time.time() < deadline:
        open_row = None
        if find_limit_order is not None:
            try:
                found = find_limit_order(
                    order_manager,
                    sym,
                    order_id=oid,
                    order_link_id=link,
                    timeout=2.0,
                )
                if found is not None:
                    open_row = {
                        "order_id": found.order_id,
                        "order_status": found.order_status,
                        "cum_exec_qty": found.cum_exec_qty,
                        "leaves_qty": found.leaves_qty,
                        "source": "open_orders",
                    }
            except Exception:
                open_row = None

        if open_row:
            st = _norm_status(open_row.get("order_status"))
            last_seen_open = open_row
            if st in TERMINAL_STATUSES:
                return _terminal_out(open_row, st, confirmed=True, via="open_orders")
            if st in OPEN_STATUSES:
                time.sleep(poll_sec)
                continue

        hist_rows: list[dict[str, Any]] = []
        try:
            hist_rows = list(
                order_manager.fetch_order_history(
                    sym,
                    category="linear",
                    order_id=oid,
                    order_link_id=link if not oid else None,
                    limit=5,
                )
                or []
            )
        except Exception:
            hist_rows = []

        if hist_rows:
            parsed = _parse_hist_row(hist_rows[0])
            st = _norm_status(parsed.get("order_status"))
            if st in TERMINAL_STATUSES:
                return _terminal_out(parsed, st, confirmed=True, via="order_history")
            if st in OPEN_STATUSES:
                time.sleep(poll_sec)
                continue

        if open_row is None and not hist_rows:
            time.sleep(poll_sec)
            continue

        time.sleep(poll_sec)

    if last_seen_open:
        return {
            "ok": False,
            "terminal_confirmed": False,
            "status": "StillOpen",
            "reason": "timeout_still_on_book",
            "order_status": last_seen_open.get("order_status"),
            "last_open": last_seen_open,
        }
    return {
        "ok": False,
        "terminal_confirmed": False,
        "status": "Ambiguous",
        "reason": "timeout_no_terminal_proof",
        "note": "order absent from open book is not sufficient cancel proof without history",
    }


def _terminal_out(row: dict[str, Any], st: str, *, confirmed: bool, via: str) -> dict[str, Any]:
    cum = row.get("cum_exec_qty")
    try:
        cum_f = float(cum) if cum not in (None, "") else 0.0
    except (TypeError, ValueError):
        cum_f = 0.0
    filled = st == "filled" or (st == "partiallyfilledcanceled" and cum_f > 0) or (
        st in OPEN_STATUSES and cum_f > 0
    )
    partial = st in ("partiallyfilled", "partiallyfilledcanceled") and cum_f > 0
    cancelled = st in ("cancelled", "deactivated", "rejected", "partiallyfilledcanceled") and not (
        st == "filled"
    )
    return {
        "ok": True,
        "terminal_confirmed": confirmed,
        "status": row.get("order_status") or st,
        "normalized_status": st,
        "via": via,
        "order_id": row.get("order_id"),
        "cum_exec_qty": cum,
        "filled_during_wait": filled and st == "filled",
        "partial_fill": partial,
        "cancelled": cancelled and not (st == "filled"),
        "row": row,
    }