"""Central private WebSocket readiness (direction-neutral, epoch-scoped)."""

from __future__ import annotations

import os
import time
from typing import Any, Literal

from .hlm_worker_status_v1 import load_worker_status, save_worker_status, utc_now

OverallStatus = Literal["READY", "NOT_READY"]

REQUIRED_POSITION_TOPIC = "position.linear"
REQUIRED_ORDER_TOPIC = "order.linear"
EXEC_FAST_TOPIC = "execution.fast.linear"
EXEC_FULL_TOPIC = "execution.linear"

_HEARTBEAT_PONG_TIMEOUT_SEC = float(os.environ.get("HLM_PRIVATE_WS_PONG_TIMEOUT_SEC", "35"))


def pong_response_deadline_sec() -> float:
    """Monotonic allowance after an application ping before readiness fails."""
    return float(os.environ.get("HLM_PRIVATE_WS_PING_RESPONSE_SEC", str(_HEARTBEAT_PONG_TIMEOUT_SEC)))


def _ws_url_label() -> str:
    env = os.environ.get("BYBIT_ENVIRONMENT", "mainnet").strip().lower()
    return "testnet" if env == "testnet" else "mainnet"


def default_readiness_patch() -> dict[str, Any]:
    return {
        "private_ws_readiness": {
            "account_environment": _ws_url_label(),
            "connection_epoch": 0,
            "connected": False,
            "authenticated": False,
            "position_subscribed": False,
            "order_subscribed": False,
            "execution_fast_subscribed": False,
            "execution_full_subscribed": False,
            "heartbeat_ok": False,
            "exchange_synced": False,
            "sync_conflict": False,
            "message_queue_overflow_unresolved": False,
            "message_queue_overflow_generation": 0,
            "last_message_queue_overflow": None,
            "overall": "NOT_READY",
            "last_ping_at": None,
            "last_pong_at": None,
            "heartbeat_evidence_epoch": 0,
            "heartbeat_connection_instance_id": None,
            "heartbeat_pong_deadline_mono": None,
            "last_disconnect_reason": None,
            "last_sync_at": None,
            "last_sync_symbols": [],
            "ensure_requested_at": None,
        }
    }


def _coerce_bool(val: Any) -> bool:
    return bool(val) if val is not None else False


def _legacy_ws_status_matches_readiness(raw: dict[str, Any], ws: dict[str, Any]) -> bool:
    """Legacy ws.* is live connection evidence only when epoch-aligned with private_ws_readiness."""
    we = ws.get("connection_epoch")
    if we is None:
        return False
    re = raw.get("connection_epoch")
    if re is None:
        return False
    try:
        return int(we) == int(re) and int(we) > 0
    except (TypeError, ValueError):
        return False


def _legacy_offline_subscriptions() -> dict[str, bool]:
    return {
        EXEC_FAST_TOPIC: False,
        EXEC_FULL_TOPIC: False,
        REQUIRED_POSITION_TOPIC: False,
        REQUIRED_ORDER_TOPIC: False,
    }


def sync_legacy_ws_offline_evidence(
    *,
    connection_epoch: int,
    reconnect_count: int | None = None,
) -> dict[str, Any]:
    """Align legacy ws.* / streams with disconnected readiness for the given epoch (single writer)."""
    ws_patch: dict[str, Any] = {
        "connected": False,
        "authenticated": False,
        "subscriptions": _legacy_offline_subscriptions(),
        "connection_epoch": int(connection_epoch),
    }
    if reconnect_count is not None:
        ws_patch["reconnect_count"] = int(reconnect_count)
    save_worker_status(
        {
            "ws": ws_patch,
            "streams": {
                "fast_execution": "offline",
                "full_execution": "offline",
                "position": "offline",
                "order": "offline",
            },
            "autonomous_worker": {"ws_connected": False},
        }
    )
    return ws_patch


def detach_stale_legacy_ws_connection_evidence() -> None:
    """Drop pre-reconnect ws.* fields so readiness cannot inherit a prior process connection."""
    st = load_worker_status()
    raw = dict(st.get("private_ws_readiness") or {})
    ws = dict(st.get("ws") or {})
    if _legacy_ws_status_matches_readiness(raw, ws):
        return
    epoch = int(raw.get("connection_epoch") or 0)
    sync_legacy_ws_offline_evidence(connection_epoch=epoch)
    if raw.get("connected") or raw.get("authenticated") or raw.get("position_subscribed"):
        patch_readiness(
            {
                "connected": False,
                "authenticated": False,
                "position_subscribed": False,
                "order_subscribed": False,
                "execution_fast_subscribed": False,
                "execution_full_subscribed": False,
                "heartbeat_ok": False,
            }
        )


def readiness_from_status(status: dict[str, Any] | None = None) -> dict[str, Any]:
    st = status if status is not None else load_worker_status()
    base = default_readiness_patch()["private_ws_readiness"]
    raw = dict(st.get("private_ws_readiness") or {})
    ws = dict(st.get("ws") or {})
    out = {**base, **raw}
    if _legacy_ws_status_matches_readiness(raw, ws):
        if ws.get("connected") is not None and "connected" not in raw:
            out["connected"] = _coerce_bool(ws.get("connected"))
        if ws.get("authenticated") is not None and "authenticated" not in raw:
            out["authenticated"] = _coerce_bool(ws.get("authenticated"))
        subs = ws.get("subscriptions") or {}
        if REQUIRED_POSITION_TOPIC in subs and "position_subscribed" not in raw:
            out["position_subscribed"] = _coerce_bool(subs.get(REQUIRED_POSITION_TOPIC))
        if REQUIRED_ORDER_TOPIC in subs and "order_subscribed" not in raw:
            out["order_subscribed"] = _coerce_bool(subs.get(REQUIRED_ORDER_TOPIC))
        if EXEC_FAST_TOPIC in subs and "execution_fast_subscribed" not in raw:
            out["execution_fast_subscribed"] = _coerce_bool(subs.get(EXEC_FAST_TOPIC))
        if EXEC_FULL_TOPIC in subs and "execution_full_subscribed" not in raw:
            out["execution_full_subscribed"] = _coerce_bool(subs.get(EXEC_FULL_TOPIC))
    out["overall"] = _compute_overall(out)
    return out


def _compute_overall(r: dict[str, Any]) -> OverallStatus:
    if r.get("message_queue_overflow_unresolved"):
        return "NOT_READY"
    if r.get("sync_conflict"):
        return "NOT_READY"
    required = (
        r.get("connected")
        and r.get("authenticated")
        and r.get("position_subscribed")
        and r.get("order_subscribed")
        and heartbeat_is_valid(r)
        and r.get("exchange_synced")
    )
    return "READY" if required else "NOT_READY"


def readiness_blockers(r: dict[str, Any] | None = None) -> list[str]:
    """Observational — does not change READY/NOT_READY semantics."""
    snap = r if r is not None else readiness_from_status()
    blockers: list[str] = []
    if snap.get("message_queue_overflow_unresolved"):
        blockers.append("message_queue_overflow")
    if snap.get("sync_conflict"):
        blockers.append("sync_conflict")
    if not snap.get("connected"):
        blockers.append("not_connected")
    if not snap.get("authenticated"):
        blockers.append("not_authenticated")
    if not snap.get("position_subscribed"):
        blockers.append("position_not_subscribed")
    if not snap.get("order_subscribed"):
        blockers.append("order_not_subscribed")
    if not heartbeat_is_valid(snap):
        blockers.append("heartbeat_not_ok")
    if not snap.get("exchange_synced"):
        blockers.append("exchange_not_synced")
    return blockers


def patch_readiness(patch: dict[str, Any], *, recompute: bool = True) -> dict[str, Any]:
    cur = readiness_from_status()
    prev_overall = cur.get("overall")
    merged = {**cur, **patch}
    if recompute:
        merged["overall"] = _compute_overall(merged)
    merged["account_environment"] = _ws_url_label()
    save_worker_status({"private_ws_readiness": merged})
    if prev_overall != merged.get("overall"):
        try:
            from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

            emit_ws_connection_event(
                "ws_readiness_transition",
                payload={
                    "from_overall": prev_overall,
                    "to_overall": merged.get("overall"),
                    "blockers": readiness_blockers(merged),
                    "connection_epoch": merged.get("connection_epoch"),
                },
            )
        except Exception:
            pass
    return merged


def invalidate_readiness_for_epoch(
    *,
    connection_epoch: int,
    reason: str,
    reconnect_count: int | None = None,
) -> dict[str, Any]:
    merged = patch_readiness(
        {
            "connection_epoch": connection_epoch,
            "connected": False,
            "authenticated": False,
            "position_subscribed": False,
            "order_subscribed": False,
            "execution_fast_subscribed": False,
            "execution_full_subscribed": False,
            "heartbeat_ok": False,
            "heartbeat_evidence_epoch": 0,
            "heartbeat_connection_instance_id": None,
            "last_ping_at": None,
            "last_pong_at": None,
            "heartbeat_pong_deadline_mono": None,
            "exchange_synced": False,
            "sync_conflict": False,
            "last_disconnect_reason": (reason or "")[:240] or None,
            "overall": "NOT_READY",
        },
        recompute=True,
    )
    sync_legacy_ws_offline_evidence(
        connection_epoch=int(merged.get("connection_epoch") or connection_epoch),
        reconnect_count=reconnect_count,
    )
    return merged


def reset_heartbeat_evidence_for_epoch(
    *,
    connection_epoch: int,
    connection_instance_id: str | None = None,
) -> dict[str, Any]:
    return patch_readiness(
        {
            "connection_epoch": connection_epoch,
            "heartbeat_ok": False,
            "heartbeat_evidence_epoch": 0,
            "heartbeat_connection_instance_id": connection_instance_id,
            "last_ping_at": None,
            "last_pong_at": None,
            "heartbeat_pong_deadline_mono": None,
        }
    )


def _epoch_matches_live_readiness(connection_epoch: int, connection_instance_id: str | None) -> bool:
    cur = readiness_from_status()
    try:
        live_epoch = int(cur.get("connection_epoch") or 0)
    except (TypeError, ValueError):
        return False
    if live_epoch != int(connection_epoch):
        return False
    live_inst = cur.get("heartbeat_connection_instance_id")
    if connection_instance_id and live_inst not in (None, connection_instance_id):
        return False
    return True


def record_epoch_heartbeat_ping_sent(
    *,
    connection_epoch: int,
    connection_instance_id: str | None,
    ping_at: str,
    pong_deadline_mono: float | None = None,
) -> dict[str, Any]:
    """Record an outstanding application ping without clearing prior epoch pong evidence."""
    if not _epoch_matches_live_readiness(connection_epoch, connection_instance_id):
        return readiness_from_status()
    merged = patch_readiness(
        {
            "connection_epoch": connection_epoch,
            "heartbeat_connection_instance_id": connection_instance_id,
            "last_ping_at": ping_at,
            "heartbeat_pong_deadline_mono": pong_deadline_mono,
        }
    )
    valid = heartbeat_is_valid(merged)
    if valid != _coerce_bool(merged.get("heartbeat_ok")):
        merged = patch_readiness({"heartbeat_ok": valid})
    return merged


def record_epoch_heartbeat_pong_deadline_expired(
    *,
    connection_epoch: int,
    connection_instance_id: str | None,
) -> dict[str, Any]:
    if not _epoch_matches_live_readiness(connection_epoch, connection_instance_id):
        return readiness_from_status()
    return patch_readiness(
        {
            "heartbeat_ok": False,
            "heartbeat_pong_deadline_mono": time.monotonic() - 1.0,
        }
    )


def record_epoch_heartbeat_pong(
    *,
    connection_epoch: int,
    connection_instance_id: str | None,
    conn_id: str | None = None,
) -> dict[str, Any]:
    if not _epoch_matches_live_readiness(connection_epoch, connection_instance_id):
        return readiness_from_status()
    pong_at = utc_now()
    merged = patch_readiness(
        {
            "connection_epoch": connection_epoch,
            "heartbeat_connection_instance_id": connection_instance_id,
            "heartbeat_evidence_epoch": connection_epoch,
            "last_pong_at": pong_at,
            "heartbeat_ok": True,
            "heartbeat_pong_deadline_mono": None,
            "bybit_conn_id": (conn_id or "")[:120] or None,
        }
    )
    save_worker_status(
        {
            "ws": {
                "last_pong_at": pong_at,
                "connection_epoch": connection_epoch,
            }
        }
    )
    return merged


def mark_exchange_sync_complete(
    *,
    connection_epoch: int,
    symbols: list[str],
    conflict: bool = False,
    overflow_generation: int | None = None,
) -> dict[str, Any]:
    from .hlm_worker_status_v1 import save_worker_status_under_lock

    transition: dict[str, Any] = {}

    def _builder(cur: dict[str, Any]) -> dict[str, Any]:
        snap = readiness_from_status(cur)
        transition["prev_overall"] = snap.get("overall")
        try:
            live_epoch = int(snap.get("connection_epoch") or 0)
        except (TypeError, ValueError):
            live_epoch = 0
        stale_ignore = {
            "last_stale_sync_ignored_at": utc_now(),
            "last_stale_rest_sync_epoch": int(connection_epoch),
        }
        if live_epoch != int(connection_epoch):
            merged = {**snap, **stale_ignore}
            merged["overall"] = _compute_overall(merged)
            merged["account_environment"] = _ws_url_label()
            transition["merged"] = merged
            return {"private_ws_readiness": merged}
        current_ov = int(snap.get("message_queue_overflow_generation") or 0)
        overflow_open = bool(snap.get("message_queue_overflow_unresolved"))
        if overflow_open and (overflow_generation is None or int(overflow_generation) != current_ov):
            merged = {
                **snap,
                **stale_ignore,
                "last_stale_sync_overflow_generation": overflow_generation,
            }
            merged["overall"] = _compute_overall(merged)
            merged["account_environment"] = _ws_url_label()
            transition["merged"] = merged
            return {"private_ws_readiness": merged}
        sync_patch: dict[str, Any] = {
            "connection_epoch": connection_epoch,
            "exchange_synced": not conflict,
            "sync_conflict": bool(conflict),
            "last_sync_at": utc_now(),
            "last_sync_symbols": [s.upper() for s in symbols if s],
        }
        if overflow_open and overflow_generation is not None and int(overflow_generation) == current_ov and not conflict:
            sync_patch["message_queue_overflow_unresolved"] = False
        merged = {**snap, **sync_patch}
        merged["overall"] = _compute_overall(merged)
        merged["account_environment"] = _ws_url_label()
        transition["merged"] = merged
        return {"private_ws_readiness": merged}

    save_worker_status_under_lock(_builder)
    merged = dict(transition.get("merged") or readiness_from_status())
    prev_overall = transition.get("prev_overall")
    if prev_overall != merged.get("overall"):
        try:
            from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

            emit_ws_connection_event(
                "ws_readiness_transition",
                payload={
                    "from_overall": prev_overall,
                    "to_overall": merged.get("overall"),
                    "blockers": readiness_blockers(merged),
                    "connection_epoch": merged.get("connection_epoch"),
                },
            )
        except Exception:
            pass
    return merged


def note_inbound_trading_message_overflow(
    *,
    evicted_identity: dict[str, Any] | None,
    incoming_identity: dict[str, Any] | None = None,
    symbols: list[str] | None = None,
) -> dict[str, Any]:
    """Invalidate exchange sync after inbound MESSAGE_QUEUE eviction. Does not drop the socket."""
    cur = readiness_from_status()
    gen = int(cur.get("message_queue_overflow_generation") or 0) + 1
    evicted = dict(evicted_identity or {})
    merged = patch_readiness(
        {
            "exchange_synced": False,
            "message_queue_overflow_unresolved": True,
            "message_queue_overflow_generation": gen,
            "last_message_queue_overflow": {
                "at": utc_now(),
                "generation": gen,
                "evicted": evicted,
                "incoming": dict(incoming_identity or {}),
                "symbols": [s.upper() for s in (symbols or []) if s],
                "connection_epoch": cur.get("connection_epoch"),
            },
        }
    )
    try:
        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

        emit_ws_connection_event(
            "ws_rest_resync_started",
            payload={
                "reason": "message_queue_overflow",
                "overflow_generation": gen,
                "evicted": evicted,
                "connection_epoch": merged.get("connection_epoch"),
                "blockers": readiness_blockers(merged),
            },
        )
    except Exception:
        pass
    try:
        from .hlm_private_ws_service_v1 import schedule_message_queue_overflow_recovery

        schedule_message_queue_overflow_recovery(overflow_generation=gen, symbols=symbols)
    except Exception:
        pass
    return merged


def heartbeat_is_valid(r: dict[str, Any] | None = None) -> bool:
    """Current-epoch pong evidence, with an optional outstanding ping inside its deadline."""
    snap = r if r is not None else readiness_from_status()
    try:
        conn_epoch = int(snap.get("connection_epoch") or 0)
        evidence_epoch = int(snap.get("heartbeat_evidence_epoch") or 0)
    except (TypeError, ValueError):
        return False
    if conn_epoch <= 0 or evidence_epoch != conn_epoch:
        return False
    deadline = snap.get("heartbeat_pong_deadline_mono")
    if deadline is not None:
        try:
            deadline_f = float(deadline)
        except (TypeError, ValueError):
            deadline_f = None
        if deadline_f is not None and time.monotonic() >= deadline_f:
            return False
    return True


def assert_ready_for_primary_entry() -> dict[str, Any]:
    """Fail-closed gate for new REAL primary entry (direction-neutral)."""
    from .hlm_live_p6_real_gate_v1 import real_execution_armed

    if not real_execution_armed():
        return {"ok": True, "skipped": "real_execution_not_armed"}
    snap = readiness_from_status()
    valid = heartbeat_is_valid(snap)
    if valid != _coerce_bool(snap.get("heartbeat_ok")):
        snap = patch_readiness({"heartbeat_ok": valid})
    if snap.get("overall") != "READY":
        out = {
            "ok": False,
            "blocked": True,
            "reason": "private_ws_not_ready",
            "private_ws_readiness": snap,
        }
        try:
            from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

            emit_ws_connection_event(
                "ws_primary_entry_readiness",
                payload={"ok": False, "reason": "private_ws_not_ready", "blockers": readiness_blockers(snap)},
            )
        except Exception:
            pass
        return out
    try:
        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

        emit_ws_connection_event("ws_primary_entry_readiness", payload={"ok": True})
    except Exception:
        pass
    return {"ok": True, "private_ws_readiness": snap}


def readiness_public_snapshot() -> dict[str, Any]:
    snap = readiness_from_status()
    snap = {**snap, "heartbeat_ok": heartbeat_is_valid(snap)}
    if snap["heartbeat_ok"] != readiness_from_status().get("heartbeat_ok"):
        snap = patch_readiness({"heartbeat_ok": snap["heartbeat_ok"]})
    return {
        "private_ws_readiness": snap,
        "execution_subscription": {
            "execution_fast_linear": snap.get("execution_fast_subscribed"),
            "execution_linear": snap.get("execution_full_subscribed"),
        },
    }