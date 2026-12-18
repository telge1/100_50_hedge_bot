"""REST recovery boundary — WS notifications trigger fresh REST evidence (injectable)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from hlm.observability import ComponentId, log_decision

from .event_normalize import PrivateWsNormalizedMessage
from .models import RecoveryPhase


class RestRecoveryScope(str, Enum):
    POSITIONS = "positions"
    OPEN_ORDERS = "open_orders"
    ORDER_HISTORY = "order_history"
    EXECUTION_HISTORY = "execution_history"


@dataclass(frozen=True, slots=True)
class RestConfirmationSemanticHint:
    """Optional WS-derived facts REST must corroborate (not timestamps alone)."""

    symbol: str
    kind: str
    order_id: str | None = None
    min_cum_exec_qty: str | None = None
    expected_order_status: str | None = None
    position_idx: int | None = None
    min_position_size: str | None = None


@dataclass(frozen=True, slots=True)
class RestRecoveryRequest:
    """Targeted REST confirmation — must not reuse stale cached exchange snapshots."""

    correlation_id: str
    connection_instance_id: str
    connection_generation: int
    symbols: tuple[str, ...]
    scopes: frozenset[RestRecoveryScope]
    force_fresh: bool = True
    triggered_by: str = "reconnect_subscribed"
    semantic: RestConfirmationSemanticHint | None = None


@dataclass(frozen=True, slots=True)
class RestRecoveryResult:
    ok: bool
    complete: bool
    correlation_id: str
    connection_generation: int
    evidence_fresh: bool
    stale_cache_rejected: bool = False
    incomplete_sections: tuple[str, ...] = ()
    section_status: tuple[tuple[str, str], ...] = ()
    trading_authorized: bool = False
    requested_at_mono: float | None = None
    completed_at_mono: float | None = None
    """Per-scope latest exchange update time (ms) observed in REST payload — freshness vs WS."""
    section_observation_exchange_ms: tuple[tuple[str, int], ...] = ()
    conflicting_sections: tuple[str, ...] = ()
    semantic_ok: bool | None = None
    semantic_rejection: str | None = None
    compose_call_count: int = 0


class RestRecoveryPort(Protocol):
    async def run_recovery(self, request: RestRecoveryRequest) -> RestRecoveryResult:
        """Fetch/consult REST evidence — implementations must not arm trading."""


@dataclass
class FakeRestRecoveryPort:
    """Deterministic recovery for unit tests."""

    results: list[RestRecoveryResult] = field(default_factory=list)
    calls: list[RestRecoveryRequest] = field(default_factory=list)
    default_ok: bool = True

    async def run_recovery(self, request: RestRecoveryRequest) -> RestRecoveryResult:
        self.calls.append(request)
        if self.results:
            return self.results.pop(0)
        if request.force_fresh is False:
            return RestRecoveryResult(
                ok=False,
                complete=False,
                correlation_id=request.correlation_id,
                connection_generation=request.connection_generation,
                evidence_fresh=False,
                stale_cache_rejected=True,
                incomplete_sections=("positions",),
            )
        return RestRecoveryResult(
            ok=self.default_ok,
            complete=self.default_ok,
            correlation_id=request.correlation_id,
            connection_generation=request.connection_generation,
            evidence_fresh=True,
            section_status=(
                (RestRecoveryScope.POSITIONS.value, "fresh"),
                (RestRecoveryScope.OPEN_ORDERS.value, "fresh"),
            ),
            trading_authorized=False,
        )


def new_recovery_correlation_id() -> str:
    return f"pv2-rest-{uuid.uuid4().hex[:16]}"


@dataclass(frozen=True, slots=True)
class WsNotificationEnvelope:
    """WS payload normalized for notification — never authoritative exchange evidence."""

    normalized: PrivateWsNormalizedMessage
    recovery_phase_at_receive: RecoveryPhase
    authoritative_exchange_evidence: bool = False
    buffer_overflow: bool = False


@dataclass
class RecoveryPendingBuffer:
    max_size: int = 64
    events: list[WsNotificationEnvelope] = field(default_factory=list)
    overflow: bool = False
    discarded_count: int = 0

    def append(self, env: WsNotificationEnvelope) -> None:
        if len(self.events) >= self.max_size:
            self.overflow = True
            self.discarded_count += 1
            return
        self.events.append(env)

    def drain(self) -> list[WsNotificationEnvelope]:
        out = list(self.events)
        self.events.clear()
        return out


def log_recovery_transition(
    *,
    phase: RecoveryPhase,
    connection_instance_id: str,
    connection_generation: int,
    correlation_id: str | None = None,
    result: RestRecoveryResult | None = None,
) -> None:
    log_decision(
        ComponentId.WEBSOCKET_PRIVATE,
        event_name="ws_private_recovery_phase",
        message="private ws recovery phase transition",
        decision=phase.value,
        inputs={
            "connection_instance_id": connection_instance_id,
            "connection_generation": connection_generation,
            "correlation_id": correlation_id,
        },
        result={
            "ok": result.ok if result else None,
            "complete": result.complete if result else None,
            "evidence_fresh": result.evidence_fresh if result else None,
            "stale_cache_rejected": result.stale_cache_rejected if result else None,
        }
        if result
        else None,
    )