"""Typed private WebSocket lifecycle contracts (connection scope only — not HLM trade generation)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# Mirrors ``hlm_private_ws_readiness_v1`` topic constants (documentation contract).
REQUIRED_POSITION_TOPIC = "position.linear"
REQUIRED_ORDER_TOPIC = "order.linear"
EXEC_FULL_TOPIC = "execution.linear"
EXEC_FAST_TOPIC = "execution.fast.linear"

# Binding V2 profile (operator decision): position + order only; execution/wallet via REST.
V2_HLM_SUBSCRIPTION_TOPICS: tuple[str, ...] = (
    REQUIRED_POSITION_TOPIC,
    REQUIRED_ORDER_TOPIC,
)

# Legacy production worker default (`hlm_worker_ws_v1.hlm_ws_topics`) — unchanged in production.
LEGACY_PRODUCTION_WS_TOPICS: tuple[str, ...] = (
    REQUIRED_POSITION_TOPIC,
    REQUIRED_ORDER_TOPIC,
    EXEC_FULL_TOPIC,
)

# V2 lifecycle handshake and normalization gate use the minimal profile.
DEFAULT_CORE_TOPICS: tuple[str, ...] = V2_HLM_SUBSCRIPTION_TOPICS


class ConnectionState(str, Enum):
    """Socket + control-plane state — does not imply exchange position truth."""

    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    AUTHENTICATING = "authenticating"
    AUTHENTICATED = "authenticated"
    SUBSCRIBING = "subscribing"
    SUBSCRIBED = "subscribed"
    DEGRADED = "degraded"
    CLOSING = "closing"
    CLOSED = "closed"


class LifecycleErrorCategory(str, Enum):
    TRANSPORT = "transport"
    AUTH = "auth"
    SUBSCRIBE = "subscribe"
    HEARTBEAT = "heartbeat"
    PROTOCOL = "protocol"
    SHUTDOWN = "shutdown"


class RecoveryPhase(str, Enum):
    """Stream operational phase — subscription ≠ exchange-complete; ≠ trading authorization."""

    DISCONNECTED = "disconnected"
    BACKOFF = "backoff"
    HANDSHAKE = "handshake"
    RECOVERY_REQUIRED = "recovery_required"
    RECOVERY_IN_PROGRESS = "recovery_in_progress"
    RECOVERY_COMPLETE = "recovery_complete"
    RUNNING = "running"
    RECOVERY_FAILED = "recovery_failed"
    SHUTDOWN = "shutdown"


# Bybit recommends ping every 20s; default orchestrator heartbeat interval matches docs.
BYBIT_RECOMMENDED_HEARTBEAT_INTERVAL_SEC = 20.0


@dataclass(frozen=True, slots=True)
class ReconnectBackoffConfig:
    """Bounded reconnect scheduling — avoid rapid connect/disconnect (Bybit IP limits)."""

    initial_delay_sec: float = 1.0
    max_delay_sec: float = 60.0
    multiplier: float = 2.0
    min_delay_sec: float = 0.5
    max_attempts: int | None = None
    jitter_fraction: float = 0.0
    connect_timeout_sec: float = 15.0
    handshake_timeout_sec: float = 15.0


@dataclass(frozen=True, slots=True)
class ConnectionIdentity:
    connection_instance_id: str
    connection_generation: int


@dataclass(frozen=True, slots=True)
class PrivateWsTimingConfig:
    """Injectable monotonic deadlines — tests use zero/epsilon values."""

    recv_timeout_sec: float = 8.0
    control_timeout_sec: float = 15.0
    ping_response_deadline_sec: float = 35.0


@dataclass(frozen=True, slots=True)
class HandshakeResult:
    ok: bool
    identity: ConnectionIdentity
    state: ConnectionState
    error_category: LifecycleErrorCategory | None = None
    rejection_reason: str | None = None
    requested_topics: tuple[str, ...] = ()
    acknowledged_topics: tuple[str, ...] = ()
    authenticated: bool = False
    subscribed: bool = False


@dataclass(frozen=True, slots=True)
class InboundEvent:
    """Non-control WS payload — topic push only in this phase (no normalization)."""

    topic: str
    generation: int
    payload: dict[str, Any]


@dataclass
class EpochHeartbeatSnapshot:
    generation: int
    heartbeat_ok: bool = False
    outstanding_ping_mono: float | None = None
    pong_deadline_mono: float | None = None
    last_rtt_ms: float | None = None
    conn_id: str | None = None


@dataclass
class PrivateWsLifecycleSnapshot:
    """Read-only view for observability/tests — not trading readiness."""

    identity: ConnectionIdentity
    state: ConnectionState
    authenticated: bool
    subscribed_topics: dict[str, bool]
    heartbeat: EpochHeartbeatSnapshot
    disconnect_reason: str | None = None
    connected_at_mono: float | None = None
    closed_at_mono: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)