"""Reconnect orchestration and REST recovery boundary tests."""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Any

from hlm.exchange.bybit.websocket.private import (
    FakePrivateWebSocketConnection,
    FakePrivateWebSocketTransport,
    FakeRestRecoveryPort,
    PrivateWebSocketLifecycle,
    PrivateWsReconnectOrchestrator,
    PrivateWsTimingConfig,
    RecoveryPhase,
    ReconnectBackoffConfig,
    RestRecoveryResult,
    V2_HLM_SUBSCRIPTION_TOPICS,
    compute_backoff_delay,
)


class _Signer:
    def build_auth_message(self) -> dict[str, Any]:
        return {"op": "auth", "args": ["k", 1, "s"]}


def _transport_ok() -> FakePrivateWebSocketTransport:
    return FakePrivateWebSocketTransport(
        connection=FakePrivateWebSocketConnection(
            inbound=deque(
                [
                    json.dumps({"op": "auth", "success": True}),
                    json.dumps(
                        {
                            "op": "subscribe",
                            "success": True,
                            "args": list(V2_HLM_SUBSCRIPTION_TOPICS),
                        }
                    ),
                ]
            )
        )
    )


def test_backoff_bounded_exponential() -> None:
    cfg = ReconnectBackoffConfig(initial_delay_sec=1.0, max_delay_sec=8.0, multiplier=2.0)
    assert compute_backoff_delay(1, cfg) == 1.0
    assert compute_backoff_delay(3, cfg) == 4.0
    assert compute_backoff_delay(10, cfg) == 8.0


def test_reconnect_resubscribe_and_recovery_complete() -> None:
    async def _run() -> None:
        port = FakeRestRecoveryPort(default_ok=True)
        orch = PrivateWsReconnectOrchestrator(
            lifecycle=PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=2.0)),
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_delay_sec=0.05),
        )
        n = {"count": 0}

        def _factory() -> FakePrivateWebSocketTransport:
            n["count"] += 1
            return _transport_ok()

        await orch.run_reconnect_loop(
            transport_factory=_factory,
            auth_signer=_Signer(),
            recovery_port=port,
            stop_after_healthy_sessions=1,
        )
        assert orch.phase == RecoveryPhase.RECOVERY_COMPLETE
        assert port.calls
        assert port.calls[0].force_fresh is True
        assert len(port.calls[0].scopes) >= 1
        assert n["count"] == 1
        await orch.shutdown()

    asyncio.run(_run())


def test_recovery_stale_rest_rejected() -> None:
    async def _run() -> None:
        port = FakeRestRecoveryPort(
            results=[
                RestRecoveryResult(
                    ok=False,
                    complete=False,
                    correlation_id="c1",
                    connection_generation=1,
                    evidence_fresh=False,
                    stale_cache_rejected=True,
                )
            ]
        )
        orch = PrivateWsReconnectOrchestrator(
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_attempts=1),
            lifecycle=PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=2.0)),
        )
        await orch.run_reconnect_loop(
            transport_factory=_transport_ok,
            auth_signer=_Signer(),
            recovery_port=port,
            stop_after_healthy_sessions=1,
        )
        assert orch.phase == RecoveryPhase.RECOVERY_FAILED
        assert orch.diagnostics.recovery_failures == 1
        await orch.shutdown()

    asyncio.run(_run())


def test_events_buffered_during_recovery_not_authoritative() -> None:
    async def _run() -> None:
        orch = PrivateWsReconnectOrchestrator(buffer_capacity=4)
        orch._set_phase(RecoveryPhase.RECOVERY_IN_PROGRESS)  # noqa: SLF001
        payload = {
            "topic": "order.linear",
            "id": "m1",
            "creationTime": 1,
            "data": [{"symbol": "DOGEUSDT", "orderId": "o1", "orderStatus": "New"}],
        }
        env = await orch.ingest_normalized_payload(payload, received_at_mono=1.0)
        assert env is not None
        assert env.authoritative_exchange_evidence is False
        assert len(orch.pending_buffer.events) == 1

    asyncio.run(_run())


def test_buffer_overflow_invalidates_completeness() -> None:
    async def _run() -> None:
        orch = PrivateWsReconnectOrchestrator(buffer_capacity=2)
        orch._set_phase(RecoveryPhase.RECOVERY_IN_PROGRESS)  # noqa: SLF001
        payload = {
            "topic": "order.linear",
            "creationTime": 1,
            "data": [{"symbol": "DOGEUSDT", "orderId": "x", "orderStatus": "New"}],
        }
        for i in range(3):
            p = {**payload, "id": f"m{i}"}
            await orch.ingest_normalized_payload(p, received_at_mono=float(i))
        assert orch.pending_buffer.overflow
        assert orch.diagnostics.buffer_overflows == 1

    asyncio.run(_run())


def test_repeated_cycles_no_duplicate_worker_tasks() -> None:
    async def _run() -> None:
        orch = PrivateWsReconnectOrchestrator(
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_delay_sec=0.02),
        )
        port = FakeRestRecoveryPort()
        for _ in range(3):
            await orch.run_reconnect_loop(
                transport_factory=_transport_ok,
                auth_signer=_Signer(),
                recovery_port=port,
                stop_after_healthy_sessions=1,
            )
            await orch._lifecycle.shutdown(reason="cycle_end")  # noqa: SLF001
            orch._set_phase(RecoveryPhase.DISCONNECTED)  # noqa: SLF001
        d = orch.diagnostics
        assert d.worker_task_active is False
        assert d.heartbeat_task_active is False
        assert d.receive_task_active is False
        assert d.successful_sessions == 3
        await orch.shutdown()

    asyncio.run(_run())


async def _yield_sleep(_delay: float) -> None:
    await __import__("asyncio").sleep(0)


def test_shutdown_during_backoff() -> None:
    async def _run() -> None:
        orch = PrivateWsReconnectOrchestrator(
            backoff=ReconnectBackoffConfig(initial_delay_sec=5.0, max_attempts=5),
            async_sleep=_yield_sleep,
        )
        task = asyncio.create_task(
            orch.run_reconnect_loop(
                transport_factory=_transport_ok,
                auth_signer=_Signer(),
                stop_after_healthy_sessions=99,
            )
        )
        await asyncio.sleep(0.05)
        await orch.shutdown()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert orch.phase == RecoveryPhase.SHUTDOWN

    asyncio.run(_run())


def test_generation_increments_on_each_handshake() -> None:
    async def _run() -> None:
        life = PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=2.0))
        orch = PrivateWsReconnectOrchestrator(
            lifecycle=life,
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01, max_attempts=2),
        )
        port = FakeRestRecoveryPort()
        await orch.run_reconnect_loop(
            transport_factory=_transport_ok,
            auth_signer=_Signer(),
            recovery_port=port,
            stop_after_healthy_sessions=1,
        )
        g1 = life.connection_generation
        await life.shutdown(reason="next")
        orch._set_phase(RecoveryPhase.DISCONNECTED)  # noqa: SLF001
        await orch.run_reconnect_loop(
            transport_factory=_transport_ok,
            auth_signer=_Signer(),
            recovery_port=port,
            stop_after_healthy_sessions=1,
        )
        assert life.connection_generation > g1
        await orch.shutdown()

    asyncio.run(_run())


def test_observability_recovery_logged(tmp_path, monkeypatch) -> None:
    from hlm.observability import ComponentId, configure_observability, shutdown_observability

    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    cfg = configure_observability(force=True)

    async def _run() -> None:
        orch = PrivateWsReconnectOrchestrator(
            backoff=ReconnectBackoffConfig(initial_delay_sec=0.01),
            lifecycle=PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=2.0)),
        )
        await orch.run_reconnect_loop(
            transport_factory=_transport_ok,
            auth_signer=_Signer(),
            recovery_port=FakeRestRecoveryPort(),
            stop_after_healthy_sessions=1,
        )
        await orch.shutdown()

    asyncio.run(_run())
    time.sleep(0.05)
    text = cfg.log_path_for(ComponentId.WEBSOCKET_PRIVATE).read_text(encoding="utf-8")
    assert "ws_private_recovery_phase" in text or "ws_private_stream_phase" in text
    shutdown_observability()