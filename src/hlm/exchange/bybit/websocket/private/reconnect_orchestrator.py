"""Controlled reconnect, resubscribe and REST recovery orchestration (V2 isolated)."""

from __future__ import annotations

import asyncio
import contextlib
import random
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from hlm.observability import ComponentId, log_decision

from .event_normalize import normalize_private_ws_message
from .lifecycle import PrivateWebSocketLifecycle
from .models import (
    BYBIT_RECOMMENDED_HEARTBEAT_INTERVAL_SEC,
    RecoveryPhase,
    ReconnectBackoffConfig,
    V2_HLM_SUBSCRIPTION_TOPICS,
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
    worker_task_active: bool = False
    receive_task_active: bool = False
    heartbeat_task_active: bool = False


class PrivateWsReconnectOrchestrator:
    """
    One authoritative reconnect worker per instance.

    Does not integrate with production worker; uses injectable transport and REST recovery.
    """

    def __init__(
        self,
        *,
        lifecycle: PrivateWebSocketLifecycle | None = None,
        backoff: ReconnectBackoffConfig | None = None,
        buffer_capacity: int = 64,
        monotonic: Callable[[], float] | None = None,
        utc_now_iso: Callable[[], str] | None = None,
    ) -> None:
        self._lifecycle = lifecycle or PrivateWebSocketLifecycle(monotonic=monotonic)
        self._backoff = backoff or ReconnectBackoffConfig()
        self._buffer = RecoveryPendingBuffer(max_size=buffer_capacity)
        self._utc_now_iso = utc_now_iso or (lambda: "1970-01-01T00:00:00Z")
        self._phase = RecoveryPhase.DISCONNECTED
        self._shutdown_requested = False
        self._worker_task: asyncio.Task[None] | None = None
        self._receive_task: asyncio.Task[None] | None = None
        self._backoff_wait_task: asyncio.Task[None] | None = None
        self._healthy_generation: int | None = None
        self._diagnostics = OrchestratorDiagnostics()
        self._last_recovery_correlation: str | None = None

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

    async def _cancel_task(self, task: asyncio.Task[None] | None) -> None:
        if task is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def _wait_backoff(self, attempt: int) -> bool:
        """Returns False if shutdown during backoff."""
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
            await asyncio.sleep(delay)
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

    async def _session_cycle(
        self,
        transport: Any,
        *,
        auth_signer: Any,
        recovery_port: RestRecoveryPort,
        symbols: tuple[str, ...],
        topics: tuple[str, ...],
    ) -> bool:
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
        return True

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
    ) -> None:
        port = recovery_port or FakeRestRecoveryPort()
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
            transport = transport_factory()
            if await self._session_cycle(
                transport,
                auth_signer=auth_signer,
                recovery_port=port,
                symbols=symbols,
                topics=topics,
            ):
                healthy += 1
                if stop_after_healthy_sessions is not None and healthy >= stop_after_healthy_sessions:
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
        self._shutdown_requested = True
        self._set_phase(RecoveryPhase.SHUTDOWN)
        await self._cancel_task(self._worker_task)
        await self._cancel_task(self._receive_task)
        await self._cancel_task(self._backoff_wait_task)
        self._worker_task = None
        self._receive_task = None
        await self._lifecycle.shutdown(reason=reason)
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name="ws_private_orchestrator_shutdown",
            message="reconnect orchestrator shutdown complete",
            decision="closed",
            result={
                "reason": reason,
                "reconnect_attempts": self._diagnostics.reconnect_attempts,
                "successful_sessions": self._diagnostics.successful_sessions,
            },
        )

    def recommended_heartbeat_interval_sec(self) -> float:
        return BYBIT_RECOMMENDED_HEARTBEAT_INTERVAL_SEC