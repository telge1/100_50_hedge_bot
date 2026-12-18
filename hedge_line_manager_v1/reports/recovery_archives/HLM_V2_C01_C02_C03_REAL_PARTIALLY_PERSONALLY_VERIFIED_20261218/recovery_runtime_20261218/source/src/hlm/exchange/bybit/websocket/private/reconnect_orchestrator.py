"""Controlled reconnect, resubscribe, REST recovery and continuous runtime orchestration."""

from __future__ import annotations

import asyncio
import contextlib
import random
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from hlm.observability import ComponentId, log_decision

from .event_normalize import normalize_private_ws_message
from .lifecycle import PrivateWebSocketLifecycle
from .models import (
    BYBIT_RECOMMENDED_HEARTBEAT_INTERVAL_SEC,
    ConnectionState,
    RecoveryPhase,
    ReconnectBackoffConfig,
    V2_HLM_SUBSCRIPTION_TOPICS,
)
from .notification_boundary import (
    PrivateWsNotificationPort,
    notification_from_normalized,
)
from .recovery_boundary import (
    FakeRestRecoveryPort,
    RecoveryPendingBuffer,
    RestRecoveryPort,
    RestRecoveryRequest,
    RestRecoveryScope,
    WsNotificationEnvelope,
    log_recovery_transition,
    new_recovery_correlation_id,
)
def compute_backoff_delay(
    attempt: int,
    config: ReconnectBackoffConfig,
    *,
    jitter: Callable[[float], float] | None = None,
) -> float:
    if attempt <= 1:
        base = config.initial_delay_sec
    else:
        base = min(config.initial_delay_sec * (config.multiplier ** (attempt - 1)), config.max_delay_sec)
    base = max(base, config.min_delay_sec)
    if config.jitter_fraction <= 0:
        return base
    fn = jitter or (lambda b: b * (1.0 + random.uniform(0, config.jitter_fraction)))
    return fn(base)


@dataclass
class OrchestratorDiagnostics:
    reconnect_attempts: int = 0
    successful_sessions: int = 0
    recovery_failures: int = 0
    buffer_overflows: int = 0
    disconnect_count: int = 0
    notifications_delivered: int = 0
    runtime_starts: int = 0
    worker_task_active: bool = False
    receive_task_active: bool = False
    heartbeat_task_active: bool = False
    last_disconnect_reason: str | None = None
    shutdown_duration_ms: float | None = None


class PrivateWsReconnectOrchestrator:
    """
    One authoritative reconnect supervisor per instance.

    Owns: reconnect worker, per-generation receive loop, REST recovery scheduling.
    Delegates: socket handshake, heartbeat pings, transport I/O to ``PrivateWebSocketLifecycle``.
    """

    def __init__(
        self,
        *,
        lifecycle: PrivateWebSocketLifecycle | None = None,
        backoff: ReconnectBackoffConfig | None = None,
        buffer_capacity: int = 64,
        monotonic: Callable[[], float] | None = None,
        utc_now_iso: Callable[[], str] | None = None,
        heartbeat_interval_sec: float | None = None,
        async_sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        mono = monotonic or time.monotonic
        self._async_sleep = async_sleep
        self._lifecycle = lifecycle or PrivateWebSocketLifecycle(monotonic=mono, async_sleep=async_sleep)
        self._backoff = backoff or ReconnectBackoffConfig()
        self._buffer = RecoveryPendingBuffer(max_size=buffer_capacity)
        self._mono = mono
        self._utc_now_iso = utc_now_iso or (lambda: "1970-01-01T00:00:00Z")
        self._heartbeat_interval = (
            heartbeat_interval_sec if heartbeat_interval_sec is not None else BYBIT_RECOMMENDED_HEARTBEAT_INTERVAL_SEC
        )
        self._phase = RecoveryPhase.DISCONNECTED
        self._shutdown_requested = False
        self._worker_task: asyncio.Task[None] | None = None
        self._receive_task: asyncio.Task[None] | None = None
        self._recovery_task: asyncio.Task[None] | None = None
        self._healthy_generation: int | None = None
        self._diagnostics = OrchestratorDiagnostics()
        self._last_recovery_correlation: str | None = None
        self._notification_port: PrivateWsNotificationPort | None = None
        self._runtime_generation: int | None = None
        self._shutdown_started_mono: float | None = None

    @property
    def phase(self) -> RecoveryPhase:
        return self._phase

    @property
    def diagnostics(self) -> OrchestratorDiagnostics:
        d = self._diagnostics
        d.heartbeat_task_active = bool(
            self._lifecycle._heartbeat_task and not self._lifecycle._heartbeat_task.done()  # noqa: SLF001
        )
        d.receive_task_active = bool(self._receive_task and not self._receive_task.done())
        d.worker_task_active = bool(self._worker_task and not self._worker_task.done())
        return d

    @property
    def pending_buffer(self) -> RecoveryPendingBuffer:
        return self._buffer

    def _set_phase(self, phase: RecoveryPhase) -> None:
        self._phase = phase
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_stream_phase",
            message="private ws stream operational phase",
            decision=phase.value,
            inputs={
                "connection_instance_id": self._lifecycle.snapshot().identity.connection_instance_id,
                "connection_generation": self._lifecycle.connection_generation,
            },
        )

    def _invalidate_buffer(self, *, reason: str) -> None:
        if self._buffer.events or self._buffer.overflow:
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_recovery_buffer_invalidated",
                message="recovery buffer invalidated",
                decision="discard",
                inputs={"reason": reason[:120]},
                result={
                    "buffered_count": len(self._buffer.events),
                    "overflow": self._buffer.overflow,
                    "discarded_count": self._buffer.discarded_count,
                },
            )
        self._buffer.events.clear()
        self._buffer.overflow = False

    async def _cancel_task(self, task: asyncio.Task[None] | None) -> None:
        if task is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def _wait_backoff(self, attempt: int) -> bool:
        delay = compute_backoff_delay(attempt, self._backoff)
        self._set_phase(RecoveryPhase.BACKOFF)
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_reconnect_backoff",
            message="reconnect backoff scheduled",
            decision="wait",
            inputs={"attempt": attempt, "delay_sec": round(delay, 3)},
        )
        try:
            sleep_fn = self._async_sleep or asyncio.sleep
            await sleep_fn(delay)
        except asyncio.CancelledError:
            return False
        return not self._shutdown_requested

    async def _run_rest_recovery(
        self,
        *,
        recovery_port: RestRecoveryPort,
        symbols: tuple[str, ...],
        generation: int,
        scopes: frozenset[RestRecoveryScope] | None = None,
    ) -> bool:
        if generation != self._lifecycle.connection_generation:
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_recovery_stale_generation",
                message="recovery skipped stale generation",
                decision="reject",
                inputs={"requested_generation": generation, "active_generation": self._lifecycle.connection_generation},
            )
            return False
        self._set_phase(RecoveryPhase.RECOVERY_REQUIRED)
        corr = new_recovery_correlation_id()
        self._last_recovery_correlation = corr
        req = RestRecoveryRequest(
            correlation_id=corr,
            connection_instance_id=self._lifecycle.snapshot().identity.connection_instance_id,
            connection_generation=generation,
            symbols=symbols,
            scopes=scopes
            or frozenset({RestRecoveryScope.POSITIONS, RestRecoveryScope.OPEN_ORDERS}),
            force_fresh=True,
            triggered_by="post_subscribe_reconnect",
        )
        self._set_phase(RecoveryPhase.RECOVERY_IN_PROGRESS)
        log_recovery_transition(
            phase=RecoveryPhase.RECOVERY_IN_PROGRESS,
            connection_instance_id=req.connection_instance_id,
            connection_generation=generation,
            correlation_id=corr,
        )
        result = await recovery_port.run_recovery(req)
        if result.connection_generation != generation:
            self._set_phase(RecoveryPhase.RECOVERY_FAILED)
            self._diagnostics.recovery_failures += 1
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_recovery_stale_result",
                message="recovery result rejected stale generation",
                decision="reject",
                inputs={"expected_generation": generation, "result_generation": result.connection_generation},
            )
            return False
        log_recovery_transition(
            phase=RecoveryPhase.RECOVERY_COMPLETE if result.ok and result.complete else RecoveryPhase.RECOVERY_FAILED,
            connection_instance_id=req.connection_instance_id,
            connection_generation=generation,
            correlation_id=corr,
            result=result,
        )
        if result.stale_cache_rejected or not result.evidence_fresh:
            self._set_phase(RecoveryPhase.RECOVERY_FAILED)
            self._diagnostics.recovery_failures += 1
            return False
        if not result.ok or not result.complete:
            self._set_phase(RecoveryPhase.RECOVERY_FAILED)
            self._diagnostics.recovery_failures += 1
            return False
        if result.trading_authorized:
            self._set_phase(RecoveryPhase.RECOVERY_FAILED)
            return False
        self._set_phase(RecoveryPhase.RECOVERY_COMPLETE)
        self._healthy_generation = generation
        return True

    async def _deliver_notification(
        self,
        env: WsNotificationEnvelope,
        *,
        was_buffered: bool = False,
    ) -> None:
        if self._shutdown_requested:
            return
        port = self._notification_port
        if port is None:
            return
        note = notification_from_normalized(
            env.normalized,
            was_recovery_buffered=was_buffered,
            buffer_overflow=env.buffer_overflow,
        )
        await port.deliver(note)
        self._diagnostics.notifications_delivered += 1

    async def _emit_buffered_notifications(self) -> bool:
        """Deliver recovery buffer as non-authoritative notifications; fail if overflow."""
        if self._buffer.overflow:
            self._set_phase(RecoveryPhase.RECOVERY_FAILED)
            return False
        drained = self._buffer.drain()
        for env in drained:
            await self._deliver_notification(env, was_buffered=True)
        return True

    async def _process_topic_payload(
        self,
        payload: dict[str, Any],
        *,
        epoch: int,
        received_at_mono: float,
    ) -> None:
        if epoch != self._lifecycle.connection_generation:
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_stale_generation_event",
                message="dropped stale generation topic event",
                decision="reject",
                inputs={"event_generation": epoch, "active_generation": self._lifecycle.connection_generation},
            )
            return
        conn_id = self._lifecycle.snapshot().identity.connection_instance_id
        norm = normalize_private_ws_message(
            payload,
            connection_instance_id=conn_id,
            connection_generation=epoch,
            active_connection_generation=self._lifecycle.connection_generation,
            received_at_mono=received_at_mono,
            received_at_utc_iso=self._utc_now_iso(),
        )
        env = WsNotificationEnvelope(
            normalized=norm,
            recovery_phase_at_receive=self._phase,
            authoritative_exchange_evidence=False,
        )
        if self._phase in (
            RecoveryPhase.RECOVERY_REQUIRED,
            RecoveryPhase.RECOVERY_IN_PROGRESS,
            RecoveryPhase.HANDSHAKE,
        ):
            self._buffer.append(env)
            if self._buffer.overflow:
                self._diagnostics.buffer_overflows += 1
            return
        if self._phase == RecoveryPhase.RUNNING:
            await self._deliver_notification(env)

    async def _receive_loop(self, epoch: int) -> None:
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_receive_loop_start",
            message="private ws receive loop started",
            decision="start",
            inputs={
                "connection_instance_id": self._lifecycle.snapshot().identity.connection_instance_id,
                "connection_generation": epoch,
            },
        )
        try:
            while not self._shutdown_requested and self._runtime_generation == epoch:
                if self._lifecycle.connection_generation != epoch:
                    break
                if self._lifecycle.state != ConnectionState.SUBSCRIBED:
                    await self._end_runtime(
                        epoch=epoch,
                        reason=self._lifecycle.snapshot().disconnect_reason or "lifecycle_left_subscribed",
                    )
                    return
                if self._lifecycle.check_heartbeat_timeout(now_mono=self._mono()):
                    await self._end_runtime(epoch=epoch, reason="heartbeat:pong_deadline")
                    return
                try:
                    raw = await asyncio.wait_for(
                        self._lifecycle.recv_event(epoch=epoch),
                        timeout=self._lifecycle.recv_timeout_sec,
                    )
                except asyncio.TimeoutError as exc:
                    if self._lifecycle.check_heartbeat_timeout(now_mono=self._mono()):
                        await self._end_runtime(epoch=epoch, reason="heartbeat:pong_deadline")
                        return
                    tag = str(exc.args[0]) if exc.args else ""
                    if tag == "fake_recv_exhausted":
                        await self._end_runtime(epoch=epoch, reason=tag)
                        return
                    if tag == "fake_inbound_empty":
                        continue
                    continue
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    await self._end_runtime(epoch=epoch, reason=f"recv_exception:{type(exc).__name__}")
                    return
                if raw is None:
                    continue
                await self._process_topic_payload(raw.payload, epoch=epoch, received_at_mono=self._mono())
        finally:
            log_decision(
                ComponentId.WEBSOCKET_PRIVATE,
                event_name="ws_private_receive_loop_stop",
                message="private ws receive loop stopped",
                decision="stop",
                inputs={"connection_generation": epoch},
            )

    async def _end_runtime(self, *, epoch: int, reason: str) -> None:
        if self._shutdown_requested:
            return
        self._diagnostics.disconnect_count += 1
        self._diagnostics.last_disconnect_reason = reason[:200]
        self._invalidate_buffer(reason=f"disconnect:{reason}")
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_runtime_disconnect",
            message="private ws continuous runtime disconnect",
            decision="disconnect",
            inputs={
                "connection_generation": epoch,
                "reason": reason[:200],
            },
        )
        await self._cancel_runtime_tasks(epoch)
        await self._lifecycle.shutdown(reason=reason)
        self._runtime_generation = None
        self._set_phase(RecoveryPhase.DISCONNECTED)

    async def _cancel_runtime_tasks(self, epoch: int) -> None:
        if self._receive_task is not None:
            await self._cancel_task(self._receive_task)
            self._receive_task = None
        if self._lifecycle.connection_generation == epoch:
            await self._lifecycle._cancel_heartbeat_task()  # noqa: SLF001

    async def _start_continuous_runtime(self, epoch: int) -> None:
        if self._shutdown_requested:
            return
        if self._receive_task and not self._receive_task.done():
            raise RuntimeError("receive_loop_already_active")
        if self._lifecycle._heartbeat_task and not self._lifecycle._heartbeat_task.done():  # noqa: SLF001
            raise RuntimeError("heartbeat_already_active")
        if not await self._emit_buffered_notifications():
            await self._lifecycle.shutdown(reason="recovery_buffer_overflow")
            return
        self._runtime_generation = epoch
        self._set_phase(RecoveryPhase.RUNNING)
        self._diagnostics.runtime_starts += 1
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_runtime_start",
            message="private ws continuous runtime started",
            decision="running",
            inputs={
                "connection_instance_id": self._lifecycle.snapshot().identity.connection_instance_id,
                "connection_generation": epoch,
                "heartbeat_interval_sec": self._heartbeat_interval,
            },
        )
        await self._lifecycle.start_heartbeat_loop(epoch=epoch, interval_sec=self._heartbeat_interval)
        self._receive_task = asyncio.create_task(self._receive_loop(epoch), name=f"pv2-recv-{epoch}")

    async def _wait_runtime_disconnect(self, epoch: int) -> None:
        task = self._receive_task
        if task is None:
            return
        try:
            await task
        except asyncio.CancelledError:
            return

    async def _session_cycle(
        self,
        transport: Any,
        *,
        auth_signer: Any,
        recovery_port: RestRecoveryPort,
        symbols: tuple[str, ...],
        topics: tuple[str, ...],
        continuous_after_recovery: bool,
    ) -> bool:
        self._invalidate_buffer(reason="new_session")
        self._set_phase(RecoveryPhase.HANDSHAKE)
        try:
            handshake = await asyncio.wait_for(
                self._lifecycle.connect_and_handshake(
                    transport,
                    auth_signer=auth_signer,
                    topics=topics,
                ),
                timeout=self._backoff.handshake_timeout_sec,
            )
        except asyncio.TimeoutError:
            await self._lifecycle.shutdown(reason="handshake_timeout")
            return False
        if not handshake.ok or not handshake.subscribed:
            return False
        gen = handshake.identity.connection_generation
        ok = await self._run_rest_recovery(
            recovery_port=recovery_port,
            symbols=symbols,
            generation=gen,
        )
        if not ok:
            await self._lifecycle.shutdown(reason="recovery_failed")
            return False
        self._diagnostics.successful_sessions += 1
        if not continuous_after_recovery:
            await self._lifecycle.shutdown(reason="session_handshake_recovery_complete")
            return True
        if self._buffer.overflow:
            await self._lifecycle.shutdown(reason="recovery_buffer_overflow")
            return False
        await self._start_continuous_runtime(gen)
        await self._wait_runtime_disconnect(gen)
        return self._lifecycle.state == ConnectionState.CLOSED or not self._shutdown_requested

    async def ingest_normalized_payload(
        self,
        payload: dict[str, Any],
        *,
        received_at_mono: float,
    ) -> WsNotificationEnvelope | None:
        gen = self._lifecycle.connection_generation
        norm = normalize_private_ws_message(
            payload,
            connection_instance_id=self._lifecycle.snapshot().identity.connection_instance_id,
            connection_generation=gen,
            active_connection_generation=gen,
            received_at_mono=received_at_mono,
            received_at_utc_iso=self._utc_now_iso(),
        )
        env = WsNotificationEnvelope(
            normalized=norm,
            recovery_phase_at_receive=self._phase,
            authoritative_exchange_evidence=False,
        )
        if self._phase in (
            RecoveryPhase.RECOVERY_REQUIRED,
            RecoveryPhase.RECOVERY_IN_PROGRESS,
            RecoveryPhase.HANDSHAKE,
        ):
            self._buffer.append(env)
            if self._buffer.overflow:
                self._diagnostics.buffer_overflows += 1
        elif self._phase == RecoveryPhase.RUNNING:
            await self._deliver_notification(env)
        return env

    async def run_reconnect_loop(
        self,
        *,
        transport_factory: Callable[[], Any],
        auth_signer: Any,
        recovery_port: RestRecoveryPort | None = None,
        symbols: tuple[str, ...] = ("DOGEUSDT",),
        topics: tuple[str, ...] = V2_HLM_SUBSCRIPTION_TOPICS,
        stop_after_healthy_sessions: int | None = 1,
        continuous_after_recovery: bool = False,
        notification_port: PrivateWsNotificationPort | None = None,
    ) -> None:
        port = recovery_port or FakeRestRecoveryPort()
        self._notification_port = notification_port
        attempt = 0
        healthy = 0
        while not self._shutdown_requested:
            attempt += 1
            self._diagnostics.reconnect_attempts = attempt
            if self._backoff.max_attempts is not None and attempt > self._backoff.max_attempts:
                break
            if attempt > 1:
                cont = await self._wait_backoff(attempt)
                if not cont:
                    break
            if self._lifecycle._connection is not None and self._lifecycle.state not in (  # noqa: SLF001
                ConnectionState.CLOSED,
                ConnectionState.DISCONNECTED,
            ):
                log_decision(
                    ComponentId.WEBSOCKET_PRIVATE,
                    event_name="ws_private_overlapping_socket_prevented",
                    message="refused new session while prior socket active",
                    decision="reject",
                    level="WARNING",
                )
                await self._lifecycle.shutdown(reason="overlap_fail_closed")
                continue
            transport = transport_factory()
            session_ok = await self._session_cycle(
                transport,
                auth_signer=auth_signer,
                recovery_port=port,
                symbols=symbols,
                topics=topics,
                continuous_after_recovery=continuous_after_recovery,
            )
            if session_ok:
                healthy += 1
                if stop_after_healthy_sessions is not None and healthy >= stop_after_healthy_sessions:
                    if continuous_after_recovery and self._receive_task and not self._receive_task.done():
                        await self._end_runtime(
                            epoch=self._runtime_generation or self._lifecycle.connection_generation,
                            reason="stop_after_sessions",
                        )
                    return
            if self._shutdown_requested:
                break

    async def start_background_loop(
        self,
        *,
        transport_factory: Callable[[], Any],
        auth_signer: Any,
        recovery_port: RestRecoveryPort,
        symbols: tuple[str, ...],
        **kwargs: Any,
    ) -> None:
        if self._worker_task and not self._worker_task.done():
            raise RuntimeError("reconnect_worker_already_running")
        self._shutdown_requested = False

        async def _worker() -> None:
            try:
                await self.run_reconnect_loop(
                    transport_factory=transport_factory,
                    auth_signer=auth_signer,
                    recovery_port=recovery_port,
                    symbols=symbols,
                    **kwargs,
                )
            except asyncio.CancelledError:
                return

        self._worker_task = asyncio.create_task(_worker(), name="pv2-reconnect-worker")

    async def shutdown(self, *, reason: str = "orchestrator_shutdown") -> None:
        started = self._mono()
        self._shutdown_requested = True
        self._set_phase(RecoveryPhase.SHUTDOWN)
        epoch = self._runtime_generation
        if epoch is not None:
            await self._cancel_runtime_tasks(epoch)
        self._runtime_generation = None
        await self._cancel_task(self._worker_task)
        self._worker_task = None
        if self._receive_task is not None:
            await self._cancel_task(self._receive_task)
            self._receive_task = None
        await self._lifecycle.shutdown(reason=reason)
        duration_ms = round((self._mono() - started) * 1000.0, 2)
        self._diagnostics.shutdown_duration_ms = duration_ms
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_orchestrator_shutdown",
            message="reconnect orchestrator shutdown complete",
            decision="closed",
            result={
                "reason": reason,
                "reconnect_attempts": self._diagnostics.reconnect_attempts,
                "successful_sessions": self._diagnostics.successful_sessions,
                "shutdown_duration_ms": duration_ms,
                "receive_task_active": self.diagnostics.receive_task_active,
                "heartbeat_task_active": self.diagnostics.heartbeat_task_active,
                "worker_task_active": self.diagnostics.worker_task_active,
            },
        )

    def recommended_heartbeat_interval_sec(self) -> float:
        return self._heartbeat_interval