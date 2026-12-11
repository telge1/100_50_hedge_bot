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
        "stage_duration",
        "coordinator_evaluation",
        "ledger_persist_result",
        "ws_message_dequeued",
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
    return evicted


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
