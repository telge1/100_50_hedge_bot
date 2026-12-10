"""Authoritative Hedge Open fill reference for Close Rest (REST execution VWAP by order id)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_live_close_rest_gate_v1 import CLOSE_REST_HEDGE_ACTION

CONFIRMED_HEDGE_FILL_SOURCE = "rest_execution_vwap"
HEDGE_OPEN_ACTION = "hedge_open_50"


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def resolve_hedge_open_order_id(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> str:
    oid = str(lifecycle.get("hedge_order_id") or "").strip()
    if oid:
        return oid
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    for row in omap.values():
        if not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") in (HEDGE_OPEN_ACTION, "hedge_open"):
            cand = str(row.get("order_id") or "").strip()
            if cand:
                return cand
    return ""


def _executor_order_manager(executor: Any | None) -> Any | None:
    if executor is None:
        return None
    try:
        return executor._om_or_load()
    except Exception:
        return None


def _fetch_execution_rows(om: Any, *, symbol: str, order_id: str) -> list[dict[str, Any]] | None:
    sym = symbol.upper()
    rows_out: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(8):
        if hasattr(om, "fetch_execution_list_result"):
            page = om.fetch_execution_list_result(symbol=sym, limit=100, cursor=cursor)
        elif hasattr(om, "fetch_execution_list"):
            raw = om.fetch_execution_list(symbol=sym, limit=100)
            page = {"ok": True, "list": list(raw or [])}
        else:
            return None
        if not page or not page.get("ok"):
            return None
        rows_out.extend(list(page.get("list") or []))
        cursor = page.get("nextPageCursor") or page.get("cursor")
        if not cursor:
            break
    return [r for r in rows_out if str(r.get("orderId") or "") == order_id]


def vwap_price_from_executions(rows: list[dict[str, Any]]) -> Decimal | None:
    notional = Decimal("0")
    qty_sum = Decimal("0")
    for row in rows:
        if str(row.get("execType") or "").lower() in ("cancel", "bust"):
            continue
        qty = _dec(row.get("execQty") or row.get("qty"))
        if qty <= 0:
            continue
        px = _dec(row.get("execPrice") or row.get("price"))
        if px <= 0:
            continue
        notional += px * qty
        qty_sum += qty
    if qty_sum <= 0:
        return None
    return notional / qty_sum


def fetch_hedge_open_fill_vwap_from_rest(
    executor: Any | None,
    *,
    symbol: str,
    hedge_order_id: str,
) -> dict[str, Any]:
    oid = str(hedge_order_id or "").strip()
    if not oid:
        return {"ok": False, "error": "missing_hedge_order_id"}
    om = _executor_order_manager(executor)
    if om is None:
        return {"ok": False, "error": "execution_list_unavailable"}
    rows = _fetch_execution_rows(om, symbol=symbol, order_id=oid)
    if rows is None:
        return {"ok": False, "error": "hedge_open_execution_list_failed"}
    vwap = vwap_price_from_executions(rows)
    if vwap is None or vwap <= 0:
        return {"ok": False, "error": "hedge_open_execution_fill_unavailable", "execution_rows": len(rows)}
    return {
        "ok": True,
        "price": vwap,
        "hedge_order_id": oid,
        "execution_rows": len(rows),
        "source": CONFIRMED_HEDGE_FILL_SOURCE,
    }


def try_persist_confirmed_hedge_open_fill_vwap(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    executor: Any | None,
    symbol: str,
    persist: bool = True,
) -> dict[str, Any]:
    """Resolve VWAP for hedge open order; persist once per order id (no short_avg fallback)."""
    oid = resolve_hedge_open_order_id(session_doc=session_doc, lifecycle=lifecycle)
    existing_px = lifecycle.get("confirmed_hedge_entry_price")
    existing_oid = str(lifecycle.get("confirmed_hedge_entry_order_id") or "")
    existing_src = str(lifecycle.get("confirmed_hedge_entry_price_source") or "")
    if (
        existing_px
        and existing_oid
        and oid
        and existing_oid == oid
        and existing_src == CONFIRMED_HEDGE_FILL_SOURCE
    ):
        try:
            return {
                "ok": True,
                "price": Decimal(str(existing_px)),
                "hedge_order_id": oid,
                "source": "lifecycle_cache",
                "skipped_fetch": True,
            }
        except Exception:
            pass

    rest = fetch_hedge_open_fill_vwap_from_rest(executor, symbol=symbol, hedge_order_id=oid)
    if not rest.get("ok"):
        return rest

    price = rest["price"]
    if persist:
        lifecycle["confirmed_hedge_entry_price"] = format(price, "f")
        lifecycle["confirmed_hedge_entry_order_id"] = oid
        lifecycle["confirmed_hedge_entry_price_source"] = CONFIRMED_HEDGE_FILL_SOURCE
    return {**rest, "persisted": persist}


def resolve_confirmed_hedge_fill_for_close_rest(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    executor: Any | None,
    symbol: str,
) -> dict[str, Any]:
    out = try_persist_confirmed_hedge_open_fill_vwap(
        session_doc=session_doc,
        lifecycle=lifecycle,
        executor=executor,
        symbol=symbol,
        persist=True,
    )
    if out.get("ok"):
        return out
    return {
        **out,
        "blocker": True,
        "reason": out.get("error") or "missing_confirmed_hedge_fill",
        "hedge_action_hint": CLOSE_REST_HEDGE_ACTION,
    }