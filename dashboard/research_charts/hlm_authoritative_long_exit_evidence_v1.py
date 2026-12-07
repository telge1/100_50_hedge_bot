"""Authoritative long-exit evidence for hedge cancel (WS execution + optional history, no book pattern)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .hlm_fast_execution_v1 import HlmRawExecution, ingest_ws_message
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_terminal_reconcile_v1 import fetch_entry_history_row
from .hlm_live_ws_entry_fill_v1 import parse_link_generation
from .hlm_order_ownership_v1 import order_belongs_to_setup
from .hlm_setup_actions_v1 import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    RE_HEDGE_50,
)
from .hlm_worker_ownership_v1 import resolve_action_for_link

_SESSION_EXIT_KEY = "authoritative_long_exit_evidence"
_SESSION_ENTRY_KEY = "authoritative_entry_fill_evidence"

_HEDGE_ACTIONS = frozenset(
    {
        HEDGE_OPEN_50,
        HEDGE_CLOSE_25,
        HEDGE_CLOSE_REST,
        HEDGE_FINAL_CLOSE,
        RE_HEDGE_50,
    }
)


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def _exec_time_ms(exec_time: str) -> int:
    s = str(exec_time or "").strip()
    if not s:
        return 0
    try:
        if s.isdigit():
            return int(s)
        return int(float(s))
    except (TypeError, ValueError):
        return 0


def planned_long_qty_for_session(*, session_doc: dict[str, Any], preview: dict[str, Any] | None) -> Decimal:
    strat = dict((preview or {}).get("strategy") or {})
    q = strat.get("planned_long_qty")
    if q is not None and str(q).strip():
        return _dec(q)
    promoted = session_doc.get("promoted_long_qty")
    if promoted is not None and str(promoted).strip():
        return _dec(promoted)
    return Decimal("0")


def entry_anchor_exec_time_ms(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    executor: Any | None = None,
) -> int:
    ev = dict(session_doc.get(_SESSION_ENTRY_KEY) or {})
    t = ev.get("exec_time_ms")
    if t is not None:
        return int(t)
    row = dict((session_doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})
    if executor and (row.get("order_id") or row.get("order_link_id")):
        om = _history_order_manager(executor)
        if om is None:
            om = executor
        hist = fetch_entry_history_row(
            om,
            symbol=symbol.upper(),
            order_id=str(row.get("order_id") or "") or None,
            order_link_id=str(row.get("order_link_id") or "") or None,
        )
        if hist:
            for key in ("updatedTime", "createdTime", "execTime"):
                v = hist.get(key)
                if v:
                    return _exec_time_ms(str(v))
    return 0


def record_authoritative_entry_fill_evidence(
    session_doc: dict[str, Any],
    *,
    exec_time: str,
    exec_id: str | None,
    generation: int | None,
    cum_exec_qty: Decimal | None = None,
    via: str = "ws",
) -> None:
    """Persist entry anchor for exit ordering (called from entry WS path only)."""
    ms = _exec_time_ms(exec_time)
    if ms <= 0 and not exec_id:
        return
    session_doc[_SESSION_ENTRY_KEY] = {
        "exec_time_ms": ms,
        "exec_id": exec_id,
        "generation": generation,
        "cum_exec_qty": format(cum_exec_qty, "f") if cum_exec_qty is not None else None,
        "via": via,
        "recorded_at_ms": int(time.time() * 1000),
    }


def evidence_dict_confirms_full_exit(
    ev: dict[str, Any] | None,
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
) -> bool:
    if not ev or not ev.get("confirmed"):
        return False
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    if ev.get("generation") is not None and int(ev["generation"]) != gen:
        return False
    entry_qty = _dec(ev.get("entry_qty"))
    exit_qty = _dec(ev.get("cum_exit_qty"))
    if entry_qty <= 0:
        entry_qty = planned_long_qty_for_session(session_doc=session_doc, preview=preview)
    if entry_qty <= 0 or exit_qty < entry_qty:
        return False
    return True


def persist_authoritative_long_exit_evidence(
    session_doc: dict[str, Any],
    *,
    preview: dict[str, Any] | None,
    cum_exit_qty: Decimal,
    entry_qty: Decimal,
    exec_ids: list[str],
    last_exec_time_ms: int,
    via: str,
    generation: int | None = None,
) -> dict[str, Any]:
    gen = generation if generation is not None else int(session_doc.get("entry_order_link_generation") or 1)
    ev = {
        "confirmed": cum_exit_qty >= entry_qty > 0,
        "generation": gen,
        "entry_qty": format(entry_qty, "f"),
        "cum_exit_qty": format(cum_exit_qty, "f"),
        "exec_ids": list(exec_ids),
        "last_exec_time_ms": last_exec_time_ms,
        "via": via,
        "recorded_at_ms": int(time.time() * 1000),
    }
    if ev["confirmed"]:
        session_doc[_SESSION_EXIT_KEY] = ev
    return ev


@dataclass
class LongExitAccumulator:
    cum_exit_qty: Decimal = Decimal("0")
    exec_ids: set[str] = field(default_factory=set)
    last_exec_time_ms: int = 0

    def add(self, raw: HlmRawExecution) -> None:
        if raw.duplicate or raw.ignored_reason:
            return
        if raw.exec_id and raw.exec_id in self.exec_ids:
            return
        if raw.exec_id:
            self.exec_ids.add(raw.exec_id)
        self.cum_exit_qty += raw.exec_qty
        ms = _exec_time_ms(raw.exec_time)
        if ms > self.last_exec_time_ms:
            self.last_exec_time_ms = ms


_ACCUM: dict[tuple[str, str, int], LongExitAccumulator] = {}


def reset_long_exit_accumulators() -> None:
    _ACCUM.clear()


def _accum_key(symbol: str, live_setup_id: str, generation: int) -> tuple[str, str, int]:
    return (symbol.upper(), live_setup_id, generation)


def _long_exit_execution_accepted(
    raw: HlmRawExecution,
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    executor: Any | None,
) -> tuple[bool, str | None]:
    sym = symbol.upper()
    base = live_setup_id.replace("-live", "")
    if raw.ignored_reason or raw.duplicate:
        return False, raw.ignored_reason or "duplicate_exec_id"
    if raw.symbol and raw.symbol != sym:
        return False, "symbol_mismatch"
    if str(raw.side or "").lower() != "sell":
        return False, "not_long_exit_sell"
    if raw.position_idx is not None and raw.position_idx != 1:
        return False, "not_position_idx_1"
    link = str(raw.order_link_id or "").strip()
    if link and order_belongs_to_setup(link, base):
        action = resolve_action_for_link(link, base)
        if action == MAIN_LONG_OPEN:
            return False, "entry_buy_tag_on_sell"
        if action in _HEDGE_ACTIONS:
            return False, "hedge_tagged_execution"
        if action is not None and action != MAIN_LONG_CLOSE:
            return False, f"non_long_close_action_{action}"
    sess_gen = int(session_doc.get("entry_order_link_generation") or 1)
    if link:
        link_gen = parse_link_generation(link)
        if link_gen is not None and link_gen != sess_gen:
            return False, "stale_exit_generation"
    entry_ms = entry_anchor_exec_time_ms(session_doc=session_doc, symbol=sym, executor=executor)
    exec_ms = _exec_time_ms(raw.exec_time)
    if entry_ms > 0 and exec_ms > 0 and exec_ms < entry_ms:
        return False, "execution_before_entry_fill"
    return True, None


def match_execution_for_long_exit(
    raw: HlmRawExecution,
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    executor: Any | None = None,
) -> dict[str, Any]:
    ok, reason = _long_exit_execution_accepted(
        raw,
        symbol=symbol,
        live_setup_id=live_setup_id,
        session_doc=session_doc,
        preview=preview,
        executor=executor,
    )
    out: dict[str, Any] = {"matched": False, "reason": reason, "full_exit": False}
    if not ok:
        return out
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    acc = _ACCUM.setdefault(_accum_key(symbol, live_setup_id, gen), LongExitAccumulator())
    acc.add(raw)
    entry_qty = planned_long_qty_for_session(session_doc=session_doc, preview=preview)
    if entry_qty <= 0:
        row = dict((session_doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})
        entry_qty = _dec(row.get("cum_exec_qty"))
    out["matched"] = True
    out["cum_exit_qty"] = format(acc.cum_exit_qty, "f")
    out["entry_qty"] = format(entry_qty, "f")
    out["full_exit"] = entry_qty > 0 and acc.cum_exit_qty >= entry_qty
    if out["full_exit"]:
        persist_authoritative_long_exit_evidence(
            session_doc,
            preview=preview,
            cum_exit_qty=acc.cum_exit_qty,
            entry_qty=entry_qty,
            exec_ids=sorted(acc.exec_ids),
            last_exec_time_ms=acc.last_exec_time_ms,
            via="ws_execution",
            generation=gen,
        )
    return out


def record_long_exit_from_ws_events(
    events: list[HlmRawExecution],
    sessions: list[tuple[str, str, dict[str, Any]]],
    *,
    preview_by_sid: dict[str, dict[str, Any]] | None = None,
    executor: Any | None = None,
) -> list[dict[str, Any]]:
    previews = preview_by_sid or {}
    hints: list[dict[str, Any]] = []
    for raw in events:
        if raw.ignored_reason or raw.duplicate:
            continue
        for sym, sid, doc in sessions:
            preview = previews.get(sid)
            verdict = match_execution_for_long_exit(
                raw,
                symbol=sym,
                live_setup_id=sid,
                session_doc=doc,
                preview=preview,
                executor=executor,
            )
            if verdict.get("matched"):
                hints.append({"symbol": sym, "live_setup_id": sid, "exec_id": raw.exec_id, "verdict": verdict})
    return hints


def record_long_exit_ws_message(
    message: dict[str, Any],
    sessions: list[tuple[str, str, dict[str, Any]]],
    *,
    seen_exec_ids: set[str],
    pre_parsed: list[HlmRawExecution] | None = None,
    preview_by_sid: dict[str, dict[str, Any]] | None = None,
    executor: Any | None = None,
) -> list[dict[str, Any]]:
    events = pre_parsed if pre_parsed is not None else ingest_ws_message(message, seen_exec_ids=seen_exec_ids)
    return record_long_exit_from_ws_events(events, sessions, preview_by_sid=preview_by_sid, executor=executor)


def _history_order_manager(executor: Any | None) -> Any | None:
    if executor is None:
        return None
    if hasattr(executor, "fetch_order_history"):
        return executor
    loader = getattr(executor, "_om_or_load", None)
    if callable(loader):
        try:
            om = loader()
            if om is not None and hasattr(om, "fetch_order_history"):
                return om
        except Exception:
            pass
    return executor if hasattr(executor, "fetch_order_history") else None


def reconcile_long_exit_from_order_history(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    executor: Any | None,
) -> dict[str, Any] | None:
    """Cancel-path only: infer filled long close from order history when WS was missed."""
    om = _history_order_manager(executor)
    if om is None or not hasattr(om, "fetch_order_history"):
        return None
    sym = symbol.upper()
    entry_qty = planned_long_qty_for_session(session_doc=session_doc, preview=preview)
    if entry_qty <= 0:
        return None
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    entry_ms = entry_anchor_exec_time_ms(session_doc=session_doc, symbol=sym, executor=executor)
    base = str(session_doc.get("live_setup_id") or "").replace("-live", "")
    try:
        rows = list(om.fetch_order_history(sym, category="linear", limit=50) or [])
    except Exception:
        rows = []
    total_cum = Decimal("0")
    exec_ids: list[str] = []
    last_ms = 0
    for row in rows:
        info = row.get("info") if isinstance(row, dict) and row.get("info") else row
        if not isinstance(info, dict):
            continue
        if str(info.get("symbol") or sym).upper() != sym:
            continue
        if str(info.get("side") or "").lower() != "sell":
            continue
        try:
            pidx = int(info.get("positionIdx") or 0)
        except (TypeError, ValueError):
            pidx = 0
        if pidx not in (0, 1):
            continue
        link = str(info.get("orderLinkId") or "")
        if link and order_belongs_to_setup(link, base):
            action = resolve_action_for_link(link, base)
            if action in _HEDGE_ACTIONS or action == MAIN_LONG_OPEN:
                continue
            link_gen = parse_link_generation(link)
            if link_gen is not None and link_gen != gen:
                continue
        updated = _exec_time_ms(str(info.get("updatedTime") or info.get("createdTime") or ""))
        if entry_ms > 0 and updated > 0 and updated < entry_ms:
            continue
        st = str(info.get("orderStatus") or "").lower()
        cum = _dec(info.get("cumExecQty"))
        if st not in ("filled", "partiallyfilled") and cum <= 0:
            continue
        if cum <= 0:
            continue
        total_cum += cum
        exec_ids.append(str(info.get("orderId") or link or "history"))
        if updated > last_ms:
            last_ms = updated
    if total_cum < entry_qty:
        return None
    return persist_authoritative_long_exit_evidence(
        session_doc,
        preview=preview,
        cum_exit_qty=total_cum,
        entry_qty=entry_qty,
        exec_ids=exec_ids,
        last_exec_time_ms=last_ms,
        via="order_history",
        generation=gen,
    )


def authoritative_long_exit_confirmed(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    symbol: str,
    executor: Any | None = None,
    allow_history_reconcile: bool = False,
) -> tuple[bool, str | None, dict[str, Any] | None]:
    persisted = dict(session_doc.get(_SESSION_EXIT_KEY) or {})
    if evidence_dict_confirms_full_exit(persisted, session_doc=session_doc, preview=preview):
        return True, "authoritative_long_exit_session_evidence", persisted
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    acc = _ACCUM.get(_accum_key(symbol.upper(), str(session_doc.get("live_setup_id") or ""), gen))
    if acc:
        entry_qty = planned_long_qty_for_session(session_doc=session_doc, preview=preview)
        if entry_qty > 0 and acc.cum_exit_qty >= entry_qty:
            ev = persist_authoritative_long_exit_evidence(
                session_doc,
                preview=preview,
                cum_exit_qty=acc.cum_exit_qty,
                entry_qty=entry_qty,
                exec_ids=sorted(acc.exec_ids),
                last_exec_time_ms=acc.last_exec_time_ms,
                via="ws_accumulator",
                generation=gen,
            )
            return True, "authoritative_long_exit_ws_accumulator", ev
        if acc.cum_exit_qty > 0:
            return False, "long_exit_partial_only", None
    if allow_history_reconcile and executor is not None:
        ev = reconcile_long_exit_from_order_history(
            symbol=symbol,
            session_doc=session_doc,
            preview=preview,
            executor=executor,
        )
        if ev and ev.get("confirmed"):
            return True, "authoritative_long_exit_order_history", ev
    return False, "hedge_cancel_blocked_no_authoritative_long_exit", None