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
from hlm.persistence.real_session_store import load_real_session, resolve_real_exec_dir
from hlm.positions.reconcile_probe import probe_long_qty_from_reconcile
from hlm.reconciliation.flat_position_lifecycle import (
    can_skip_flat_reconcile_on_priority_confirmed_long,
    needs_flat_position_lifecycle_reconcile,
    reconcile_flat_position_lifecycle_session,
)
from hlm.reconciliation.position_authority_integration import (
    attach_position_authority,
    update_position_authority_from_hints,
    update_position_authority_from_reconcile,
    ws_position_hint_from_probe,
)
from hlm.exchange.bybit.websocket.private.entry_fill_match import analyze_ws_message_for_sessions
from hlm.exchange.bybit.websocket.private.wake_scheduling import (
    finish_ingestion_wake_cycle,
    is_ws_lifecycle_followup_wake,
    is_ws_private_ingestion_wake,
    mark_ingestion_wake_consumed,
    note_ingestion_wake_lock_busy,
    schedule_lifecycle_followup_wake,
    schedule_private_ws_ingestion_wakes_for_message,
)

from .hlm_private_websocket_runtime_shim_v1 import _wire_private_websocket_runtime_ports
from .hlm_live_worker_queue_v1 import serialized_setup
from .hlm_worker_status_v1 import save_worker_status, utc_now

_wire_private_websocket_runtime_ports()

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
_WS_START_REQUEST = threading.Event()
_PRIVATE_WS_START_REASON: str | None = None


def queue_depth() -> int:
    return len(MESSAGE_QUEUE)


def _priority_p1hfg_dispatch_required(
    *,
    preview: dict[str, Any] | None,
    long_qty: Decimal,
) -> bool:
    """Authorized initial hedge open must run even on P1HF-E priority skip_heavy_lifecycle."""
    if autonomous_observe_only():
        return False
    if long_qty <= 0:
        return False
    from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
    from .hlm_hedge_execution_scope_v1 import hedge_scope_is_initial_p1hfg_only
    from .hlm_live_entry_preparation_v1 import hedge_auto_placement_allowed, is_entry_only_preview

    if not hedge_execution_writes_allowed() or not hedge_scope_is_initial_p1hfg_only():
        return False
    if not preview or is_entry_only_preview(preview) or not hedge_auto_placement_allowed(preview):
        return False
    return True


def enqueue_ws_message(msg: dict[str, Any]) -> None:
    try:
        from .hlm_execution_trace_obs_v1 import (
            attach_receiver_envelope,
            emit_raw_private_message_once,
            record_bounded_deque_append,
        )

        wrapped = attach_receiver_envelope(msg if isinstance(msg, dict) else {})
        emit_raw_private_message_once(wrapped)
        record_bounded_deque_append(
            MESSAGE_QUEUE,
            wrapped,
            queue_name="MESSAGE_QUEUE",
            capacity=4000,
        )
        return
    except Exception:
        pass
    MESSAGE_QUEUE.append(msg)


def dispatch_priority_hedge_after_confirmed_long(
    symbol: str,
    live_setup_id: str,
    *,
    confirmed_long_qty: Decimal | str,
    primary_side: str = "long",
    order_id: str = "",
    source: str = "market_entry_order_confirmed",
) -> dict[str, Any]:
    """Same priority path as WS fill wake — immediate reconcile, hedge_dispatch_only when eligible."""
    sym = symbol.upper()
    token = str(order_id or live_setup_id).strip() or live_setup_id
    hint = {
        "exec_id": f"{source}:{token}",
        "symbol": sym,
        "live_setup_id": live_setup_id,
        ("confirmed_short_qty" if primary_side == "short"
         else "confirmed_long_qty"): str(confirmed_long_qty),
        "source": source,
    }
    _schedule_wake(sym, live_setup_id, hint)
    try:
        return reconcile_owned_session(sym, live_setup_id, wake_hint=hint)
    except Exception as exc:
        logger.warning("priority hedge dispatch failed %s %s: %s", sym, live_setup_id, exc, exc_info=True)
        return {"ok": False, "error": str(exc)[:200]}


def worker_running() -> bool:
    return _STARTED and not _STOP.is_set()


def _worker_shutdown_join_budget_sec() -> float:
    raw = os.getenv("HLM_WORKER_SHUTDOWN_JOIN_SEC", "5")
    try:
        val = float(raw)
    except (TypeError, ValueError):
        val = 5.0
    return max(0.1, min(val, 60.0))


def stop_autonomous_worker() -> None:
    _STOP.set()
    try:
        save_worker_status(
            {
                "autonomous_worker": {
                    "running": False,
                    "stopped_at": utc_now(),
                    "observe_only": autonomous_observe_only(),
                }
            }
        )
    except Exception:
        logger.warning("autonomous worker status persist failed during stop", exc_info=True)
    try:
        current = threading.current_thread()
        deadline = time.monotonic() + _worker_shutdown_join_budget_sec()
        for label, th_ref in (
            ("hlm-autonomous-ws", _WS_THREAD),
            ("hlm-autonomous-reconcile", _RECONCILE_THREAD),
        ):
            th = th_ref
            if th is None or not th.is_alive():
                continue
            if th is current:
                logger.warning("autonomous worker stop skipped self-join on %s", label)
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning(
                    "autonomous worker thread %s still alive after shutdown join budget exhausted",
                    label,
                )
                continue
            th.join(timeout=remaining)
            if th.is_alive():
                logger.warning(
                    "autonomous worker thread %s still alive after %.2fs join timeout",
                    label,
                    max(remaining, 0.0),
                )
    finally:
        try:
            from .hlm_observability_runtime_bootstrap_v1 import shutdown_dashboard_observability

            shutdown_dashboard_observability()
        except Exception:
            logger.warning("HLM observability shutdown failed after worker stop", exc_info=True)


def schedule_order_lifecycle_wake(hint: dict[str, Any]) -> None:
    """Priority reconcile wake from order.linear lifecycle (direction-neutral)."""
    sym = str(hint.get("symbol") or "").upper()
    sid = str(hint.get("live_setup_id") or "")
    if sym and sid:
        _schedule_wake(sym, sid, hint)


def _schedule_wake(symbol: str, live_setup_id: str, hint: dict[str, Any]) -> None:
    sym = symbol.upper()
    enriched = {
        **hint,
        "queue_enqueued_mono": time.monotonic(),
        "queue_enqueued_utc": utc_now(),
    }
    item = (sym, live_setup_id, enriched)
    try:
        from .hlm_execution_trace_obs_v1 import record_bounded_deque_append

        record_bounded_deque_append(
            _WAKE_QUEUE,
            item,
            queue_name="WAKE_QUEUE",
            capacity=500,
            left=bool(hint.get("exec_id")),
        )
        return
    except Exception:
        pass
    if hint.get("exec_id"):
        _WAKE_QUEUE.appendleft(item)
    else:
        _WAKE_QUEUE.append(item)


def _wake_pending_for(symbol: str, live_setup_id: str) -> bool:
    sym = symbol.upper()
    return any(w[0] == sym and w[1] == live_setup_id for w in _WAKE_QUEUE)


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
    ingest_scheduled = schedule_private_ws_ingestion_wakes_for_message(
        msg,
        sessions,
        schedule_wake=_schedule_wake,
    )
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
        hint = {**hint, "correlation_id": f"hlm-ws-fill:{hint['symbol']}:{hint.get('exec_id') or 'none'}"}
        _schedule_wake(hint["symbol"], hint["live_setup_id"], hint)
        record_worker_wake(ws_hint=True)
    if not wakes:
        record_worker_wake(ws_hint=False)
    save_worker_status(
        {
            "ws": {"last_event_at": utc_now(), "queue_depth": queue_depth()},
            "autonomous_worker": {
                "last_execution_wake_count": len(wakes),
                "last_ingestion_wake_count": ingest_scheduled,
                "last_ws_recv_at": utc_now(),
            },
            "ws_execution_telemetry": ws_telemetry_snapshot(),
        }
    )


def _immediate_private_ws_recovery_required() -> bool:
    """Active/pending REAL sessions need WS without waiting for HLM panel open."""
    counts = count_owned_sessions()
    return counts["active_sessions"] > 0 or counts["pending_sessions"] > 0


def _private_ws_connect_permitted() -> bool:
    """Read-only private WS is independent of REAL order-write arming."""
    if os.environ.get("HLM_PRIVATE_READ_ENABLED", "").strip() != "1":
        return False
    return True


def request_autonomous_private_ws_start(*, reason: str = "ensure") -> bool:
    global _PRIVATE_WS_START_REASON
    if os.environ.get("HLM_AUTONOMOUS_WS_ENABLED", "1").strip() == "0":
        return False
    _PRIVATE_WS_START_REASON = (reason or "ensure")[:120]
    _WS_START_REQUEST.set()
    save_worker_status(
        {
            "autonomous_worker": {
                "private_ws_start_requested": True,
                "private_ws_start_reason": _PRIVATE_WS_START_REASON,
            }
        }
    )
    return True


def private_ws_start_requested() -> bool:
    return _WS_START_REQUEST.is_set()


def _run_ws_loop() -> None:
    global _WS_CONNECTED
    if os.environ.get("HLM_AUTONOMOUS_WS_ENABLED", "1").strip() == "0":
        return
    from .hlm_worker_ws_v1 import HlmWorkerWsClient

    client = HlmWorkerWsClient(_on_ws_message)

    async def _main() -> None:
        global _WS_CONNECTED
        while not _STOP.is_set():
            if not _private_ws_connect_permitted():
                await asyncio.sleep(2)
                continue
            if not (_WS_START_REQUEST.is_set() or _immediate_private_ws_recovery_required()):
                await asyncio.sleep(1)
                continue
            try:
                await client.run(probe_seconds=None)
            except Exception as exc:
                logger.warning("autonomous WS loop ended: %s", exc)
            _WS_CONNECTED = False
            from .hlm_private_ws_readiness_v1 import load_worker_status, sync_legacy_ws_offline_evidence

            st = load_worker_status()
            raw = dict(st.get("private_ws_readiness") or {})
            ws = dict(st.get("ws") or {})
            epoch = int(raw.get("connection_epoch") or ws.get("connection_epoch") or 0)
            sync_legacy_ws_offline_evidence(
                connection_epoch=epoch,
                reconnect_count=ws.get("reconnect_count"),
            )
            if _STOP.is_set():
                break
            await asyncio.sleep(2)

    try:
        asyncio.run(_main())
    except Exception as exc:
        logger.error("HLM autonomous WS thread exit: %s", exc)


class _ReconcileHalt(Exception):
    """Stop this periodic tick without using pre-yield snapshots."""


def _reconcile_yield_boundary(
    boundary: str,
    *,
    out: dict[str, Any],
    timing: Any,
    executor: Any = None,
    refetch_positions: bool = False,
) -> dict[str, Any] | None:
    from .hlm_setup_cooperative_yield_v1 import CooperativeYieldAbort, note_periodic_yield_boundary

    try:
        refreshed = note_periodic_yield_boundary(
            boundary,
            refetch_positions=refetch_positions,
            executor=executor,
        )
    except CooperativeYieldAbort as exc:
        out["ok"] = True
        out["yield_recovery"] = exc.reason
        out["cooperative_yield"] = dict(exc.meta)
        out["continuation"] = "safe_reconcile_recovery"
        timing.meta["cooperative_yield"] = dict(exc.meta)
        raise _ReconcileHalt() from exc
    if not refreshed:
        return None
    timing.meta["cooperative_yield"] = dict(refreshed["meta"])
    out["cooperative_yield"] = dict(refreshed["meta"])
    if not refreshed.get("continue_reconcile"):
        out["session_closed_during_yield"] = True
        out["continuation"] = refreshed.get("stop_reason")
        raise _ReconcileHalt()
    return refreshed


def reconcile_owned_session(
    symbol: str,
    live_setup_id: str,
    *,
    wake_hint: dict[str, Any] | None = None,
    exec_root: Any = None,
) -> dict[str, Any]:
    """REST/session reconcile for one owned session (no browser)."""
    from .hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
    from .hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_execution_runtime_ports()
    _wire_reconciliation_runtime_ports()
    from .hlm_autonomous_worker_config_v1 import autonomous_observe_only as observe_only
    from .hlm_live_pending_entry_v1 import reconcile_pending_entry_session
    from .hlm_live_real_session_v1 import HlmLiveRealSession
    from .hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from .hlm_setup_cooperative_yield_v1 import CooperativeYieldAbort
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    sym = symbol.upper()
    ingest_wake = is_ws_private_ingestion_wake(wake_hint)
    priority_ws = bool(wake_hint and wake_hint.get("exec_id"))
    background_periodic = wake_hint is None
    correlation = None
    if wake_hint and wake_hint.get("correlation_id"):
        correlation = str(wake_hint["correlation_id"])
    out: dict[str, Any] = {"ok": True, "symbol": sym, "live_setup_id": live_setup_id, "actual_exchange_writes": 0}
    with autonomous_fill_timing_scope(
        symbol=sym, live_setup_id=live_setup_id, correlation_id=correlation
    ) as timing:
        timing.mark_wall("reconcile_started")
        timing.mark("worker_wake")
        dequeue_mono = time.monotonic()
        if wake_hint:
            timing.meta["exec_id"] = wake_hint.get("exec_id")
            timing.meta["exec_time"] = wake_hint.get("exec_time")
            timing.meta["ws_recv_ms"] = wake_hint.get("ws_recv_ms")
            if wake_hint.get("exec_time"):
                timing.meta["exchange_exec_time_ms"] = wake_hint.get("exec_time")
            timing.meta["ws_hint"] = True
            timing.meta["priority_ws_fill"] = priority_ws
            enq = wake_hint.get("queue_enqueued_mono")
            if isinstance(enq, (int, float)):
                timing.meta["queue_wait_ms"] = round((dequeue_mono - float(enq)) * 1000.0, 2)
                timing.mark("queue_dequeued")
            if wake_hint.get("queue_enqueued_utc"):
                timing.wall_utc["queue_enqueued"] = str(wake_hint["queue_enqueued_utc"])
        if ingest_wake:
            timing.meta["reconcile_mode"] = "ws_private_ingestion"
        elif is_ws_lifecycle_followup_wake(wake_hint):
            timing.meta["reconcile_mode"] = "ws_lifecycle_followup"
        else:
            timing.meta["reconcile_mode"] = (
                "priority_ws_fill" if priority_ws else ("background_periodic" if background_periodic else "wake")
            )
        lock_blocking = priority_ws
        if ingest_wake:
            lock_blocking = False
        _yield_hold = None
        _yield_token = None
        if background_periodic:
            from .hlm_live_worker_queue_v1 import lock_for
            from .hlm_setup_cooperative_yield_v1 import (
                LockHold,
                PeriodicYieldContext,
                bind_periodic_yield,
                cooperative_yield_enabled,
            )

            if cooperative_yield_enabled():
                _yield_hold = LockHold()
                _yield_token = bind_periodic_yield(
                    PeriodicYieldContext(
                        symbol=sym,
                        live_setup_id=live_setup_id,
                        hold=_yield_hold,
                        lock=lock_for(sym, live_setup_id),
                        exec_root=exec_root,
                    )
                )
        try:
            with serialized_setup(sym, live_setup_id, blocking=lock_blocking, lock_hold=_yield_hold) as lock_acquired:
                if not lock_acquired:
                    from .hlm_ws_execution_telemetry_v1 import record_reconcile_deferred

                    record_reconcile_deferred("setup_lock_busy")
                    if ingest_wake:
                        note_ingestion_wake_lock_busy(sym, live_setup_id)
                        finish_ingestion_wake_cycle(
                            sym,
                            live_setup_id,
                            message_queue_depth=queue_depth(),
                            schedule_wake=_schedule_wake,
                        )
                    out["reconcile_deferred"] = "setup_lock_busy"
                    out["ok"] = True
                    timing.mark("setup_lock_busy")
                    return out
                timing.mark("setup_lock_acquired")
                timing.mark_wall("lock_acquired")
                rest_calls_inside_setup_lock = 0
                try:
                    doc = load_real_session(sym, live_setup_id, root=exec_root) or {}
                    preview_root = resolve_live_preview_dir()
                    preview = load_preview(sym, live_setup_id, root=preview_root)
                    sess = HlmLiveRealSession.open(sym, live_setup_id, preview_root=preview_root)
                    executor = sess.executor
                    timing.mark("session_loaded")
                    if ingest_wake:
                        try:
                            from .hlm_execution_trace_v1 import trace_emit

                            trace_emit(
                                stage="worker",
                                event_type="ws_ingestion_wake_consumed",
                                payload={
                                    "symbol": sym,
                                    "live_setup_id": live_setup_id,
                                    "message_queue_depth": queue_depth(),
                                },
                                symbol=sym,
                                live_setup_id=live_setup_id,
                            )
                        except Exception:
                            pass
                        mark_ingestion_wake_consumed(sym, live_setup_id)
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
                                priority_ws_fill=False,
                                background_periodic=False,
                            )
                            out["pending_entry_reconcile"] = rec
                            out["actual_exchange_writes"] += int(rec.get("actual_exchange_writes") or 0)
                            timing.mark("pending_reconcile_done")
                            doc = load_real_session(sym, live_setup_id, root=exec_root) or doc
                        tick: dict[str, Any] = {"ok": True, "actual_exchange_writes": 0, "ws_ingest_only": True}
                        if real_session_active(sym, live_setup_id):
                            tick = process_real_worker_tick(
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                setup_id=live_setup_id,
                                executor=executor,
                                observe_only=observe_only(),
                                ws_ingest_only=True,
                            )
                            out["worker_tick"] = tick
                            out["actual_exchange_writes"] += int(tick.get("actual_exchange_writes") or 0)
                            if tick.get("lifecycle_followup"):
                                schedule_lifecycle_followup_wake(
                                    sym,
                                    live_setup_id,
                                    schedule_wake=_schedule_wake,
                                    reason=str(tick.get("lifecycle_followup_reason") or "post_ingest"),
                                )
                        finish_ingestion_wake_cycle(
                            sym,
                            live_setup_id,
                            message_queue_depth=queue_depth(),
                            schedule_wake=_schedule_wake,
                        )
                        timing.mark("worker_tick_done")
                        timing.meta["ws_ingest_only"] = True
                        timing.mark_wall("audit_persisted")
                        append_audit_event(
                            symbol=sym,
                            live_setup_id=live_setup_id,
                            event_type="autonomous_fill_timing",
                            payload={
                                **timing.to_audit_payload(),
                                "ws_ingest_only": True,
                                "actual_exchange_writes": out["actual_exchange_writes"],
                                "observe_only": observe_only(),
                                "audit_ts_marks_end_of_reconcile": True,
                            },
                        )
                        timing.mark("setup_lock_released")
                        timing.mark_wall("lock_released")
                        raise _ReconcileHalt()
                    _refreshed = _reconcile_yield_boundary(
                        "before_pending_entry",
                        out=out,
                        timing=timing,
                        executor=executor,
                    )
                    if _refreshed:
                        doc = _refreshed["session"]
                        preview = _refreshed["preview"]

                    promoted_long_qty = Decimal("0")
                    is_short = (
                        str(doc.get("primary_side") or (preview or {}).get("primary_side") or "long").lower()
                        == "short"
                    )
                    if priority_ws and wake_hint:
                        probe = (
                            wake_hint.get("confirmed_short_qty") or wake_hint.get("short_qty_probe")
                            if is_short
                            else (wake_hint.get("confirmed_long_qty") or wake_hint.get("long_qty_probe"))
                        )
                        if probe is not None:
                            try:
                                promoted_long_qty = Decimal(str(probe))
                            except Exception:
                                promoted_long_qty = Decimal("0")
                    priority_entry_qty_probe: Decimal | None = None
                    if priority_ws and wake_hint and promoted_long_qty > 0:
                        priority_entry_qty_probe = promoted_long_qty
                    if pending_entry_session_active(doc):
                        rest_calls_inside_setup_lock += 1
                        timing.mark_wall("rest_confirmation_start")
                        rec = reconcile_pending_entry_session(
                            symbol=sym,
                            live_setup_id=live_setup_id,
                            doc=dict(doc),
                            executor=executor,
                            preview=preview,
                            preview_root=preview_root,
                            persist_preview=True,
                            priority_ws_fill=priority_ws,
                            background_periodic=background_periodic and not priority_ws,
                            priority_entry_qty_probe=priority_entry_qty_probe,
                        )
                        timing.mark_wall("rest_confirmation_end")
                        out["pending_entry_reconcile"] = rec
                        out["actual_exchange_writes"] += int(rec.get("actual_exchange_writes") or 0)
                        timing.mark("pending_reconcile_done")
                        if rec.get("promoted_to_real_session"):
                            timing.mark_wall("session_promotion")
                            from .hlm_ws_execution_telemetry_v1 import record_promotion

                            via = "ws_hint" if wake_hint and wake_hint.get("exec_id") else "rest_fallback"
                            record_promotion(via=via)
                        try:
                            if is_short:
                                promoted_long_qty = Decimal(str(rec.get("short_qty_probe") or "0"))
                            else:
                                promoted_long_qty = Decimal(str(rec.get("long_qty_probe") or "0"))
                        except Exception:
                            promoted_long_qty = Decimal("0")
                        doc = load_real_session(sym, live_setup_id, root=exec_root) or doc

                    _refreshed = _reconcile_yield_boundary(
                        "after_pending_entry",
                        out=out,
                        timing=timing,
                        executor=executor,
                    )
                    if _refreshed:
                        doc = _refreshed["session"]
                        preview = _refreshed["preview"]

                    skip_heavy_lifecycle = priority_ws and pending_entry_session_active(doc) is False and promoted_long_qty > 0

                    skip_flat_on_priority_long = can_skip_flat_reconcile_on_priority_confirmed_long(
                        priority_ws_fill=priority_ws,
                        promoted_long_qty=promoted_long_qty,
                        session=doc,
                    )
                    if needs_flat_position_lifecycle_reconcile(doc) and not (priority_ws and pending_entry_session_active(doc)):
                        if skip_flat_on_priority_long:
                            out["flat_position_reconcile"] = {
                                "ok": True,
                                "skipped": "priority_ws_confirmed_long_flat_ineligible",
                                "deferred": True,
                            }
                            timing.meta["flat_reconcile_skipped"] = "priority_ws_confirmed_long"
                            timing.mark("flat_reconcile_done")
                        else:
                            rest_calls_inside_setup_lock += 1
                            from research_charts.workspace_session import get_workspace

                            from .hlm_live_real_worker_bridge_v1 import get_engine

                            _flat_base = live_setup_id.replace("-live", "")
                            _flat_engine = get_engine(symbol=sym, setup_id=live_setup_id)
                            _flat_worker_state = _flat_engine.ensure_setup(sym, _flat_base)
                            _flat_engine._load_fills(_flat_worker_state)
                            _session_tg = int(doc.get("trade_generation") or 1)
                            if (
                                _flat_worker_state.recorded_trade_generation is not None
                                and int(_flat_worker_state.recorded_trade_generation) != _session_tg
                            ):
                                flat = {
                                    "ok": False,
                                    "blocked": True,
                                    "reason": "worker_session_trade_generation_mismatch",
                                    "session_trade_generation": _session_tg,
                                    "worker_recorded_trade_generation": int(
                                        _flat_worker_state.recorded_trade_generation
                                    ),
                                }
                            else:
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
                                    workspace=get_workspace(),
                                    worker_state=_flat_worker_state,
                                )
                            out["flat_position_reconcile"] = flat
                            timing.mark("flat_reconcile_done")
                            doc = load_real_session(sym, live_setup_id, root=exec_root) or doc
                            if flat.get("released") and preview is not None:
                                try:
                                    from .hlm_live_drawing_ownership_release_v1 import (
                                        maybe_repair_stale_real_hedge_drawings_light,
                                    )

                                    post_flat_repair = maybe_repair_stale_real_hedge_drawings_light(
                                        get_workspace(),
                                        symbol=sym,
                                        live_setup_id=live_setup_id,
                                        session=dict(doc),
                                        preview=preview,
                                        executor=executor,
                                        operator="hlm_autonomous_worker_post_flat_repair",
                                    )
                                    if post_flat_repair:
                                        out["post_flat_drawing_repair"] = post_flat_repair
                                except Exception:
                                    pass

                    _refreshed = _reconcile_yield_boundary(
                        "after_flat_reconcile",
                        out=out,
                        timing=timing,
                        executor=executor,
                    )
                    if _refreshed:
                        doc = _refreshed["session"]
                        preview = _refreshed["preview"]

                    long_qty = promoted_long_qty
                    periodic_positions_reconcile: dict[str, Any] | None = None
                    if long_qty <= 0 and not (priority_ws and promoted_long_qty > 0):
                        try:
                            rest_calls_inside_setup_lock += 1
                            rec = executor.reconcile_positions(symbol=sym)
                            periodic_positions_reconcile = rec

                            if rec.get("ok"):
                                if is_short:
                                    from hlm.positions.reconcile_probe import probe_quantities_from_reconcile
                                    probe = probe_quantities_from_reconcile(rec, symbol=sym)
                                    probed = Decimal(str(probe.get("short_qty") or "0")) if probe.get("ok") else Decimal("0")
                                else:
                                    probed = probe_long_qty_from_reconcile(rec, symbol=sym)
                                if probed > 0:
                                    long_qty = probed
                            else:
                                out["position_probe_error"] = str(rec.get("reason") or "reconcile_failed")[:120]
                        except Exception as exc:
                            out["position_probe_error"] = str(exc)[:120]
                    if periodic_positions_reconcile is not None or (priority_ws and promoted_long_qty > 0):
                        if periodic_positions_reconcile is not None:
                            _, auth_bundle = update_position_authority_from_reconcile(
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                trade_generation=doc.get("trade_generation"),
                                reconcile=periodic_positions_reconcile,
                                ws_position_hint=ws_position_hint_from_probe(
                                    long_qty=promoted_long_qty if not is_short and promoted_long_qty > 0 else None,
                                    short_qty=promoted_long_qty if is_short and promoted_long_qty > 0 else None,
                                    source="worker_promoted_long",
                                ),
                            )
                        else:
                            auth_bundle = update_position_authority_from_hints(
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                trade_generation=doc.get("trade_generation"),
                                ws_position_hint=ws_position_hint_from_probe(
                                    long_qty=promoted_long_qty if not is_short else None,
                                    short_qty=promoted_long_qty if is_short else None,
                                    source="worker_priority_ws",
                                ),
                            )
                            if priority_ws and promoted_long_qty > 0:
                                timing.meta["position_probe_reused"] = True
                        attach_position_authority(out, auth_bundle)
                    timing.mark("position_confirmation")
                    _refreshed = _reconcile_yield_boundary(
                        "after_position_confirmation",
                        out=out,
                        timing=timing,
                        executor=executor,
                        refetch_positions=True,
                    )
                    if _refreshed:
                        doc = _refreshed["session"]
                        preview = _refreshed["preview"]
                        _pos = (_refreshed.get("meta") or {}).get("position_refresh") or {}
                        if _pos.get("ok"):
                            if is_short:
                                from hlm.positions.reconcile_probe import probe_quantities_from_reconcile
                                probe = probe_quantities_from_reconcile(_pos, symbol=sym)
                                _probed = Decimal(str(probe.get("short_qty") or "0")) if probe.get("ok") else Decimal("0")
                            else:
                                _probed = probe_long_qty_from_reconcile(_pos, symbol=sym)
                            long_qty = _probed if _probed > 0 else Decimal("0")
                        else:
                            long_qty = Decimal("0")

                    run_priority_hedge_only = (
                        skip_heavy_lifecycle
                        and real_session_active(sym, live_setup_id)
                        and _priority_p1hfg_dispatch_required(preview=preview, long_qty=long_qty)
                    )
                    from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending

                    run_full_worker_tick = (
                        (real_session_active(sym, live_setup_id) or session_accounting_recovery_pending(doc))
                        and not skip_heavy_lifecycle
                    )
                    if run_full_worker_tick or run_priority_hedge_only:
                        from .hlm_hedge_worker_snapshot_v1 import fetch_worker_open_orders

                        worker_open_snap = fetch_worker_open_orders(sym, executor)
                        confirmed_long = long_qty if priority_ws and promoted_long_qty > 0 else None
                        worker_long_hint = long_qty if long_qty > 0 and confirmed_long is None else None
                        try:
                            from .hlm_execution_trace_v1 import trace_accounting_flow

                            trace_accounting_flow(
                                event_type="worker_position_probe",
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                payload={
                                    "promoted_long_qty": format(promoted_long_qty, "f"),
                                    "long_qty_after_probe": format(long_qty, "f"),
                                    "priority_ws": priority_ws,
                                    "position_probe_reused": timing.meta.get("position_probe_reused"),
                                    "position_probe_error": out.get("position_probe_error"),
                                    "confirmed_long_qty": format(confirmed_long, "f") if confirmed_long is not None else None,
                                    "worker_position_long_hint": format(worker_long_hint, "f")
                                    if worker_long_hint is not None
                                    else None,
                                    "audit_finding_3": "promoted_long_qty defaults to 0; bridge takes positive hints only",
                                },
                            )
                        except Exception:
                            pass
                        try:
                            tick = process_real_worker_tick(
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                setup_id=live_setup_id,
                                executor=executor,
                                observe_only=observe_only(),
                                open_orders=worker_open_snap.as_list() if worker_open_snap.ok else None,
                                hedge_dispatch_only=run_priority_hedge_only,
                                confirmed_long_qty=confirmed_long if not is_short else None,
                                confirmed_short_qty=confirmed_long if is_short else None,
                                worker_position_long_qty=worker_long_hint if not is_short else None,
                                worker_position_short_qty=worker_long_hint if is_short else None,
                            )
                        except CooperativeYieldAbort as exc:
                            out["ok"] = True
                            out["yield_recovery"] = exc.reason
                            out["cooperative_yield"] = dict(exc.meta)
                            out["continuation"] = "safe_reconcile_recovery"
                            timing.meta["cooperative_yield"] = dict(exc.meta)
                            raise _ReconcileHalt() from exc
                        except Exception as exc:
                            import traceback

                            from .hlm_worker_execution_fault_v1 import record_worker_execution_fault

                            tb = traceback.format_exc()
                            record_worker_execution_fault(
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                stage="autonomous_worker_tick",
                                error_type=type(exc).__name__,
                                message=str(exc),
                                extra={"traceback": tb[:2000]},
                            )
                            append_audit_event(
                                symbol=sym,
                                live_setup_id=live_setup_id,
                                event_type="execution_fault",
                                payload={
                                    "stage": "autonomous_worker_tick",
                                    "error_type": type(exc).__name__,
                                    "message": str(exc)[:500],
                                    "traceback": tb[:2000],
                                },
                            )
                            tick = {
                                "ok": False,
                                "execution_fault": type(exc).__name__,
                                "message": str(exc)[:200],
                                "actual_exchange_writes": 0,
                            }
                            out["worker_tick_error"] = tick
                        else:
                            out["worker_tick"] = tick
                            out["actual_exchange_writes"] += int(tick.get("actual_exchange_writes") or 0)
                            if tick.get("yield_recovery"):
                                out["yield_recovery"] = tick.get("yield_recovery")
                                out["continuation"] = tick.get("continuation")
                            if tick.get("cooperative_yield"):
                                out["cooperative_yield"] = tick.get("cooperative_yield")
                            if tick.get("execution_fault"):
                                out["worker_tick_error"] = tick
                        timing.mark("worker_tick_done")
                        if run_priority_hedge_only:
                            timing.meta["priority_hedge_dispatch_only"] = True

                    readiness = compute_hedge_readiness_observe(preview=preview, long_qty=long_qty, symbol=sym, primary_side="short" if is_short else "long")
                    out["hedge_readiness"] = readiness
                    timing.mark("hedge_readiness")
                    timing.mark_wall("hedge_readiness")
                    timing.mark_wall("state_persistence")
                    timing.mark("state_persistence")
                except _ReconcileHalt:
                    readiness = out.get("hedge_readiness") or {}
                timing.meta["rest_calls_inside_setup_lock"] = rest_calls_inside_setup_lock
                timing.mark_wall("audit_persisted")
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
                        "audit_ts_marks_end_of_reconcile": True,
                    },
                )
            timing.mark("setup_lock_released")
            timing.mark_wall("lock_released")
            if "setup_lock_acquired" in timing.marks_ms:
                timing.meta["setup_lock_hold_ms"] = round(
                    timing.marks_ms["setup_lock_released"] - timing.marks_ms["setup_lock_acquired"],
                    2,
                )
                try:
                    from .hlm_execution_trace_obs_v1 import emit_stage_duration

                    wait_ms = None
                    if "setup_lock_wait" in timing.marks_ms and "setup_lock_acquired" in timing.marks_ms:
                        wait_ms = round(
                            timing.marks_ms["setup_lock_acquired"]
                            - timing.marks_ms.get("setup_lock_wait", timing.marks_ms["setup_lock_acquired"]),
                            2,
                        )
                    emit_stage_duration(
                        stage_name="setup_lock",
                        duration_ms=timing.meta["setup_lock_hold_ms"],
                        extra={
                            "hold_ms": timing.meta["setup_lock_hold_ms"],
                            "wait_ms": wait_ms,
                            "emitted_after_lock_release": True,
                        },
                    )
                except Exception:
                    pass
        finally:
            if _yield_token is not None:
                from .hlm_setup_cooperative_yield_v1 import unbind_periodic_yield

                unbind_periodic_yield(_yield_token)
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
            if _wake_pending_for(sym, sid):
                continue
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
    try:
        from .hlm_observability_runtime_bootstrap_v1 import ensure_dashboard_observability_configured

        ensure_dashboard_observability_configured()
    except Exception:
        pass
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
        if _immediate_private_ws_recovery_required():
            request_autonomous_private_ws_start(reason="active_session_recovery")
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
        "private_ws_start_requested": _WS_START_REQUEST.is_set(),
        "private_ws_immediate_recovery": _immediate_private_ws_recovery_required(),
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


def simulate_private_ws_message_for_tests(msg: dict[str, Any]) -> None:
    """Production-equivalent enqueue + entry wakes + private-topic ingestion wakes."""
    _on_ws_message(msg)


def drain_wake_queue_for_tests() -> list[tuple[str, str, dict[str, Any]]]:
    out: list[tuple[str, str, dict[str, Any]]] = []
    while _WAKE_QUEUE:
        out.append(_WAKE_QUEUE.popleft())
    return out