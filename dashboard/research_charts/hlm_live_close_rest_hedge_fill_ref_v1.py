"""Authoritative Hedge Open fill reference for Close Rest (REST execution VWAP by order id)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_hedge_lifecycle_v1 import HEDGE_FILLED
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_HEDGE_ACTION

CONFIRMED_HEDGE_FILL_SOURCE = "rest_execution_vwap"
HEDGE_OPEN_ACTION = "hedge_open_50"
_MAX_EXEC_PAGES = 8
_EXEC_PAGE_LIMIT = 100

_LIFECYCLE_CONFIRMED_KEYS = (
    "confirmed_hedge_entry_price",
    "confirmed_hedge_entry_order_id",
    "confirmed_hedge_entry_price_source",
    "confirmed_hedge_entry_trade_generation",
    "confirmed_hedge_entry_live_setup_id",
    "confirmed_hedge_entry_exec_qty",
    "confirmed_hedge_entry_final",
)


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def _trace(
    event_type: str,
    payload: dict[str, Any],
    *,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    trade_generation: int | None = None,
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        stage = "bybit_rest" if "rest" in event_type or "execution" in event_type else "worker"
        trace_emit(
            stage=stage,
            event_type=event_type,
            payload=payload,
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
        )
    except Exception:
        pass


def _session_trade_generation(session_doc: dict[str, Any]) -> int | None:
    raw = session_doc.get("trade_generation")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _session_live_setup_id(session_doc: dict[str, Any]) -> str:
    return str(session_doc.get("live_setup_id") or "").strip()


def clear_confirmed_hedge_entry_reference(lifecycle: dict[str, Any]) -> bool:
    """Remove persisted VWAP bindings (idempotent)."""
    cleared = False
    for key in _LIFECYCLE_CONFIRMED_KEYS:
        if key in lifecycle:
            lifecycle.pop(key, None)
            cleared = True
    return cleared


def invalidate_confirmed_hedge_fill_if_cycle_changed(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> dict[str, Any]:
    """Drop stale hedge-fill reference when session/cycle/order binding no longer matches."""
    oid = resolve_hedge_open_order_id(session_doc=session_doc, lifecycle=lifecycle)
    bound_oid = str(lifecycle.get("confirmed_hedge_entry_order_id") or "")
    tg = _session_trade_generation(session_doc)
    bound_tg = lifecycle.get("confirmed_hedge_entry_trade_generation")
    sid = _session_live_setup_id(session_doc)
    bound_sid = str(lifecycle.get("confirmed_hedge_entry_live_setup_id") or "")

    reasons: list[str] = []
    if bound_oid and oid and bound_oid != oid:
        reasons.append("hedge_order_id_changed")
    if bound_oid and not oid:
        reasons.append("hedge_order_id_cleared")
    if bound_tg is not None and tg is not None and int(bound_tg) != int(tg):
        reasons.append("trade_generation_changed")
    if bound_sid and sid and bound_sid != sid:
        reasons.append("live_setup_id_changed")

    if not reasons:
        return {"invalidated": False}

    clear_confirmed_hedge_entry_reference(lifecycle)
    sym = str(session_doc.get("symbol") or "")
    _trace(
        "hedge_fill_ref_cycle_reset",
        {
            "reasons": reasons,
            "previous_order_id": bound_oid or None,
            "current_order_id": oid or None,
            "previous_trade_generation": bound_tg,
            "current_trade_generation": tg,
            "previous_live_setup_id": bound_sid or None,
            "current_live_setup_id": sid or None,
        },
        symbol=sym or None,
        live_setup_id=sid or None,
        trade_generation=tg,
    )
    return {"invalidated": True, "reasons": reasons}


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


def dedupe_execution_rows(
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    order_id: str,
) -> tuple[list[dict[str, Any]], int]:
    """Filter by symbol/order id; dedupe by execId."""
    sym = symbol.upper()
    oid = str(order_id or "").strip()
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    suppressed = 0
    for row in rows:
        row_sym = str(row.get("symbol") or sym).upper()
        row_oid = str(row.get("orderId") or "")
        if row_sym != sym:
            continue
        if oid and row_oid != oid:
            continue
        eid = str(row.get("execId") or row.get("exec_id") or "").strip()
        if eid:
            if eid in seen:
                suppressed += 1
                continue
            seen.add(eid)
        out.append(row)
    if suppressed:
        _trace(
            "hedge_fill_ref_duplicate_exec_suppressed",
            {"suppressed_count": suppressed, "order_id": oid, "symbol": sym},
            symbol=sym,
        )
    return out, suppressed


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


def execution_qty_sum(rows: list[dict[str, Any]]) -> Decimal:
    total = Decimal("0")
    for row in rows:
        if str(row.get("execType") or "").lower() in ("cancel", "bust"):
            continue
        qty = _dec(row.get("execQty") or row.get("qty"))
        if qty > 0:
            total += qty
    return total


def expected_hedge_open_executed_qty(lifecycle: dict[str, Any]) -> Decimal | None:
    target = _dec(lifecycle.get("hedge_target_qty"))
    cum = _dec(lifecycle.get("hedge_cum_filled_qty"))
    if target > 0:
        return target
    if cum > 0:
        return cum
    return None


def _fetch_execution_pages_for_order(
    om: Any,
    *,
    symbol: str,
    order_id: str,
) -> dict[str, Any]:
    sym = symbol.upper()
    oid = str(order_id or "").strip()
    rows_out: list[dict[str, Any]] = []
    cursor: str | None = None
    pages = 0
    incomplete = False
    kw_base: dict[str, Any] = {"symbol": sym, "limit": _EXEC_PAGE_LIMIT, "order_id": oid}

    for _ in range(_MAX_EXEC_PAGES):
        pages += 1
        page = None
        if hasattr(om, "fetch_execution_list_result"):
            page = om.fetch_execution_list_result(**kw_base, cursor=cursor)
        elif hasattr(om, "fetch_execution_list"):
            raw = om.fetch_execution_list(symbol=sym, limit=_EXEC_PAGE_LIMIT, order_id=oid, cursor=cursor)
            page = {"ok": True, "list": list(raw or [])}
        else:
            return {"ok": False, "error": "execution_list_unavailable"}
        if not page or not page.get("ok"):
            return {"ok": False, "error": "hedge_open_execution_list_failed", "pages_fetched": pages}
        rows_out.extend(list(page.get("list") or []))
        cursor = page.get("nextPageCursor") or page.get("cursor")
        if not cursor:
            break
    if cursor:
        incomplete = True

    deduped, dupes = dedupe_execution_rows(rows_out, symbol=sym, order_id=oid)
    return {
        "ok": True,
        "rows": deduped,
        "raw_row_count": len(rows_out),
        "duplicate_suppressed": dupes,
        "pages_fetched": pages,
        "pagination_incomplete": incomplete,
    }


def _order_fully_filled_on_exchange(om: Any, *, symbol: str, order_id: str) -> dict[str, Any]:
    if not hasattr(om, "fetch_order_history"):
        return {"ok": False, "skipped": True}
    hist = om.fetch_order_history(symbol=symbol.upper(), order_id=order_id, limit=5)
    if not hist:
        return {"ok": False, "error": "hedge_open_order_history_unavailable"}
    row = hist[0] if isinstance(hist[0], dict) else {}
    status = str(row.get("orderStatus") or row.get("status") or "").lower()
    cum = _dec(row.get("cumExecQty") or row.get("cum_exec_qty"))
    order_qty = _dec(row.get("qty") or row.get("orderQty"))
    if status not in ("filled",):
        return {
            "ok": False,
            "error": "hedge_open_order_not_fully_filled",
            "order_status": status,
            "cum_exec_qty": format(cum, "f"),
        }
    return {
        "ok": True,
        "cum_exec_qty": cum,
        "order_qty": order_qty,
        "order_status": status,
    }


def fetch_hedge_open_fill_vwap_from_rest(
    executor: Any | None,
    *,
    symbol: str,
    hedge_order_id: str,
    lifecycle: dict[str, Any] | None = None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    oid = str(hedge_order_id or "").strip()
    sym = symbol.upper()
    if not oid:
        return {"ok": False, "error": "missing_hedge_order_id"}
    lc = lifecycle or {}
    sess = session_doc or {}

    if str(lc.get("hedge_state") or "") != HEDGE_FILLED:
        return {"ok": False, "error": "hedge_open_not_fully_filled_state"}

    om = _executor_order_manager(executor)
    if om is None:
        return {"ok": False, "error": "execution_list_unavailable"}

    expected = expected_hedge_open_executed_qty(lc)
    if expected is None or expected <= 0:
        return {"ok": False, "error": "hedge_open_expected_qty_unknown"}

    page = _fetch_execution_pages_for_order(om, symbol=sym, order_id=oid)
    if not page.get("ok"):
        return page

    _trace(
        "hedge_fill_ref_rest_acquisition",
        {
            "order_id": oid,
            "pages_fetched": page.get("pages_fetched"),
            "execution_rows": len(page.get("rows") or []),
            "raw_row_count": page.get("raw_row_count"),
            "duplicate_suppressed": page.get("duplicate_suppressed"),
            "pagination_incomplete": page.get("pagination_incomplete"),
        },
        symbol=sym,
        live_setup_id=_session_live_setup_id(sess) or None,
        trade_generation=_session_trade_generation(sess),
    )

    if page.get("pagination_incomplete"):
        return {
            "ok": False,
            "error": "hedge_open_execution_history_incomplete",
            "pages_fetched": page.get("pages_fetched"),
        }

    rows = list(page.get("rows") or [])
    exec_qty = execution_qty_sum(rows)
    if exec_qty <= 0:
        return {"ok": False, "error": "hedge_open_execution_fill_unavailable", "execution_rows": 0}

    if exec_qty != expected:
        _trace(
            "hedge_fill_ref_incomplete_execution_qty",
            {
                "order_id": oid,
                "execution_qty": format(exec_qty, "f"),
                "expected_qty": format(expected, "f"),
            },
            symbol=sym,
            live_setup_id=_session_live_setup_id(sess) or None,
            trade_generation=_session_trade_generation(sess),
        )
        return {
            "ok": False,
            "error": "hedge_open_execution_qty_mismatch",
            "execution_qty": format(exec_qty, "f"),
            "expected_qty": format(expected, "f"),
            "execution_rows": len(rows),
        }

    hist = _order_fully_filled_on_exchange(om, symbol=sym, order_id=oid)
    if hist.get("ok") is False and not hist.get("skipped"):
        return {**hist, "ok": False}
    if hist.get("ok") and hist.get("cum_exec_qty") and _dec(hist.get("cum_exec_qty")) != exec_qty:
        return {
            "ok": False,
            "error": "hedge_open_execution_qty_mismatch",
            "execution_qty": format(exec_qty, "f"),
            "exchange_cum_exec_qty": format(_dec(hist.get("cum_exec_qty")), "f"),
        }

    vwap = vwap_price_from_executions(rows)
    if vwap is None or vwap <= 0:
        return {"ok": False, "error": "hedge_open_execution_fill_unavailable", "execution_rows": len(rows)}

    _trace(
        "hedge_fill_ref_confirmed_vwap",
        {
            "order_id": oid,
            "vwap": format(vwap, "f"),
            "execution_qty": format(exec_qty, "f"),
            "execution_rows": len(rows),
        },
        symbol=sym,
        live_setup_id=_session_live_setup_id(sess) or None,
        trade_generation=_session_trade_generation(sess),
    )

    return {
        "ok": True,
        "price": vwap,
        "hedge_order_id": oid,
        "execution_rows": len(rows),
        "execution_qty": exec_qty,
        "source": CONFIRMED_HEDGE_FILL_SOURCE,
    }


def _bindings_match(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    oid: str,
) -> bool:
    if str(lifecycle.get("confirmed_hedge_entry_final")) not in (True, "true", "True", 1):
        return False
    if str(lifecycle.get("confirmed_hedge_entry_order_id") or "") != oid:
        return False
    if str(lifecycle.get("confirmed_hedge_entry_price_source") or "") != CONFIRMED_HEDGE_FILL_SOURCE:
        return False
    tg = _session_trade_generation(session_doc)
    bound_tg = lifecycle.get("confirmed_hedge_entry_trade_generation")
    if tg is not None and bound_tg is not None and int(bound_tg) != int(tg):
        return False
    sid = _session_live_setup_id(session_doc)
    bound_sid = str(lifecycle.get("confirmed_hedge_entry_live_setup_id") or "")
    if sid and bound_sid and bound_sid != sid:
        return False
    return bool(lifecycle.get("confirmed_hedge_entry_price"))


def try_persist_confirmed_hedge_open_fill_vwap(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    executor: Any | None,
    symbol: str,
    persist: bool = True,
) -> dict[str, Any]:
    """Resolve VWAP for hedge open order; persist only when REST evidence is complete (no short_avg fallback)."""
    invalidate_confirmed_hedge_fill_if_cycle_changed(session_doc=session_doc, lifecycle=lifecycle)
    oid = resolve_hedge_open_order_id(session_doc=session_doc, lifecycle=lifecycle)
    existing_px = lifecycle.get("confirmed_hedge_entry_price")

    if oid and _bindings_match(session_doc=session_doc, lifecycle=lifecycle, oid=oid):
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

    rest = fetch_hedge_open_fill_vwap_from_rest(
        executor,
        symbol=symbol,
        hedge_order_id=oid,
        lifecycle=lifecycle,
        session_doc=session_doc,
    )
    if not rest.get("ok"):
        return rest

    price = rest["price"]
    exec_qty = rest.get("execution_qty")
    if persist:
        lifecycle["confirmed_hedge_entry_price"] = format(price, "f")
        lifecycle["confirmed_hedge_entry_order_id"] = oid
        lifecycle["confirmed_hedge_entry_price_source"] = CONFIRMED_HEDGE_FILL_SOURCE
        lifecycle["confirmed_hedge_entry_final"] = True
        tg = _session_trade_generation(session_doc)
        if tg is not None:
            lifecycle["confirmed_hedge_entry_trade_generation"] = tg
        sid = _session_live_setup_id(session_doc)
        if sid:
            lifecycle["confirmed_hedge_entry_live_setup_id"] = sid
        if exec_qty is not None:
            lifecycle["confirmed_hedge_entry_exec_qty"] = format(exec_qty, "f")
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