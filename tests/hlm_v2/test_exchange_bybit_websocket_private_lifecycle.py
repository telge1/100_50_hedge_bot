"""Private WebSocket lifecycle — fake transport, generation isolation, observability."""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Any

import pytest

from hlm.exchange.bybit.websocket.private import (
    DEFAULT_CORE_TOPICS,
    ConnectionState,
    FakePrivateWebSocketConnection,
    FakePrivateWebSocketTransport,
    PrivateWebSocketLifecycle,
    PrivateWsTimingConfig,
    is_auth_success,
    is_pong_message,
    is_subscribe_success,
)
from hlm.observability import ComponentId, configure_observability, shutdown_observability


class _FakeSigner:
    def build_auth_message(self) -> dict[str, Any]:
        return {"op": "auth", "args": ["redacted-key", 1, "redacted-sig"]}


def _scripted_transport(*raw_messages: str) -> FakePrivateWebSocketTransport:
    return FakePrivateWebSocketTransport(
        connection=FakePrivateWebSocketConnection(inbound=deque(raw_messages))
    )


def _success_handshake_script(*, topics: tuple[str, ...] = DEFAULT_CORE_TOPICS) -> FakePrivateWebSocketTransport:
    return _scripted_transport(
        json.dumps({"op": "auth", "success": True}),
        json.dumps({"op": "subscribe", "success": True, "args": list(topics)}),
    )


@pytest.fixture
def obs_env(tmp_path, monkeypatch):
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    cfg = configure_observability(force=True)
    yield cfg
    shutdown_observability()


def test_handshake_success_subscribed() -> None:
    async def _run() -> None:
        life = PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(recv_timeout_sec=1.0, control_timeout_sec=2.0))
        result = await life.connect_and_handshake(
            _success_handshake_script(),
            auth_signer=_FakeSigner(),
            topics=DEFAULT_CORE_TOPICS,
        )
        assert result.ok is True
        assert result.subscribed is True
        assert life.state == ConnectionState.SUBSCRIBED
        await life.shutdown()

    asyncio.run(_run())


def test_auth_rejection_fail_closed() -> None:
    async def _run() -> None:
        transport = _scripted_transport(
            json.dumps({"op": "auth", "success": False, "ret_msg": "invalid sign"}),
        )
        life = PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=1.0, recv_timeout_sec=0.5))
        result = await life.connect_and_handshake(transport, auth_signer=_FakeSigner(), topics=DEFAULT_CORE_TOPICS)
        assert result.ok is False
        assert result.authenticated is False
        assert result.subscribed is False
        assert life.state == ConnectionState.CLOSED

    asyncio.run(_run())


def test_auth_timeout() -> None:
    async def _run() -> None:
        transport = FakePrivateWebSocketTransport(
            connection=FakePrivateWebSocketConnection(inbound=deque(), fail_recv_after=0)
        )
        life = PrivateWebSocketLifecycle(
            timing=PrivateWsTimingConfig(control_timeout_sec=0.2, recv_timeout_sec=0.1)
        )
        result = await life.connect_and_handshake(transport, auth_signer=_FakeSigner(), topics=DEFAULT_CORE_TOPICS)
        assert result.ok is False
        assert result.rejection_reason == "control_timeout"
        assert life.state == ConnectionState.CLOSED

    asyncio.run(_run())


def test_subscribe_rejection() -> None:
    async def _run() -> None:
        transport = _scripted_transport(
            json.dumps({"op": "auth", "success": True}),
            json.dumps({"op": "subscribe", "success": False, "ret_msg": "denied"}),
        )
        life = PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=1.0))
        result = await life.connect_and_handshake(transport, auth_signer=_FakeSigner(), topics=DEFAULT_CORE_TOPICS)
        assert result.ok is False
        assert result.authenticated is True
        assert result.subscribed is False
        assert life.state == ConnectionState.CLOSED

    asyncio.run(_run())


def test_partial_subscription_ack_fail_closed() -> None:
    async def _run() -> None:
        transport = _scripted_transport(
            json.dumps({"op": "auth", "success": True}),
            json.dumps(
                {
                    "op": "subscribe",
                    "success": True,
                    "connTopics": ["position.linear"],
                }
            ),
        )
        life = PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=1.0))
        result = await life.connect_and_handshake(transport, auth_signer=_FakeSigner(), topics=DEFAULT_CORE_TOPICS)
        assert result.ok is False
        assert result.rejection_reason == "partial_subscription_ack"
        assert life.state == ConnectionState.CLOSED

    asyncio.run(_run())


def test_late_auth_ack_not_accepted_for_new_generation() -> None:
    life = PrivateWebSocketLifecycle()
    life._generation = 2  # noqa: SLF001 — generation isolation contract
    assert life.accept_late_control_message({"op": "auth", "success": True}, epoch=1) is False


def test_stale_epoch_event_not_delivered() -> None:
    async def _run() -> None:
        life = PrivateWebSocketLifecycle()
        await life.connect_and_handshake(
            _success_handshake_script(),
            auth_signer=_FakeSigner(),
            topics=DEFAULT_CORE_TOPICS,
        )
        stale_gen = life.connection_generation - 1
        assert stale_gen >= 0
        ev = await life.recv_event(epoch=stale_gen)
        assert ev is None
        await life.shutdown()

    asyncio.run(_run())


def test_heartbeat_pong_and_timeout() -> None:
    async def _run() -> None:
        fixed = {"t": 100.0}
        life = PrivateWebSocketLifecycle(
            timing=PrivateWsTimingConfig(ping_response_deadline_sec=5.0),
            monotonic=lambda: fixed["t"],
        )
        await life.connect_and_handshake(
            _success_handshake_script(),
            auth_signer=_FakeSigner(),
            topics=DEFAULT_CORE_TOPICS,
        )
        gen = life.connection_generation
        await life.send_heartbeat_ping(epoch=gen)
        life._handle_pong(  # noqa: SLF001
            {"op": "pong", "retCode": 0, "connId": "c1"},
            epoch=gen,
            receive_mono=100.2,
        )
        assert life.snapshot().heartbeat.heartbeat_ok is True
        await life.send_heartbeat_ping(epoch=gen)
        fixed["t"] = 106.0
        assert life.check_heartbeat_timeout(now_mono=106.0) is True
        await life.shutdown()

    asyncio.run(_run())


def test_shutdown_idempotent_and_cleans_connection() -> None:
    async def _run() -> None:
        life = PrivateWebSocketLifecycle()
        transport = _success_handshake_script()
        await life.connect_and_handshake(transport, auth_signer=_FakeSigner(), topics=DEFAULT_CORE_TOPICS)
        await life.shutdown(reason="test")
        await life.shutdown(reason="test")
        assert life.state == ConnectionState.CLOSED
        assert transport.connection is not None
        assert transport.connection._closed is True  # noqa: SLF001

    asyncio.run(_run())


def test_heartbeat_task_cancelled_on_shutdown() -> None:
    async def _run() -> None:
        life = PrivateWebSocketLifecycle()
        await life.connect_and_handshake(
            _success_handshake_script(),
            auth_signer=_FakeSigner(),
            topics=DEFAULT_CORE_TOPICS,
        )
        await life.start_heartbeat_loop(epoch=life.connection_generation, interval_sec=3600.0)
        assert life._heartbeat_task is not None  # noqa: SLF001
        await life.shutdown()
        assert life._heartbeat_task is None  # noqa: SLF001

    asyncio.run(_run())


def test_protocol_helpers_match_legacy_worker_ws() -> None:
    from research_charts.hlm_worker_ws_v1 import (  # noqa: PLC0415 — equivalence test only
        _is_auth_success,
        _is_pong_message,
        _is_subscribe_success,
    )

    auth_ok = {"op": "auth", "success": True}
    sub_ok = {"op": "subscribe", "success": True}
    pong = {"op": "pong", "retCode": 0}
    assert is_auth_success(auth_ok) == _is_auth_success(auth_ok)
    assert is_subscribe_success(sub_ok) == _is_subscribe_success(sub_ok)
    assert is_pong_message(pong) == _is_pong_message(pong)


def test_observability_routing_no_secrets(obs_env) -> None:
    async def _run() -> None:
        life = PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=1.0))
        await life.connect_and_handshake(
            _success_handshake_script(),
            auth_signer=_FakeSigner(),
            topics=DEFAULT_CORE_TOPICS,
        )
        await life.shutdown()

    asyncio.run(_run())
    time.sleep(0.05)
    path = obs_env.log_path_for(ComponentId.WEBSOCKET_PRIVATE)
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "ws_private_auth_result" in text
    assert "redacted-sig" not in text
    assert "api_secret" not in text.lower()