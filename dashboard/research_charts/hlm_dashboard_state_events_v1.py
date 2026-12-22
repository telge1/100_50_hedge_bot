"""Single SSE fan-out transport for confirmed authoritative HLM dashboard state."""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
from typing import Any

SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1 = "hlm_dashboard_state_event_v1"
_CLIENT_QUEUE_MAXSIZE = 64

_lock = threading.Lock()
_client_queues: list[queue.Queue[str]] = []
_global_seq = 0


def register_dashboard_state_events_client() -> queue.Queue[str]:
    q: queue.Queue[str] = queue.Queue(maxsize=_CLIENT_QUEUE_MAXSIZE)
    with _lock:
        _client_queues.append(q)
    return q


def unregister_dashboard_state_events_client(client_queue: queue.Queue[str]) -> None:
    with _lock:
        try:
            _client_queues.remove(client_queue)
        except ValueError:
            pass


def build_confirmed_dashboard_state_payload(symbol: str, live_setup_id: str) -> dict[str, Any]:
    """Same light real-state body the UI poll uses — no exchange REST."""
    from .hlm_live_real_projection_v1 import apply_projection_to_status_position
    from .hlm_live_service_v1 import _live_real_state_light

    sym = str(symbol or "").strip().upper()
    sid = str(live_setup_id or "").strip()
    body = _live_real_state_light(sym, sid)
    proj = body.get("canonical_projection")
    if isinstance(proj, dict):
        body = apply_projection_to_status_position(body, proj)
    return body


def publish_confirmed_hlm_dashboard_state(
    symbol: str,
    live_setup_id: str,
    *,
    reason: str,
    trade_generation: Any = None,
    state_revision: Any = None,
) -> dict[str, Any] | None:
    """Enqueue one authoritative state event to every connected dashboard client."""
    global _global_seq
    sym = str(symbol or "").strip().upper()
    sid = str(live_setup_id or "").strip()
    if not sym or not sid:
        return None
    try:
        state_body = build_confirmed_dashboard_state_payload(sym, sid)
    except Exception:
        return None
    if not state_body.get("ok"):
        return None
    with _lock:
        _global_seq += 1
        seq = _global_seq
        targets = list(_client_queues)
    sess = state_body.get("session") or {}
    event: dict[str, Any] = {
        "schema": SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1,
        "reason": str(reason or "confirmed_state"),
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": trade_generation if trade_generation is not None else sess.get("trade_generation"),
        "state_revision": state_revision if state_revision is not None else sess.get("state_revision"),
        "seq": seq,
        "pushed_at": time.time(),
        "state": state_body,
    }
    payload = json.dumps(event, default=str)
    stale_clients: list[queue.Queue[str]] = []
    for client_q in targets:
        try:
            client_q.put_nowait(payload)
            continue
        except queue.Full:
            pass
        try:
            client_q.get_nowait()
        except queue.Empty:
            pass
        try:
            client_q.put_nowait(payload)
        except queue.Full:
            stale_clients.append(client_q)
    for client_q in stale_clients:
        unregister_dashboard_state_events_client(client_q)
    return event


async def iter_dashboard_state_sse(request: Any, client_queue: queue.Queue[str]):
    """Async generator for ``text/event-stream`` responses."""
    yield ": connected\n\n"
    while True:
        if await request.is_disconnected():
            break
        try:
            data = await asyncio.to_thread(client_queue.get, True, 20.0)
        except queue.Empty:
            yield ": heartbeat\n\n"
            continue
        yield f"event: hlm_state\ndata: {data}\n\n"