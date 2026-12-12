"""Explicit external/manual position reductions into the canonical worker ledger (read-only REST)."""

from __future__ import annotations

import logging
import threading
import time
from decimal import Decimal
from typing import Any

from .hlm_setup_actions_v1 import HEDGE_FINAL_CLOSE, MAIN_LONG_CLOSE
from .hlm_setup_ledger_v1 import HlmSetupFill, apply_fill, replay_ledger
from .hlm_worker_execution_accounting_recovery_v1 import (
    _fetch_execution_pages,
    reconcile_recovery_exec_state,
    resolve_order_manager_for_accounting_recovery,
)

logger = logging.getLogger(__name__)

EXTERNAL_CLOSURE_DATA_SOURCE = "EXTERNAL_ATTRIBUTED"
SESSION_ATTRIBUTIONS_KEY = "attributed_external_closures"
SESSION_APPLIED_KEY = "attributed_external_closure_applied"
SESSION_UNRESOLVED_KEY = "unresolved_external_closure_evidence"

_LOCK = threading.Lock()
_INFLIGHT: set[str] = set()

_EXTERNAL_REDUCTION_ACTIONS = frozenset({MAIN_LONG_CLOSE, HEDGE_FINAL_CLOSE})


def _utc_stamp() -> str:
    from .hlm_live_flat_position_reconcile_v1 import _utc_stamp as u

    return u()


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    return d if d.is_finite() else None


def order_id_owned_in_session(session: dict[str, Any], order_id: str) -> bool:
    oid = str(order_id or "").strip()
    if not oid:
        return False
    for mapped in (session.get("order_map") or {}).values():
        if isinstance(mapped, dict) and str(mapped.get("order_id") or "").strip() == oid:
            return True
    ids = session.get("logical_order_identities") or {}
    if isinstance(ids, dict):
        for row in ids.values():
            if isinstance(row, dict) and str(row.get("order_id") or "").strip() == oid:
                return True
    return False


def infer_physical_reduction_action(*, side: str, position_idx: int | None) -> str | None:
    """Map exchange reduce fill to a canonical close action (never an open)."""
    if position_idx not in (1, 2):
        return None
    s = str(side or "").strip().lower()
    if position_idx == 1 and s == "sell":
        return MAIN_LONG_CLOSE
    if position_idx == 2 and s == "buy":
        return HEDGE_FINAL_CLOSE
    if position_idx == 2 and s == "sell":
        return HEDGE_FINAL_CLOSE
    return None


def _fill_present(worker_state: Any, exec_id: str) -> bool:
    eid = str(exec_id or "").strip()
    if not eid:
        return False
    for fill in getattr(worker_state, "fills", None) or []:
        if str(getattr(fill, "execution_id", "") or "") == eid:
            return True
    return False


def _record_applied(session: dict[str, Any], row: dict[str, Any]) -> None:
    hist = list(session.get(SESSION_APPLIED_KEY) or [])
    hist.append({**row, "applied_at": _utc_stamp()})
    session[SESSION_APPLIED_KEY] = hist[-50:]


def _record_unresolved(session: dict[str, Any], row: dict[str, Any]) -> None:
    hist = list(session.get(SESSION_UNRESOLVED_KEY) or [])
    hist.append({**row, "recorded_at": _utc_stamp()})
    session[SESSION_UNRESOLVED_KEY] = hist[-50:]


def attributions_for_trade(session: dict[str, Any], trade_generation: int | None) -> list[dict[str, Any]]:
    tg = int(trade_generation if trade_generation is not None else session.get("trade_generation") or 0)
    out: list[dict[str, Any]] = []
    for row in list(session.get(SESSION_ATTRIBUTIONS_KEY) or []):
        if not isinstance(row, dict):
            continue
        if int(row.get("trade_generation") or tg) != tg:
            continue
        out.append(dict(row))
    return out


def apply_external_attributed_execution_row(
    engine: Any,
    worker_state: Any,
    session: dict[str, Any],
    *,
    symbol: str,
    rest_row: dict[str, Any],
    attribution: dict[str, Any],
) -> dict[str, Any]:
    """Apply one REST execution row proven external (not HLM order_map)."""
    sym = symbol.upper()
    exec_id = str(rest_row.get("execId") or rest_row.get("exec_id") or "").strip()
    order_id = str(rest_row.get("orderId") or rest_row.get("order_id") or "").strip()
    if not exec_id:
        return {"ok": False, "reason": "missing_exec_id"}
    if order_id_owned_in_session(session, order_id):
        return {"ok": False, "reason": "order_id_hlm_owned", "order_id": order_id}
    if _fill_present(worker_state, exec_id):
        return {"ok": True, "skipped": "ledger_complete", "exec_id": exec_id}
    pos_idx = rest_row.get("positionIdx")
    if pos_idx is None and attribution.get("position_idx") is not None:
        pos_idx = attribution.get("position_idx")
    try:
        pos_i = int(pos_idx) if pos_idx is not None else None
    except (TypeError, ValueError):
        pos_i = None
    action = infer_physical_reduction_action(side=str(rest_row.get("side") or ""), position_idx=pos_i)
    if action not in _EXTERNAL_REDUCTION_ACTIONS:
        return {"ok": False, "reason": "not_physical_reduction", "exec_id": exec_id, "side": rest_row.get("side"), "position_idx": pos_i}
    qty = _dec(rest_row.get("execQty") or rest_row.get("exec_qty"))
    price = _dec(rest_row.get("execPrice") or rest_row.get("exec_price"))
    if qty is None or qty <= 0 or price is None or price <= 0:
        return {"ok": False, "reason": "incomplete_exec_economics", "exec_id": exec_id}
    tg = int(session.get("trade_generation") or 1)
    if worker_state.recorded_trade_generation is not None and int(worker_state.recorded_trade_generation) != tg:
        return {"ok": False, "reason": "stale_trade_generation", "exec_id": exec_id}
    if worker_state.accounting is None:
        worker_state.accounting = replay_ledger([], hedge_setup_id=worker_state.setup_id, symbol=sym, data_source="WORKER")
    side = str(rest_row.get("side") or "")
    fee = _dec(rest_row.get("execFee") or rest_row.get("fee"))
    fill = HlmSetupFill(
        hedge_setup_id=worker_state.setup_id,
        symbol=sym,
        execution_id=exec_id,
        order_id=order_id or None,
        order_link_id=str(rest_row.get("orderLinkId") or "") or None,
        timestamp=str(rest_row.get("execTime") or rest_row.get("createdTime") or _utc_stamp()),
        side=side,
        position_idx=int(pos_i),
        action=action,
        qty=qty,
        fill_price=price,
        fee=fee,
        fee_currency=str(rest_row.get("feeCurrency") or "USDT"),
        data_source=EXTERNAL_CLOSURE_DATA_SOURCE,
    )
    seen = {str(getattr(f, "execution_id", "") or "") for f in (worker_state.fills or [])}
    if not apply_fill(worker_state.accounting, fill, seen=seen):
        return {"ok": True, "skipped": "duplicate", "exec_id": exec_id}
    worker_state.fills = list(worker_state.fills or [])
    worker_state.fills.append(fill)
    worker_state.accounting = replay_ledger(
        worker_state.fills,
        hedge_setup_id=worker_state.setup_id,
        symbol=sym,
        data_source="WORKER",
    )
    reconcile_recovery_exec_state(worker_state, exec_id)
    dedupe = worker_state.dedupe_store()
    if not dedupe.seen(exec_id):
        dedupe._seen.add(exec_id)
        try:
            dedupe.save()
        except Exception:
            pass
    engine._persist_fills(worker_state)
    engine._publish_accounting(worker_state)
    applied_row = {
        "exec_id": exec_id,
        "order_id": order_id,
        "action": action,
        "qty": format(qty, "f"),
        "fill_price": format(price, "f"),
        "classification": attribution.get("classification") or "external_manual_close",
        "cross_lock_pair_exec_id": attribution.get("cross_lock_pair_exec_id"),
        "attribution_operator": attribution.get("operator"),
    }
    _record_applied(session, applied_row)
    return {"ok": True, "applied": True, **applied_row}


def recover_attributed_external_position_closures(
    engine: Any,
    worker_state: Any,
    session: dict[str, Any],
    *,
    symbol: str,
    executor: Any | None,
) -> dict[str, Any]:
    """REST GET execution/list for operator-attributed external orders (REAL writes disarmed)."""
    sym = symbol.upper()
    tg = int(session.get("trade_generation") or 1)
    if worker_state.recorded_trade_generation is None:
        worker_state.recorded_trade_generation = tg
    attributions = attributions_for_trade(session, tg)
    if not attributions:
        return {"ok": True, "skipped": "no_attributions", "applied": []}
    om = resolve_order_manager_for_accounting_recovery(executor)
    if om is None:
        return {"ok": False, "reason": "execution_list_unavailable"}
    applied: list[dict[str, Any]] = []
    for attr in attributions:
        order_id = str(attr.get("order_id") or "").strip()
        if not order_id:
            _record_unresolved(session, {**attr, "reason": "missing_order_id"})
            continue
        key = f"{sym}:{order_id}:{tg}"
        with _LOCK:
            if key in _INFLIGHT:
                continue
            _INFLIGHT.add(key)
        try:
            if order_id_owned_in_session(session, order_id):
                _record_unresolved(session, {**attr, "reason": "order_id_hlm_owned"})
                continue
            want_exec = str(attr.get("exec_id") or "").strip()
            rows = _fetch_execution_pages(om, symbol=sym, order_id=order_id)
            if not rows:
                _record_unresolved(session, {**attr, "reason": "execution_list_empty"})
                continue
            for rest_row in rows:
                eid = str(rest_row.get("execId") or "").strip()
                if want_exec and eid != want_exec:
                    continue
                out = apply_external_attributed_execution_row(
                    engine,
                    worker_state,
                    session,
                    symbol=sym,
                    rest_row=rest_row,
                    attribution=attr,
                )
                applied.append(out)
        finally:
            with _LOCK:
                _INFLIGHT.discard(key)
    if worker_state.fills:
        worker_state.accounting = replay_ledger(
            worker_state.fills,
            hedge_setup_id=worker_state.setup_id,
            symbol=sym,
            data_source="WORKER",
        )
    ledger_long = format(worker_state.accounting.long_qty, "f") if worker_state.accounting else "0"
    ledger_short = format(worker_state.accounting.short_qty, "f") if worker_state.accounting else "0"
    return {
        "ok": True,
        "applied": applied,
        "ledger_long_qty": ledger_long,
        "ledger_short_qty": ledger_short,
        "ledger_flat": worker_state.accounting is not None
        and worker_state.accounting.long_qty <= 0
        and worker_state.accounting.short_qty <= 0,
    }


def worker_ledger_residual_qtys(worker_state: Any) -> dict[str, str]:
    if worker_state.accounting is None:
        return {"long_qty": "0", "short_qty": "0"}
    return {
        "long_qty": format(worker_state.accounting.long_qty, "f"),
        "short_qty": format(worker_state.accounting.short_qty, "f"),
    }


def clear_external_closure_test_state() -> None:
    with _LOCK:
        _INFLIGHT.clear()