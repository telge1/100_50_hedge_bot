"""Injectable read-only private WebSocket transport boundary (no trading ops)."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Protocol

from .models import V2_HLM_SUBSCRIPTION_TOPICS


class PrivateWsAuthSigner(Protocol):
    """Builds Bybit private WS auth payload — signing stays outside this component."""

    def build_auth_message(self) -> dict[str, Any]:
        """Return ``{"op": "auth", "args": [...]}`` without logging secrets."""


class PrivateWebSocketConnection(Protocol):
    async def send_json(self, message: dict[str, Any]) -> None: ...

    async def recv_text(self) -> str: ...

    async def close(self) -> None: ...


class PrivateWebSocketTransport(Protocol):
    async def connect(self) -> PrivateWebSocketConnection: ...


def subscribe_message(*, topics: tuple[str, ...] | list[str], req_id: str | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"op": "subscribe", "args": list(topics)}
    if req_id:
        msg["req_id"] = req_id
    return msg


def ping_message(*, req_id: str | None = None) -> dict[str, Any]:
    msg: dict[str, Any] = {"op": "ping"}
    if req_id:
        msg["req_id"] = req_id
    return msg


def is_auth_success(msg: dict[str, Any]) -> bool:
    return msg.get("op") == "auth" and msg.get("success") is True


def is_subscribe_success(msg: dict[str, Any]) -> bool:
    return msg.get("op") == "subscribe" and msg.get("success") is True


def pong_ret_code_ok(msg: dict[str, Any]) -> bool:
    if "retCode" not in msg:
        return True
    try:
        return int(msg.get("retCode")) == 0
    except (TypeError, ValueError):
        return False


def is_pong_message(msg: dict[str, Any]) -> bool:
    """Application-level JSON pong (Bybit documented shapes)."""
    op = str(msg.get("op") or "")
    if op == "pong":
        return pong_ret_code_ok(msg)
    if op == "ping":
        ret_msg = str(msg.get("ret_msg") or msg.get("retMsg") or "").lower()
        if ret_msg == "pong" and pong_ret_code_ok(msg):
            return True
        if msg.get("success") is True and ret_msg == "pong":
            return True
    return False


def control_failure_message(msg: dict[str, Any]) -> bool:
    op = str(msg.get("op") or "")
    return op in ("auth", "subscribe") and msg.get("success") is False


def extract_ack_topics(msg: dict[str, Any], *, requested: tuple[str, ...]) -> tuple[str, ...]:
    """Best-effort topic list from subscribe ack — never fabricate missing topics."""
    raw = msg.get("args") or msg.get("topics") or msg.get("topic")
    if isinstance(raw, list) and raw:
        return tuple(str(x) for x in raw)
    if isinstance(raw, str) and raw:
        return (raw,)
    conn_topics = msg.get("connTopics")
    if isinstance(conn_topics, list) and conn_topics:
        return tuple(str(x) for x in conn_topics)
    # Single global success ack without per-topic evidence — treat as full request only when success.
    if is_subscribe_success(msg):
        return requested
    return ()


def required_topics_satisfied(*, requested: tuple[str, ...], acknowledged: tuple[str, ...]) -> bool:
    req = set(requested)
    ack = set(acknowledged)
    for core in V2_HLM_SUBSCRIPTION_TOPICS:
        if core in req and core not in ack:
            return False
    return all(t in ack for t in req) if req else True


@dataclass
class FakeTransportConnectionStats:
    connects: int = 0
    closes: int = 0


FAKE_TRANSPORT_CONNECTION_STATS = FakeTransportConnectionStats()


def reset_fake_transport_connection_stats() -> None:
    FAKE_TRANSPORT_CONNECTION_STATS.connects = 0
    FAKE_TRANSPORT_CONNECTION_STATS.closes = 0


@dataclass
class FakePrivateWebSocketConnection:
    """Scripted inbound queue for deterministic lifecycle tests."""

    inbound: deque[str] = field(default_factory=deque)
    sent: list[dict[str, Any]] = field(default_factory=list)
    recv_delay_sec: float = 0.0
    fail_recv_after: int | None = None
    recv_exception_after: int | None = None
    empty_recv_sleep_sec: float = 0.0
    _recv_count: int = 0
    _closed: bool = False

    async def send_json(self, message: dict[str, Any]) -> None:
        if self._closed:
            raise RuntimeError("fake_ws_closed")
        self.sent.append(dict(message))

    async def recv_text(self) -> str:
        if self._closed:
            raise RuntimeError("fake_ws_closed")
        if self.fail_recv_after is not None and self._recv_count >= self.fail_recv_after:
            raise asyncio.TimeoutError("fake_recv_exhausted")
        if self.recv_delay_sec > 0:
            await asyncio.sleep(self.recv_delay_sec)
        if not self.inbound:
            if self.empty_recv_sleep_sec > 0:
                await asyncio.sleep(self.empty_recv_sleep_sec)
            if not self.inbound:
                raise asyncio.TimeoutError("fake_inbound_empty")
        self._recv_count += 1
        if self.recv_exception_after is not None and self._recv_count >= self.recv_exception_after:
            raise RuntimeError("fake_recv_exception")
        return self.inbound.popleft()

    async def close(self) -> None:
        if not self._closed:
            FAKE_TRANSPORT_CONNECTION_STATS.closes += 1
        self._closed = True


@dataclass
class FakePrivateWebSocketTransport:
    connection: FakePrivateWebSocketConnection | None = None
    connect_error: str | None = None

    async def connect(self) -> FakePrivateWebSocketConnection:
        if self.connect_error:
            raise RuntimeError(self.connect_error)
        if self.connection is None:
            self.connection = FakePrivateWebSocketConnection()
        if not self.connection._closed:
            FAKE_TRANSPORT_CONNECTION_STATS.connects += 1
        return self.connection