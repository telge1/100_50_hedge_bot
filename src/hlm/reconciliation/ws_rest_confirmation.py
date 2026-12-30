"""Targeted REST confirmation triggered by private WS notifications (Phase 2b.5)."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable

from hlm.core.direction import profile_for_primary_side, require_primary_side
from hlm.exchange.bybit.websocket.private.event_normalize import NormalizationOutcome
from hlm.exchange.bybit.websocket.private.notification_boundary import PrivateWsNotification, PrivateWsNotificationPort
from hlm.exchange.bybit.websocket.private.recovery_boundary import (
    RestRecoveryPort,
    RestRecoveryRequest,
    RestRecoveryResult,
    RestRecoveryScope,
    new_recovery_correlation_id,
)
from hlm.observability import ComponentId, log_decision

AsyncSleep = Callable[[float], Awaitable[None]]
MonoClock = Callable[[], float]


class WsRestConfirmationStatus(str, Enum):
    CONFIRMED = "confirmed"
    PENDING = "pending"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class WsRestConfirmationSession:
    """Session-bound direction and active WS generation for confirmation."""

    connection_instance_id: str
    active_connection_generation: int
    primary_side: str
    default_symbols: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class WsRestConfirmationPolicy:
    max_attempts: int = 3
    retry_delay_sec: float = 0.0
    coalesce_window_sec: float = 0.0
    initial_delay_sec: float = 0.0


@dataclass(frozen=True, slots=True)
class WsRestConfirmationEvidence:
    status: WsRestConfirmationStatus
    notification_correlation_id: str
    confirmation_correlation_id: str | None
    connection_generation: int
    primary_side: str
    symbols: tuple[str, ...]
    scopes: frozenset[RestRecoveryScope]
    rest_request_count: int
    ws_exchange_time_ms: int | None
    rest_requested_at_mono: float | None
    rest_completed_at_mono: float | None
    section_observation_exchange_ms: tuple[tuple[str, int], ...]
    rejection_reason: str | None = None
    trading_authorized: bool = False
    semantic_ok: bool | None = None
    semantic_rejection: str | None = None
    rest_compose_call_count: int = 0


@dataclass
class _CoalesceState:
    symbols: set[str] = field(default_factory=set)
    scopes: set[RestRecoveryScope] = field(default_factory=set)
    ws_exchange_time_ms: int | None = None
    notification_correlation_id: str = ""
    received_at_mono: float = 0.0


def _fresh_enough(
    *,
    ws_exchange_time_ms: int | None,
    result: RestRecoveryResult,
) -> bool:
    if not result.evidence_fresh or result.stale_cache_rejected:
        return False
    if ws_exchange_time_ms is None:
        return result.ok and result.complete
    if not result.section_observation_exchange_ms:
        return False
    for _, obs_ms in result.section_observation_exchange_ms:
        if obs_ms < ws_exchange_time_ms:
            return False
    return result.ok and result.complete


class WsRestConfirmationCoordinator:
    """WS notifies; injectable REST port confirms — returns evidence only."""

    def __init__(
        self,
        *,
        recovery_port: RestRecoveryPort,
        session: WsRestConfirmationSession,
        policy: WsRestConfirmationPolicy | None = None,
        async_sleep: AsyncSleep | None = None,
        mono_clock: MonoClock | None = None,
    ) -> None:
        self._recovery_port = recovery_port
        self._session = session
        self._policy = policy or WsRestConfirmationPolicy()
        self._async_sleep = async_sleep or asyncio.sleep
        self._mono = mono_clock or time.monotonic
        self._profile = profile_for_primary_side(require_primary_side(session.primary_side))
        self._lock = asyncio.Lock()
        self._inflight: asyncio.Task[WsRestConfirmationEvidence] | None = None
        self._coalesce = _CoalesceState()
        self._superseded_while_inflight = False

    @property
    def direction_profile(self):
        return self._profile

    async def confirm_notification(self, notification: PrivateWsNotification) -> WsRestConfirmationEvidence:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.RECONCILIATION,
                event_name='ws_rest_notification_received',
                message='ws rest notification received',
                decision="received",
                inputs={
            "notification_correlation_id": notification.correlation_id,
            "exchange_message_id": notification.exchange_message_id,
            "connection_instance_id": notification.connection_instance_id,
            "connection_generation": notification.connection_generation,
            "topic": notification.topic,
            "symbols": list(notification.symbols),
            "ws_exchange_time_ms": notification.exchange_creation_time_ms,
            "received_at_mono": notification.received_at_mono,
            "primary_side": self._session.primary_side,
        },
                result={
                "scopes": sorted(s.value for s in notification.confirmation_scopes),
                "normalization_outcome": notification.normalization_outcome.value,
                "buffer_overflow": notification.buffer_overflow_at_delivery,
                "authoritative_exchange_evidence":
                    notification.authoritative_exchange_evidence,
            },
            )
        except Exception:
            pass
        async with self._lock:
            return await self._confirm_locked(notification)

    async def _confirm_locked(self, notification: PrivateWsNotification) -> WsRestConfirmationEvidence:
        base = self._validate_notification(notification)
        if base is not None:
            return base
        self._merge_coalesce(notification)
        if self._inflight is not None and not self._inflight.done():
            self._superseded_while_inflight = True
            await self._inflight
        if self._superseded_while_inflight:
            self._merge_coalesce(notification)
        return await self._run_confirmation_cycle(notification)

    def _merge_coalesce(self, notification: PrivateWsNotification) -> None:
        syms = set(notification.symbols) or set(self._session.default_symbols)
        self._coalesce.symbols |= syms
        self._coalesce.scopes |= set(notification.confirmation_scopes)
        ws_ms = notification.exchange_creation_time_ms
        if ws_ms is not None:
            prev = self._coalesce.ws_exchange_time_ms
            self._coalesce.ws_exchange_time_ms = ws_ms if prev is None else max(prev, ws_ms)
        self._coalesce.notification_correlation_id = notification.correlation_id
        self._coalesce.received_at_mono = notification.received_at_mono

    async def _run_confirmation_cycle(self, notification: PrivateWsNotification) -> WsRestConfirmationEvidence:
        self._superseded_while_inflight = False
        batch = self._take_coalesce_batch(notification)
        task = asyncio.create_task(self._execute_with_retries(batch, notification))
        self._inflight = task
        try:
            return await task
        finally:
            if self._inflight is task:
                self._inflight = None
            if self._superseded_while_inflight and self._coalesce.symbols:
                pass

    def _take_coalesce_batch(self, notification: PrivateWsNotification) -> _CoalesceState:
        if not self._coalesce.symbols:
            self._merge_coalesce(notification)
        batch = _CoalesceState(
            symbols=set(self._coalesce.symbols),
            scopes=set(self._coalesce.scopes) or set(notification.confirmation_scopes),
            ws_exchange_time_ms=self._coalesce.ws_exchange_time_ms,
            notification_correlation_id=self._coalesce.notification_correlation_id or notification.correlation_id,
            received_at_mono=self._coalesce.received_at_mono or notification.received_at_mono,
        )
        self._coalesce = _CoalesceState()
        if not batch.scopes:
            batch.scopes = set(notification.confirmation_scopes) or {RestRecoveryScope.POSITIONS}
        if not batch.symbols:
            batch.symbols = set(self._session.default_symbols) or set(notification.symbols)
        return batch

    async def _execute_with_retries(
        self,
        batch: _CoalesceState,
        notification: PrivateWsNotification,
    ) -> WsRestConfirmationEvidence:
        scopes = frozenset(batch.scopes)
        symbols = tuple(sorted(batch.symbols))
        ws_ms = batch.ws_exchange_time_ms
        attempts = 0
        last_reason = "rest_lag"
        last_result: RestRecoveryResult | None = None
        confirmation_corr: str | None = None

        if self._policy.initial_delay_sec > 0:
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.RECONCILIATION,
                    event_name='ws_rest_initial_delay',
                    message='ws rest initial delay',
                    decision="scheduled",
                    inputs={
                "notification_correlation_id": notification.correlation_id,
                "exchange_message_id": notification.exchange_message_id,
                "connection_instance_id": notification.connection_instance_id,
                "connection_generation": notification.connection_generation,
                "topic": notification.topic,
                "symbols": list(notification.symbols),
                "ws_exchange_time_ms": notification.exchange_creation_time_ms,
                "received_at_mono": notification.received_at_mono,
                "primary_side": self._session.primary_side,
            },
                    result={
                    "initial_delay_sec": self._policy.initial_delay_sec,
                    "retry_delay_sec": self._policy.retry_delay_sec,
                    "max_attempts": self._policy.max_attempts,
                },
                )
            except Exception:
                pass
            await self._async_sleep(self._policy.initial_delay_sec)
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.RECONCILIATION,
                    event_name='ws_rest_initial_delay_completed',
                    message='ws rest initial delay completed',
                    decision="completed",
                    inputs={
                "notification_correlation_id": notification.correlation_id,
                "exchange_message_id": notification.exchange_message_id,
                "connection_instance_id": notification.connection_instance_id,
                "connection_generation": notification.connection_generation,
                "topic": notification.topic,
                "symbols": list(notification.symbols),
                "ws_exchange_time_ms": notification.exchange_creation_time_ms,
                "received_at_mono": notification.received_at_mono,
                "primary_side": self._session.primary_side,
            },
                    result={"delay_sec": self._policy.initial_delay_sec},
                )
            except Exception:
                pass

        while attempts < self._policy.max_attempts:
            attempts += 1
            confirmation_corr = new_recovery_correlation_id()
            started = self._mono()
            req = RestRecoveryRequest(
                correlation_id=confirmation_corr,
                connection_instance_id=self._session.connection_instance_id,
                connection_generation=notification.connection_generation,
                symbols=symbols,
                scopes=scopes,
                force_fresh=True,
                triggered_by=f"ws_notification:{notification.topic or 'unknown'}",
                semantic=notification.semantic_hint,
            )
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.RECONCILIATION,
                    event_name='ws_rest_attempt_dispatched',
                    message='ws rest attempt dispatched',
                    decision="dispatched",
                    inputs={
                "notification_correlation_id": notification.correlation_id,
                "exchange_message_id": notification.exchange_message_id,
                "connection_instance_id": notification.connection_instance_id,
                "connection_generation": notification.connection_generation,
                "topic": notification.topic,
                "symbols": list(notification.symbols),
                "ws_exchange_time_ms": notification.exchange_creation_time_ms,
                "received_at_mono": notification.received_at_mono,
                "primary_side": self._session.primary_side,
            },
                    result={
                    "confirmation_correlation_id": confirmation_corr,
                    "attempt": attempts,
                    "max_attempts": self._policy.max_attempts,
                    "requested_at_mono": started,
                    "force_fresh": req.force_fresh,
                    "scopes": sorted(s.value for s in scopes),
                },
                )
            except Exception:
                pass
            result = await self._recovery_port.run_recovery(req)
            last_result = result
            duration = self._mono() - started
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.RECONCILIATION,
                    event_name='ws_rest_attempt_observed',
                    message='ws rest attempt observed',
                    decision="observed",
                    inputs={
                "notification_correlation_id": notification.correlation_id,
                "exchange_message_id": notification.exchange_message_id,
                "connection_instance_id": notification.connection_instance_id,
                "connection_generation": notification.connection_generation,
                "topic": notification.topic,
                "symbols": list(notification.symbols),
                "ws_exchange_time_ms": notification.exchange_creation_time_ms,
                "received_at_mono": notification.received_at_mono,
                "primary_side": self._session.primary_side,
            },
                    result={
                    "confirmation_correlation_id": confirmation_corr,
                    "attempt": attempts,
                    "duration_sec": duration,
                    "ok": result.ok,
                    "complete": result.complete,
                    "evidence_fresh": result.evidence_fresh,
                    "stale_cache_rejected": result.stale_cache_rejected,
                    "incomplete_sections": [
                        str(x) for x in (result.incomplete_sections or ())
                    ],
                    "conflicting_sections": [
                        str(x) for x in (result.conflicting_sections or ())
                    ],
                    "section_observation_exchange_ms": list(
                        result.section_observation_exchange_ms or ()
                    ),
                    "semantic_ok": result.semantic_ok,
                    "semantic_rejection": result.semantic_rejection,
                    "result_generation": result.connection_generation,
                    "trading_authorized": result.trading_authorized,
                    "rest_requested_at_mono": result.requested_at_mono,
                    "rest_completed_at_mono": result.completed_at_mono,
                    "rest_compose_call_count": result.compose_call_count,
                },
                )
            except Exception:
                pass

            if result.connection_generation != self._session.active_connection_generation:
                ev = self._evidence(
                    status=WsRestConfirmationStatus.REJECTED,
                    notification=notification,
                    confirmation_corr=confirmation_corr,
                    symbols=symbols,
                    scopes=scopes,
                    ws_ms=ws_ms,
                    result=result,
                    rest_request_count=attempts,
                    reason="stale_connection_generation",
                )
                self._log_evidence(ev, duration_sec=duration)
                return ev

            if result.trading_authorized:
                ev = self._evidence(
                    status=WsRestConfirmationStatus.REJECTED,
                    notification=notification,
                    confirmation_corr=confirmation_corr,
                    symbols=symbols,
                    scopes=scopes,
                    ws_ms=ws_ms,
                    result=result,
                    rest_request_count=attempts,
                    reason="trading_authorized_forbidden",
                )
                self._log_evidence(ev, duration_sec=duration)
                return ev

            if result.conflicting_sections:
                ev = self._evidence(
                    status=WsRestConfirmationStatus.REJECTED,
                    notification=notification,
                    confirmation_corr=confirmation_corr,
                    symbols=symbols,
                    scopes=scopes,
                    ws_ms=ws_ms,
                    result=result,
                    rest_request_count=attempts,
                    reason="rest_conflicting_sections",
                )
                self._log_evidence(ev, duration_sec=duration)
                return ev

            if result.semantic_ok is False:
                ev = self._evidence(
                    status=WsRestConfirmationStatus.REJECTED,
                    notification=notification,
                    confirmation_corr=confirmation_corr,
                    symbols=symbols,
                    scopes=scopes,
                    ws_ms=ws_ms,
                    result=result,
                    rest_request_count=attempts,
                    reason=result.semantic_rejection or "semantic_mismatch",
                )
                self._log_evidence(ev, duration_sec=duration)
                return ev

            if (
                result.ok
                and result.complete
                and not result.incomplete_sections
                and _fresh_enough(ws_exchange_time_ms=ws_ms, result=result)
            ):
                ev = self._evidence(
                    status=WsRestConfirmationStatus.CONFIRMED,
                    notification=notification,
                    confirmation_corr=confirmation_corr,
                    symbols=symbols,
                    scopes=scopes,
                    ws_ms=ws_ms,
                    result=result,
                    rest_request_count=attempts,
                    reason=None,
                )
                self._log_evidence(ev, duration_sec=duration)
                return ev

            if result.stale_cache_rejected:
                last_reason = "stale_cache_rejected"
            elif result.incomplete_sections:
                last_reason = "rest_incomplete"
            elif not result.evidence_fresh:
                last_reason = "rest_not_fresh"
            elif not _fresh_enough(ws_exchange_time_ms=ws_ms, result=result):
                last_reason = "rest_observation_predates_ws"
            else:
                last_reason = "rest_not_complete"

            if attempts < self._policy.max_attempts and self._policy.retry_delay_sec > 0:
                try:
                    from hlm.observability import ComponentId, log_decision
                    log_decision(
                        ComponentId.RECONCILIATION,
                        event_name='ws_rest_retry_delay',
                        message='ws rest retry delay',
                        decision="scheduled",
                        inputs={
                    "notification_correlation_id": notification.correlation_id,
                    "exchange_message_id": notification.exchange_message_id,
                    "connection_instance_id": notification.connection_instance_id,
                    "connection_generation": notification.connection_generation,
                    "topic": notification.topic,
                    "symbols": list(notification.symbols),
                    "ws_exchange_time_ms": notification.exchange_creation_time_ms,
                    "received_at_mono": notification.received_at_mono,
                    "primary_side": self._session.primary_side,
                },
                        result={
                        "attempt": attempts,
                        "next_attempt": attempts + 1,
                        "reason": last_reason,
                        "retry_delay_sec": self._policy.retry_delay_sec,
                    },
                    )
                except Exception:
                    pass
                await self._async_sleep(self._policy.retry_delay_sec)
                try:
                    from hlm.observability import ComponentId, log_decision
                    log_decision(
                        ComponentId.RECONCILIATION,
                        event_name='ws_rest_retry_delay_completed',
                        message='ws rest retry delay completed',
                        decision="completed",
                        inputs={
                    "notification_correlation_id": notification.correlation_id,
                    "exchange_message_id": notification.exchange_message_id,
                    "connection_instance_id": notification.connection_instance_id,
                    "connection_generation": notification.connection_generation,
                    "topic": notification.topic,
                    "symbols": list(notification.symbols),
                    "ws_exchange_time_ms": notification.exchange_creation_time_ms,
                    "received_at_mono": notification.received_at_mono,
                    "primary_side": self._session.primary_side,
                },
                        result={
                        "attempt": attempts,
                        "next_attempt": attempts + 1,
                        "retry_delay_sec": self._policy.retry_delay_sec,
                    },
                    )
                except Exception:
                    pass

        ev = self._evidence(
            status=WsRestConfirmationStatus.PENDING,
            notification=notification,
            confirmation_corr=confirmation_corr,
            symbols=symbols,
            scopes=scopes,
            ws_ms=ws_ms,
            result=last_result,
            rest_request_count=attempts,
            reason=last_reason,
        )
        self._log_evidence(ev, duration_sec=0.0)
        return ev

    def _validate_notification(self, notification: PrivateWsNotification) -> WsRestConfirmationEvidence | None:
        if notification.buffer_overflow_at_delivery:
            return self._reject(notification, "buffer_overflow", (), frozenset())
        if notification.connection_generation != self._session.active_connection_generation:
            return self._reject(notification, "stale_ws_generation", notification.symbols, notification.confirmation_scopes)
        if notification.normalization_outcome == NormalizationOutcome.STALE_GENERATION:
            return self._reject(notification, "normalization_stale_generation", notification.symbols, notification.confirmation_scopes)
        if notification.normalization_outcome not in (
            NormalizationOutcome.SUCCESS,
            NormalizationOutcome.PARTIAL,
        ):
            return self._reject(notification, f"normalization_{notification.normalization_outcome.value}", notification.symbols, notification.confirmation_scopes)
        if notification.authoritative_exchange_evidence:
            return self._reject(notification, "ws_marked_authoritative", notification.symbols, notification.confirmation_scopes)
        if not notification.confirmation_scopes and not notification.symbols and not self._session.default_symbols:
            return self._reject(notification, "no_confirmation_scope", (), frozenset())
        return None

    def _reject(
        self,
        notification: PrivateWsNotification,
        reason: str,
        symbols: tuple[str, ...],
        scopes: frozenset[RestRecoveryScope],
    ) -> WsRestConfirmationEvidence:
        ev = WsRestConfirmationEvidence(
            status=WsRestConfirmationStatus.REJECTED,
            notification_correlation_id=notification.correlation_id,
            confirmation_correlation_id=None,
            connection_generation=notification.connection_generation,
            primary_side=self._session.primary_side,
            symbols=symbols,
            scopes=scopes,
            rest_request_count=0,
            ws_exchange_time_ms=notification.exchange_creation_time_ms,
            rest_requested_at_mono=None,
            rest_completed_at_mono=None,
            section_observation_exchange_ms=(),
            rejection_reason=reason,
        )
        self._log_evidence(ev, duration_sec=0.0)
        return ev

    def _evidence(
        self,
        *,
        status: WsRestConfirmationStatus,
        notification: PrivateWsNotification,
        confirmation_corr: str | None,
        symbols: tuple[str, ...],
        scopes: frozenset[RestRecoveryScope],
        ws_ms: int | None,
        result: RestRecoveryResult | None,
        rest_request_count: int,
        reason: str | None,
    ) -> WsRestConfirmationEvidence:
        return WsRestConfirmationEvidence(
            status=status,
            notification_correlation_id=notification.correlation_id,
            confirmation_correlation_id=confirmation_corr,
            connection_generation=notification.connection_generation,
            primary_side=self._session.primary_side,
            symbols=symbols,
            scopes=scopes,
            rest_request_count=rest_request_count,
            ws_exchange_time_ms=ws_ms,
            rest_requested_at_mono=result.requested_at_mono if result else None,
            rest_completed_at_mono=result.completed_at_mono if result else None,
            section_observation_exchange_ms=result.section_observation_exchange_ms if result else (),
            rejection_reason=reason,
            trading_authorized=bool(result and result.trading_authorized),
            semantic_ok=result.semantic_ok if result else None,
            semantic_rejection=result.semantic_rejection if result else None,
            rest_compose_call_count=result.compose_call_count if result else 0,
        )

    def _log_evidence(self, ev: WsRestConfirmationEvidence, *, duration_sec: float) -> None:
        log_decision(
            ComponentId.RECONCILIATION,
            event_name="ws_rest_confirmation_outcome",
            message="ws-triggered rest confirmation outcome",
            decision=ev.status.value,
            inputs={
                "notification_correlation_id": ev.notification_correlation_id,
                "confirmation_correlation_id": ev.confirmation_correlation_id,
                "connection_generation": ev.connection_generation,
                "primary_side": ev.primary_side,
                "primary_position_idx": self._profile.primary_position_idx,
                "hedge_position_idx": self._profile.hedge_position_idx,
                "symbols": list(ev.symbols),
                "scopes": sorted(s.value for s in ev.scopes),
                "ws_exchange_time_ms": ev.ws_exchange_time_ms,
                "rest_request_count": ev.rest_request_count,
            },
            result={
                "rejection_reason": ev.rejection_reason,
                "semantic_ok": ev.semantic_ok,
                "semantic_rejection": ev.semantic_rejection,
                "rest_compose_call_count": ev.rest_compose_call_count,
                "trading_authorized": ev.trading_authorized,
                "duration_sec": round(duration_sec, 6),
                "section_observation_exchange_ms": list(ev.section_observation_exchange_ms),
                "rest_requested_at_mono": ev.rest_requested_at_mono,
                "rest_completed_at_mono": ev.rest_completed_at_mono,
            },
        )


class WsRestConfirmationNotificationPort:
    """``PrivateWsNotificationPort`` adapter that runs REST confirmation (optional downstream)."""

    def __init__(
        self,
        coordinator: WsRestConfirmationCoordinator,
        *,
        downstream: PrivateWsNotificationPort | None = None,
        evidence_sink: list[WsRestConfirmationEvidence] | None = None,
        after_evidence: Any | None = None,
    ) -> None:
        self._coordinator = coordinator
        self._downstream = downstream
        self._evidence_sink = evidence_sink
        self._after_evidence = after_evidence

    async def deliver(self, notification: PrivateWsNotification) -> None:
        ev = await self._coordinator.confirm_notification(notification)
        if self._evidence_sink is not None:
            self._evidence_sink.append(ev)
        hook = self._after_evidence
        if hook is not None:
            outcome = hook(ev)
            if outcome is not None and hasattr(outcome, "__await__"):
                await outcome
        if self._downstream is not None:
            await self._downstream.deliver(notification)


@dataclass
class ConfigurableFakeRestRecoveryPort:
    """Test double with per-call freshness and generation control."""

    results: list[RestRecoveryResult] = field(default_factory=list)
    calls: list[RestRecoveryRequest] = field(default_factory=list)
    mono_clock: MonoClock | None = None

    async def run_recovery(self, request: RestRecoveryRequest) -> RestRecoveryResult:
        self.calls.append(request)
        started = (self.mono_clock or time.monotonic)()
        if self.results:
            r = self.results.pop(0)
            return _with_timestamps(r, request, started, self.mono_clock)
        return RestRecoveryResult(
            ok=True,
            complete=True,
            correlation_id=request.correlation_id,
            connection_generation=request.connection_generation,
            evidence_fresh=True,
            section_observation_exchange_ms=(
                (RestRecoveryScope.POSITIONS.value, 9_999_999),
                (RestRecoveryScope.OPEN_ORDERS.value, 9_999_999),
            ),
            requested_at_mono=started,
            completed_at_mono=started + 0.001,
        )


def _with_timestamps(
    template: RestRecoveryResult,
    request: RestRecoveryRequest,
    started: float,
    mono_clock: MonoClock | None,
) -> RestRecoveryResult:
    completed = (mono_clock or time.monotonic)()
    return RestRecoveryResult(
        ok=template.ok,
        complete=template.complete,
        correlation_id=request.correlation_id,
        connection_generation=template.connection_generation,
        evidence_fresh=template.evidence_fresh,
        stale_cache_rejected=template.stale_cache_rejected,
        incomplete_sections=template.incomplete_sections,
        section_status=template.section_status,
        trading_authorized=template.trading_authorized,
        requested_at_mono=template.requested_at_mono if template.requested_at_mono is not None else started,
        completed_at_mono=template.completed_at_mono if template.completed_at_mono is not None else completed + 0.001,
        section_observation_exchange_ms=template.section_observation_exchange_ms,
        conflicting_sections=template.conflicting_sections,
    )