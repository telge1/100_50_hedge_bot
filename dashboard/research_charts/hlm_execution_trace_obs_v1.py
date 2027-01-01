"""P6-WS observability helpers on top of hlm_execution_trace_v1 (not a new logger).

Correlation envelope, reason codes, queue-drop snapshots, and structured emitters.
Inbound parsers must ignore ``_hlm_obs``. The original Bybit ``id`` is stored as
``exchange_message_id`` and is never replaced by the local correlation id.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from typing import Any

OBS_ENVELOPE_KEY = "_hlm_obs"
ACCOUNT_SCOPE = "hlm_private_linear"

REASON_NEVER_OBSERVED_LOCALLY = "never_observed_locally"
REASON_PARSER_REJECTED = "parser_rejected"
REASON_OWNERSHIP_UNRESOLVED = "ownership_unresolved"
REASON_QUEUED = "queued"
REASON_QUEUE_DELAYED = "queue_delayed"
REASON_QUEUE_DROPPED = "queue_dropped"
REASON_AUTHORITY_REJECTED = "authority_rejected"
REASON_LEDGER_NOT_APPLIED = "ledger_not_applied"
REASON_PERSIST_FAILED = "persist_failed"
REASON_APPLIED_PERSISTED = "applied_persisted"
REASON_DEFERRED = "deferred"
REASON_DUPLICATE = "duplicate"
REASON_STALE = "stale"
REASON_UNSUPPORTED = "unsupported"
REASON_MALFORMED = "malformed"
REASON_UNOWNED = "unowned"
REASON_AUTHORITY_ACCEPTED = "authority_accepted"
REASON_DEQUEUED = "dequeued"
REASON_NORMALIZED = "normalized"
REASON_RECEIVED = "received"
REASON_PARSED = "parsed"
REASON_PROCESSING_COMPLETED = "processing_completed"

DEDUPE_CASE_A = "case_a_marker_and_ledger"
DEDUPE_CASE_B = "case_b_marker_without_ledger"
DEDUPE_CASE_C = "case_c_ledger_without_marker"
DEDUPE_CASE_D = "case_d_neither"

# NORMAL/STANDARD: lifecycle, failures, outcomes that operators must see.
NORMAL_EVENT_TYPES = frozenset(
    {
        "ws_ensure_requested",
        "ws_connection_reused",
        "ws_connection_init",
        "ws_epoch_changed",
        "ws_auth_requested",
        "ws_auth_result",
        "ws_subscribe_requested",
        "ws_subscribe_ack",
        "ws_topics_ready",
        "ws_disconnected",
        "ws_reconnect_scheduled",
        "ws_reconnect_completed",
        "ws_rest_resync_started",
        "ws_rest_resync_completed",
        "ws_readiness_transition",
        "ws_primary_entry_readiness",
        "ws_heartbeat_timeout",
        "queue_overflow",
        "message_processing_outcome",
        "coordinator_write_gate",
        "flat_reconcile_decision",
        "exchange_write_audit",
        "worker_exception",
        "ws_parser_rejected",
        "chart_price_mismatch",
        "overlay_stale_generation",
        "flat_accounting_lifecycle",
        "drawing_setup_mismatch",
        "initial_long_tp_decision",
        "initial_long_tp_operator_scheduled",
        "initial_long_tp_operator_complete",
        "initial_long_tp_operator_blocked",
        "initial_long_tp_operator_skipped",
        "initial_long_tp_operator_rejected",
        "native_amend_price",
        "overlay_restore",
        "hedge_line_submit_timing",
        "sse_build",
        "sse_publish",
        "hlm_overlay_refresh_failed",
        "hlm_overlay_refresh_completed",
        "hlm_overlay_sync_operation",
        "hlm_overlay_push_merge_timing",
    }
)

# DEBUG only (plus FULL): authority/recovery/durations/routine heartbeat.
DEBUG_EVENT_TYPES = frozenset(
    {
        "ws_heartbeat",
        "ws_idle_recv_timeout",
        "ws_row_identified",
        "message_received",
        "order_authority_decision",
        "position_authority_leg",
        "exec_dedupe_membership",
        "accounting_recovery_decision",
        "queue_sample",
        "priority_wake",
        "ws_ingestion_wake_scheduled",
        "ws_ingestion_wake_coalesced",
        "ws_ingestion_wake_consumed",
        "ws_ingestion_wake_lock_busy",
        "ws_ingest_only_complete",
        "stage_duration",
        "coordinator_evaluation",
        "ledger_persist_result",
        "ws_message_dequeued",
        "chart_projection",
        "overlay_delivery",
        "panel_projection",
        "stage_lock_timing",
    }
)

CRITICAL_EVENT_TYPES = frozenset(
    {
        "queue_overflow",
        "ws_disconnected",
        "ws_heartbeat_timeout",
        "ws_auth_result",
        "coordinator_write_gate",
        "flat_reconcile_decision",
        "worker_exception",
        "message_processing_outcome",
        "exchange_write_audit",
        "flat_accounting_lifecycle",
    }
)

_LOCK = threading.Lock()
_WS_RUNTIME: dict[str, Any] = {
    "connection_instance_id": None,
    "connection_epoch": 0,
    "last_ping_mono": None,
    "last_ping_utc": None,
}
_QUEUE_METRICS: dict[str, Any] = {
    "ws_message_queue_capacity": 4000,
    "ws_message_queue_depth": 0,
    "ws_message_queue_dropped": 0,
    "ws_message_queue_high_water": 0,
    "ws_wake_queue_capacity": 500,
    "ws_wake_queue_depth": 0,
    "ws_wake_queue_dropped": 0,
    "ws_wake_queue_high_water": 0,
    "ws_message_oldest_age_ms": None,
}


def _account_environment() -> str:
    env = os.environ.get("BYBIT_ENVIRONMENT", "mainnet").strip().lower()
    return "testnet" if env == "testnet" else "mainnet"


def set_ws_runtime(
    *,
    connection_instance_id: str | None = None,
    connection_epoch: int | None = None,
    last_ping_mono: float | None = None,
    last_ping_utc: str | None = None,
) -> dict[str, Any]:
    with _LOCK:
        if connection_instance_id:
            _WS_RUNTIME["connection_instance_id"] = connection_instance_id
        if connection_epoch is not None:
            _WS_RUNTIME["connection_epoch"] = int(connection_epoch)
        if last_ping_mono is not None:
            _WS_RUNTIME["last_ping_mono"] = float(last_ping_mono)
        if last_ping_utc is not None:
            _WS_RUNTIME["last_ping_utc"] = last_ping_utc
        return dict(_WS_RUNTIME)


def ws_runtime_snapshot() -> dict[str, Any]:
    with _LOCK:
        return dict(_WS_RUNTIME)


def new_connection_instance_id() -> str:
    return f"hlm-ws-inst-{uuid.uuid4().hex[:16]}"


def new_message_correlation_id(*, connection_epoch: int | None) -> str:
    epoch = int(connection_epoch or 0)
    return f"hlm-mc-{epoch}-{time.monotonic_ns()}-{uuid.uuid4().hex[:10]}"


def get_obs(message: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(message, dict):
        return {}
    raw = message.get(OBS_ENVELOPE_KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def message_without_obs(message: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(message, dict):
        return {}
    return {k: v for k, v in message.items() if k != OBS_ENVELOPE_KEY}


def obs_identity(message: Any) -> dict[str, Any]:
    if isinstance(message, tuple) and len(message) >= 3:
        hint = message[2] if isinstance(message[2], dict) else {}
        return {
            "kind": "wake_hint",
            "symbol": message[0],
            "live_setup_id": message[1],
            "exec_id": hint.get("exec_id"),
            "correlation_id": hint.get("correlation_id") or hint.get("message_correlation_id"),
            "source": hint.get("source"),
        }
    if not isinstance(message, dict):
        return {"kind": type(message).__name__}
    obs = get_obs(message)
    return {
        "kind": "ws_message",
        "message_correlation_id": obs.get("message_correlation_id"),
        "exchange_message_id": obs.get("exchange_message_id"),
        "topic": obs.get("topic") or message.get("topic"),
        "received_utc": obs.get("received_utc"),
        "received_mono": obs.get("received_mono"),
        "connection_epoch": obs.get("connection_epoch"),
        "data_row_count": _data_row_count(message),
    }


def _data_row_count(message: dict[str, Any]) -> int:
    data = message.get("data")
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        return 1
    return 0


def attach_receiver_envelope(
    message: dict[str, Any],
    *,
    connection_epoch: int | None = None,
    connection_instance_id: str | None = None,
) -> dict[str, Any]:
    """Shallow copy plus ``_hlm_obs``. Does not mutate Bybit ``id`` or ``data`` rows."""
    src = message if isinstance(message, dict) else {}
    existing = get_obs(src)
    if existing.get("message_correlation_id"):
        out = dict(src)
        out[OBS_ENVELOPE_KEY] = dict(existing)
        return out
    rt = ws_runtime_snapshot()
    epoch = connection_epoch if connection_epoch is not None else rt.get("connection_epoch")
    inst = connection_instance_id or rt.get("connection_instance_id")
    exchange_id = src.get("id")
    if exchange_id is not None:
        exchange_id = str(exchange_id)
    cid = new_message_correlation_id(connection_epoch=int(epoch or 0))
    out = dict(src)
    out[OBS_ENVELOPE_KEY] = {
        "schema": "hlm_ws_obs_envelope_v1",
        "message_correlation_id": cid,
        "exchange_message_id": exchange_id,
        "received_mono": time.monotonic(),
        "received_utc": _utc(),
        "connection_epoch": int(epoch or 0),
        "connection_instance_id": inst,
        "topic": str(src.get("topic") or src.get("op") or ""),
        "account_environment": _account_environment(),
        "account_scope": ACCOUNT_SCOPE,
        "category": str(src.get("category") or "linear"),
        "raw_emitted": False,
        "data_row_count": _data_row_count(src),
    }
    return out


def mark_obs(message: dict[str, Any], **fields: Any) -> dict[str, Any]:
    obs = get_obs(message)
    obs.update(fields)
    if isinstance(message, dict):
        message[OBS_ENVELOPE_KEY] = obs
    return obs


def bind_context_from_message(message: dict[str, Any] | None) -> None:
    try:
        from .hlm_execution_trace_v1 import bind_trace_context
    except Exception:
        return
    obs = get_obs(message)
    if not obs:
        return
    bind_trace_context(
        correlation_id=str(obs.get("message_correlation_id") or "") or None,
        message_correlation_id=str(obs.get("message_correlation_id") or "") or None,
        exchange_message_id=str(obs.get("exchange_message_id") or "") or None,
        connection_epoch=obs.get("connection_epoch"),
        connection_instance_id=str(obs.get("connection_instance_id") or "") or None,
        category=str(obs.get("category") or "") or None,
        topic=str(obs.get("topic") or "") or None,
        account_environment=str(obs.get("account_environment") or "") or None,
    )


def emit_raw_private_message_once(message: dict[str, Any]) -> None:
    """FULL raw dump at the first receiver only. Skips wallet. Never logs auth args."""
    obs = get_obs(message)
    if obs.get("raw_emitted"):
        return
    topic = str((obs.get("topic") if obs else None) or message.get("topic") or "")
    if "wallet" in topic.lower():
        mark_obs(message, raw_emitted=True, raw_skipped="wallet_topic")
        return
    op = str(message.get("op") or "")
    if op == "auth":
        mark_obs(message, raw_emitted=True, raw_skipped="auth_control")
        return
    try:
        from .hlm_execution_trace_v1 import execution_trace_mode, trace_ws_message_raw

        if execution_trace_mode() == "FULL":
            bind_context_from_message(message)
            trace_ws_message_raw(message_without_obs(message))
    except Exception:
        pass
    mark_obs(message, raw_emitted=True)


def emit_ws_connection_event(
    event_type: str,
    *,
    payload: dict[str, Any] | None = None,
    symbol: str | None = None,
    live_setup_id: str | None = None,
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        rt = ws_runtime_snapshot()
        body = {
            "connection_instance_id": rt.get("connection_instance_id"),
            "connection_epoch": rt.get("connection_epoch"),
            "account_environment": _account_environment(),
            "account_scope": ACCOUNT_SCOPE,
            **(payload or {}),
        }
        # Never attach credentials even if a caller passes them.
        for banned in ("api_key", "api_secret", "args", "signature", "sign", "secret"):
            body.pop(banned, None)
        trace_emit(
            stage="worker",
            event_type=event_type,
            payload=body,
            symbol=symbol,
            live_setup_id=live_setup_id,
        )
    except Exception:
        pass


_ROUTINE_OUTCOMES = frozenset(
    {
        REASON_QUEUED,
        REASON_DEQUEUED,
        REASON_RECEIVED,
        REASON_PARSED,
        REASON_NORMALIZED,
        REASON_AUTHORITY_ACCEPTED,
        REASON_APPLIED_PERSISTED,
        REASON_PROCESSING_COMPLETED,
    }
)


def emit_processing_outcome(
    *,
    reason: str,
    payload: dict[str, Any] | None = None,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    message: dict[str, Any] | None = None,
    data_row_index: int | None = None,
    force_normal: bool | None = None,
) -> None:
    """Per-row outcome. Failures and force_normal stay visible in NORMAL/STANDARD."""
    try:
        from .hlm_execution_trace_v1 import execution_trace_mode, trace_emit

        mode = execution_trace_mode()
        if mode == "OFF":
            return
        routine = reason in _ROUTINE_OUTCOMES
        if routine and not force_normal and mode in ("STANDARD", "NORMAL"):
            return
        obs = get_obs(message)
        body = {
            "reason": reason,
            "message_correlation_id": obs.get("message_correlation_id"),
            "exchange_message_id": obs.get("exchange_message_id"),
            "data_row_index": data_row_index,
            "connection_epoch": obs.get("connection_epoch"),
            "topic": obs.get("topic"),
            **(payload or {}),
        }
        bind_context_from_message(message)
        trace_emit(
            stage="worker",
            event_type="message_processing_outcome",
            payload=body,
            symbol=symbol,
            live_setup_id=live_setup_id,
            data_row_index=data_row_index,
        )
    except Exception:
        pass


def emit_debug_event(
    event_type: str,
    *,
    payload: dict[str, Any] | None = None,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    message: dict[str, Any] | None = None,
    stage: str = "worker",
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        bind_context_from_message(message)
        obs = get_obs(message)
        body = {
            "message_correlation_id": obs.get("message_correlation_id"),
            "exchange_message_id": obs.get("exchange_message_id"),
            **(payload or {}),
        }
        trace_emit(
            stage=stage,
            event_type=event_type,
            payload=body,
            symbol=symbol,
            live_setup_id=live_setup_id,
        )
    except Exception:
        pass


def record_bounded_deque_append(
    dq: Any,
    item: Any,
    *,
    queue_name: str,
    capacity: int,
    left: bool = False,
) -> Any:
    """Append to a maxlen deque using the existing side. Does not change maxlen or eviction policy.

    ``left=True`` matches ``appendleft`` (evicts the rightmost item when full).
    ``left=False`` matches ``append`` (evicts the leftmost / oldest item when full).
    """
    evicted = None
    evicted_identity = None
    incoming_identity = obs_identity(item)
    maxlen = getattr(dq, "maxlen", None)
    cap = int(maxlen or capacity)
    if maxlen is not None and len(dq) >= maxlen:
        try:
            evicted = dq[-1] if left else dq[0]
            evicted_identity = obs_identity(evicted)
        except Exception:
            evicted = None
    if left:
        dq.appendleft(item)
    else:
        dq.append(item)
    depth = len(dq)
    with _LOCK:
        if queue_name == "MESSAGE_QUEUE":
            _QUEUE_METRICS["ws_message_queue_capacity"] = cap
            _QUEUE_METRICS["ws_message_queue_depth"] = depth
            _QUEUE_METRICS["ws_message_queue_high_water"] = max(
                int(_QUEUE_METRICS.get("ws_message_queue_high_water") or 0), depth
            )
            oldest = None
            if dq:
                try:
                    oldest_obs = get_obs(dq[0]) if isinstance(dq[0], dict) else {}
                    recv = oldest_obs.get("received_mono")
                    if isinstance(recv, (int, float)):
                        oldest = round((time.monotonic() - float(recv)) * 1000.0, 2)
                except Exception:
                    oldest = None
            _QUEUE_METRICS["ws_message_oldest_age_ms"] = oldest
            if evicted_identity is not None:
                _QUEUE_METRICS["ws_message_queue_dropped"] = int(_QUEUE_METRICS["ws_message_queue_dropped"]) + 1
        elif queue_name == "WAKE_QUEUE":
            _QUEUE_METRICS["ws_wake_queue_capacity"] = cap
            _QUEUE_METRICS["ws_wake_queue_depth"] = depth
            _QUEUE_METRICS["ws_wake_queue_high_water"] = max(
                int(_QUEUE_METRICS.get("ws_wake_queue_high_water") or 0), depth
            )
            if evicted_identity is not None:
                _QUEUE_METRICS["ws_wake_queue_dropped"] = int(_QUEUE_METRICS["ws_wake_queue_dropped"]) + 1
    if evicted_identity is not None:
        age_ms = None
        if isinstance(evicted, dict):
            recv = get_obs(evicted).get("received_mono")
            if isinstance(recv, (int, float)):
                age_ms = round((time.monotonic() - float(recv)) * 1000.0, 2)
        try:
            from .hlm_execution_trace_v1 import trace_emit

            trace_emit(
                stage="worker",
                event_type="queue_overflow",
                payload={
                    "queue_name": queue_name,
                    "capacity": cap,
                    "depth_after": depth,
                    "reason": "bounded_deque_maxlen",
                    "evicted": evicted_identity,
                    "incoming": incoming_identity,
                    "evicted_age_ms": age_ms,
                    "note": "evicted is the older dropped item; incoming is the new item that stayed",
                },
            )
            emit_processing_outcome(
                reason=REASON_QUEUE_DROPPED,
                payload={
                    "queue_name": queue_name,
                    "dropped_identity": evicted_identity,
                    "incoming_identity": incoming_identity,
                },
                message=evicted if isinstance(evicted, dict) else None,
                force_normal=True,
            )
        except Exception:
            pass
        try:
            publish_queue_metrics_to_status()
        except Exception:
            pass
        if queue_name == "MESSAGE_QUEUE":
            try:
                from .hlm_private_ws_readiness_v1 import note_inbound_trading_message_overflow

                note_inbound_trading_message_overflow(
                    evicted_identity=evicted_identity,
                    incoming_identity=incoming_identity,
                    symbols=_symbols_from_ws_item(evicted) + _symbols_from_ws_item(item),
                )
            except Exception:
                pass
    return evicted


def _symbols_from_ws_item(item: Any) -> list[str]:
    if not isinstance(item, dict):
        return []
    found: list[str] = []
    data = item.get("data")
    rows = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    for row in rows:
        if isinstance(row, dict) and row.get("symbol"):
            found.append(str(row.get("symbol")).upper())
    if item.get("symbol"):
        found.append(str(item.get("symbol")).upper())
    out: list[str] = []
    seen: set[str] = set()
    for s in found:
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def queue_metrics_snapshot() -> dict[str, Any]:
    with _LOCK:
        return dict(_QUEUE_METRICS)


def publish_queue_metrics_to_status() -> None:
    try:
        from .hlm_execution_trace_v1 import trace_metrics_snapshot
        from .hlm_worker_status_v1 import save_worker_status

        save_worker_status(
            {
                "obs_queues": {
                    **queue_metrics_snapshot(),
                    "trace_writer": {
                        k: trace_metrics_snapshot().get(k)
                        for k in (
                            "enqueued",
                            "written",
                            "dropped_queue_full",
                            "dropped_critical",
                            "dropped_mode_off",
                            "writer_errors",
                            "rotation_errors",
                            "queue_depth",
                            "queue_high_water",
                            "max_queue",
                            "mode",
                        )
                    },
                }
            }
        )
    except Exception:
        pass


def classify_exec_dedupe_membership(*, marker_present: bool, ledger_present: bool) -> str:
    if marker_present and ledger_present:
        return DEDUPE_CASE_A
    if marker_present and not ledger_present:
        return DEDUPE_CASE_B
    if ledger_present and not marker_present:
        return DEDUPE_CASE_C
    return DEDUPE_CASE_D


def strategy_role_for_idx(session: dict[str, Any] | None, position_idx: int | None) -> str | None:
    if position_idx is None:
        return None
    try:
        from .hlm_direction_ws_contract_v1 import resolve_direction_ws_contract

        contract = resolve_direction_ws_contract(session or {})
        if int(position_idx) == int(contract.primary_position_idx):
            return "primary"
        if int(position_idx) == int(contract.hedge_position_idx):
            return "hedge"
    except Exception:
        return None
    return None


def duration_ms(t0_mono: float | None) -> float | None:
    if t0_mono is None:
        return None
    return round((time.monotonic() - float(t0_mono)) * 1000.0, 3)


def _utc() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def emit_flat_reconcile_decision(
    *,
    session: dict[str, Any] | None,
    exchange_snapshot: dict[str, Any] | None,
    position_authority: dict[str, Any] | None,
    worker_accounting: dict[str, Any] | None,
    result: dict[str, Any] | None,
) -> None:
    sess = session or {}
    pa = position_authority or {}
    snap = exchange_snapshot or {}
    acct = worker_accounting or {}
    out = result or {}
    try:
        from .hlm_execution_trace_v1 import current_trace_context, trace_emit
        from .hlm_private_ws_readiness_v1 import readiness_from_status

        epoch = None
        try:
            epoch = readiness_from_status().get("connection_epoch")
        except Exception:
            epoch = None
        ctx = current_trace_context()
        payload = {
            "decision": "allowed" if out.get("ok") and not out.get("blocked") else ("deferred" if out.get("deferred") else "blocked"),
            "reason": out.get("reason"),
            "physical_long": {
                "qty_snapshot": snap.get("long_qty"),
                "authority_state": pa.get("long_state"),
                "current_qty": pa.get("current_long_qty") or pa.get("last_confirmed_long_qty"),
            },
            "physical_short": {
                "qty_snapshot": snap.get("short_qty"),
                "authority_state": pa.get("short_state"),
                "current_qty": pa.get("current_short_qty") or pa.get("last_confirmed_short_qty"),
            },
            "snapshot_ok": snap.get("ok"),
            "snapshot_source": snap.get("source"),
            "positions_ok": snap.get("positions_ok"),
            "open_orders_ok": snap.get("open_orders_ok"),
            "connection_epoch": epoch,
            "owned_blocking_orders": out.get("blocking_orders"),
            "pending_intent": (sess.get("pending_intent") or {}).get("action") if isinstance(sess.get("pending_intent"), dict) else None,
            "accounting_long_qty": acct.get("long_qty"),
            "accounting_short_qty": acct.get("short_qty"),
            "accounting_incomplete_at_release": out.get("accounting_incomplete_at_release"),
            "accounting_deficits": out.get("accounting_deficits"),
            "conflicts": pa.get("conflicts"),
            "trade_generation": sess.get("trade_generation"),
            "entry_order_link_generation": sess.get("entry_order_link_generation"),
            "result": {k: out.get(k) for k in ("ok", "blocked", "reason") if k in out},
        }
        trace_emit(
            stage="worker",
            event_type="flat_reconcile_decision",
            payload=payload,
            symbol=str(sess.get("symbol") or ctx.symbol or "") or None,
            live_setup_id=str(sess.get("live_setup_id") or ctx.live_setup_id or "") or None,
            trade_generation=sess.get("trade_generation"),
        )
    except Exception:
        pass


def emit_coordinator_evaluation(
    *,
    symbol: str,
    live_setup_id: str,
    result: dict[str, Any],
    session_doc: dict[str, Any] | None = None,
) -> None:
    try:
        from .hlm_direction_ws_contract_v1 import resolve_direction_ws_contract
        from .hlm_execution_trace_v1 import trace_emit

        sess = session_doc or {}
        contract = resolve_direction_ws_contract(sess)
        blocked = list(result.get("blocked_actions") or [])
        payload = {
            "main_state": result.get("main_state"),
            "primary_next_action": result.get("primary_next_action"),
            "primary_reason": result.get("primary_reason"),
            "allowed_actions": result.get("allowed_actions"),
            "blocked_actions": blocked,
            "authority_blocked": result.get("authority_blocked"),
            "opening_writes_blocked": result.get("authority_blocked"),
            "physical_primary_position_idx": contract.primary_position_idx,
            "physical_hedge_position_idx": contract.hedge_position_idx,
            "direction_contract": contract.name,
            "long_qty": result.get("long_qty"),
            "short_qty": result.get("short_qty"),
            "pending_intent": (sess.get("pending_intent") or {}).get("action") if isinstance(sess.get("pending_intent"), dict) else None,
            "source_path": result.get("source_path"),
            "trade_generation": sess.get("trade_generation"),
            "s9_state": str(result.get("main_state") or "") == "S9_EXIT_RECONCILIATION",
            "s9_blockers": [
                {"action": b.get("action"), "reason": b.get("reason")}
                for b in blocked
            ]
            if str(result.get("main_state") or "") == "S9_EXIT_RECONCILIATION"
            else None,
        }
        trace_emit(
            stage="worker",
            event_type="coordinator_evaluation",
            payload=payload,
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=sess.get("trade_generation"),
        )
    except Exception:
        pass


def emit_flat_accounting_lifecycle(
    *,
    phase: str,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    try:
        from .hlm_execution_trace_v1 import current_trace_context, trace_emit

        ctx = current_trace_context()
        body = {"phase": phase, **(payload or {})}
        body.setdefault("worker_tick_id", ctx.worker_tick_id)
        trace_emit(
            stage="worker",
            event_type="flat_accounting_lifecycle",
            payload=body,
            symbol=symbol or ctx.symbol or None,
            live_setup_id=live_setup_id or ctx.live_setup_id or None,
            trade_generation=body.get("trade_generation"),
        )
    except Exception:
        pass


def emit_accounting_recovery(**payload: Any) -> None:
    try:
        from .hlm_execution_trace_v1 import current_trace_context, trace_emit

        ctx = current_trace_context()
        body = dict(payload)
        body.setdefault("message_correlation_id", ctx.message_correlation_id)
        body.setdefault("worker_tick_id", ctx.worker_tick_id)
        trace_emit(
            stage="worker",
            event_type="accounting_recovery_decision",
            payload=body,
            symbol=payload.get("symbol") or ctx.symbol,
            live_setup_id=payload.get("live_setup_id") or ctx.live_setup_id,
        )
    except Exception:
        pass


def emit_dedupe_membership(
    *,
    exec_id: str,
    marker_present: bool,
    ledger_present: bool,
    resolver: str,
    result: str,
    resolved: bool,
    extra: dict[str, Any] | None = None,
) -> None:
    case = classify_exec_dedupe_membership(marker_present=marker_present, ledger_present=ledger_present)
    try:
        from .hlm_execution_trace_v1 import current_trace_context, trace_emit

        ctx = current_trace_context()
        trace_emit(
            stage="worker",
            event_type="exec_dedupe_membership",
            payload={
                "exec_id": exec_id,
                "case": case,
                "marker_present": marker_present,
                "ledger_present": ledger_present,
                "resolver": resolver,
                "result": result,
                "resolved": bool(resolved),
                **(extra or {}),
            },
            symbol=ctx.symbol or None,
            live_setup_id=ctx.live_setup_id or None,
        )
        bind_trace_context = None
        try:
            from .hlm_execution_trace_v1 import bind_trace_context as _bind

            _bind(exec_id=exec_id)
        except Exception:
            bind_trace_context = None
            _ = bind_trace_context
    except Exception:
        pass


def emit_exchange_write_audit(
    *,
    state: str,
    symbol: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    try:
        from .hlm_execution_trace_v1 import current_trace_context, trace_emit

        ctx = current_trace_context()
        trace_emit(
            stage="order_engine",
            event_type="exchange_write_audit",
            payload={"state": state, **(payload or {})},
            symbol=symbol or ctx.symbol or None,
            live_setup_id=ctx.live_setup_id or None,
        )
    except Exception:
        pass


def emit_position_authority_legs(
    *,
    bundle: dict[str, Any],
    previous: dict[str, Any] | None,
    incoming: Any,
) -> None:
    try:
        from .hlm_execution_trace_v1 import bind_trace_context, trace_emit
        from .hlm_direction_ws_contract_v1 import PHYSICAL_LONG_POSITION_IDX, PHYSICAL_SHORT_POSITION_IDX

        sess = {"trade_direction": None}
        for idx, leg in ((PHYSICAL_LONG_POSITION_IDX, "long"), (PHYSICAL_SHORT_POSITION_IDX, "short")):
            bind_trace_context(
                symbol=str(bundle.get("symbol") or "") or None,
                live_setup_id=str(bundle.get("live_setup_id") or "") or None,
                physical_position_idx=idx,
                strategy_role=strategy_role_for_idx(bundle, idx),
                trade_generation=bundle.get("trade_generation"),
            )
            prev_qty = (previous or {}).get(f"current_{leg}_qty")
            new_qty = bundle.get(f"current_{leg}_qty")
            explicit_zero = new_qty == 0 or new_qty == "0"
            missing = new_qty is None
            trace_emit(
                stage="bybit_rest_normalized",
                event_type="position_authority_leg",
                payload={
                    "physical_position_idx": idx,
                    "leg": leg,
                    "source": bundle.get("source"),
                    "previous_qty": None if prev_qty is None else str(prev_qty),
                    "incoming_qty": None if new_qty is None else str(new_qty),
                    "explicit_zero": bool(explicit_zero) and not missing,
                    "missing_value": missing,
                    "previous_avg": (previous or {}).get(f"{leg}_avg_price"),
                    "incoming_avg": bundle.get(f"{leg}_avg_price"),
                    "previous_tp": (previous or {}).get(f"{leg}_take_profit"),
                    "incoming_tp": bundle.get(f"{leg}_take_profit"),
                    "previous_sl": (previous or {}).get(f"{leg}_stop_loss"),
                    "incoming_sl": bundle.get(f"{leg}_stop_loss"),
                    "mark_price": bundle.get("mark_price"),
                    "unrealised_pnl": bundle.get(f"{leg}_unrealised_pnl"),
                    "seq": bundle.get(f"{leg}_ws_seq"),
                    "freshness": bundle.get("freshness"),
                    "state_before": (previous or {}).get(f"{leg}_state"),
                    "state_after": bundle.get(f"{leg}_state"),
                    "conflicts": bundle.get("conflicts"),
                    "reason": bundle.get("reason"),
                    "incoming_kind": type(incoming).__name__,
                },
                symbol=str(bundle.get("symbol") or "") or None,
                live_setup_id=str(bundle.get("live_setup_id") or "") or None,
            )
    except Exception:
        pass


def emit_chart_projection(
    *,
    kind: str,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    try:
        from .hlm_execution_trace_v1 import current_trace_context, trace_emit

        ctx = current_trace_context()
        body = dict(payload or {})
        body.setdefault("kind", kind)
        body.setdefault("message_correlation_id", ctx.message_correlation_id)
        body.setdefault("action_id", ctx.action_id)
        event = "chart_projection"
        if kind == "overlay":
            event = "overlay_restore" if str(body.get("restore_source") or "") else "overlay_delivery"
        elif kind == "panel":
            event = "panel_projection"
        elif kind == "price_mismatch":
            event = "chart_price_mismatch"
        elif kind == "stale_generation":
            event = "overlay_stale_generation"
            if str((payload or {}).get("event") or "") == "drawing_setup_mismatch":
                event = "drawing_setup_mismatch"
        trace_emit(
            stage="chart",
            event_type=event,
            payload=body,
            symbol=symbol or ctx.symbol or None,
            live_setup_id=live_setup_id or ctx.live_setup_id or None,
            trade_generation=body.get("trade_generation"),
        )
    except Exception:
        pass


def emit_stage_duration(
    *,
    stage_name: str,
    duration_ms: float | None,
    clock_domain: str = "time.monotonic",
    extra: dict[str, Any] | None = None,
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        trace_emit(
            stage="worker",
            event_type="stage_duration" if stage_name != "setup_lock" else "stage_lock_timing",
            payload={
                "stage_name": stage_name,
                "duration_ms": duration_ms,
                "clock_domain": clock_domain,
                **(extra or {}),
            },
        )
    except Exception:
        pass


def emit_hedge_line_submit_timing(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    hedge_line_submit: dict[str, Any],
    worker_run_reason: str | None = None,
    priority_hedge_dispatch: bool = False,
    actual_exchange_writes: int = 0,
    hedge_order_id: str | None = None,
    live_line_ref: str | None = None,
    hedge_action: str = "hedge_open_50",
) -> None:
    """Persist existing P1HFG hedge_line_submit timing (read-only snapshot) to execution trace JSONL."""
    try:
        from .hlm_execution_trace_v1 import trace_emit

        tg: int | None = None
        if trade_generation is not None:
            try:
                tg = int(trade_generation)
            except (TypeError, ValueError):
                tg = None
        trace_emit(
            stage="worker",
            event_type="hedge_line_submit_timing",
            payload={
                "hedge_action": hedge_action,
                "hedge_line_submit": dict(hedge_line_submit),
                "worker_run_reason": worker_run_reason,
                "priority_hedge_dispatch": bool(priority_hedge_dispatch),
                "actual_exchange_writes": int(actual_exchange_writes or 0),
                "hedge_order_id": hedge_order_id,
                "live_line_ref": live_line_ref,
            },
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=tg,
        )
    except Exception:
        pass


def reset_obs_runtime_for_tests() -> None:
    with _LOCK:
        _WS_RUNTIME.update(
            {
                "connection_instance_id": None,
                "connection_epoch": 0,
                "last_ping_mono": None,
                "last_ping_utc": None,
            }
        )
        _QUEUE_METRICS.update(
            {
                "ws_message_queue_dropped": 0,
                "ws_message_queue_high_water": 0,
                "ws_message_queue_depth": 0,
                "ws_wake_queue_dropped": 0,
                "ws_wake_queue_high_water": 0,
                "ws_wake_queue_depth": 0,
                "ws_message_oldest_age_ms": None,
            }
        )

# P283_BEGIN
def emit_partial_tp_diagnostic(
    stage, *, symbol=None, rows=None,
    session=None, preview=None, force=False,
    **identity
):
    """Observe existing state; never alter business objects."""
    try:
        from hlm.observability import ComponentId, log_decision

        allowed = (
            "drawing_id", "sim_drawing_id",
            "hedge_action", "hlm_exit_kind", "chart_kind",
            "hedge_setup_id", "live_setup_id",
            "live_line_ref", "order_id", "exchange_order_id",
            "hlm_exchange_order_id",
            "confirmed_trigger_price",
            "hlm_exchange_trigger_price", "trigger_price_exchange",
            "execution_status", "exchange_status", "order_status",
            "owner", "ownership", "locked", "draggable",
            "trade_generation", "generation",
            "partial_tp_primary", "revision",
            "price", "visible", "armed"
        )

        selected = []
        total = 0

        for row in rows or ():
            if not isinstance(row, dict):
                continue

            meta = row.get("metadata") or {}
            if not isinstance(meta, dict):
                continue

            combined = {**row, **meta}

            overlay = str(row.get("id") or "")
            relevant = (
                combined.get("hedge_action") == "hedge_close_25"
                or combined.get("hlm_exit_kind") == "hedge_close_25_real"
                or combined.get("chart_kind") == "hedge_close_25_real"
                or "hedge_close_25_real" in overlay
            )

            if not relevant:
                continue

            total += 1
            if len(selected) >= 64:
                continue

            out = {
                k: combined[k] for k in allowed
                if k in combined and isinstance(
                    combined[k], (str, int, float, bool, type(None))
                )
            }

            out["overlay_id"] = overlay or None
            out["price"] = row.get("price")
            selected.append(out)

        session = session or {}
        preview = preview or {}

        bindings = []
        binding_total = 0

        for ref, row in (session.get("order_map") or {}).items():
            if not isinstance(row, dict):
                continue

            if (
                row.get("hedge_action") != "hedge_close_25"
                and row.get("chart_kind") != "hedge_close_25_real"
            ):
                continue

            binding_total += 1
            if len(bindings) >= 64:
                continue

            bindings.append({
                "live_line_ref": str(ref),
                **{
                    k: row[k] for k in allowed
                    if k in row and isinstance(
                        row[k], (str, int, float, bool, type(None))
                    )
                }
            })

        if not force and not total and not binding_total:
            return

        log_decision(
            ComponentId.CHART,
            event_name="partial_tp_e2e_diagnostic",
            message="P28.3 partial TP observation",
            decision="observed",
            inputs={
                "stage": stage,
                "symbol": symbol,
                "trade_generation": session.get("trade_generation"),
                "live_setup_id": session.get("live_setup_id"),
                "preview_revision": preview.get("revision"),
                **identity,
            },
            result={
                "overlay_count": total,
                "overlays": selected,
                "binding_count": binding_total,
                "bindings": bindings,
                "truncated": total > 64 or binding_total > 64,
            },
        )
    except Exception:
        pass  # Passive diagnostics must never stop trading.
# P283_END
