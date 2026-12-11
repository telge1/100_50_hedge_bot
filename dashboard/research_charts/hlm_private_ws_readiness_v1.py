"""Central private WebSocket readiness (direction-neutral, epoch-scoped)."""

from __future__ import annotations

import os
from typing import Any, Literal

from .hlm_worker_status_v1 import load_worker_status, save_worker_status, utc_now

OverallStatus = Literal["READY", "NOT_READY"]

REQUIRED_POSITION_TOPIC = "position.linear"
REQUIRED_ORDER_TOPIC = "order.linear"
EXEC_FAST_TOPIC = "execution.fast.linear"
EXEC_FULL_TOPIC = "execution.linear"

_HEARTBEAT_PONG_TIMEOUT_SEC = float(os.environ.get("HLM_PRIVATE_WS_PONG_TIMEOUT_SEC", "35"))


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
            "overall": "NOT_READY",
            "last_ping_at": None,
            "last_pong_at": None,
            "last_disconnect_reason": None,
            "last_sync_at": None,
            "last_sync_symbols": [],
            "ensure_requested_at": None,
        }
    }


def _coerce_bool(val: Any) -> bool:
    return bool(val) if val is not None else False


def readiness_from_status(status: dict[str, Any] | None = None) -> dict[str, Any]:
    st = status if status is not None else load_worker_status()
    base = default_readiness_patch()["private_ws_readiness"]
    raw = dict(st.get("private_ws_readiness") or {})
    ws = dict(st.get("ws") or {})
    out = {**base, **raw}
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
    if r.get("sync_conflict"):
        return "NOT_READY"
    required = (
        r.get("connected")
        and r.get("authenticated")
        and r.get("position_subscribed")
        and r.get("order_subscribed")
        and r.get("heartbeat_ok")
        and r.get("exchange_synced")
    )
    return "READY" if required else "NOT_READY"


def patch_readiness(patch: dict[str, Any], *, recompute: bool = True) -> dict[str, Any]:
    cur = readiness_from_status()
    merged = {**cur, **patch}
    if recompute:
        merged["overall"] = _compute_overall(merged)
    merged["account_environment"] = _ws_url_label()
    save_worker_status({"private_ws_readiness": merged})
    return merged


def invalidate_readiness_for_epoch(*, connection_epoch: int, reason: str) -> dict[str, Any]:
    return patch_readiness(
        {
            "connection_epoch": connection_epoch,
            "connected": False,
            "authenticated": False,
            "position_subscribed": False,
            "order_subscribed": False,
            "execution_fast_subscribed": False,
            "execution_full_subscribed": False,
            "heartbeat_ok": False,
            "exchange_synced": False,
            "sync_conflict": False,
            "last_disconnect_reason": (reason or "")[:240] or None,
            "overall": "NOT_READY",
        },
        recompute=True,
    )


def mark_exchange_sync_complete(
    *,
    connection_epoch: int,
    symbols: list[str],
    conflict: bool = False,
) -> dict[str, Any]:
    return patch_readiness(
        {
            "connection_epoch": connection_epoch,
            "exchange_synced": not conflict,
            "sync_conflict": bool(conflict),
            "last_sync_at": utc_now(),
            "last_sync_symbols": [s.upper() for s in symbols if s],
        }
    )


def heartbeat_is_valid(r: dict[str, Any] | None = None) -> bool:
    snap = r if r is not None else readiness_from_status()
    if not snap.get("last_pong_at"):
        return False
    if not snap.get("last_ping_at"):
        return False
    try:
        from datetime import datetime, timezone

        fmt = "%Y-%m-%dT%H:%M:%SZ"

        def _parse(ts: str) -> float:
            return datetime.strptime(ts, fmt).replace(tzinfo=timezone.utc).timestamp()

        pong_t = _parse(str(snap["last_pong_at"]))
        ping_t = _parse(str(snap["last_ping_at"]))
        if pong_t < ping_t - 1.0:
            return False
        import time

        if time.time() - pong_t > _HEARTBEAT_PONG_TIMEOUT_SEC:
            return False
    except Exception:
        return _coerce_bool(snap.get("heartbeat_ok"))
    return True


def assert_ready_for_primary_entry() -> dict[str, Any]:
    """Fail-closed gate for new REAL primary entry (direction-neutral)."""
    from .hlm_live_p6_real_gate_v1 import real_execution_armed

    if not real_execution_armed():
        return {"ok": True, "skipped": "real_execution_not_armed"}
    snap = readiness_from_status()
    if not heartbeat_is_valid(snap):
        snap = patch_readiness({"heartbeat_ok": False})
    if snap.get("overall") != "READY":
        return {
            "ok": False,
            "blocked": True,
            "reason": "private_ws_not_ready",
            "private_ws_readiness": snap,
        }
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