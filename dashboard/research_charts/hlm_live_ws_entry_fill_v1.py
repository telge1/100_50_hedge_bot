"""WS-first entry fill matching for HLM-owned pending/active sessions (P1HF-B)."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .hlm_fast_execution_v1 import HlmRawExecution, ingest_ws_message
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_order_ownership_v1 import order_belongs_to_setup, resolve_tag_for_order_link
from .hlm_setup_actions_v1 import MAIN_LONG_OPEN
from .hlm_worker_ownership_v1 import classify_event_ownership, resolve_action_for_link

_GEN_RE = re.compile(r":g(\d+)$", re.I)


@dataclass
class EntryFillAccumulator:
    cum_exec_qty: Decimal = Decimal("0")
    exec_ids: set[str] = field(default_factory=set)
    last_exec_time: str = ""
    last_price: Decimal = Decimal("0")

    def add(self, raw: HlmRawExecution) -> None:
        if raw.duplicate or raw.ignored_reason:
            return
        if raw.exec_id and raw.exec_id in self.exec_ids:
            return
        if raw.exec_id:
            self.exec_ids.add(raw.exec_id)
        self.cum_exec_qty += raw.exec_qty
        self.last_exec_time = raw.exec_time or self.last_exec_time
        if raw.exec_price > 0:
            self.last_price = raw.exec_price


_ACCUM: dict[tuple[str, str, str], EntryFillAccumulator] = {}


def reset_entry_fill_accumulators() -> None:
    _ACCUM.clear()


def parse_link_generation(order_link_id: str) -> int | None:
    link = str(order_link_id or "").strip()
    m = _GEN_RE.search(link)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return 1


def _session_entry_row(doc: dict[str, Any]) -> dict[str, Any]:
    return dict((doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})


def _is_entry_main_long_action(order_link_id: str, setup_id: str) -> bool:
    base = setup_id.replace("-live", "")
    action = resolve_action_for_link(order_link_id, base)
    return action == MAIN_LONG_OPEN


def match_execution_to_owned_session(
    raw: HlmRawExecution,
    *,
    symbol: str,
    live_setup_id: str,
    doc: dict[str, Any],
) -> dict[str, Any]:
    """Return acceptance verdict for a trade execution vs session entry binding."""
    sym = symbol.upper()
    base = live_setup_id.replace("-live", "")
    out: dict[str, Any] = {
        "matched": False,
        "reason": None,
        "quarantine": False,
    }
    if raw.ignored_reason or raw.duplicate:
        out["reason"] = raw.ignored_reason or "duplicate_exec_id"
        return out
    if raw.symbol and raw.symbol != sym:
        out["reason"] = "symbol_mismatch"
        return out
    if str(raw.side or "").lower() != "buy":
        out["reason"] = "not_entry_buy_side"
        return out
    row = _session_entry_row(doc)
    mapped_oid = str(row.get("order_id") or "").strip()
    mapped_link = str(row.get("order_link_id") or "").strip()
    link = str(raw.order_link_id or "").strip()
    if not link and mapped_oid and raw.order_id and mapped_oid == raw.order_id:
        link = mapped_link
    if not link:
        out["reason"] = "missing_order_link_id"
        try:
            from .hlm_execution_trace_v1 import trace_accounting_flow

            trace_accounting_flow(
                event_type="ws_entry_match",
                symbol=sym,
                live_setup_id=live_setup_id,
                payload={
                    "path": "fast_entry_matching",
                    "exec_id": raw.exec_id,
                    "verdict": out,
                    "order_link_id": raw.order_link_id,
                    "order_id": raw.order_id,
                    "mapped_order_id": mapped_oid,
                },
            )
        except Exception:
            pass
        return out
    if not order_belongs_to_setup(link, base):
        out["reason"] = "foreign_setup_link"
        out["quarantine"] = True
        return out
    if not _is_entry_main_long_action(link, live_setup_id):
        out["reason"] = "not_main_long_open_tag"
        return out
    sess_gen = int(doc.get("entry_order_link_generation") or 1)
    link_gen = parse_link_generation(link)
    if link_gen is not None and link_gen != sess_gen:
        out["reason"] = "stale_entry_generation"
        out["quarantine"] = True
        return out
    if mapped_oid and raw.order_id and mapped_oid != raw.order_id:
        out["reason"] = "order_id_mismatch"
        out["quarantine"] = True
        return out
    if mapped_link and link and mapped_link != link:
        out["reason"] = "order_link_mismatch"
        out["quarantine"] = True
        return out
    tag = resolve_tag_for_order_link(base, link) or "live-entry"
    owner = classify_event_ownership(order_link_id=link, symbol=sym, active_setups={sym: base})
    if owner.get("ownership") != "accepted":
        out["reason"] = owner.get("reason") or "ownership_rejected"
        out["quarantine"] = True
        return out
    accum_key = (sym, live_setup_id, mapped_oid or raw.order_id or link)
    acc = _ACCUM.setdefault(accum_key, EntryFillAccumulator())
    acc.add(raw)
    out["matched"] = True
    out["tag"] = tag
    out["position_idx"] = raw.position_idx
    out["partial_label"] = raw.partial_label
    out["cum_exec_qty_session"] = format(acc.cum_exec_qty, "f")
    out["exec_id"] = raw.exec_id
    try:
        from .hlm_execution_trace_v1 import trace_accounting_flow

        trace_accounting_flow(
            event_type="ws_entry_match",
            symbol=sym,
            live_setup_id=live_setup_id,
            payload={
                "path": "fast_entry_matching",
                "exec_id": raw.exec_id,
                "verdict": out,
                "order_link_id": raw.order_link_id,
                "order_id": raw.order_id,
                "mapped_order_id_fallback": bool(
                    not str(raw.order_link_id or "").strip()
                    and mapped_oid
                    and raw.order_id
                    and mapped_oid == raw.order_id
                ),
            },
        )
    except Exception:
        pass
    return out


def analyze_ws_message_for_sessions(
    message: dict[str, Any],
    sessions: list[tuple[str, str, dict[str, Any]]],
    *,
    seen_exec_ids: set[str],
    ws_recv_monotonic: float | None = None,
) -> list[dict[str, Any]]:
    """Return wake hints for sessions with entry-relevant executions."""
    from .hlm_ws_execution_telemetry_v1 import record_match_result

    events = ingest_ws_message(message, seen_exec_ids=seen_exec_ids)
    recv_ms = round((ws_recv_monotonic or time.monotonic()) * 1000.0, 3)
    wakes: list[dict[str, Any]] = []
    for raw in events:
        if raw.ignored_reason or raw.duplicate:
            continue
        matched_any = False
        last_reason = "no_owned_session_match"
        last_quarantine = False
        for sym, sid, doc in sessions:
            verdict = match_execution_to_owned_session(raw, symbol=sym, live_setup_id=sid, doc=doc)
            if not verdict.get("matched"):
                last_reason = str(verdict.get("reason") or "no_match")
                last_quarantine = bool(verdict.get("quarantine"))
                continue
            matched_any = True
            record_match_result(matched=True, quarantine=False, reason=None)
            wakes.append(
                {
                    "symbol": sym,
                    "live_setup_id": sid,
                    "exec_id": raw.exec_id,
                    "order_id": raw.order_id,
                    "order_link_id": raw.order_link_id,
                    "exec_time": raw.exec_time,
                    "ws_recv_ms": recv_ms,
                    "verdict": verdict,
                }
            )
        if not matched_any:
            record_match_result(matched=False, quarantine=last_quarantine, reason=last_reason)
            try:
                from .hlm_execution_trace_v1 import trace_accounting_flow

                trace_accounting_flow(
                    event_type="ws_entry_match",
                    payload={
                        "path": "fast_entry_matching",
                        "exec_id": raw.exec_id,
                        "matched": False,
                        "reason": last_reason,
                        "quarantine": last_quarantine,
                        "order_link_id": raw.order_link_id,
                        "order_id": raw.order_id,
                    },
                )
            except Exception:
                pass
    return wakes