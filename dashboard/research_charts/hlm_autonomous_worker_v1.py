"""P1HF-B persistent dashboard singleton: WS-first fill wake + REST reconcile."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections import deque
from decimal import Decimal
from typing import Any

from .hlm_autonomous_fill_timing_v1 import autonomous_fill_timing_scope
from .hlm_autonomous_hedge_readiness_v1 import compute_hedge_readiness_observe
from .hlm_autonomous_session_scan_v1 import count_owned_sessions, iter_owned_real_sessions
from .hlm_autonomous_worker_config_v1 import (
    autonomous_observe_only,
    autonomous_reconcile_interval_sec,
    autonomous_worker_enabled,
    autonomous_ws_disconnect_rest_boost,
)
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_session_v1 import real_session_active
from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir
from .hlm_live_ws_entry_fill_v1 import analyze_ws_message_for_sessions
from .hlm_live_worker_queue_v1 import serialized_setup
from .hlm_worker_status_v1 import save_worker_status, utc_now

logger = logging.getLogger(__name__)

MESSAGE_QUEUE: deque[dict[str, Any]] = deque(maxlen=4000)
_WAKE_QUEUE: deque[tuple[str, str, dict[str, Any]]] = deque(maxlen=500)
_SEEN_EXEC_IDS: set[str] = set()

_START_LOCK = threading.Lock()
_STARTED = False
_STOP = threading.Event()
_WS_THREAD: threading.Thread | None = None
_RECONCILE_THREAD: threading.Thread | None = None
_INPROC_LOCK = threading.Lock()
_LAST_RECONCILE_AT: str | None = None
_QUARANTINE: list[dict[str, Any]] = []
_WS_CONNECTED = False


def queue_depth() -> int:
    return len(MESSAGE_QUEUE)


def enqueue_ws_message(msg: dict[str, Any]) -> None:
    MESSAGE_QUEUE.append(msg)


def worker_running() -> bool:
    return _STARTED and not _STOP.is_set()


def stop_autonomous_worker() -> None:
    _STOP.set()
    save_worker_status(
        {
            "autonomous_worker": {
                "running": False,
                "stopped_at": utc_now(),
                "observe_only": autonomous_observe_only(),
            }
        }
    )


def _schedule_wake(symbol: str, live_setup_id: str, hint: dict[str, Any]) -> None:
    _WAKE_QUEUE.append((symbol.upper(), live_setup_id, hint))


def _on_ws_message(msg: dict[str, Any]) -> None:
    global _WS_CONNECTED
    from .hlm_ws_execution_telemetry_v1 import record_worker_wake, snapshot as ws_telemetry_snapshot

    recv_mono = time.monotonic()
    _WS_CONNECTED = True
    enqueue_ws_message(msg)
    sessions = list(iter_owned_real_sessions())
    if not sessions:
        save_worker_status(
            {
                "ws": {"last_event_at": utc_now(), "queue_depth": queue_depth()},
                "ws_execution_telemetry": ws_telemetry_snapshot(),
            }
        )
        return
    wakes = analyze_ws_message_for_sessions(
        msg,
        sessions,
        seen_exec_ids=_SEEN_EXEC_IDS,
        ws_recv_monotonic=recv_mono,
    )
    for hint in wakes:
        if hint.get("verdict", {}).get("quarantine"):
            _QUARANTINE.append({**hint, "ts": utc_now()})
            if len(_QUARANTINE) > 200:
                del _QUARANTINE[:50]
        _schedule_wake(hint["symbol"], hint["live_setup_id"], hint)
        record_worker_wake(ws_hint=True)
    if not wakes:
        record_worker_wake(ws_hint=False)
    save_worker_status(
        {
            "ws": {"last_event_at": utc_now(), "queue_depth": queue_depth()},
            "autonomous_worker": {
                "last_execution_wake_count": len(wakes),
                "last_ws_recv_at": utc_now(),
            },
            "ws_execution_telemetry": ws_telemetry_snapshot(),
        }
    )


def _run_ws_loop() -> None:
    global _WS_CONNECTED
    if os.environ.get("HLM_AUTONOMOUS_WS_ENABLED", "1").strip() == "0":
        return
    from .hlm_live_p6_real_gate_v1 import real_execution_armed
    from .hlm_worker_ws_v1 import HlmWorkerWsClient

    if not real_execution_armed():
        logger.info("HLM autonomous WS skipped — real execution not armed")
        return

    client = HlmWorkerWsClient(_on_ws_message)

    async def _main() -> None:
        global _WS_CONNECTED
        while not _STOP.is_set():
            try:
                await client.run(probe_seconds=None)
            except Exception as exc:
                logger.warning("autonomous WS loop ended: %s", exc)
            _WS_CONNECTED = False
            save_worker_status({"ws": {"connected": False}, "autonomous_worker": {"ws_connected": False}})
            if _STOP.is_set():
                break
            await asyncio.sleep(2)

    try:
        asyncio.run(_main())
    except Exception as exc:
        logger.error("HLM autonomous WS thread exit: %s", exc)


def reconcile_owned_session(
    symbol: str,
    live_setup_id: str,
    *,
    wake_hint: dict[str, Any] | None = None,
    exec_root: Any = None,
) -> dict[str, Any]:
    """REST/session reconcile for one owned session (no browser)."""
    from .hlm_autonomous_worker_config_v1 import autonomous_observe_only as observe_only
    from .hlm_live_flat_position_reconcile_v1 import (
        needs_flat_position_lifecycle_reconcile,
        reconcile_flat_position_lifecycle_session,
    )
    from .hlm_live_pending_entry_v1 import reconcile_pending_entry_session
    from .hlm_live_real_session_v1 import HlmLiveRealSession
    from .hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    sym = symbol.upper()
    out: dict[str, Any] = {"ok": True, "symbol": sym, "live_setup_id": live_setup_id, "actual_exchange_writes": 0}
    with autonomous_fill_timing_scope(symbol=sym, live_setup_id=live_setup_id) as timing:
        timing.mark("worker_wake")
        if wake_hint:
            timing.meta["exec_id"] = wake_hint.get("exec_id")
            timing.meta["exec_time"] = wake_hint.get("exec_time")
            if wake_hint.get("exec_time"):
                timing.marks_ms["exchange_exec_time"] = float(wake_hint["exec_time"])
            timing.meta["ws_hint"] = True
        with serialized_setup(sym, live_setup_id, blocking=False) as lock_acquired:
            if not lock_acquired:
                from .hlm_ws_execution_telemetry_v1 import record_reconcile_deferred

                record_reconcile_deferred("setup_lock_busy")
                out["reconcile_deferred"] = "setup_lock_busy"
                out["ok"] = True
                timing.mark("setup_lock_busy")
                return out
            timing.mark("setup_lock_acquired")
            rest_calls_inside_setup_lock = 0
            doc = load_real_session(sym, live_setup_id, root=exec_root) or {}
            preview_root = resolve_live_preview_dir()
            preview = load_preview(sym, live_setup_id, root=preview_root)
            sess = HlmLiveRealSession.open(sym, live_setup_id, preview_root=preview_root)
            executor = sess.executor
            timing.mark("session_loaded")

            if pending_entry_session_active(doc):
                rest_calls_inside_setup_lock += 1
                rec = reconcile_pending_entry_session(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    doc=dict(doc),
                    executor=executor,
                    preview=preview,
                    preview_root=preview_root,
                    persist_preview=True,
                )
                out["pending_entry_reconcile"] = rec
                out["actual_exchange_writes"] += int(rec.get("actual_exchange_writes") or 0)
                timing.mark("pending_reconcile_done")
                if rec.get("promoted_to_real_session"):
                    from .hlm_ws_execution_telemetry_v1 import record_promotion

                    via = "ws_hint" if wake_hint and wake_hint.get("exec_id") else "rest_fallback"
                    record_promotion(via=via)
                doc = load_real_session(sym, live_setup_id, root=exec_root) or doc

            if needs_flat_position_lifecycle_reconcile(doc):
                rest_calls_inside_setup_lock += 1
                flat = reconcile_flat_position_lifecycle_session(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    session=dict(doc),
                    executor=executor,
                    preview=preview,
                    preview_root=preview_root,
                    persist_preview=True,
                    operator="hlm_autonomous_worker",
                    strict_entry_fill_proof=False,
                )
                out["flat_position_reconcile"] = flat
                timing.mark("flat_reconcile_done")
                doc = load_real_session(sym, live_setup_id, root=exec_root) or doc

            long_qty = Decimal("0")
            try:
                rest_calls_inside_setup_lock += 1
                rec = executor.reconcile_positions(symbol=sym)
                positions = rec.get("positions")
                rows: list[dict[str, Any]] = []
                if isinstance(positions, dict) and positions.get("ok"):
                    rows = list(positions.get("long") or [])
                for row in rows:
                    long_qty = Decimal(str(row.get("size") or row.get("qty") or "0"))
                    if long_qty > 0:
                        break
            except Exception as exc:
                out["position_probe_error"] = str(exc)[:120]
            timing.mark("position_confirmation")

            if real_session_active(sym, live_setup_id):
                tick = process_real_worker_tick(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    setup_id=live_setup_id,
                    executor=executor,
                    observe_only=observe_only(),
                )
                out["worker_tick"] = tick
                out["actual_exchange_writes"] += int(tick.get("actual_exchange_writes") or 0)
                timing.mark("worker_tick_done")

            readiness = compute_hedge_readiness_observe(preview=preview, long_qty=long_qty, symbol=sym)
            out["hedge_readiness"] = readiness
            timing.mark("hedge_readiness")
            timing.mark("state_persistence")
            timing.mark("setup_lock_released")
            timing.meta["rest_calls_inside_setup_lock"] = rest_calls_inside_setup_lock
            if "setup_lock_acquired" in timing.marks_ms:
                timing.meta["setup_lock_hold_ms"] = round(
                    timing.marks_ms["setup_lock_released"] - timing.marks_ms["setup_lock_acquired"],
                    2,
                )

            append_audit_event(
                symbol=sym,
                live_setup_id=live_setup_id,
                event_type="autonomous_fill_timing",
                payload={
                    **timing.to_audit_payload(),
                    "promoted": bool(out.get("pending_entry_reconcile", {}).get("promoted_to_real_session")),
                    "hedge_would_run": readiness.get("hedge_execution_would_run"),
                    "actual_exchange_writes": out["actual_exchange_writes"],
                    "observe_only": observe_only(),
                },
            )
    return out


def _reconcile_loop() -> None:
    global _LAST_RECONCILE_AT
    interval = autonomous_reconcile_interval_sec()
    while not _STOP.is_set():
        _STOP.wait(0.25)
        # drain wakes first
        while _WAKE_QUEUE and not _STOP.is_set():
            sym, sid, hint = _WAKE_QUEUE.popleft()
            try:
                reconcile_owned_session(sym, sid, wake_hint=hint)
            except Exception as exc:
                logger.error("autonomous wake reconcile %s %s: %s", sym, sid, exc, exc_info=True)
        now = time.monotonic()
        if not hasattr(_reconcile_loop, "_last_pass"):
            _reconcile_loop._last_pass = 0.0  # type: ignore[attr-defined]
        boost = interval / 3.0 if autonomous_ws_disconnect_rest_boost() and not _WS_CONNECTED else interval
        if now - _reconcile_loop._last_pass < boost:  # type: ignore[attr-defined]
            continue
        _reconcile_loop._last_pass = now  # type: ignore[attr-defined]
        sessions = list(iter_owned_real_sessions())
        if not sessions:
            continue
        for sym, sid, _doc in sessions:
            if _STOP.is_set():
                break
            try:
                reconcile_owned_session(sym, sid)
            except Exception as exc:
                logger.error("autonomous periodic reconcile %s %s: %s", sym, sid, exc, exc_info=True)
        _LAST_RECONCILE_AT = utc_now()
        counts = count_owned_sessions()
        save_worker_status(
            {
                "autonomous_worker": {
                    "last_reconcile_at": _LAST_RECONCILE_AT,
                    "pending_sessions": counts["pending_sessions"],
                    "active_sessions": counts["active_sessions"],
                    "queue_depth": queue_depth(),
                    "wake_queue_depth": len(_WAKE_QUEUE),
                    "quarantine_count": len(_QUARANTINE),
                    "observe_only": autonomous_observe_only(),
                    "execution_armed": False if autonomous_observe_only() else None,
                }
            }
        )


def start_autonomous_worker_background() -> bool:
    """Idempotent in-process start (dashboard startup)."""
    global _STARTED, _WS_THREAD, _RECONCILE_THREAD
    if not autonomous_worker_enabled():
        logger.info("HLM autonomous worker disabled (HLM_AUTONOMOUS_WORKER_ENABLED=0)")
        return False
    with _START_LOCK:
        if _STARTED:
            return True
        if not _INPROC_LOCK.acquire(blocking=False):
            logger.warning("HLM autonomous worker in-process lock busy")
            return False
        _STOP.clear()
        _WS_THREAD = threading.Thread(target=_run_ws_loop, name="hlm-autonomous-ws", daemon=True)
        _RECONCILE_THREAD = threading.Thread(target=_reconcile_loop, name="hlm-autonomous-reconcile", daemon=True)
        _WS_THREAD.start()
        _RECONCILE_THREAD.start()
        _STARTED = True
        save_worker_status(
            {
                "autonomous_worker": {
                    "running": True,
                    "started_at": utc_now(),
                    "observe_only": autonomous_observe_only(),
                    "mode": "dashboard_singleton",
                },
                "verification": {"live_fill_processing": "AUTONOMOUS_OBSERVE_RECONCILE_V1"},
            }
        )
        logger.info(
            "HLM autonomous worker started (observe_only=%s)",
            autonomous_observe_only(),
        )
        return True


def autonomous_worker_status_snapshot() -> dict[str, Any]:
    counts = count_owned_sessions()
    return {
        "running": worker_running(),
        "observe_only": autonomous_observe_only(),
        "ws_connected": _WS_CONNECTED,
        "queue_depth": queue_depth(),
        "wake_queue_depth": len(_WAKE_QUEUE),
        "last_reconcile_at": _LAST_RECONCILE_AT,
        "pending_sessions": counts["pending_sessions"],
        "active_sessions": counts["active_sessions"],
        "quarantine_count": len(_QUARANTINE),
        "exec_dir": str(resolve_real_exec_dir()),
    }


# test hooks
def inject_ws_message_for_tests(msg: dict[str, Any]) -> list[dict[str, Any]]:
    sessions = list(iter_owned_real_sessions())
    return analyze_ws_message_for_sessions(msg, sessions, seen_exec_ids=_SEEN_EXEC_IDS)


def drain_wake_queue_for_tests() -> list[tuple[str, str, dict[str, Any]]]:
    out: list[tuple[str, str, dict[str, Any]]] = []
    while _WAKE_QUEUE:
        out.append(_WAKE_QUEUE.popleft())
    return out