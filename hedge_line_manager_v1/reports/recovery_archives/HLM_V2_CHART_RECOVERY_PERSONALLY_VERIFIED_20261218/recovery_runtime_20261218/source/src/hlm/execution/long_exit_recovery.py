"""REST long-exit evidence recovery via canonical order manager reads (no writes)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping

from hlm.execution.execution_runtime_ports import (
    execution_runtime_ports,
    get_long_exit_evidence,
    ingest_rest_execution_rows,
)
from hlm.execution.order_ownership import (
    compact_order_link_id,
    order_belongs_to_setup,
    resolve_tag_for_order_link,
)


@dataclass(frozen=True)
class EntryAnchor:
    qty: Decimal
    observation_timestamp: float | None


def _live_entry_ref() -> str:
    ref = execution_runtime_ports().live_entry_ref
    return ref if ref else "ll-entry"


def _dec_strict(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite() or d < 0:
        return None
    return d


def _link_trade_generation(order_link_id: str) -> int | None:
    link = str(order_link_id or "")
    if not link:
        return None
    m = re.search(r":g(\d+)$", link, re.I)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return 1


def _generation_matches(order_link_id: str, trade_generation: int | str | None) -> bool:
    if trade_generation is None:
        return False
    link_gen = _link_trade_generation(order_link_id)
    if link_gen is None:
        return False
    return str(link_gen) == str(trade_generation)


def _order_observation_timestamp(row: Mapping[str, Any]) -> float | None:
    for key in ("updatedTime", "createdTime", "execTime"):
        raw = row.get(key)
        if raw is None:
            continue
        try:
            ms = int(str(raw))
            return ms / 1000.0 if ms > 10_000_000_000 else float(ms)
        except (TypeError, ValueError):
            continue
    return None


def _exec_observation_timestamp(row: Mapping[str, Any]) -> float | None:
    for key in ("execTime", "updatedTime", "createdTime"):
        raw = row.get(key)
        if raw is None:
            continue
        try:
            ms = int(str(raw))
            return ms / 1000.0 if ms > 10_000_000_000 else float(ms)
        except (TypeError, ValueError):
            continue
    return None


def _confirmed_cum_exec_qty(row: Mapping[str, Any]) -> Decimal | None:
    cum = _dec_strict(row.get("cumExecQty"))
    if cum is not None and cum > 0:
        return cum
    return None


def _entry_anchor_from_history(
    om: Any,
    *,
    symbol: str,
    setup_id: str,
    trade_generation: int | str | None,
    session_doc: dict[str, Any] | None,
) -> EntryAnchor | None:
    if trade_generation is None:
        return None
    sym = symbol.upper()
    sid = setup_id.replace("-live", "")
    live_entry_ref = _live_entry_ref()
    candidates: list[tuple[str, str | None]] = []
    if session_doc:
        entry = dict((session_doc.get("order_map") or {}).get(live_entry_ref) or {})
        link = str(entry.get("order_link_id") or "")
        oid = str(entry.get("order_id") or "")
        if link:
            candidates.append((link, oid or None))
        elif oid:
            candidates.append(("", oid))
    gen = int(trade_generation)
    for tag in ("main-long-open", "live-entry"):
        candidates.append((compact_order_link_id(sid, tag, generation=gen), None))
    seen: set[str] = set()
    best_qty: Decimal | None = None
    best_ts: float | None = None
    for link, oid in candidates:
        key = link or oid
        if not key or key in seen:
            continue
        seen.add(key)
        if link and not order_belongs_to_setup(link, sid):
            continue
        hist = None
        if hasattr(om, "fetch_order_history"):
            if oid:
                hist = om.fetch_order_history(symbol=sym, order_id=oid, limit=10)
            elif link:
                hist = om.fetch_order_history(symbol=sym, order_link_id=link, limit=10)
        if not hist:
            continue
        for row in hist:
            if link:
                row_link = str(row.get("orderLinkId") or "")
                if row_link and row_link != link:
                    continue
                if row_link and not _generation_matches(row_link, trade_generation):
                    continue
            cum = _confirmed_cum_exec_qty(row)
            if cum is None:
                continue
            ts = _order_observation_timestamp(row)
            if best_qty is None or cum > best_qty:
                best_qty = cum
                best_ts = ts
            elif cum == best_qty and ts is not None:
                best_ts = max(best_ts or ts, ts)
    if best_qty is None or best_qty <= 0:
        return None
    return EntryAnchor(qty=best_qty, observation_timestamp=best_ts)


def _fetch_execution_pages(
    om: Any,
    *,
    symbol: str,
    start_time_ms: int | None = None,
    max_pages: int = 5,
) -> list[dict[str, Any]] | None:
    out: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(max_pages):
        if hasattr(om, "fetch_execution_list_result"):
            page = om.fetch_execution_list_result(
                symbol=symbol, limit=100, cursor=cursor, start_time_ms=start_time_ms
            )
        else:
            rows = om.fetch_execution_list(symbol=symbol, limit=100)
            return list(rows) if rows is not None else None
        if not page or not page.get("ok"):
            return None
        out.extend(list(page.get("list") or []))
        cursor = page.get("nextPageCursor") or page.get("cursor")
        if not cursor:
            break
    return out


def _resolve_position_idx(
    om: Any,
    *,
    symbol: str,
    row: Mapping[str, Any],
    cache: dict[str, int],
) -> int | None:
    raw = row.get("positionIdx")
    if raw is not None:
        try:
            idx = int(raw)
            return idx if idx in (1, 2) else None
        except (TypeError, ValueError):
            pass
    oid = str(row.get("orderId") or "")
    if oid and oid in cache:
        return cache[oid]
    link = str(row.get("orderLinkId") or "")
    hist = None
    if hasattr(om, "fetch_order_history"):
        if oid:
            hist = om.fetch_order_history(symbol=symbol.upper(), order_id=oid, limit=5)
        elif link:
            hist = om.fetch_order_history(symbol=symbol.upper(), order_link_id=link, limit=5)
    if hist:
        for h in hist:
            try:
                idx = int(h.get("positionIdx") or 0)
            except (TypeError, ValueError):
                continue
            if idx in (1, 2):
                if oid:
                    cache[oid] = idx
                return idx
    return None


def _is_long_exit_execution(
    row: Mapping[str, Any],
    *,
    setup_id: str,
    position_idx: int | None,
) -> bool:
    if position_idx != 1:
        return False
    side = str(row.get("side") or "").strip().lower()
    if side != "sell":
        return False
    link = str(row.get("orderLinkId") or "")
    if link:
        if not order_belongs_to_setup(link, setup_id):
            return False
        tag = resolve_tag_for_order_link(setup_id, link)
        if tag in ("hedge-close-25", "hedge-close-rest", "hedge-final-close"):
            return False
        return True
    # Unbound/manual sell — caller must enforce entry time anchor.
    return True


def recover_long_exit_evidence_from_order_manager(
    om: Any,
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pull scoped Sell long exits; requires confirmed entry anchor and real execIds."""
    sym = symbol.upper()
    setup_id = live_setup_id.replace("-live", "")
    if trade_generation is None:
        return {"ok": False, "reason": "trade_generation_required"}
    if om is None or not hasattr(om, "fetch_execution_list"):
        return {"ok": False, "reason": "execution_list_unavailable"}

    anchor = _entry_anchor_from_history(
        om, symbol=sym, setup_id=setup_id, trade_generation=trade_generation, session_doc=session_doc
    )
    if anchor is None or anchor.qty <= 0:
        return {"ok": False, "reason": "entry_reference_unconfirmed"}

    ws_existing = get_long_exit_evidence(
        symbol=sym, live_setup_id=live_setup_id, trade_generation=trade_generation
    )
    if ws_existing and ws_existing.get("full_exit_confirmed"):
        return {"ok": True, **ws_existing}

    key_seen: set[str] = set()
    if ws_existing:
        key_seen = set(ws_existing.get("exec_ids") or [])

    start_ms = None
    if anchor.observation_timestamp:
        start_ms = int(anchor.observation_timestamp * 1000)

    rows = _fetch_execution_pages(om, symbol=sym, start_time_ms=start_ms)
    if rows is None:
        return {"ok": False, "reason": "execution_list_read_failed"}

    idx_cache: dict[str, int] = {}
    ingest_rows: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        exec_id = str(row.get("execId") or row.get("exec_id") or "")
        if not exec_id:
            continue
        if exec_id in key_seen:
            continue
        obs = _exec_observation_timestamp(row)
        if obs is None:
            continue
        if anchor.observation_timestamp is not None and obs < anchor.observation_timestamp:
            continue
        link = str(row.get("orderLinkId") or "")
        if link:
            if not _generation_matches(link, trade_generation):
                continue
        else:
            if anchor.observation_timestamp is None:
                continue
        position_idx = _resolve_position_idx(om, symbol=sym, row=row, cache=idx_cache)
        if not _is_long_exit_execution(row, setup_id=setup_id, position_idx=position_idx):
            continue
        qty = _dec_strict(row.get("execQty") or row.get("qty"))
        if qty is None or qty <= 0:
            continue
        ingest_rows.append(
            {
                "exec_id": exec_id,
                "exit_qty": qty,
                "reference_long_qty": anchor.qty,
                "observation_timestamp": obs,
                "order_id": str(row.get("orderId") or ""),
                "order_link_id": link,
            }
        )

    if not ingest_rows:
        return {
            "ok": False,
            "reason": "no_scoped_long_exit_executions",
            "reference_long_qty": format(anchor.qty, "f"),
        }

    existing_ref = _dec_strict(ws_existing.get("reference_long_qty") if ws_existing else None)
    ref_for_ingest = anchor.qty if existing_ref is None else max(existing_ref, anchor.qty)

    summary = ingest_rest_execution_rows(
        symbol=sym,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        rows=ingest_rows,
        reference_long_qty=ref_for_ingest,
    )
    if summary and summary.get("full_exit_confirmed"):
        return {"ok": True, **summary}
    return {
        "ok": False,
        "reason": "recovery_did_not_confirm_full_exit",
        "reference_long_qty": format(ref_for_ingest, "f"),
        "partial": bool(summary),
    }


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
    return recover_long_exit_evidence_from_order_manager(
        om,
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        session_doc=session_doc,
    )


__all__ = [
    "EntryAnchor",
    "recover_long_exit_evidence_for_hlm_executor",
    "recover_long_exit_evidence_from_order_manager",
]