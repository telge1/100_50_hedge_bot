"""Continuous private WebSocket runtime, heartbeat, receive routing and resource safety."""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Any, Awaitable, Callable

import pytest

from hlm.exchange.bybit.websocket.private import (
    CollectingNotificationPort,
    FakePrivateWebSocketConnection,
    FakePrivateWebSocketTransport,
    FAKE_TRANSPORT_CONNECTION_STATS,
    PrivateWebSocketLifecycle,
    PrivateWsReconnectOrchestrator,
    PrivateWsTimingConfig,
    RecoveryPhase,
    ReconnectBackoffConfig,
    RestRecoveryResult,
    V2_HLM_SUBSCRIPTION_TOPICS,
    reset_fake_transport_connection_stats,
)
from hlm.observability import ComponentId, configure_observability, shutdown_observability


async def _yield_sleep(_delay: float) -> None:
    """Injected sleep: yield to the event loop without wall-clock delay."""
    await asyncio.sleep(0)


class _Signer:
    def build_auth_message(self) -> dict[str, Any]:
        return {"op": "auth", "args": ["k", 1, "s"]}


def _position_topic_msg() -> str:
    payload = {
        "id": "msg-1",
        "topic": "position.linear",
        "creationTime": 1000,
        "data": [{"symbol": "DOGEUSDT", "side": "Buy", "size": "1", "entryPrice": "0.1"}],
    }
    return json.dumps(payload)


def _handshake_transport(*extra_inbound: str) -> FakePrivateWebSocketTransport:
    inbound = deque(
        [
            json.dumps({"op": "auth", "success": True}),
            json.dumps({"op": "subscribe", "success": True, "args": list(V2_HLM_SUBSCRIPTION_TOPICS)}),
            *extra_inbound,
        ]
    )
    return FakePrivateWebSocketTransport(connection=FakePrivateWebSocketConnection(inbound=inbound))


def _async_tasks_count() -> int:
    return sum(1 for t in asyncio.all_tasks() if not t.done())


def _fake_clock_sleep_factory(clock: dict[str, float]) -> Callable[[float], Awaitable[None]]:
    async def _sleep(delay: float) -> None:
        clock["t"] += delay
        await asyncio.sleep(0)

    return _sleep


def _handshake_conn(*extra_inbound: str, **conn_kw: Any) -> FakePrivateWebSocketConnection:
    return FakePrivateWebSocketConnection(
        inbound=deque(
            [
                json.dumps({"op": "auth", "success": True}),
                json.dumps({"op": "subscribe", "success": True, "args": list(V2_HLM_SUBSCRIPTION_TOPICS)}),
                *extra_inbound,
            ]
        ),
        **conn_kw,
    )


def test_continuous_receive_delivers_notification() -> None:
    async def _run() -> None:
        port = CollectingNotificationPort()
        timing = PrivateWsTimingConfig(control_timeout_sec=2.0, recv_timeout_sec=0.05, ping_response_deadline_sec=30.0)
        life = PrivateWebSocketLifecycle(timing=timing, async_sleep=_yield_sleep)
        orch = PrivateWsReconnectOrchestrator(
            lifecycle=life,
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_delay_sec=0.02),
            heartbeat_interval_sec=3600.0,
            async_sleep=_yield_sleep,
        )
        conn = _handshake_conn(_position_topic_msg(), fail_recv_after=3)
        await orch.run_reconnect_loop(
            transport_factory=lambda: FakePrivateWebSocketTransport(connection=conn),
            auth_signer=_Signer(),
            continuous_after_recovery=True,
            stop_after_healthy_sessions=1,
            notification_port=port,
        )
        await orch.shutdown()
        assert port.notifications
        assert port.notifications[0].topic == "position.linear"
        assert port.notifications[0].authoritative_exchange_evidence is False
        assert orch.diagnostics.runtime_starts >= 1

    asyncio.run(_run())


def test_interleaved_pong_and_topic() -> None:
    async def _run() -> None:
        port = CollectingNotificationPort()
        timing = PrivateWsTimingConfig(control_timeout_sec=2.0, recv_timeout_sec=0.05)
        orch = PrivateWsReconnectOrchestrator(
            lifecycle=PrivateWebSocketLifecycle(timing=timing, async_sleep=_yield_sleep),
            heartbeat_interval_sec=3600.0,
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01),
            async_sleep=_yield_sleep,
        )
        conn = _handshake_conn(json.dumps({"op": "pong", "ret_msg": "pong"}), _position_topic_msg(), fail_recv_after=4)
        await orch.run_reconnect_loop(
            transport_factory=lambda: FakePrivateWebSocketTransport(connection=conn),
            auth_signer=_Signer(),
            continuous_after_recovery=True,
            stop_after_healthy_sessions=1,
            notification_port=port,
        )
        assert len(port.notifications) == 1
        await orch.shutdown()

    asyncio.run(_run())


def test_heartbeat_timeout_triggers_reconnect() -> None:
    async def _run() -> None:
        clock = {"t": 0.0}

        def mono() -> float:
            return clock["t"]

        sleep_fn = _fake_clock_sleep_factory(clock)
        timing = PrivateWsTimingConfig(
            control_timeout_sec=2.0,
            recv_timeout_sec=0.001,
            ping_response_deadline_sec=0.004,
        )
        life = PrivateWebSocketLifecycle(timing=timing, monotonic=mono, async_sleep=sleep_fn)
        orch = PrivateWsReconnectOrchestrator(
            lifecycle=life,
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_delay_sec=0.02, max_attempts=2),
            heartbeat_interval_sec=0.002,
            monotonic=mono,
            async_sleep=sleep_fn,
        )
        conn = _handshake_conn(_position_topic_msg(), fail_recv_after=3)
        loop_task = asyncio.create_task(
            orch.run_reconnect_loop(
                transport_factory=lambda: FakePrivateWebSocketTransport(connection=conn),
                auth_signer=_Signer(),
                continuous_after_recovery=True,
                stop_after_healthy_sessions=1,
            )
        )
        for _ in range(200):
            if orch.phase == RecoveryPhase.RUNNING:
                break
            await asyncio.sleep(0)
        else:
            loop_task.cancel()
            pytest.fail("runtime did not enter RUNNING")
        await life.send_heartbeat_ping(epoch=life.connection_generation)
        clock["t"] = 0.01
        await asyncio.wait_for(loop_task, timeout=1.0)
        assert orch.diagnostics.disconnect_count >= 1
        reason = orch.diagnostics.last_disconnect_reason or life.snapshot().disconnect_reason or ""
        assert "heartbeat" in reason.lower() or "pong" in reason.lower()
        await orch.shutdown()

    asyncio.run(_run())


def test_auth_failure_then_backoff_no_overlap() -> None:
    async def _run() -> None:
        fail = FakePrivateWebSocketTransport(
            connection=FakePrivateWebSocketConnection(
                inbound=deque([json.dumps({"op": "auth", "success": False, "ret_msg": "bad"})])
            )
        )
        calls = {"n": 0}

        def factory() -> FakePrivateWebSocketTransport:
            calls["n"] += 1
            return fail if calls["n"] == 1 else _handshake_transport()

        orch = PrivateWsReconnectOrchestrator(
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_attempts=2),
            heartbeat_interval_sec=3600.0,
            async_sleep=_yield_sleep,
        )
        await orch.run_reconnect_loop(
            transport_factory=factory,
            auth_signer=_Signer(),
            continuous_after_recovery=False,
            stop_after_healthy_sessions=1,
        )
        assert orch.diagnostics.successful_sessions == 1
        assert orch.diagnostics.reconnect_attempts >= 2
        await orch.shutdown()

    asyncio.run(_run())


def test_stale_recovery_result_rejected() -> None:
    async def _run() -> None:
        from hlm.exchange.bybit.websocket.private import FakeRestRecoveryPort

        port = FakeRestRecoveryPort(
            results=[
                RestRecoveryResult(
                    ok=True,
                    complete=True,
                    correlation_id="x",
                    connection_generation=0,
                    evidence_fresh=True,
                    trading_authorized=False,
                )
            ]
        )
        orch = PrivateWsReconnectOrchestrator(
            backoff=ReconnectBackoffConfig(max_attempts=1, initial_delay_sec=0.01),
            async_sleep=_yield_sleep,
        )
        await orch.run_reconnect_loop(
            transport_factory=lambda: _handshake_transport(),
            auth_signer=_Signer(),
            recovery_port=port,
            continuous_after_recovery=False,
            stop_after_healthy_sessions=1,
        )
        assert orch.phase == RecoveryPhase.RECOVERY_FAILED
        await orch.shutdown()

    asyncio.run(_run())


def test_recovery_buffer_drained_as_notifications() -> None:
    async def _run() -> None:
        from hlm.exchange.bybit.websocket.private import FakeRestRecoveryPort

        port = CollectingNotificationPort()
        orch = PrivateWsReconnectOrchestrator(buffer_capacity=8, async_sleep=_yield_sleep)

        class _RecoveryWithWs(FakeRestRecoveryPort):
            async def run_recovery(self, request):  # type: ignore[no-untyped-def]
                await orch.ingest_normalized_payload(
                    json.loads(_position_topic_msg()),
                    received_at_mono=1.0,
                )
                return await super().run_recovery(request)

        rec = _RecoveryWithWs(default_ok=True)
        conn = _handshake_conn(_position_topic_msg(), fail_recv_after=3)
        await orch.run_reconnect_loop(
            transport_factory=lambda: FakePrivateWebSocketTransport(connection=conn),
            auth_signer=_Signer(),
            recovery_port=rec,
            continuous_after_recovery=True,
            stop_after_healthy_sessions=1,
            notification_port=port,
        )
        buffered = [n for n in port.notifications if n.was_recovery_buffered]
        assert buffered
        await orch.shutdown()

    asyncio.run(_run())


def test_buffer_overflow_blocks_running() -> None:
    async def _run() -> None:
        orch = PrivateWsReconnectOrchestrator(buffer_capacity=1)
        orch._set_phase(RecoveryPhase.RECOVERY_IN_PROGRESS)  # noqa: SLF001
        p = json.loads(_position_topic_msg())
        for i in range(3):
            await orch.ingest_normalized_payload({**p, "id": str(i)}, received_at_mono=float(i))
        assert orch.pending_buffer.overflow
        ok = await orch._emit_buffered_notifications()  # noqa: SLF001
        assert ok is False
        assert orch.phase == RecoveryPhase.RECOVERY_FAILED
        await orch.shutdown()

    asyncio.run(_run())


def test_overflow_during_recovery_blocks_runtime() -> None:
    async def _run() -> None:
        from hlm.exchange.bybit.websocket.private import FakeRestRecoveryPort

        orch = PrivateWsReconnectOrchestrator(
            buffer_capacity=1,
            backoff=ReconnectBackoffConfig(max_attempts=1, initial_delay_sec=0.01),
            async_sleep=_yield_sleep,
        )

        class _OverflowRecovery(FakeRestRecoveryPort):
            async def run_recovery(self, request):  # type: ignore[no-untyped-def]
                for i in range(3):
                    await orch.ingest_normalized_payload(
                        {**json.loads(_position_topic_msg()), "id": str(i)},
                        received_at_mono=float(i),
                    )
                return await super().run_recovery(request)

        await orch.run_reconnect_loop(
            transport_factory=lambda: _handshake_transport(),
            auth_signer=_Signer(),
            recovery_port=_OverflowRecovery(default_ok=True),
            continuous_after_recovery=True,
            stop_after_healthy_sessions=1,
        )
        assert orch.diagnostics.runtime_starts == 0
        await orch.shutdown()

    asyncio.run(_run())


def test_recv_exception_disconnect() -> None:
    async def _run() -> None:
        conn = _handshake_conn(_position_topic_msg(), recv_exception_after=3)
        orch = PrivateWsReconnectOrchestrator(
            heartbeat_interval_sec=3600.0,
            backoff=ReconnectBackoffConfig(max_attempts=1, initial_delay_sec=0.01),
            async_sleep=_yield_sleep,
        )
        await orch.run_reconnect_loop(
            transport_factory=lambda: FakePrivateWebSocketTransport(connection=conn),
            auth_signer=_Signer(),
            continuous_after_recovery=True,
            stop_after_healthy_sessions=1,
        )
        assert orch.diagnostics.disconnect_count >= 1
        await orch.shutdown()

    asyncio.run(_run())


def test_shutdown_during_running_bounded() -> None:
    async def _run() -> None:
        timing = PrivateWsTimingConfig(control_timeout_sec=2.0, recv_timeout_sec=0.05)
        orch = PrivateWsReconnectOrchestrator(
            lifecycle=PrivateWebSocketLifecycle(timing=timing, async_sleep=_yield_sleep),
            heartbeat_interval_sec=3600.0,
            async_sleep=_yield_sleep,
        )
        conn = _handshake_conn()
        task = asyncio.create_task(
            orch.run_reconnect_loop(
                transport_factory=lambda: FakePrivateWebSocketTransport(connection=conn),
                auth_signer=_Signer(),
                continuous_after_recovery=True,
                stop_after_healthy_sessions=99,
            )
        )
        await asyncio.sleep(0)
        await orch.shutdown()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        d = orch.diagnostics
        assert d.shutdown_duration_ms is not None
        assert d.receive_task_active is False
        assert d.heartbeat_task_active is False
        assert orch.phase == RecoveryPhase.SHUTDOWN

    asyncio.run(_run())


def test_repeated_100_reconnect_cycles_resource_bounds() -> None:
    async def _run() -> None:
        reset_fake_transport_connection_stats()
        before_tasks = _async_tasks_count()
        orch = PrivateWsReconnectOrchestrator(
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.001, max_delay_sec=0.01),
            heartbeat_interval_sec=3600.0,
            async_sleep=_yield_sleep,
        )
        n = {"c": 0}

        def factory() -> FakePrivateWebSocketTransport:
            n["c"] += 1
            return _handshake_transport()

        await orch.run_reconnect_loop(
            transport_factory=factory,
            auth_signer=_Signer(),
            continuous_after_recovery=False,
            stop_after_healthy_sessions=100,
        )
        await orch.shutdown()
        after_tasks = _async_tasks_count()
        d = orch.diagnostics
        assert d.successful_sessions == 100
        assert d.receive_task_active is False
        assert d.heartbeat_task_active is False
        assert d.worker_task_active is False
        assert after_tasks <= before_tasks + 2
        assert FAKE_TRANSPORT_CONNECTION_STATS.connects >= 100
        assert FAKE_TRANSPORT_CONNECTION_STATS.closes >= 1

    asyncio.run(_run())


def test_observability_runtime_events(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    cfg = configure_observability(force=True)

    async def _run() -> None:
        orch = PrivateWsReconnectOrchestrator(
            heartbeat_interval_sec=3600.0,
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01),
            async_sleep=_yield_sleep,
        )
        conn = _handshake_conn(_position_topic_msg(), fail_recv_after=3)
        await orch.run_reconnect_loop(
            transport_factory=lambda: FakePrivateWebSocketTransport(connection=conn),
            auth_signer=_Signer(),
            continuous_after_recovery=True,
            stop_after_healthy_sessions=1,
        )
        await orch.shutdown()

    asyncio.run(_run())
    for _ in range(20):
        text = cfg.log_path_for(ComponentId.WEBSOCKET_PRIVATE).read_text(encoding="utf-8")
        if "ws_private_runtime_start" in text and "ws_private_receive_loop_start" in text:
            break
        time.sleep(0.01)
    else:
        pytest.fail("observability log missing runtime events")
    shutdown_observability()