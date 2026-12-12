"""HLM private WS listener — read-only, canonical auth pattern."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Callable

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_private_ws_readiness_v1 import (
    EXEC_FAST_TOPIC,
    EXEC_FULL_TOPIC,
    REQUIRED_ORDER_TOPIC,
    REQUIRED_POSITION_TOPIC,
    invalidate_readiness_for_epoch,
    patch_readiness,
)
from .hlm_worker_guard_v1 import assert_worker_orders_disabled
from .hlm_worker_status_v1 import save_worker_status, utc_now

logger = logging.getLogger(__name__)

WS_MAINNET = "wss://stream.bybit.com/v5/private"
WS_TESTNET = "wss://stream-testnet.bybit.com/v5/private"

BYBIT_DOCUMENTED_PONG_EXAMPLE = {
    "retCode": 0,
    "retMsg": "OK",
    "op": "pong",
    "data": ["1711002002529"],
    "connId": "cnt5leec0hvan15eukcg-2v",
}

def hlm_ws_topics() -> tuple[str, ...]:
    """Target three-topic architecture; fast execution opt-in for legacy verification."""
    core = ("position.linear", "order.linear", "execution.linear")
    if os.environ.get("HLM_WS_FAST_EXECUTION_ENABLED", "0").strip() == "1":
        return ("execution.fast.linear",) + core
    return core


HLM_WS_TOPICS = hlm_ws_topics()

def _ping_interval_sec() -> float:
    return float(os.environ.get("HLM_PRIVATE_WS_PING_INTERVAL_SEC", "20"))


def _recv_timeout_sec() -> float:
    return float(os.environ.get("HLM_PRIVATE_WS_RECV_TIMEOUT_SEC", "8"))


def _pong_deadline_sec() -> float:
    return float(os.environ.get("HLM_PRIVATE_WS_PONG_TIMEOUT_SEC", "35"))


def _pong_response_deadline_sec() -> float:
    """Monotonic deadline for an outstanding application ping on the current connection."""
    return float(os.environ.get("HLM_PRIVATE_WS_PING_RESPONSE_SEC", str(_pong_deadline_sec())))


def _control_timeout_sec() -> float:
    return float(os.environ.get("HLM_PRIVATE_WS_CONTROL_TIMEOUT_SEC", "15"))


def _ws_url() -> str:
    env = os.environ.get("BYBIT_ENVIRONMENT", "mainnet").strip().lower()
    return WS_TESTNET if env == "testnet" else WS_MAINNET


def _load_credentials() -> tuple[str, str]:
    with hlm_dev.manual_box_credentials_import_scope():
        from research.manual_long_box_live_sync_v1.order_settings.config import load_settings

        settings = load_settings()
    key = (settings.api_key or "").strip()
    secret = (settings.api_secret or "").strip()
    if not key or not secret:
        raise RuntimeError("BYBIT credentials missing for worker WS")
    return key, secret


def auth_message(api_key: str, api_secret: str) -> dict[str, Any]:
    expires = int((time.time() + 1) * 1000)
    signature = hmac.new(
        api_secret.encode("utf-8"),
        f"GET/realtime{expires}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {"op": "auth", "args": [api_key, expires, signature]}


def subscribe_message(*, req_id: str | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"op": "subscribe", "args": list(hlm_ws_topics())}
    if req_id:
        msg["req_id"] = req_id
    return msg


def ping_message(*, req_id: str | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"op": "ping"}
    if req_id:
        msg["req_id"] = req_id
    return msg


def _is_auth_success(msg: dict[str, Any]) -> bool:
    return msg.get("op") == "auth" and msg.get("success") is True


def _is_subscribe_success(msg: dict[str, Any]) -> bool:
    return msg.get("op") == "subscribe" and msg.get("success") is True


def _pong_ret_code_ok(msg: dict[str, Any]) -> bool:
    if "retCode" not in msg:
        return True
    try:
        return int(msg.get("retCode")) == 0
    except (TypeError, ValueError):
        return False


def _is_pong_message(msg: dict[str, Any]) -> bool:
    """Application-level JSON pong (not the WebSocket protocol pong frame)."""
    op = str(msg.get("op") or "")
    if op == "pong":
        return _pong_ret_code_ok(msg)
    if op == "ping":
        ret_msg = str(msg.get("ret_msg") or "").lower()
        if ret_msg == "pong" and _pong_ret_code_ok(msg):
            return True
        if msg.get("success") is True and ret_msg == "pong":
            return True
    return False


def _pong_conn_id(msg: dict[str, Any]) -> str | None:
    for key in ("connId", "conn_id"):
        val = msg.get(key)
        if val not in (None, ""):
            return str(val)
    return None


@dataclass
class _EpochHeartbeatState:
    epoch: int
    outstanding_ping_mono: float | None = None
    pong_deadline_mono: float | None = None
    last_rtt_ms: float | None = None
    conn_id: str | None = None
    heartbeat_ok: bool = False

    def reset_for_epoch(self, epoch: int) -> None:
        self.epoch = epoch
        self.outstanding_ping_mono = None
        self.pong_deadline_mono = None
        self.last_rtt_ms = None
        self.conn_id = None
        self.heartbeat_ok = False

    def register_ping_sent(self, *, ping_mono: float) -> None:
        self.outstanding_ping_mono = ping_mono
        self.pong_deadline_mono = ping_mono + _pong_response_deadline_sec()
        self.heartbeat_ok = False

    def register_pong(self, *, receive_mono: float, conn_id: str | None) -> float | None:
        if self.outstanding_ping_mono is None:
            return None
        rtt_ms = round((receive_mono - self.outstanding_ping_mono) * 1000.0, 2)
        self.last_rtt_ms = rtt_ms
        self.outstanding_ping_mono = None
        self.pong_deadline_mono = None
        self.heartbeat_ok = True
        if conn_id:
            self.conn_id = conn_id
        return rtt_ms

    def outstanding_pong_expired(self, *, now_mono: float) -> bool:
        if self.outstanding_ping_mono is None or self.pong_deadline_mono is None:
            return False
        return now_mono >= self.pong_deadline_mono


def _subscription_flags_for_topics(topics: tuple[str, ...] | list[str]) -> dict[str, bool]:
    args = set(topics)
    return {
        REQUIRED_POSITION_TOPIC: REQUIRED_POSITION_TOPIC in args,
        REQUIRED_ORDER_TOPIC: REQUIRED_ORDER_TOPIC in args,
        EXEC_FAST_TOPIC: EXEC_FAST_TOPIC in args,
        EXEC_FULL_TOPIC: EXEC_FULL_TOPIC in args,
    }


class HlmWorkerWsClient:
    """Read-only private WS — single receive dispatcher, app-level ping/pong."""

    def __init__(self, on_message: Callable[[dict[str, Any]], None]) -> None:
        assert_worker_orders_disabled()
        self.on_message = on_message
        self.running = True
        self.reconnect_count = 0
        self.subscribed: dict[str, bool] = {t: False for t in HLM_WS_TOPICS}
        self.connection_epoch = 0
        self._last_disconnect_reason: str | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._hb = _EpochHeartbeatState(epoch=0)
        from .hlm_execution_trace_obs_v1 import new_connection_instance_id, set_ws_runtime

        self.connection_instance_id = new_connection_instance_id()
        set_ws_runtime(connection_instance_id=self.connection_instance_id, connection_epoch=0)

    async def _cancel_heartbeat_task(self) -> None:
        task = self._heartbeat_task
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        self._heartbeat_task = None

    def _begin_epoch_heartbeat(self, epoch: int) -> None:
        self._hb.reset_for_epoch(epoch)
        from .hlm_private_ws_readiness_v1 import reset_heartbeat_evidence_for_epoch

        reset_heartbeat_evidence_for_epoch(connection_epoch=epoch, connection_instance_id=self.connection_instance_id)

    def _record_pong(
        self,
        data: dict[str, Any],
        *,
        epoch: int,
        receive_mono: float,
    ) -> None:
        if epoch != self.connection_epoch or epoch != self._hb.epoch:
            return
        rtt_ms = self._hb.register_pong(receive_mono=receive_mono, conn_id=_pong_conn_id(data))
        if rtt_ms is None:
            return
        try:
            from .hlm_execution_trace_obs_v1 import emit_debug_event

            emit_debug_event(
                "ws_heartbeat",
                payload={
                    "kind": "pong_valid",
                    "rtt_ms": rtt_ms,
                    "connection_epoch": epoch,
                    "connection_instance_id": self.connection_instance_id,
                    "conn_id": self._hb.conn_id,
                },
            )
        except Exception:
            pass
        from .hlm_private_ws_readiness_v1 import record_epoch_heartbeat_pong

        record_epoch_heartbeat_pong(
            connection_epoch=epoch,
            connection_instance_id=self.connection_instance_id,
            conn_id=self._hb.conn_id,
        )

    def _bump_epoch(self) -> int:
        self.connection_epoch += 1
        try:
            from .hlm_execution_trace_obs_v1 import emit_ws_connection_event, set_ws_runtime

            prev = self.connection_epoch - 1
            set_ws_runtime(
                connection_instance_id=self.connection_instance_id,
                connection_epoch=self.connection_epoch,
            )
            emit_ws_connection_event(
                "ws_epoch_changed",
                payload={"from_epoch": prev, "to_epoch": self.connection_epoch},
            )
        except Exception:
            pass
        return self.connection_epoch

    async def _recv_dispatch(
        self,
        ws: Any,
        *,
        epoch: int,
        deadline: float | None = None,
    ) -> dict[str, Any] | None:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise asyncio.TimeoutError("recv deadline exceeded")
            raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        else:
            raw = await asyncio.wait_for(ws.recv(), timeout=_recv_timeout_sec())
        data = json.loads(raw)
        if _is_pong_message(data):
            self._record_pong(data, epoch=epoch, receive_mono=time.monotonic())
            return None
        if "topic" in data:
            self._handle_topic_message(data)
            return None
        return data

    async def _await_control_response(
        self,
        ws: Any,
        *,
        epoch: int,
        predicate: Callable[[dict[str, Any]], bool],
        timeout: float | None = None,
    ) -> dict[str, Any]:
        wait = _control_timeout_sec() if timeout is None else timeout
        end = time.monotonic() + wait
        while True:
            msg = await self._recv_dispatch(ws, epoch=epoch, deadline=end)
            if msg is None:
                continue
            if predicate(msg):
                return msg
            op = str(msg.get("op") or "")
            if op in ("auth", "subscribe") and msg.get("success") is False:
                try:
                    from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                    emit_ws_connection_event(
                        "ws_auth_result" if op == "auth" else "ws_subscribe_ack",
                        payload={
                            "success": False,
                            "op": op,
                            "ret_msg": str(msg.get("ret_msg") or "")[:200],
                        },
                    )
                except Exception:
                    pass
                raise RuntimeError(f"WS control failure op={op} ret={msg.get('ret_msg')}")

    async def _heartbeat_loop(self, ws: Any, *, epoch: int) -> None:
        try:
            while self.running and self.connection_epoch == epoch:
                await asyncio.sleep(_ping_interval_sec())
                if self.connection_epoch != epoch:
                    break
                ping_at = utc_now()
                ping_mono = time.monotonic()
                try:
                    from .hlm_execution_trace_obs_v1 import emit_debug_event, set_ws_runtime

                    set_ws_runtime(last_ping_mono=ping_mono, last_ping_utc=ping_at, connection_epoch=epoch)
                    emit_debug_event(
                        "ws_heartbeat",
                        payload={"kind": "ping_sent", "connection_epoch": epoch},
                    )
                except Exception:
                    pass
                from .hlm_private_ws_readiness_v1 import record_epoch_heartbeat_ping_sent

                pong_deadline_mono = ping_mono + _pong_response_deadline_sec()
                record_epoch_heartbeat_ping_sent(
                    connection_epoch=epoch,
                    connection_instance_id=self.connection_instance_id,
                    ping_at=ping_at,
                    pong_deadline_mono=pong_deadline_mono,
                )
                self._hb.register_ping_sent(ping_mono=ping_mono)
                await ws.send(json.dumps(ping_message()))
                if self._hb.outstanding_pong_expired(now_mono=time.monotonic()):
                    try:
                        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                        emit_ws_connection_event(
                            "ws_heartbeat_timeout",
                            payload={"kind": "pong_response_deadline", "connection_epoch": epoch},
                        )
                    except Exception:
                        pass
                    from .hlm_private_ws_readiness_v1 import record_epoch_heartbeat_pong_deadline_expired

                    record_epoch_heartbeat_pong_deadline_expired(
                        connection_epoch=epoch,
                        connection_instance_id=self.connection_instance_id,
                    )
                    raise RuntimeError("heartbeat pong response deadline expired")
        except asyncio.CancelledError:
            return
        except Exception as exc:
            self._last_disconnect_reason = f"heartbeat:{exc}"[:200]
            raise

    async def _session_loop(self, ws: Any, *, epoch: int, probe_seconds: float | None, started: float) -> None:
        while self.running:
            if probe_seconds and (time.time() - started) >= probe_seconds:
                return
            if self.connection_epoch != epoch:
                return
            try:
                await self._recv_dispatch(ws, epoch=epoch, deadline=None)
            except asyncio.TimeoutError:
                if self.connection_epoch == epoch and self._hb.epoch == epoch:
                    if self._hb.outstanding_pong_expired(now_mono=time.monotonic()):
                        try:
                            from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                            emit_ws_connection_event(
                                "ws_heartbeat_timeout",
                                payload={"kind": "pong_response_deadline", "connection_epoch": epoch},
                            )
                        except Exception:
                            pass
                        from .hlm_private_ws_readiness_v1 import record_epoch_heartbeat_pong_deadline_expired

                        record_epoch_heartbeat_pong_deadline_expired(
                            connection_epoch=epoch,
                            connection_instance_id=self.connection_instance_id,
                        )
                        raise RuntimeError("heartbeat pong response deadline expired") from None
                try:
                    from .hlm_execution_trace_obs_v1 import emit_debug_event

                    emit_debug_event(
                        "ws_idle_recv_timeout",
                        payload={
                            "connection_epoch": epoch,
                            "recv_timeout_sec": _recv_timeout_sec(),
                            "note": "idle receive timeout is not a heartbeat failure",
                        },
                    )
                except Exception:
                    pass
                continue

    async def run(self, *, probe_seconds: float | None = None) -> None:
        import websockets

        api_key, api_secret = _load_credentials()
        started = time.time()
        while self.running:
            await self._cancel_heartbeat_task()
            epoch = self._bump_epoch()
            self._begin_epoch_heartbeat(epoch)
            invalidate_readiness_for_epoch(connection_epoch=epoch, reason="connecting")
            self.subscribed = {t: False for t in HLM_WS_TOPICS}
            hb_task: asyncio.Task[None] | None = None
            try:
                try:
                    from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                    emit_ws_connection_event(
                        "ws_connection_init",
                        payload={"connection_epoch": epoch, "reconnect_count": self.reconnect_count},
                    )
                except Exception:
                    pass
                async with websockets.connect(_ws_url()) as ws:
                    save_worker_status(
                        {
                            "ws": {
                                "connected": False,
                                "authenticated": False,
                                "subscriptions": {},
                                "connection_epoch": epoch,
                            }
                        }
                    )
                    patch_readiness(
                        {
                            "connection_epoch": epoch,
                            "connected": True,
                            "authenticated": False,
                            "position_subscribed": False,
                            "order_subscribed": False,
                            "execution_fast_subscribed": False,
                            "execution_full_subscribed": False,
                            "heartbeat_ok": False,
                            "exchange_synced": False,
                        }
                    )
                    save_worker_status(
                        {
                            "worker_online": True,
                            "ws": {
                                "connected": True,
                                "authenticated": False,
                                "reconnect_count": self.reconnect_count,
                                "connection_epoch": epoch,
                            },
                            "verification": {"ws_connection": "WS_CONNECTION_VERIFIED"},
                        }
                    )
                    try:
                        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                        emit_ws_connection_event(
                            "ws_auth_requested",
                            payload={"connection_epoch": epoch, "args_redacted": True},
                        )
                    except Exception:
                        pass
                    await ws.send(json.dumps(auth_message(api_key, api_secret)))
                    auth = await self._await_control_response(ws, epoch=epoch, predicate=_is_auth_success)
                    _ = auth
                    try:
                        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                        emit_ws_connection_event(
                            "ws_auth_result",
                            payload={"success": True, "connection_epoch": epoch, "args_redacted": True},
                        )
                    except Exception:
                        pass
                    patch_readiness({"connection_epoch": epoch, "connected": True, "authenticated": True})
                    save_worker_status(
                        {
                            "ws": {"connected": True, "authenticated": True, "connection_epoch": epoch},
                            "verification": {"ws_connection": "WS_CONNECTION_VERIFIED"},
                        }
                    )
                    sub_req_id = f"hlm-sub-{epoch}"
                    try:
                        from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                        emit_ws_connection_event(
                            "ws_subscribe_requested",
                            payload={
                                "connection_epoch": epoch,
                                "req_id": sub_req_id,
                                "topics": list(hlm_ws_topics()),
                            },
                        )
                    except Exception:
                        pass
                    await ws.send(json.dumps(subscribe_message(req_id=sub_req_id)))
                    sub = await self._await_control_response(ws, epoch=epoch, predicate=_is_subscribe_success)
                    if sub.get("success") is True:
                        for t in HLM_WS_TOPICS:
                            self.subscribed[t] = True
                        flags = _subscription_flags_for_topics(HLM_WS_TOPICS)
                        patch_readiness(
                            {
                                "connection_epoch": epoch,
                                **{
                                    "position_subscribed": flags[REQUIRED_POSITION_TOPIC],
                                    "order_subscribed": flags[REQUIRED_ORDER_TOPIC],
                                    "execution_fast_subscribed": flags[EXEC_FAST_TOPIC],
                                    "execution_full_subscribed": flags[EXEC_FULL_TOPIC],
                                },
                            }
                        )
                        save_worker_status(
                            {
                                "ws": {
                                    "subscriptions": {t: True for t in HLM_WS_TOPICS},
                                    "connection_epoch": epoch,
                                },
                                "streams": {
                                    "fast_execution": "online",
                                    "full_execution": "online",
                                    "position": "online",
                                    "order": "online",
                                },
                                "verification": {
                                    "ws_subscription": "WS_SUBSCRIPTION_VERIFIED",
                                    "local_event_processing": "LOCAL_EVENT_PROCESSING_VERIFIED",
                                },
                            }
                        )
                        try:
                            from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                            emit_ws_connection_event(
                                "ws_subscribe_ack",
                                payload={
                                    "success": True,
                                    "req_id": sub_req_id,
                                    "topics": list(HLM_WS_TOPICS),
                                    "connection_epoch": epoch,
                                },
                            )
                            emit_ws_connection_event(
                                "ws_topics_ready",
                                payload={
                                    "required": [REQUIRED_POSITION_TOPIC, REQUIRED_ORDER_TOPIC, EXEC_FULL_TOPIC],
                                    "subscribed": list(HLM_WS_TOPICS),
                                    "connection_epoch": epoch,
                                },
                            )
                            if self.reconnect_count:
                                emit_ws_connection_event(
                                    "ws_reconnect_completed",
                                    payload={
                                        "reconnect_count": self.reconnect_count,
                                        "connection_epoch": epoch,
                                    },
                                )
                        except Exception:
                            pass
                        try:
                            from .hlm_private_ws_service_v1 import on_private_ws_subscribed_sync

                            on_private_ws_subscribed_sync(connection_epoch=epoch)
                        except Exception as sync_exc:
                            logger.warning("post-subscribe REST sync failed: %s", sync_exc)
                    hb_task = asyncio.create_task(self._heartbeat_loop(ws, epoch=epoch))
                    self._heartbeat_task = hb_task
                    await self._session_loop(ws, epoch=epoch, probe_seconds=probe_seconds, started=started)
                    if probe_seconds is not None:
                        return
            except asyncio.TimeoutError as exc:
                self._last_disconnect_reason = "control_or_recv_timeout"
                raise RuntimeError(self._last_disconnect_reason) from exc
            except Exception as exc:
                self.reconnect_count += 1
                reason = self._last_disconnect_reason or str(exc)[:200]
                logger.warning("WS reconnect %s epoch=%s: %s", self.reconnect_count, epoch, exc)
                try:
                    from .hlm_execution_trace_obs_v1 import emit_ws_connection_event

                    emit_ws_connection_event(
                        "ws_disconnected",
                        payload={
                            "reason": reason[:240],
                            "connection_epoch": epoch,
                            "reconnect_count": self.reconnect_count,
                        },
                    )
                    delay = min(5 * self.reconnect_count, 60)
                    emit_ws_connection_event(
                        "ws_reconnect_scheduled",
                        payload={
                            "delay_sec": delay,
                            "connection_epoch": epoch,
                            "reconnect_count": self.reconnect_count,
                        },
                    )
                except Exception:
                    pass
                invalidate_readiness_for_epoch(connection_epoch=epoch, reason=reason)
                save_worker_status(
                    {
                        "ws": {
                            "connected": False,
                            "reconnect_count": self.reconnect_count,
                            "connection_epoch": epoch,
                        }
                    }
                )
                await asyncio.sleep(min(5 * self.reconnect_count, 60))
            finally:
                if hb_task:
                    hb_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await hb_task
                self._heartbeat_task = None

    def _handle_topic_message(self, data: dict[str, Any]) -> None:
        topic = str(data.get("topic") or "")
        from .hlm_ws_execution_telemetry_v1 import snapshot as ws_telemetry_snapshot
        from .hlm_ws_execution_telemetry_v1 import record_ws_message_received

        record_ws_message_received(topic)
        payload = data.get("data")
        if isinstance(payload, dict):
            data = {**data, "data": [payload]}
        try:
            from .hlm_execution_trace_obs_v1 import attach_receiver_envelope, emit_raw_private_message_once

            data = attach_receiver_envelope(
                data,
                connection_epoch=self.connection_epoch,
                connection_instance_id=self.connection_instance_id,
            )
            emit_raw_private_message_once(data)
        except Exception:
            pass
        save_worker_status(
            {
                "ws": {"last_event_at": utc_now()},
                "verification": {"live_fill_processing": "LIVE_FILL_PROCESSING_PENDING"},
                "ws_execution_telemetry": ws_telemetry_snapshot(),
            }
        )
        try:
            self.on_message(data)
        except Exception as exc:
            logger.error("Worker message handler error: %s", exc, exc_info=True)