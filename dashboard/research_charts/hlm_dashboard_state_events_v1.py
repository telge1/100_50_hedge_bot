"""Single SSE fan-out transport for confirmed authoritative HLM dashboard state."""

from __future__ import annotations

import asyncio
import hashlib
import json
import queue
import threading
import time
from typing import Any, Mapping

SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1 = "hlm_dashboard_state_event_v1"
_CLIENT_QUEUE_MAXSIZE = 64

_lock = threading.Lock()
_client_queues: list[queue.Queue[str]] = []
_global_seq = 0
_last_published_fingerprint: dict[tuple[str, int], str] = {}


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


def _trade_generation_key(val: Any) -> int:
    try:
        return int(val or 0)
    except (TypeError, ValueError):
        return 0


def confirmed_content_fingerprint_from_session(session: Mapping[str, Any]) -> str:
    """Fingerprint of confirmed dashboard content — revision alone is not a signal."""
    parts: list[str] = []
    omap = session.get("order_map") or {}
    if isinstance(omap, dict):
        for ref in sorted(omap.keys(), key=str):
            row = omap.get(ref)
            if not isinstance(row, dict):
                continue
            parts.append(
                "|".join(
                    [
                        str(ref),
                        str(row.get("order_id") or ""),
                        str(row.get("hedge_action") or ""),
                        str(row.get("chart_kind") or ""),
                        str(row.get("execution_status") or row.get("exchange_status") or ""),
                        str(row.get("confirmed_trigger_price") or row.get("trigger_price_exchange") or ""),
                        str(row.get("qty") or ""),
                        str(row.get("generation") or ""),
                    ]
                )
            )
    legs = session.get("exit_legs")
    if legs is not None:
        parts.append("legs:" + json.dumps(legs, sort_keys=True, default=str))
    snap = session.get("confirmed_position_snapshot")
    if isinstance(snap, dict):
        parts.append(
            "snap:"
            + json.dumps(
                {
                    "long_qty": snap.get("long_qty"),
                    "short_qty": snap.get("short_qty"),
                    "status": snap.get("status"),
                },
                sort_keys=True,
                default=str,
            )
        )
    for flag in (
        "real_session_active",
        "pending_entry_session_active",
        "setup_completed",
        "deferred_disabled",
        "opening_writes_blocked",
        "entry_cancelled",
    ):
        if flag in session:
            parts.append(f"{flag}={session.get(flag)}")
    proj = session.get("hedge_lifecycle_p1hfg")
    if isinstance(proj, dict):
        parts.append(
            "lc:"
            + json.dumps(
                {
                    "hedge_state": proj.get("hedge_state"),
                    "tp_state": proj.get("tp_state"),
                    "rehedge_state": proj.get("rehedge_state"),
                    "close_rest_state": proj.get("close_rest_state"),
                },
                sort_keys=True,
                default=str,
            )
        )
    raw = "\n".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def confirmed_content_fingerprint_from_state_body(body: Mapping[str, Any]) -> str:
    sess = body.get("session") if isinstance(body.get("session"), dict) else {}
    return confirmed_content_fingerprint_from_session(sess)


def _fingerprint_unchanged(sym: str, sid: str, trade_generation: Any, fingerprint: str) -> bool:
    key = (str(sid).strip(), _trade_generation_key(trade_generation))
    with _lock:
        return _last_published_fingerprint.get(key) == fingerprint


def _remember_fingerprint(sym: str, sid: str, trade_generation: Any, fingerprint: str) -> None:
    key = (str(sid).strip(), _trade_generation_key(trade_generation))
    with _lock:
        _last_published_fingerprint[key] = fingerprint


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


def _trace_sse_timing(
    event_type: str,
    payload: dict[str, Any],
    *,
    sym: str,
    sid: str,
    tg: Any,
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(
            stage="backend_http",
            event_type=event_type,
            payload=payload,
            symbol=sym,
            live_setup_id=sid,
            trade_generation=_trade_generation_key(tg),
        )
    except Exception:
        return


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
    build_t0 = time.perf_counter()
    try:
        state_body = build_confirmed_dashboard_state_payload(sym, sid)
    except Exception:
        return None
    build_ms = round((time.perf_counter() - build_t0) * 1000.0, 3)
    if not state_body.get("ok"):
        return None
    sess = state_body.get("session") or {}
    tg = trade_generation if trade_generation is not None else sess.get("trade_generation")
    fp = confirmed_content_fingerprint_from_state_body(state_body)
    if _fingerprint_unchanged(sym, sid, tg, fp):
        return None
    rev = state_revision if state_revision is not None else sess.get("state_revision")
    with _lock:
        _global_seq += 1
        seq = _global_seq
        targets = list(_client_queues)
    _remember_fingerprint(sym, sid, tg, fp)
    pushed_at = time.time()
    event: dict[str, Any] = {
        "schema": SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1,
        "reason": str(reason or "confirmed_state"),
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": tg,
        "state_revision": rev,
        "seq": seq,
        "pushed_at": pushed_at,
        "state": state_body,
    }
    _trace_sse_timing(
        "sse_build",
        {
            "publish_reason": str(reason or "confirmed_state"),
            "build_duration_ms": build_ms,
            "fingerprint_prefix": str(fp)[:16],
            "seq": seq,
            "state_revision": rev,
            "trade_generation": tg,
            "pushed_at": pushed_at,
        },
        sym=sym,
        sid=sid,
        tg=tg,
    )
    payload = json.dumps(event, default=str)
    enqueue_t0 = time.perf_counter()
    enqueue_at = time.time()
    stale_clients: list[queue.Queue[str]] = []
    clients_enqueued = 0
    for client_q in targets:
        try:
            client_q.put_nowait(payload)
            clients_enqueued += 1
            continue
        except queue.Full:
            pass
        try:
            client_q.get_nowait()
        except queue.Empty:
            pass
        try:
            client_q.put_nowait(payload)
            clients_enqueued += 1
        except queue.Full:
            stale_clients.append(client_q)
    for client_q in stale_clients:
        unregister_dashboard_state_events_client(client_q)
    enqueue_ms = round((time.perf_counter() - enqueue_t0) * 1000.0, 3)
    _trace_sse_timing(
        "sse_publish",
        {
            "publish_reason": str(reason or "confirmed_state"),
            "seq": seq,
            "state_revision": rev,
            "trade_generation": tg,
            "pushed_at": pushed_at,
            "enqueue_at": enqueue_at,
            "enqueue_duration_ms": enqueue_ms,
            "payload_bytes": len(payload),
            "clients_targeted": len(targets),
            "clients_enqueued": clients_enqueued,
            "clients_dropped_full": len(stale_clients),
        },
        sym=sym,
        sid=sid,
        tg=tg,
    )
    return event


def publish_confirmed_hlm_dashboard_state_after_persist(
    symbol: str,
    live_setup_id: str,
    *,
    reason: str,
    session_doc: Mapping[str, Any] | None = None,
    trade_generation: Any = None,
    state_revision: Any = None,
    persist_succeeded: bool = True,
) -> dict[str, Any] | None:
    """Fast pre-check from in-memory session, then publish if confirmed content changed."""
    if not persist_succeeded:
        return None
    sym = str(symbol or "").strip().upper()
    sid = str(live_setup_id or "").strip()
    if not sym or not sid:
        return None
    sess = dict(session_doc or {})
    tg = trade_generation if trade_generation is not None else sess.get("trade_generation")
    if sess:
        pre_fp = confirmed_content_fingerprint_from_session(sess)
        if _fingerprint_unchanged(sym, sid, tg, pre_fp):
            return None
    return publish_confirmed_hlm_dashboard_state(
        sym,
        sid,
        reason=reason,
        trade_generation=tg,
        state_revision=state_revision if state_revision is not None else sess.get("state_revision"),
    )


def publish_after_live_real_handler_success(
    symbol: str,
    live_setup_id: str,
    *,
    reason: str,
    result: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    if not result or not result.get("ok"):
        return None
    return publish_confirmed_hlm_dashboard_state_after_persist(
        symbol,
        live_setup_id,
        reason=reason,
        persist_succeeded=True,
    )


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