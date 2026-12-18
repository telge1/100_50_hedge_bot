"""``RestRecoveryPort`` backed by ``compose_exchange_snapshot`` (fake transport in CI)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal

from hlm.exchange.bybit.websocket.private.recovery_boundary import (
    RestRecoveryPort,
    RestRecoveryRequest,
    RestRecoveryResult,
    RestRecoveryScope,
)

from .auth import PrivateReadAuthProbe
from .confirmation_semantics import evaluate_semantic_confirmation
from .models import (
    ComposedExchangeSnapshot,
    ExchangeReadOutcome,
    ExchangeSnapshotRequest,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    SnapshotSection,
)
from .port import BybitRestSnapshotPort
from .snapshot_compose import compose_exchange_snapshot
from .transport import ReadonlyBybitRestTransport


def _scope_to_section(scope: RestRecoveryScope) -> SnapshotSection | None:
    return {
        RestRecoveryScope.POSITIONS: SnapshotSection.POSITIONS,
        RestRecoveryScope.OPEN_ORDERS: SnapshotSection.OPEN_ORDERS,
        RestRecoveryScope.ORDER_HISTORY: SnapshotSection.ORDER_HISTORY,
        RestRecoveryScope.EXECUTION_HISTORY: SnapshotSection.EXECUTION_HISTORY,
    }.get(scope)


def _parse_exchange_ms(value: object | None) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _observation_ms_from_compose(snap: object) -> tuple[tuple[str, int], ...]:
    from .models import ComposedExchangeSnapshot

    if not isinstance(snap, ComposedExchangeSnapshot):
        return ()
    obs: list[tuple[str, int]] = []
    if snap.positions and snap.positions.ok:
        obs.append((RestRecoveryScope.POSITIONS.value, int(snap.completed_monotonic * 1000)))
    if snap.open_orders and snap.open_orders.ok:
        max_ms = 0
        for order in snap.open_orders.orders:
            oms = _parse_exchange_ms(order.updated_time) or 0
            max_ms = max(max_ms, oms)
        if not snap.open_orders.orders and snap.open_orders.fetched_at_monotonic:
            max_ms = int(snap.open_orders.fetched_at_monotonic * 1000)
        obs.append((RestRecoveryScope.OPEN_ORDERS.value, max_ms))
    return tuple(obs)


@dataclass
class _StaticAuthProbe:
    def probe(self) -> PrivateReadAuthStatus:
        return PrivateReadAuthStatus(
            outcome=PrivateAuthOutcome.AUTHENTICATED,
            private_read_enabled=True,
            order_execution_disabled=True,
        )


@dataclass
class SnapshotComposeRestRecoveryPort:
    """Targeted REST reads via V2 snapshot composition — no preview cache."""

    transport: ReadonlyBybitRestTransport
    auth: PrivateReadAuthProbe = field(default_factory=_StaticAuthProbe)
    calls: list[RestRecoveryRequest] = field(default_factory=list)
    compose_snapshots: list[tuple[RestRecoveryRequest, ComposedExchangeSnapshot]] = field(default_factory=list)
    stale_cache_generations: set[int] = field(default_factory=set)

    async def run_recovery(self, request: RestRecoveryRequest) -> RestRecoveryResult:
        self.calls.append(request)
        started = time.monotonic()
        if request.force_fresh is False:
            return RestRecoveryResult(
                ok=False,
                complete=False,
                correlation_id=request.correlation_id,
                connection_generation=request.connection_generation,
                evidence_fresh=False,
                stale_cache_rejected=True,
                requested_at_mono=started,
                completed_at_mono=time.monotonic(),
            )
        if request.connection_generation in self.stale_cache_generations:
            return RestRecoveryResult(
                ok=False,
                complete=False,
                correlation_id=request.correlation_id,
                connection_generation=request.connection_generation,
                evidence_fresh=False,
                stale_cache_rejected=True,
                requested_at_mono=started,
                completed_at_mono=time.monotonic(),
            )

        port = BybitRestSnapshotPort(self.transport)
        sections: set[SnapshotSection] = set()
        for scope in request.scopes:
            sec = _scope_to_section(scope)
            if sec is not None:
                sections.add(sec)
        incomplete: list[str] = []
        conflicting: list[str] = []
        semantic_ok: bool | None = None
        semantic_rejection: str | None = None
        observation_parts: list[tuple[str, int]] = []
        compose_count = 0
        all_ok = True

        for sym in request.symbols:
            req = ExchangeSnapshotRequest(
                symbol=sym,
                requested_sections=frozenset(sections),
                required_sections=frozenset(sections),
            )
            snap = compose_exchange_snapshot(port, req, self.auth, correlation_id=request.correlation_id)
            compose_count += 1
            self.compose_snapshots.append((request, snap))
            observation_parts.extend(_observation_ms_from_compose(snap))
            if not snap.required_data_complete:
                all_ok = False
                for sec in snap.incomplete_sections:
                    incomplete.append(sec.value)
            for sec in snap.failed_sections:
                all_ok = False
                incomplete.append(sec.value)
            if request.semantic and request.semantic.symbol.upper() == sym.upper():
                ok_sem, reason = evaluate_semantic_confirmation(request.semantic, snap)
                semantic_ok = ok_sem
                semantic_rejection = reason
                if not ok_sem:
                    all_ok = False
                    conflicting.append("semantic")

        completed = time.monotonic()
        obs_tuple = tuple(observation_parts)
        fresh = bool(obs_tuple) and not incomplete and semantic_ok is not False
        return RestRecoveryResult(
            ok=all_ok and not incomplete,
            complete=not incomplete and semantic_ok is not False,
            correlation_id=request.correlation_id,
            connection_generation=request.connection_generation,
            evidence_fresh=fresh,
            incomplete_sections=tuple(sorted(set(incomplete))),
            conflicting_sections=tuple(conflicting),
            section_observation_exchange_ms=obs_tuple,
            requested_at_mono=started,
            completed_at_mono=completed,
            semantic_ok=semantic_ok,
            semantic_rejection=semantic_rejection,
            compose_call_count=compose_count,
        )