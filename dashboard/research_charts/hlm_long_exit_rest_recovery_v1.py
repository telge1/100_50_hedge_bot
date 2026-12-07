"""REST long-exit evidence recovery via canonical order manager reads (no writes)."""

from __future__ import annotations

import re
import time
from decimal import Decimal
from typing import Any, Mapping

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_long_exit_evidence_v1 import ingest_rest_execution_rows
from .hlm_order_ownership_v1 import compact_order_link_id, order_belongs_to_setup, resolve_tag_for_order_link


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        d = Decimal(str(val))
    except Exception:
        return Decimal("0")
    return d if d.is_finite() else Decimal("0")


def _link_trade_generation(order_link_id: str) -> int:
    m = re.search(r":g(\d+)$", str(order_link_id or ""), re.I)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return 1
    return 1


def _generation_matches(order_link_id: str, trade_generation: int | str | None) -> bool:
    if trade_generation is None:
        return True
    return str(_link_trade_generation(order_link_id)) == str(trade_generation)


def _exec_observation_timestamp(row: Mapping[str, Any]) -> float:
    for key in ("execTime", "updatedTime", "createdTime"):
        raw = row.get(key)
        if raw is None:
            continue
        try:
            ms = int(str(raw))
            return ms / 1000.0 if ms > 10_000_000_000 else float(ms)
        except (TypeError, ValueError):
            continue
    return time.time()


def _is_long_exit_execution(row: Mapping[str, Any], *, setup_id: str) -> bool:
    try:
        idx = int(row.get("positionIdx") or 0)
    except (TypeError, ValueError):
        return False
    if idx != 1:
        return False
    side = str(row.get("side") or "").strip().lower()
    if side != "sell":
        return False
    tag = resolve_tag_for_order_link(setup_id, str(row.get("orderLinkId") or ""))
    if tag in ("hedge-close-25", "hedge-close-rest", "hedge-final-close"):
        return False
    return True


def _reference_long_from_entry_history(
    om: Any,
    *,
    symbol: str,
    setup_id: str,
    trade_generation: int | str | None,
    session_doc: dict[str, Any] | None,
) -> Decimal:
    sym = symbol.upper()
    sid = setup_id.replace("-live", "")
    candidates: list[str] = []
    if session_doc:
        entry = dict((session_doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})
        link = str(entry.get("order_link_id") or "")
        oid = str(entry.get("order_id") or "")
        if link:
            candidates.append(link)
        if oid:
            hist = om.fetch_order_history(symbol=sym, order_id=oid, limit=5) if hasattr(om, "fetch_order_history") else None
            if hist:
                for row in hist:
                    cum = _dec(row.get("cumExecQty") or row.get("qty"))
                    if cum > 0:
                        return cum
    gen = int(trade_generation) if trade_generation is not None else 1
    for tag in ("main-long-open", "live-entry"):
        candidates.append(compact_order_link_id(sid, tag, generation=gen))
    seen: set[str] = set()
    for link in candidates:
        if not link or link in seen:
            continue
        seen.add(link)
        if not order_belongs_to_setup(link, sid):
            continue
        hist = om.fetch_order_history(symbol=sym, order_link_id=link, limit=5) if hasattr(om, "fetch_order_history") else None
        if not hist:
            continue
        for row in hist:
            cum = _dec(row.get("cumExecQty") or row.get("qty"))
            if cum > 0:
                return cum
    return Decimal("0")


def recover_long_exit_evidence_from_order_manager(
    om: Any,
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pull Sell idx=1 executions + entry history; ingest into generation-scoped exit evidence."""
    sym = symbol.upper()
    setup_id = live_setup_id.replace("-live", "")
    if om is None or not hasattr(om, "fetch_execution_list"):
        return {"ok": False, "reason": "execution_list_unavailable"}
    rows = om.fetch_execution_list(symbol=sym, limit=100)
    if rows is None:
        return {"ok": False, "reason": "execution_list_read_failed"}
    scoped: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        link = str(row.get("orderLinkId") or "")
        if link and not order_belongs_to_setup(link, setup_id):
            continue
        if link and not _generation_matches(link, trade_generation):
            continue
        if not _is_long_exit_execution(row, setup_id=setup_id):
            continue
        scoped.append(row)
    reference = _reference_long_from_entry_history(
        om,
        symbol=sym,
        setup_id=setup_id,
        trade_generation=trade_generation,
        session_doc=session_doc,
    )
    if not scoped:
        return {"ok": False, "reason": "no_scoped_long_exit_executions", "reference_long_qty": format(reference, "f")}
    ingest_rows: list[dict[str, Any]] = []
    for row in scoped:
        exec_id = str(row.get("execId") or row.get("exec_id") or "")
        if not exec_id:
            continue
        qty = _dec(row.get("execQty") or row.get("qty"))
        if qty <= 0:
            continue
        long_before = reference if reference > 0 else qty
        ingest_rows.append(
            {
                "exec_id": exec_id,
                "exit_qty": qty,
                "reference_long_qty": long_before,
                "observation_timestamp": _exec_observation_timestamp(row),
                "order_id": str(row.get("orderId") or ""),
                "order_link_id": str(row.get("orderLinkId") or ""),
            }
        )
    summary = ingest_rest_execution_rows(
        symbol=sym,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        rows=ingest_rows,
        reference_long_qty=reference if reference > 0 else None,
    )
    if summary and summary.get("full_exit_confirmed"):
        return {"ok": True, **summary}
    if summary:
        return {"ok": True, "partial": True, **summary}
    return {"ok": False, "reason": "recovery_did_not_confirm_full_exit", "reference_long_qty": format(reference, "f")}


def recover_long_exit_evidence_for_hlm_executor(
    executor: Any,
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    om = getattr(executor, "_om", None)
    if om is None and hasattr(executor, "_om_or_load"):
        try:
            om = executor._om_or_load()
        except Exception:
            om = None
    raw = recover_long_exit_evidence_from_order_manager(
        om,
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        session_doc=session_doc,
    )
    if not raw.get("ok"):
        return raw
    return {
        "ok": True,
        "exec_id": (raw.get("exec_ids") or ["rest-batch"])[0],
        "exit_qty": raw.get("exit_qty_total"),
        "reference_long_qty": raw.get("reference_long_qty"),
        "observation_timestamp": raw.get("latest_observation_timestamp"),
        "received_timestamp": time.time(),
        "recovery": raw,
    }