"""Terminal fill evidence during partial-TP native trigger amend confirm (TG44 race class)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable, Iterable

from .hlm_order_exchange_lifecycle_integration_v1 import (
    ledger_cum_exec_qty_for_order,
    partial_tp_target_qty,
)
from .hlm_setup_actions_v1 import HEDGE_CLOSE_25


def _historical_trigger_for_order(session_doc: dict[str, Any], order_id: str) -> str | None:
    oid = str(order_id or "").strip()
    for mapped in (session_doc.get("order_map") or {}).values():
        if str(mapped.get("order_id") or "") == oid:
            raw = mapped.get("confirmed_trigger_price")
            return str(raw) if raw not in (None, "") else None
    return None


def worker_fill_rows_for_symbol(symbol: str) -> list[Any]:
    sym = str(symbol or "").strip().upper()
    if not sym:
        return []
    try:
        from .hlm_live_real_worker_bridge_v1 import get_engine

        eng = get_engine(sym)
        st = getattr(eng, "state", None) if eng is not None else None
        return list(getattr(st, "fills", None) or [])
    except Exception:
        return []


def partial_tp_amend_confirm_terminal_fill_evidence(
    session_doc: dict[str, Any],
    *,
    order_id: str,
    fill_rows: Iterable[Any] | None = None,
) -> dict[str, Any] | None:
    """Fail-closed unless ledger fills prove full HEDGE_CLOSE_25 for this orderId."""
    oid = str(order_id or "").strip()
    if not oid:
        return None
    sym = str(session_doc.get("symbol") or "").upper()
    rows = list(fill_rows if fill_rows is not None else worker_fill_rows_for_symbol(sym))
    has_order_fill = any(
        str(getattr(f, "order_id", "") or "") == oid
        and str(getattr(f, "action", "") or "") == HEDGE_CLOSE_25
        for f in rows
    )
    if not has_order_fill:
        return None
    target = partial_tp_target_qty(session_doc, order_id=oid)
    cum = ledger_cum_exec_qty_for_order(rows, order_id=oid, action=HEDGE_CLOSE_25)
    historical_trigger = _historical_trigger_for_order(session_doc, oid)
    if target is not None and target > 0 and cum >= target:
        return {
            "full_fill_proven": True,
            "partial_fill_only": False,
            "cum_qty": format(cum, "f"),
            "target_qty": format(target, "f"),
            "historical_trigger_price": historical_trigger,
            "order_status": "Filled",
        }
    if cum > Decimal("0"):
        return {
            "full_fill_proven": False,
            "partial_fill_only": True,
            "cum_qty": format(cum, "f"),
            "target_qty": format(target, "f") if target is not None else None,
            "historical_trigger_price": historical_trigger,
        }
    return None


def terminal_fill_evidence_provider(
    session_doc: dict[str, Any],
    *,
    order_id: str,
    fill_rows: Iterable[Any] | None = None,
) -> Callable[[], dict[str, Any] | None]:
    def _probe() -> dict[str, Any] | None:
        return partial_tp_amend_confirm_terminal_fill_evidence(
            session_doc,
            order_id=order_id,
            fill_rows=fill_rows,
        )

    return _probe