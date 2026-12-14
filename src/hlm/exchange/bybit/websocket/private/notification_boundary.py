"""Read-only notification delivery for future worker integration."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Protocol

from .event_normalize import NormalizationOutcome, PrivateWsNormalizedMessage
from .recovery_boundary import RestRecoveryScope


def new_notification_correlation_id() -> str:
    return f"pv2-notify-{uuid.uuid4().hex[:16]}"


@dataclass(frozen=True, slots=True)
class PrivateWsNotification:
    """Non-authoritative normalized WS notification."""

    connection_instance_id: str
    connection_generation: int
    exchange_message_id: str | None
    exchange_creation_time_ms: int | None
    received_at_mono: float
    received_at_utc_iso: str
    normalization_outcome: NormalizationOutcome
    topic: str | None
    correlation_id: str
    authoritative_exchange_evidence: bool = False
    was_recovery_buffered: bool = False
    buffer_overflow_at_delivery: bool = False
    symbols: tuple[str, ...] = ()
    confirmation_scopes: frozenset[RestRecoveryScope] = frozenset()


class PrivateWsNotificationPort(Protocol):
    async def deliver(self, notification: PrivateWsNotification) -> None:
        """Deliver notification — must not arm trading or REST confirmation."""


@dataclass
class CollectingNotificationPort:
    """Test double capturing delivered notifications."""

    notifications: list[PrivateWsNotification] = field(default_factory=list)
    reject_after: int | None = None

    async def deliver(self, notification: PrivateWsNotification) -> None:
        if self.reject_after is not None and len(self.notifications) >= self.reject_after:
            raise RuntimeError("notification_port_reject")
        self.notifications.append(notification)


def confirmation_scopes_for_topic(topic: str | None) -> frozenset[RestRecoveryScope]:
    if topic == "position.linear":
        return frozenset({RestRecoveryScope.POSITIONS})
    if topic == "order.linear":
        return frozenset({RestRecoveryScope.POSITIONS, RestRecoveryScope.OPEN_ORDERS})
    return frozenset()


def _symbols_from_normalized(normalized: PrivateWsNormalizedMessage) -> tuple[str, ...]:
    found: set[str] = set()
    for row in normalized.position_rows:
        if row.symbol:
            found.add(row.symbol.upper())
    for row in normalized.order_rows:
        if row.symbol:
            found.add(row.symbol.upper())
    return tuple(sorted(found))


def notification_from_normalized(
    normalized: PrivateWsNormalizedMessage,
    *,
    correlation_id: str | None = None,
    was_recovery_buffered: bool = False,
    buffer_overflow: bool = False,
) -> PrivateWsNotification:
    return PrivateWsNotification(
        connection_instance_id=normalized.connection_instance_id,
        connection_generation=normalized.connection_generation,
        exchange_message_id=normalized.message_id,
        exchange_creation_time_ms=normalized.exchange_creation_time_ms,
        received_at_mono=normalized.received_at_mono,
        received_at_utc_iso=normalized.received_at_utc_iso,
        normalization_outcome=normalized.outcome,
        topic=normalized.topic,
        correlation_id=correlation_id or new_notification_correlation_id(),
        authoritative_exchange_evidence=False,
        was_recovery_buffered=was_recovery_buffered,
        buffer_overflow_at_delivery=buffer_overflow,
        symbols=_symbols_from_normalized(normalized),
        confirmation_scopes=confirmation_scopes_for_topic(normalized.topic),
    )