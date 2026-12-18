"""Bybit retCode 110072 — reconcile duplicate orderLinkId before DL-008 / identity bump."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_order_terminal_v1 import TERMINAL_STATUSES, _norm_status

_TERMINAL = {s.lower() for s in TERMINAL_STATUSES}


def _dec(val: Any) -> Decimal:
    try:
        return Decimal(str(val or "0"))
    except Exception:
        return Decimal("0")


def _row_link(row: dict[str, Any]) -> str:
    return str(row.get("orderLinkId") or row.get("order_link_id") or "").strip()


def _row_side(row: dict[str, Any]) -> str:
    return str(row.get("side") or "").strip().lower()


def _row_qty(row: dict[str, Any]) -> Decimal:
    for key in ("qty", "orderQty", "leavesQty", "cumExecQty"):
        if row.get(key) not in (None, ""):
            return _dec(row.get(key))
    return Decimal("0")


def _request_matches_row(request_body: dict[str, Any], row: dict[str, Any]) -> bool:
    if _row_side(row) != str(request_body.get("side") or "").strip().lower():
        return False
    rq = _dec(request_body.get("qty"))
    if rq > 0 and _row_qty(row) > 0 and rq != _row_qty(row):
        # conditional may differ leaves vs original qty — allow within step if close
        if abs(rq - _row_qty(row)) > Decimal("0.0001"):
            return False
    r_trig = request_body.get("triggerPrice")
    row_trig = row.get("triggerPrice") or row.get("trigger_price")
    if r_trig not in (None, "") and row_trig not in (None, ""):
        if format(_dec(r_trig), "f") != format(_dec(row_trig), "f"):
            return False
    return True


def _fetch_history_row(executor: Any, *, symbol: str, order_link_id: str) -> dict[str, Any] | None:
    try:
        om = executor._om_or_load()
        rows = list(
            om.fetch_order_history(
                symbol.upper(),
                category="linear",
                order_link_id=order_link_id,
                limit=5,
            )
            or []
        )
    except Exception:
        rows = []
    for row in rows:
        info = row.get("info") if isinstance(row, dict) and row.get("info") else row
        if isinstance(info, dict):
            return info
    return None


def recover_duplicate_order_link_create(
    executor: Any,
    *,
    prep: dict[str, Any],
    symbol: str,
    request_body: dict[str, Any],
    order_link_id: str,
) -> dict[str, Any]:
    link = str(order_link_id or prep.get("order_link_id") or "").strip()
    if not link:
        return {"ok": False, "reason": "missing_order_link_id"}
    open_rows: list[dict[str, Any]] = []
    try:
        om = executor._om_or_load()
        open_rows = list(om.fetch_open_orders(symbol.upper(), category="linear") or [])
    except Exception:
        open_rows = []
    active_match = None
    for row in open_rows:
        if _row_link(row) != link:
            continue
        st = _norm_status(row.get("orderStatus") or row.get("status"))
        if st.lower() in _TERMINAL:
            continue
        if _request_matches_row(request_body, row):
            active_match = row
            break
    if active_match:
        oid = str(active_match.get("orderId") or active_match.get("order_id") or "")
        return {
            "ok": True,
            "recovered": "active_open_order",
            "order_id": oid,
            "order_link_id": link,
            "confirm": {
                "ok": True,
                "conditional_confirmed": True,
                "status": _norm_status(active_match.get("orderStatus") or active_match.get("status")),
                "order_id": oid,
                "order_link_id": link,
                "via": "duplicate_link_open_reconcile",
            },
            "actual_exchange_writes": 0,
            "duplicate_recovery": True,
        }
    hist = _fetch_history_row(executor, symbol=symbol, order_link_id=link)
    if hist:
        st = _norm_status(hist.get("orderStatus") or hist.get("status"))
        if st.lower() in _TERMINAL:
            return {
                "ok": False,
                "recoverable_bump_generation": True,
                "reason": "historical_terminal_link_collision",
                "historical_status": st,
                "order_link_id": link,
                "duplicate_recovery": True,
            }
        if st.lower() not in _TERMINAL and _request_matches_row(request_body, hist):
            oid = str(hist.get("orderId") or hist.get("order_id") or "")
            return {
                "ok": True,
                "recovered": "history_non_terminal",
                "order_id": oid,
                "order_link_id": link,
                "confirm": {
                    "ok": True,
                    "conditional_confirmed": True,
                    "status": st,
                    "order_id": oid,
                    "order_link_id": link,
                    "via": "duplicate_link_history_reconcile",
                },
                "actual_exchange_writes": 0,
                "duplicate_recovery": True,
            }
    return {
        "ok": False,
        "reason": "duplicate_link_unresolved",
        "order_link_id": link,
        "duplicate_recovery": True,
        "exchange_status_unknown": True,
    }