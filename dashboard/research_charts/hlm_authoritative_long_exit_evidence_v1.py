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
    """Planned qty only — never used as substitute for unknown actual entry fill."""
    strat = dict((preview or {}).get("strategy") or {})
    q = strat.get("planned_long_qty")
    if q is not None and str(q).strip():
        return _dec(q)
    return Decimal("0")


def normalize_authoritative_evidence_session(session_doc: dict[str, Any]) -> None:
    """Drop entry/exit evidence from prior trade generations (in-memory or on load)."""
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    ent = dict(session_doc.get(_SESSION_ENTRY_KEY) or {})
    if ent.get("generation") is not None and int(ent["generation"]) != gen:
        session_doc.pop(_SESSION_ENTRY_KEY, None)
    ex = dict(session_doc.get(_SESSION_EXIT_KEY) or {})
    if ex.get("generation") is not None and int(ex["generation"]) != gen:
        session_doc.pop(_SESSION_EXIT_KEY, None)


def authoritative_entry_long_qty_for_session(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    executor: Any | None = None,
    allow_entry_history: bool = False,
) -> tuple[Decimal, str | None]:
    """
    Confirmed entry size for full-exit comparison (fail-closed when unknown).
    Order: session entry WS evidence → order_map cum → promoted_long_qty → optional entry history.
    """
    normalize_authoritative_evidence_session(session_doc)
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    ent = dict(session_doc.get(_SESSION_ENTRY_KEY) or {})
    if ent.get("generation") in (None, gen):
        q = _dec(ent.get("cum_exec_qty"))
        if q > 0:
            return q, "authoritative_entry_fill_evidence"
    row = dict((session_doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})
    q = _dec(row.get("cum_exec_qty"))
    if q > 0:
        return q, "entry_order_map_cum"
    q = _dec(session_doc.get("promoted_long_qty"))
    if q > 0:
        return q, "promoted_long_qty"
    if allow_entry_history and executor and (row.get("order_id") or row.get("order_link_id")):
        om = _history_order_manager(executor)
        if om is not None:
            hist = fetch_entry_history_row(
                om,
                symbol=symbol.upper(),
                order_id=str(row.get("order_id") or "") or None,
                order_link_id=str(row.get("order_link_id") or "") or None,
            )
            if hist:
                cum = _dec(hist.get("cumExecQty"))
                st = str(hist.get("orderStatus") or "").lower()
                if cum > 0 and st in ("filled", "partiallyfilled", "cancelled"):
                    return cum, "entry_order_history"
    return Decimal("0"), None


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
    gen = generation if generation is not None else int(session_doc.get("entry_order_link_generation") or 1)
    exit_ev = dict(session_doc.get(_SESSION_EXIT_KEY) or {})
    if exit_ev.get("confirmed") and ms > 0:
        exit_ms = int(exit_ev.get("last_exec_time_ms") or 0)
        if exit_ms > 0 and ms > exit_ms:
            session_doc.pop(_SESSION_EXIT_KEY, None)
    session_doc[_SESSION_ENTRY_KEY] = {
        "exec_time_ms": ms,
        "exec_id": exec_id,
        "generation": gen,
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
        entry_qty, _src = authoritative_entry_long_qty_for_session(
            session_doc=session_doc,
            symbol=str(session_doc.get("symbol") or ""),
            executor=None,
            allow_entry_history=False,
        )
    if entry_qty <= 0 or exit_qty < entry_qty:
        return False
    if int(ev.get("last_exec_time_ms") or 0) <= 0:
        return False
    ent_ms = int((session_doc.get(_SESSION_ENTRY_KEY) or {}).get("exec_time_ms") or 0)
    exit_ms = int(ev.get("last_exec_time_ms") or 0)
    if ent_ms > 0 and exit_ms > 0 and exit_ms < ent_ms:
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
    if ev["confirmed"] and last_exec_time_ms > 0:
        session_doc[_SESSION_EXIT_KEY] = ev
    return ev


def flush_authoritative_evidence_to_disk(session_doc: dict[str, Any]) -> bool:
    """Persist session when authoritative entry/exit evidence is present (worker/tick coherence)."""
    if not session_doc.get(_SESSION_ENTRY_KEY) and not session_doc.get(_SESSION_EXIT_KEY):
        return False
    try:
        from .hlm_live_real_store_v1 import save_real_session

        save_real_session(session_doc)
        return True
    except Exception:
        return False


def flush_authoritative_evidence_sessions(sessions: list[tuple[str, str, dict[str, Any]]]) -> None:
    seen: set[str] = set()
    for _sym, sid, doc in sessions:
        if sid in seen:
            continue
        seen.add(sid)
        flush_authoritative_evidence_to_disk(doc)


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


def _proves_long_close_via_order_link(
    link: str,
    *,
    base: str,
    sess_gen: int,
) -> tuple[bool, str | None]:
    if not link or not order_belongs_to_setup(link, base):
        return False, "missing_position_idx_unowned_link"
    action = resolve_action_for_link(link, base)
    if action == MAIN_LONG_CLOSE:
        link_gen = parse_link_generation(link)
        if link_gen is not None and link_gen != sess_gen:
            return False, "stale_exit_generation"
        return True, None
    if action in _HEDGE_ACTIONS or action == MAIN_LONG_OPEN:
        return False, "hedge_or_entry_tagged_execution"
    if action is not None:
        return False, f"non_long_close_action_{action}"
    return False, "missing_position_idx_unknown_tag"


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
    sess_gen = int(session_doc.get("entry_order_link_generation") or 1)
    link = str(raw.order_link_id or "").strip()
    if raw.position_idx not in (None, 1):
        return False, "not_long_position_idx"
    if raw.position_idx is None:
        ok_side, side_reason = _proves_long_close_via_order_link(link, base=base, sess_gen=sess_gen)
        if not ok_side:
            return False, side_reason or "missing_position_idx"
    if link and order_belongs_to_setup(link, base):
        action = resolve_action_for_link(link, base)
        if action == MAIN_LONG_OPEN:
            return False, "entry_buy_tag_on_sell"
        if action in _HEDGE_ACTIONS:
            return False, "hedge_tagged_execution"
        if action is not None and action != MAIN_LONG_CLOSE:
            return False, f"non_long_close_action_{action}"
        link_gen = parse_link_generation(link)
        if link_gen is not None and link_gen != sess_gen:
            return False, "stale_exit_generation"
    entry_ms = entry_anchor_exec_time_ms(session_doc=session_doc, symbol=sym, executor=executor)
    exec_ms = _exec_time_ms(raw.exec_time)
    if entry_ms <= 0 or exec_ms <= 0:
        return False, "missing_entry_or_execution_time_anchor"
    if exec_ms < entry_ms:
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
    entry_qty, _entry_src = authoritative_entry_long_qty_for_session(
        session_doc=session_doc,
        symbol=symbol.upper(),
        executor=executor,
        allow_entry_history=False,
    )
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


def _history_row_is_long_close(
    info: dict[str, Any],
    *,
    sym: str,
    base: str,
    gen: int,
) -> tuple[bool, str | None]:
    if str(info.get("symbol") or sym).upper() != sym:
        return False, "symbol_mismatch"
    if str(info.get("side") or "").lower() != "sell":
        return False, "not_sell"
    raw_pidx = info.get("positionIdx")
    link = str(info.get("orderLinkId") or "")
    try:
        pidx = int(raw_pidx) if raw_pidx not in (None, "") else None
    except (TypeError, ValueError):
        pidx = None
    if pidx == 1:
        pass
    elif pidx is None or pidx == 0:
        ok, reason = _proves_long_close_via_order_link(link, base=base, sess_gen=gen)
        if not ok:
            return False, reason or "unproven_long_close_side"
    else:
        return False, "not_long_position_idx"
    if link and order_belongs_to_setup(link, base):
        action = resolve_action_for_link(link, base)
        if action in _HEDGE_ACTIONS or action == MAIN_LONG_OPEN:
            return False, "hedge_or_entry_tag"
    return True, None


def _exit_qty_from_order_history(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    executor: Any | None,
    ws_seen_order_keys: set[str],
    ws_exit_qty: Decimal,
) -> tuple[Decimal, list[str], int]:
    om = _history_order_manager(executor)
    if om is None or not hasattr(om, "fetch_order_history"):
        return ws_exit_qty, [], 0
    sym = symbol.upper()
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    entry_ms = entry_anchor_exec_time_ms(session_doc=session_doc, symbol=sym, executor=executor)
    if entry_ms <= 0:
        return ws_exit_qty, [], 0
    base = str(session_doc.get("live_setup_id") or "").replace("-live", "")
    try:
        rows = list(om.fetch_order_history(sym, category="linear", limit=50) or [])
    except Exception:
        rows = []
    per_order: dict[str, Decimal] = {}
    exec_ids: list[str] = []
    last_ms = 0
    for row in rows:
        info = row.get("info") if isinstance(row, dict) and row.get("info") else row
        if not isinstance(info, dict):
            continue
        ok, _reason = _history_row_is_long_close(info, sym=sym, base=base, gen=gen)
        if not ok:
            continue
        updated = _exec_time_ms(str(info.get("updatedTime") or info.get("createdTime") or ""))
        if updated <= 0 or updated < entry_ms:
            continue
        st = str(info.get("orderStatus") or "").lower()
        cum = _dec(info.get("cumExecQty"))
        if st not in ("filled", "partiallyfilled", "cancelled") and cum <= 0:
            continue
        if cum <= 0:
            continue
        oid = str(info.get("orderId") or info.get("orderLinkId") or "")
        if not oid or oid in ws_seen_order_keys:
            continue
        per_order[oid] = max(per_order.get(oid, Decimal("0")), cum)
        exec_ids.append(oid)
        if updated > last_ms:
            last_ms = updated
    history_add = sum(per_order.values(), Decimal("0"))
    total = ws_exit_qty + history_add
    return total, exec_ids, last_ms


def reconcile_long_exit_from_order_history(
    *,
    symbol: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    executor: Any | None,
) -> dict[str, Any] | None:
    """Cancel-path only: complement WS partial/missed close via deduped order history."""
    normalize_authoritative_evidence_session(session_doc)
    sym = symbol.upper()
    entry_qty, _src = authoritative_entry_long_qty_for_session(
        session_doc=session_doc,
        symbol=sym,
        executor=executor,
        allow_entry_history=True,
    )
    if entry_qty <= 0:
        return None
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    acc = _ACCUM.get(_accum_key(sym, str(session_doc.get("live_setup_id") or ""), gen))
    ws_exit_qty = acc.cum_exit_qty if acc else Decimal("0")
    ws_seen = set(acc.exec_ids if acc else [])
    ws_seen.update(str(x) for x in (session_doc.get(_SESSION_EXIT_KEY) or {}).get("exec_ids") or [])
    total, hist_ids, last_ms = _exit_qty_from_order_history(
        symbol=sym,
        session_doc=session_doc,
        executor=executor,
        ws_seen_order_keys=ws_seen,
        ws_exit_qty=ws_exit_qty,
    )
    if last_ms <= 0 and acc and acc.last_exec_time_ms > 0:
        last_ms = acc.last_exec_time_ms
    if total < entry_qty or last_ms <= 0:
        return None
    all_ids = sorted(set((acc.exec_ids if acc else set()) | set(hist_ids)))
    return persist_authoritative_long_exit_evidence(
        session_doc,
        preview=preview,
        cum_exit_qty=total,
        entry_qty=entry_qty,
        exec_ids=all_ids,
        last_exec_time_ms=last_ms,
        via="order_history" if hist_ids else "ws_accumulator",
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
    normalize_authoritative_evidence_session(session_doc)
    persisted = dict(session_doc.get(_SESSION_EXIT_KEY) or {})
    if evidence_dict_confirms_full_exit(persisted, session_doc=session_doc, preview=preview):
        return True, "authoritative_long_exit_session_evidence", persisted
    gen = int(session_doc.get("entry_order_link_generation") or 1)
    sym = symbol.upper()
    entry_qty, _entry_src = authoritative_entry_long_qty_for_session(
        session_doc=session_doc,
        symbol=sym,
        executor=executor if allow_history_reconcile else None,
        allow_entry_history=allow_history_reconcile,
    )
    acc = _ACCUM.get(_accum_key(sym, str(session_doc.get("live_setup_id") or ""), gen))
    if entry_qty > 0 and acc and acc.cum_exit_qty >= entry_qty and acc.last_exec_time_ms > 0:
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
    if acc and acc.cum_exit_qty > 0 and entry_qty > 0 and acc.cum_exit_qty < entry_qty:
        if allow_history_reconcile and executor is not None:
            ev = reconcile_long_exit_from_order_history(
                symbol=symbol,
                session_doc=session_doc,
                preview=preview,
                executor=executor,
            )
            if ev and ev.get("confirmed"):
                return True, "authoritative_long_exit_order_history", ev
        return False, "long_exit_partial_only", None
    if allow_history_reconcile and executor is not None and entry_qty > 0:
        ev = reconcile_long_exit_from_order_history(
            symbol=symbol,
            session_doc=session_doc,
            preview=preview,
            executor=executor,
        )
        if ev and ev.get("confirmed"):
            return True, "authoritative_long_exit_order_history", ev
    return False, "hedge_cancel_blocked_no_authoritative_long_exit", None