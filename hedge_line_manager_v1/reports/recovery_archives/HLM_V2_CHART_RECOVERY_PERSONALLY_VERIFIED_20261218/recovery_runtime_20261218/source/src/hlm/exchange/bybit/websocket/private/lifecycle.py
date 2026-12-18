"""Explicit private WebSocket connection lifecycle (read-only, no reconnect loop)."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from hlm.observability import ComponentId, log_decision

from .models import (
    ConnectionIdentity,
    ConnectionState,
    EpochHeartbeatSnapshot,
    HandshakeResult,
    InboundEvent,
    LifecycleErrorCategory,
    PrivateWsLifecycleSnapshot,
    PrivateWsTimingConfig,
)
from .transport import (
    control_failure_message,
    extract_ack_topics,
    is_auth_success,
    is_pong_message,
    is_subscribe_success,
    ping_message,
    required_topics_satisfied,
    subscribe_message,
)


def _mono() -> float:
    return time.monotonic()


@dataclass
class _EpochHeartbeatState:
    generation: int
    outstanding_ping_mono: float | None = None
    pong_deadline_mono: float | None = None
    last_rtt_ms: float | None = None
    conn_id: str | None = None
    heartbeat_ok: bool = False

    def reset(self, generation: int) -> None:
        self.generation = generation
        self.outstanding_ping_mono = None
        self.pong_deadline_mono = None
        self.last_rtt_ms = None
        self.conn_id = None
        self.heartbeat_ok = False

    def register_ping(self, *, ping_mono: float, deadline_mono: float) -> None:
        self.outstanding_ping_mono = ping_mono
        self.pong_deadline_mono = deadline_mono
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

    def pong_expired(self, *, now_mono: float) -> bool:
        if self.outstanding_ping_mono is None or self.pong_deadline_mono is None:
            return False
        return now_mono >= self.pong_deadline_mono


class PrivateWebSocketLifecycle:
    """
    One authoritative connection scope per instance.

    Does not own production worker WS, reconnect/backoff, or exchange event normalization.
    """

    def __init__(
        self,
        *,
        timing: PrivateWsTimingConfig | None = None,
        monotonic: Callable[[], float] | None = None,
        connection_instance_id: str | None = None,
        async_sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._timing = timing or PrivateWsTimingConfig()
        self._mono = monotonic or _mono
        self._async_sleep = async_sleep
        self._instance_id = connection_instance_id or f"pv2-{uuid.uuid4().hex[:12]}"
        self._generation = 0
        self._state = ConnectionState.DISCONNECTED
        self._connection: Any | None = None
        self._authenticated = False
        self._auth_completed = False
        self._subscribed: dict[str, bool] = {}
        self._disconnect_reason: str | None = None
        self._connected_at_mono: float | None = None
        self._closed_at_mono: float | None = None
        self._hb = _EpochHeartbeatState(generation=0)
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._shutdown_lock = asyncio.Lock()
        self._handshake_complete = False

    @property
    def connection_generation(self) -> int:
        return self._generation

    @property
    def state(self) -> ConnectionState:
        return self._state

    @property
    def recv_timeout_sec(self) -> float:
        return self._timing.recv_timeout_sec

    @property
    def ping_response_deadline_sec(self) -> float:
        return self._timing.ping_response_deadline_sec

    def snapshot(self) -> PrivateWsLifecycleSnapshot:
        return PrivateWsLifecycleSnapshot(
            identity=ConnectionIdentity(self._instance_id, self._generation),
            state=self._state,
            authenticated=self._authenticated,
            subscribed_topics=dict(self._subscribed),
            heartbeat=EpochHeartbeatSnapshot(
                generation=self._hb.generation,
                heartbeat_ok=self._hb.heartbeat_ok,
                outstanding_ping_mono=self._hb.outstanding_ping_mono,
                pong_deadline_mono=self._hb.pong_deadline_mono,
                last_rtt_ms=self._hb.last_rtt_ms,
                conn_id=self._hb.conn_id,
            ),
            disconnect_reason=self._disconnect_reason,
            connected_at_mono=self._connected_at_mono,
            closed_at_mono=self._closed_at_mono,
        )

    def _transition(self, new: ConnectionState, *, reason: str | None = None) -> None:
        prev = self._state
        self._state = new
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_state_transition",
            message="private ws connection state change",
            decision="transition",
            inputs={
                "connection_instance_id": self._instance_id,
                "connection_generation": self._generation,
                "previous_state": prev.value,
                "next_state": new.value,
            },
            result={"reason": reason} if reason else None,
        )

    def _bump_generation(self) -> int:
        self._generation += 1
        self._hb.reset(self._generation)
        return self._generation

    def _epoch_valid(self, epoch: int) -> bool:
        return epoch == self._generation and self._state not in (
            ConnectionState.CLOSED,
            ConnectionState.DISCONNECTED,
        )

    async def _await_control(
        self,
        *,
        epoch: int,
        predicate: Callable[[dict[str, Any]], bool],
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        if self._connection is None:
            raise RuntimeError("no_connection")
        wait = self._timing.control_timeout_sec if timeout_sec is None else timeout_sec
        end = self._mono() + wait
        while True:
            if not self._epoch_valid(epoch):
                raise RuntimeError("stale_connection_generation")
            remaining = end - self._mono()
            if remaining <= 0:
                raise asyncio.TimeoutError("control_response_timeout")
            try:
                raw = await asyncio.wait_for(
                    self._connection.recv_text(),
                    timeout=min(remaining, self._timing.recv_timeout_sec),
                )
            except asyncio.TimeoutError as exc:
                raise asyncio.TimeoutError("control_response_timeout") from exc
            data = json.loads(raw)
            if is_pong_message(data):
                self._handle_pong(data, epoch=epoch, receive_mono=self._mono())
                continue
            if "topic" in data:
                # Control wait ignores data topics in this phase.
                continue
            if not self._epoch_valid(epoch):
                raise RuntimeError("stale_connection_generation")
            if predicate(data):
                return data
            if control_failure_message(data):
                op = str(data.get("op") or "")
                detail = str(data.get("ret_msg") or data.get("retMsg") or "control_failure")[:200]
                category = LifecycleErrorCategory.AUTH if op == "auth" else LifecycleErrorCategory.SUBSCRIBE
                await self._fail_closed(
                    epoch=epoch,
                    category=category,
                    reason=detail,
                )
                raise RuntimeError(f"ws_control_failure:{op}:{detail}")

    async def _fail_closed(
        self,
        *,
        epoch: int,
        category: LifecycleErrorCategory,
        reason: str,
    ) -> None:
        self._disconnect_reason = f"{category.value}:{reason}"[:200]
        self._transition(ConnectionState.DEGRADED, reason=self._disconnect_reason)
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_handshake_failed",
            message="private ws handshake failed closed",
            decision="reject",
            rejection_reason=self._disconnect_reason,
            inputs={
                "connection_instance_id": self._instance_id,
                "connection_generation": epoch,
                "error_category": category.value,
            },
            level="WARNING",
        )
        await self.shutdown(reason=self._disconnect_reason)

    async def connect_and_handshake(
        self,
        transport: Any,
        *,
        auth_signer: Any,
        topics: tuple[str, ...],
        subscribe_req_id: str | None = None,
    ) -> HandshakeResult:
        """Connect, authenticate, subscribe — fail-closed on any control failure."""
        await self.shutdown(reason="pre_connect_cleanup")
        gen = self._bump_generation()
        self._authenticated = False
        self._auth_completed = False
        self._subscribed = {t: False for t in topics}
        self._handshake_complete = False
        self._disconnect_reason = None
        self._transition(ConnectionState.CONNECTING)
        started = self._mono()
        try:
            self._connection = await transport.connect()
            self._connected_at_mono = self._mono()
            self._transition(ConnectionState.CONNECTED)
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_connect",
                message="private ws socket connected",
                decision="accept",
                inputs={
                    "connection_instance_id": self._instance_id,
                    "connection_generation": gen,
                },
            )
            self._transition(ConnectionState.AUTHENTICATING)
            auth_payload = auth_signer.build_auth_message()
            await self._connection.send_json(auth_payload)
            await self._await_control(epoch=gen, predicate=is_auth_success)
            self._authenticated = True
            self._auth_completed = True
            self._transition(ConnectionState.AUTHENTICATED)
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_auth_result",
                message="private ws authenticated",
                decision="accept",
                inputs={
                    "connection_instance_id": self._instance_id,
                    "connection_generation": gen,
                    "args_redacted": True,
                },
            )
            self._transition(ConnectionState.SUBSCRIBING)
            req_id = subscribe_req_id or f"pv2-sub-{gen}"
            await self._connection.send_json(subscribe_message(topics=topics, req_id=req_id))
            sub = await self._await_control(epoch=gen, predicate=is_subscribe_success)
            ack_topics = extract_ack_topics(sub, requested=topics)
            if not required_topics_satisfied(requested=topics, acknowledged=ack_topics):
                await self._fail_closed(
                    epoch=gen,
                    category=LifecycleErrorCategory.SUBSCRIBE,
                    reason="partial_subscription_ack",
                )
                return HandshakeResult(
                    ok=False,
                    identity=ConnectionIdentity(self._instance_id, gen),
                    state=self._state,
                    error_category=LifecycleErrorCategory.SUBSCRIBE,
                    rejection_reason="partial_subscription_ack",
                    requested_topics=topics,
                    acknowledged_topics=ack_topics,
                    authenticated=True,
                    subscribed=False,
                )
            for t in topics:
                self._subscribed[t] = True
            self._transition(ConnectionState.SUBSCRIBED)
            self._handshake_complete = True
            duration_ms = round((self._mono() - started) * 1000.0, 2)
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_subscribe_ack",
                message="private ws subscriptions acknowledged",
                decision="accept",
                inputs={
                    "connection_instance_id": self._instance_id,
                    "connection_generation": gen,
                    "requested_topics": list(topics),
                },
                result={"acknowledged_topics": list(ack_topics)},
                duration_ms=duration_ms,
            )
            return HandshakeResult(
                ok=True,
                identity=ConnectionIdentity(self._instance_id, gen),
                state=self._state,
                requested_topics=topics,
                acknowledged_topics=ack_topics,
                authenticated=True,
                subscribed=True,
            )
        except asyncio.TimeoutError:
            await self._fail_closed(
                epoch=gen,
                category=LifecycleErrorCategory.AUTH if not self._authenticated else LifecycleErrorCategory.SUBSCRIBE,
                reason="control_timeout",
            )
            return HandshakeResult(
                ok=False,
                identity=ConnectionIdentity(self._instance_id, gen),
                state=self._state,
                error_category=LifecycleErrorCategory.AUTH if not self._authenticated else LifecycleErrorCategory.SUBSCRIBE,
                rejection_reason="control_timeout",
                requested_topics=topics,
                authenticated=self._auth_completed,
                subscribed=False,
            )
        except RuntimeError as exc:
            if self._state not in (ConnectionState.CLOSED, ConnectionState.DEGRADED):
                await self._fail_closed(
                    epoch=gen,
                    category=LifecycleErrorCategory.TRANSPORT,
                    reason=str(exc)[:120],
                )
            detail = self._disconnect_reason or str(exc)[:120]
            category = LifecycleErrorCategory.TRANSPORT
            if detail.startswith(f"{LifecycleErrorCategory.AUTH.value}:") or "ws_control_failure:auth" in str(exc):
                category = LifecycleErrorCategory.AUTH
            elif detail.startswith(f"{LifecycleErrorCategory.SUBSCRIBE.value}:") or "ws_control_failure:subscribe" in str(
                exc
            ):
                category = LifecycleErrorCategory.SUBSCRIBE
            return HandshakeResult(
                ok=False,
                identity=ConnectionIdentity(self._instance_id, gen),
                state=self._state,
                error_category=category,
                rejection_reason=detail,
                requested_topics=topics,
                authenticated=self._auth_completed,
                subscribed=self._handshake_complete,
            )

    def accept_late_control_message(self, msg: dict[str, Any], *, epoch: int) -> bool:
        """Returns True only when message applies to the active generation."""
        if epoch != self._generation:
            return False
        if self._state in (ConnectionState.CLOSED, ConnectionState.DISCONNECTED):
            return False
        if is_auth_success(msg) and not self._authenticated:
            return True
        if is_subscribe_success(msg) and self._state == ConnectionState.SUBSCRIBING:
            return True
        return False

    async def send_heartbeat_ping(self, *, epoch: int | None = None) -> None:
        gen = epoch if epoch is not None else self._generation
        if not self._epoch_valid(gen) or self._connection is None:
            raise RuntimeError("heartbeat_not_active")
        ping_mono = self._mono()
        deadline = ping_mono + self._timing.ping_response_deadline_sec
        self._hb.register_ping(ping_mono=ping_mono, deadline_mono=deadline)
        await self._connection.send_json(ping_message())
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_heartbeat_ping",
            message="application ping sent",
            decision="emit",
            inputs={
                "connection_instance_id": self._instance_id,
                "connection_generation": gen,
            },
        )

    def check_heartbeat_timeout(self, *, now_mono: float | None = None) -> bool:
        now = self._mono() if now_mono is None else now_mono
        if self._hb.pong_expired(now_mono=now):
            self._disconnect_reason = "heartbeat:pong_deadline"
            return True
        return False

    def _handle_pong(self, data: dict[str, Any], *, epoch: int, receive_mono: float) -> None:
        if epoch != self._generation or epoch != self._hb.generation:
            return
        conn_id = data.get("connId") or data.get("conn_id")
        rtt = self._hb.register_pong(receive_mono=receive_mono, conn_id=str(conn_id) if conn_id else None)
        if rtt is None:
            return
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_heartbeat_pong",
            message="application pong accepted",
            decision="accept",
            inputs={
                "connection_instance_id": self._instance_id,
                "connection_generation": epoch,
            },
            result={"rtt_ms": rtt},
        )

    async def recv_event(self, *, epoch: int | None = None) -> InboundEvent | None:
        gen = epoch if epoch is not None else self._generation
        if not self._epoch_valid(gen) or self._connection is None:
            return None
        raw = await self._connection.recv_text()
        data = json.loads(raw)
        if is_pong_message(data):
            self._handle_pong(data, epoch=gen, receive_mono=self._mono())
            return None
        if "topic" not in data:
            return None
        if not self._epoch_valid(gen):
            return None
        return InboundEvent(topic=str(data.get("topic") or ""), generation=gen, payload=data)

    async def start_heartbeat_loop(self, *, epoch: int, interval_sec: float) -> None:
        """Optional driver — caller must cancel via ``shutdown``; not started by default."""
        await self._cancel_heartbeat_task()

        async def _loop() -> None:
            try:
                sleep_fn = self._async_sleep or asyncio.sleep
                while self._generation == epoch and self._state == ConnectionState.SUBSCRIBED:
                    await sleep_fn(interval_sec)
                    if self._generation != epoch:
                        return
                    await self.send_heartbeat_ping(epoch=epoch)
                    if self.check_heartbeat_timeout():
                        await self._fail_closed(
                            epoch=epoch,
                            category=LifecycleErrorCategory.HEARTBEAT,
                            reason="pong_deadline",
                        )
                        return
            except asyncio.CancelledError:
                return

        self._heartbeat_task = asyncio.create_task(_loop(), name=f"pv2-hb-{epoch}")

    async def _cancel_heartbeat_task(self) -> None:
        task = self._heartbeat_task
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        self._heartbeat_task = None

    async def shutdown(self, *, reason: str = "shutdown") -> None:
        async with self._shutdown_lock:
            if self._state == ConnectionState.CLOSED:
                return
            prev = self._state
            self._transition(ConnectionState.CLOSING, reason=reason)
            await self._cancel_heartbeat_task()
            conn = self._connection
            self._connection = None
            if conn is not None:
                with contextlib.suppress(Exception):
                    await conn.close()
            self._authenticated = False
            self._subscribed = {}
            self._handshake_complete = False
            self._closed_at_mono = self._mono()
            self._transition(ConnectionState.CLOSED, reason=reason)
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_shutdown",
                message="private ws lifecycle closed",
                decision="closed",
                inputs={
                    "connection_instance_id": self._instance_id,
                    "connection_generation": self._generation,
                    "previous_state": prev.value,
                },
                result={"reason": reason[:200], "outcome": "closed"},
            )