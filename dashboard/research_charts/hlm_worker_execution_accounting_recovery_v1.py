"""Targeted REST execution/list recovery into the worker ledger (canonical pipeline)."""

from __future__ import annotations

import logging
import threading
import time
from decimal import Decimal
from typing import Any

from .hlm_fast_execution_v1 import classify_raw_execution
from .hlm_order_authority_v1 import observation_lifecycle_evidence
from .hlm_setup_actions_v1 import MAIN_LONG_OPEN
from .hlm_worker_ownership_v1 import classify_event_ownership

logger = logging.getLogger(__name__)

_RECOVERY_LOCK = threading.Lock()
_INFLIGHT: set[str] = set()
_COOLDOWN_UNTIL: dict[str, float] = {}
_COOLDOWN_SEC = 8.0


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    return d if d.is_finite() else None


def ledger_exec_qty_for_order(st: Any, order_id: str) -> Decimal:
    oid = str(order_id or "").strip()
    if not oid:
        return Decimal("0")
    total = Decimal("0")
    for fill in getattr(st, "fills", None) or []:
        if str(getattr(fill, "order_id", "") or "") == oid:
            total += getattr(fill, "qty", Decimal("0"))
    return total


def accounting_deficit_for_owned_order(
    *,
    observation: dict[str, Any],
    worker_state: Any,
    session_doc: dict[str, Any],
) -> dict[str, Any]:
    """Compare owned order cumulative exec vs ledger — never fabricate fills."""
    lc = observation_lifecycle_evidence(observation)
    oid = str(lc.get("order_id") or observation.get("order_id") or "").strip()
    status = str(lc.get("order_status") or "")
    cum = _dec(lc.get("cum_exec_qty"))
    if not oid:
        return {"needs_recovery": False, "reason": "no_order_id"}
    if status not in ("Filled", "PartiallyFilled"):
        return {"needs_recovery": False, "reason": "order_not_executing", "order_status": status}
    if cum is None:
        return {"needs_recovery": False, "reason": "no_cum_exec_qty"}
    ledger_qty = ledger_exec_qty_for_order(worker_state, oid)
    tg = session_doc.get("trade_generation")
    if worker_state.recorded_trade_generation is not None and tg is not None:
        if int(worker_state.recorded_trade_generation) != int(tg):
            return {"needs_recovery": False, "reason": "stale_trade_generation"}
    deficit = cum - ledger_qty
    if deficit <= 0:
        return {
            "needs_recovery": False,
            "reason": "ledger_complete",
            "cum_exec_qty": format(cum, "f"),
            "ledger_qty": format(ledger_qty, "f"),
        }
    return {
        "needs_recovery": True,
        "order_id": oid,
        "cum_exec_qty": format(cum, "f"),
        "ledger_qty": format(ledger_qty, "f"),
        "deficit_qty": format(deficit, "f"),
        "order_status": status,
        "trade_generation": tg,
    }


def _recovery_key(symbol: str, order_id: str, trade_generation: Any) -> str:
    return f"{symbol.upper()}:{order_id}:{trade_generation}"


def _fill_present(worker_state: Any, exec_id: str) -> bool:
    eid = str(exec_id or "").strip()
    if not eid:
        return False
    for fill in getattr(worker_state, "fills", None) or []:
        if str(getattr(fill, "execution_id", "") or "") == eid:
            return True
    return False


def reconcile_recovery_exec_state(worker_state: Any, exec_id: str) -> None:
    """Allow ledger apply when durable dedupe/merge drifted ahead of persisted fills (tg18 class)."""
    eid = str(exec_id or "").strip()
    if not eid or _fill_present(worker_state, eid):
        return
    merged = getattr(worker_state, "merge_book", None)
    if merged is not None:
        book_row = merged.merges.get(eid)
        if book_row is not None and book_row.accounting_applied:
            book_row.accounting_applied = False
    dedupe = worker_state.dedupe_store()
    if dedupe.seen(eid):
        dedupe._seen.discard(eid)
        try:
            dedupe.save()
        except Exception:
            pass


def _fetch_execution_pages(om: Any, *, symbol: str, order_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(8):
        if hasattr(om, "fetch_execution_list_result"):
            page = om.fetch_execution_list_result(symbol=symbol, order_id=order_id, cursor=cursor, limit=100)
        else:
            break
        if not page or not page.get("ok"):
            break
        part = page.get("list") or []
        if isinstance(part, list):
            rows.extend([r for r in part if isinstance(r, dict)])
        cursor = page.get("nextPageCursor") or page.get("next_page_cursor")
        if not cursor:
            break
    return rows


def recover_owned_order_executions(
    engine: Any,
    worker_state: Any,
    *,
    symbol: str,
    session_doc: dict[str, Any],
    observation: dict[str, Any],
    executor: Any | None,
    ownership: dict[str, Any],
) -> dict[str, Any]:
    """
    GET /v5/execution/list for one owned order; ingest via ExecutionMergeBook + ledger apply.
    tg18 gap fix: entry market fills never used exit-only REST ingest paths.
    """
    if ownership.get("ownership") != "owned":
        return {"ok": False, "skipped": "not_owned"}
    deficit = accounting_deficit_for_owned_order(
        observation=observation,
        worker_state=worker_state,
        session_doc=session_doc,
    )
    if not deficit.get("needs_recovery"):
        return {"ok": True, "skipped": deficit.get("reason"), "deficit": deficit}
    sym = symbol.upper()
    oid = str(deficit["order_id"])
    tg = session_doc.get("trade_generation")
    key = _recovery_key(sym, oid, tg)
    now = time.monotonic()
    with _RECOVERY_LOCK:
        if key in _INFLIGHT:
            return {"ok": True, "skipped": "recovery_inflight"}
        if _COOLDOWN_UNTIL.get(key, 0) > now:
            return {"ok": True, "skipped": "recovery_cooldown"}
        _INFLIGHT.add(key)
    try:
        om = None
        if executor is not None and hasattr(executor, "_om_or_load"):
            try:
                om = executor._om_or_load()
            except Exception:
                om = None
        if om is None:
            return {"ok": False, "reason": "execution_list_unavailable"}
        rest_rows = _fetch_execution_pages(om, symbol=sym, order_id=oid)
        if not rest_rows:
            return {"ok": False, "reason": "execution_list_empty", "order_id": oid}
        setups = engine.active_setups()
        applied: list[dict[str, Any]] = []
        seen = worker_state.merge_book.seen_exec_ids
        for row in rest_rows:
            if observation.get("order_link_id") and not str(row.get("orderLinkId") or row.get("order_link_id") or ""):
                row = {**row, "orderLinkId": observation.get("order_link_id")}
            if observation.get("position_idx") is not None and row.get("positionIdx") is None:
                row = {**row, "positionIdx": observation.get("position_idx")}
            ev = classify_raw_execution(row, source="full", seen_exec_ids=seen)
            if ev is None or ev.ignored_reason:
                continue
            status, merged = worker_state.merge_book.ingest_raw_execution(ev)
            owner = classify_event_ownership(
                order_link_id=merged.order_link_id,
                symbol=merged.symbol or sym,
                active_setups=setups,
            )
            if owner.get("ownership") != "accepted":
                continue
            reconcile_recovery_exec_state(worker_state, merged.exec_id)
            apply_status = engine._try_apply(worker_state, merged, owner["action"], status)
            applied.append(
                {
                    "exec_id": merged.exec_id,
                    "merge_status": status,
                    "apply_status": apply_status,
                    "action": owner.get("action"),
                }
            )
        with _RECOVERY_LOCK:
            _COOLDOWN_UNTIL[key] = time.monotonic() + _COOLDOWN_SEC
        still = accounting_deficit_for_owned_order(
            observation=observation, worker_state=worker_state, session_doc=session_doc
        )
        return {
            "ok": True,
            "recovered": True,
            "order_id": oid,
            "rest_row_count": len(rest_rows),
            "applied": applied,
            "deficit_after": still,
        }
    except Exception as exc:
        logger.warning("execution recovery %s %s: %s", sym, oid, exc, exc_info=True)
        return {"ok": False, "reason": str(exc)[:200]}
    finally:
        with _RECOVERY_LOCK:
            _INFLIGHT.discard(key)


def clear_recovery_cooldown_for_tests() -> None:
    with _RECOVERY_LOCK:
        _INFLIGHT.clear()
        _COOLDOWN_UNTIL.clear()