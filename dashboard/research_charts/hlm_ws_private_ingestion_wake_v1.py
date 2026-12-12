"""Schedule autonomous worker ingestion for private WS topics (not entry-match only)."""

from __future__ import annotations

import threading
from typing import Any, Callable

INGESTION_WAKE_SOURCE = "ws_private_ingestion"
LIFECYCLE_FOLLOWUP_SOURCE = "ws_lifecycle_followup"

_PRIVATE_INGEST_TOPICS = frozenset(
    {
        "position.linear",
        "order.linear",
        "execution.linear",
    }
)

_COALESCE_GUARD = threading.Lock()
_INGEST_WAKE_QUEUED: set[str] = set()
_INGEST_WAKE_MORE: set[str] = set()


def _setup_key(symbol: str, live_setup_id: str) -> str:
    return f"{symbol.upper()}:{live_setup_id}"


def is_private_ingestion_topic(message: dict[str, Any]) -> bool:
    topic = str(message.get("topic") or "").strip()
    return topic in _PRIVATE_INGEST_TOPICS


def private_ws_message_symbol(message: dict[str, Any]) -> str | None:
    data = message.get("data")
    rows: list[Any]
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = [data]
    else:
        rows = []
    for row in rows:
        if isinstance(row, dict):
            sym = row.get("symbol")
            if sym:
                return str(sym).upper()
    return None


def owned_sessions_for_message(
    message: dict[str, Any],
    sessions: list[tuple[str, str, dict[str, Any]]],
) -> list[tuple[str, str]]:
    if not is_private_ingestion_topic(message):
        return []
    sym = private_ws_message_symbol(message)
    if not sym:
        return []
    return [(s, sid) for s, sid, _doc in sessions if str(s).upper() == sym]


def _trace_ingestion(event_type: str, payload: dict[str, Any]) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(stage="worker", event_type=event_type, payload=payload)
    except Exception:
        pass


def schedule_private_ws_ingestion_wake(
    symbol: str,
    live_setup_id: str,
    *,
    topic: str = "",
    schedule_wake: Callable[[str, str, dict[str, Any]], None],
) -> bool:
    """Queue one ingestion wake per setup; coalesce duplicates until consumed."""
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    if not sym or not sid:
        return False
    key = _setup_key(sym, sid)
    coalesced = False
    with _COALESCE_GUARD:
        if key in _INGEST_WAKE_QUEUED:
            _INGEST_WAKE_MORE.add(key)
            coalesced = True
        else:
            _INGEST_WAKE_QUEUED.add(key)
    hint: dict[str, Any] = {
        "source": INGESTION_WAKE_SOURCE,
        "symbol": sym,
        "live_setup_id": sid,
        "ws_private_ingestion": True,
    }
    if topic:
        hint["topic"] = topic
    if coalesced:
        _trace_ingestion(
            "ws_ingestion_wake_coalesced",
            {"symbol": sym, "live_setup_id": sid, "topic": topic or None},
        )
        return False
    _trace_ingestion(
        "ws_ingestion_wake_scheduled",
        {"symbol": sym, "live_setup_id": sid, "topic": topic or None},
    )
    schedule_wake(sym, sid, hint)
    return True


def schedule_private_ws_ingestion_wakes_for_message(
    message: dict[str, Any],
    sessions: list[tuple[str, str, dict[str, Any]]],
    *,
    schedule_wake: Callable[[str, str, dict[str, Any]], None],
) -> int:
    topic = str(message.get("topic") or "")
    targets = owned_sessions_for_message(message, sessions)
    scheduled = 0
    for sym, sid in targets:
        if schedule_private_ws_ingestion_wake(sym, sid, topic=topic, schedule_wake=schedule_wake):
            scheduled += 1
    return scheduled


def mark_ingestion_wake_consumed(symbol: str, live_setup_id: str) -> None:
    key = _setup_key(symbol, live_setup_id)
    with _COALESCE_GUARD:
        _INGEST_WAKE_QUEUED.discard(key)


def note_ingestion_wake_lock_busy(symbol: str, live_setup_id: str) -> None:
    key = _setup_key(symbol, live_setup_id)
    with _COALESCE_GUARD:
        _INGEST_WAKE_QUEUED.discard(key)
        _INGEST_WAKE_MORE.add(key)
    _trace_ingestion(
        "ws_ingestion_wake_lock_busy",
        {"symbol": symbol.upper(), "live_setup_id": live_setup_id},
    )


def finish_ingestion_wake_cycle(
    symbol: str,
    live_setup_id: str,
    *,
    message_queue_depth: int,
    schedule_wake: Callable[[str, str, dict[str, Any]], None],
) -> bool:
    """Reschedule ingestion when more WS arrived during drain or queue still has rows."""
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    key = _setup_key(sym, sid)
    need_followup = message_queue_depth > 0
    with _COALESCE_GUARD:
        if key in _INGEST_WAKE_MORE:
            need_followup = True
            _INGEST_WAKE_MORE.discard(key)
    if not need_followup:
        return False
    return schedule_private_ws_ingestion_wake(sym, sid, schedule_wake=schedule_wake)


def schedule_lifecycle_followup_wake(
    symbol: str,
    live_setup_id: str,
    *,
    schedule_wake: Callable[[str, str, dict[str, Any]], None],
    reason: str = "post_ingest",
) -> None:
    sym = symbol.upper()
    sid = str(live_setup_id or "")
    schedule_wake(
        sym,
        sid,
        {
            "source": LIFECYCLE_FOLLOWUP_SOURCE,
            "symbol": sym,
            "live_setup_id": sid,
            "followup_reason": reason,
        },
    )


def is_ws_private_ingestion_wake(wake_hint: dict[str, Any] | None) -> bool:
    if not wake_hint:
        return False
    return (
        wake_hint.get("source") == INGESTION_WAKE_SOURCE
        or bool(wake_hint.get("ws_private_ingestion"))
    )


def is_ws_lifecycle_followup_wake(wake_hint: dict[str, Any] | None) -> bool:
    return bool(wake_hint and wake_hint.get("source") == LIFECYCLE_FOLLOWUP_SOURCE)


def reset_ingestion_wake_state_for_tests() -> None:
    with _COALESCE_GUARD:
        _INGEST_WAKE_QUEUED.clear()
        _INGEST_WAKE_MORE.clear()