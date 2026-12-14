"""Read-only isolated worker bridge — private WS + REST confirmation (default OFF)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from hlm.exchange.bybit.rest.snapshot_recovery_port import SnapshotComposeRestRecoveryPort
from hlm.exchange.bybit.rest.transport import ReadonlyBybitRestTransport
from hlm.exchange.bybit.websocket.private import (
    PrivateWebSocketLifecycle,
    PrivateWsReconnectOrchestrator,
    ReconnectBackoffConfig,
    V2_HLM_SUBSCRIPTION_TOPICS,
)
from hlm.observability import ComponentId, log_decision

from .ws_rest_confirmation import (
    WsRestConfirmationCoordinator,
    WsRestConfirmationEvidence,
    WsRestConfirmationNotificationPort,
    WsRestConfirmationPolicy,
    WsRestConfirmationSession,
)

AsyncSleep = Callable[[float], Awaitable[None]]
TransportFactory = Callable[[], Any]
AuthSignerFactory = Callable[[], Any]


def isolated_private_ws_worker_enabled() -> bool:
    """Opt-in gate — production worker remains on legacy path by default."""
    return os.environ.get("HLM_V2_ISOLATED_PRIVATE_WS_WORKER", "").strip().lower() in {"1", "true", "yes"}


@dataclass
class IsolatedPrivateWsRestWorkerReceipt:
    evidence: list[WsRestConfirmationEvidence] = field(default_factory=list)
    notifications_delivered: int = 0
    rest_recovery_calls: int = 0
    rest_compose_calls: int = 0


@dataclass
class IsolatedPrivateWsRestWorkerHarness:
    """Wires orchestrator → confirmation port → snapshot REST recovery (read-only)."""

    transport: ReadonlyBybitRestTransport
    symbols: tuple[str, ...]
    primary_side: str
    connection_instance_id: str = "isolated-pv2-worker"
    enabled: bool = False
    policy: WsRestConfirmationPolicy = field(default_factory=WsRestConfirmationPolicy)
    async_sleep: AsyncSleep | None = None
    receipt: IsolatedPrivateWsRestWorkerReceipt = field(default_factory=IsolatedPrivateWsRestWorkerReceipt)
    _orchestrator: PrivateWsReconnectOrchestrator | None = field(default=None, init=False)
    _recovery_port: SnapshotComposeRestRecoveryPort | None = field(default=None, init=False)
    _generation: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        if not self.enabled:
            self.enabled = isolated_private_ws_worker_enabled()
        self._recovery_port = SnapshotComposeRestRecoveryPort(transport=self.transport)

    def _build_orchestrator(self) -> PrivateWsReconnectOrchestrator:
        sleep = self.async_sleep
        life = PrivateWebSocketLifecycle(async_sleep=sleep)
        return PrivateWsReconnectOrchestrator(
            lifecycle=life,
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_delay_sec=0.05),
            heartbeat_interval_sec=3600.0,
            async_sleep=sleep,
        )

    def _confirmation_stack(self, generation: int) -> WsRestConfirmationNotificationPort:
        assert self._recovery_port is not None
        session = WsRestConfirmationSession(
            connection_instance_id=self.connection_instance_id,
            active_connection_generation=generation,
            primary_side=self.primary_side,
            default_symbols=self.symbols,
        )
        coord = WsRestConfirmationCoordinator(
            recovery_port=self._recovery_port,
            session=session,
            policy=self.policy,
            async_sleep=self.async_sleep,
        )
        return WsRestConfirmationNotificationPort(coordinator=coord, evidence_sink=self.receipt.evidence)

    async def run_until_disconnect(
        self,
        *,
        transport_factory: TransportFactory,
        auth_signer: Any,
        continuous_after_recovery: bool = True,
    ) -> None:
        if not self.enabled:
            log_decision(
                ComponentId.RECONCILIATION,
                event_name="isolated_private_ws_worker_skipped",
                message="isolated worker bridge disabled",
                decision="skip",
                inputs={"reason": "HLM_V2_ISOLATED_PRIVATE_WS_WORKER not enabled"},
            )
            return
        assert self._recovery_port is not None
        self._orchestrator = self._build_orchestrator()
        self._generation += 1
        gen = self._generation
        port = self._confirmation_stack(gen)
        self._orchestrator._notification_port = port  # noqa: SLF001 — isolated harness wiring
        await self._orchestrator.run_reconnect_loop(
            transport_factory=transport_factory,
            auth_signer=auth_signer,
            recovery_port=self._recovery_port,
            symbols=self.symbols,
            topics=V2_HLM_SUBSCRIPTION_TOPICS,
            continuous_after_recovery=continuous_after_recovery,
        )
        self.receipt.notifications_delivered = len(self.receipt.evidence)
        self.receipt.rest_recovery_calls = len(self._recovery_port.calls)
        self.receipt.rest_compose_calls = sum(r.compose_call_count for r in self._recovery_port.calls)

    async def shutdown(self) -> None:
        if self._orchestrator is not None:
            await self._orchestrator.shutdown()