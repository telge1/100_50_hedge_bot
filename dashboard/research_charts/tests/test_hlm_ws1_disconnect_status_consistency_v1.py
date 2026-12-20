"""WS-1 — legacy ws status consistency and inner reconnect loop (no outer escape)."""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Any
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_private_ws_readiness_v1 import (
    invalidate_readiness_for_epoch,
    readiness_from_status,
    sync_legacy_ws_offline_evidence,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_status_v1 import load_worker_status, save_worker_status
from research_charts.hlm_worker_ws_v1 import HlmWorkerWsClient


def _control_script() -> deque[str]:
    out: deque[str] = deque()
    out.append('{"success": true, "op": "auth"}')
    out.append('{"success": true, "op": "subscribe", "conn_id": "fake"}')
    return out


class _FakeWs:
    def __init__(self, inbound: deque[str]) -> None:
        self._initial = deque(inbound)
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []

    async def send(self, raw: str) -> None:
        self.sent.append(__import__("json").loads(raw))

    async def recv(self) -> str:
        if self._initial:
            return self._initial.popleft()
        return await asyncio.wait_for(self._queue.get(), timeout=30.0)

    async def __aenter__(self) -> _FakeWs:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


class _CloseAfterControlWs(_FakeWs):
    """Abnormal closure during session recv (after auth/subscribe)."""

    async def recv(self) -> str:
        if self._initial:
            return self._initial.popleft()
        from websockets.exceptions import ConnectionClosedError

        raise ConnectionClosedError(None, None)


@pytest.fixture
def ws1_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "ws1")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_PRIVATE_WS_CONTROL_TIMEOUT_SEC", "0.3")
    monkeypatch.setenv("HLM_PRIVATE_WS_RECV_TIMEOUT_SEC", "0.15")
    monkeypatch.setattr("research_charts.hlm_worker_ws_v1._load_credentials", lambda: ("k", "s"))
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.on_private_ws_subscribed_sync",
        lambda **kw: None,
    )
    yield paths


def test_invalidate_clears_stale_legacy_authenticated_and_streams(ws1_env):
    save_worker_status(
        {
            "private_ws_readiness": {
                "connection_epoch": 1,
                "connected": True,
                "authenticated": True,
                "position_subscribed": True,
                "order_subscribed": True,
                "overall": "READY",
            },
            "ws": {
                "connected": False,
                "authenticated": True,
                "connection_epoch": 1,
                "subscriptions": {
                    "execution.fast.linear": True,
                    "execution.linear": True,
                    "position.linear": True,
                    "order.linear": True,
                },
            },
            "streams": {
                "fast_execution": "online",
                "full_execution": "online",
                "position": "online",
                "order": "online",
            },
        }
    )
    invalidate_readiness_for_epoch(connection_epoch=3, reason="abnormal_closure", reconnect_count=2)
    st = load_worker_status()
    assert st["ws"]["connected"] is False
    assert st["ws"]["authenticated"] is False
    assert st["ws"]["connection_epoch"] == 3
    assert st["ws"]["reconnect_count"] == 2
    assert st["ws"]["subscriptions"]["position.linear"] is False
    assert st["streams"]["position"] == "offline"
    snap = readiness_from_status()
    assert snap["connection_epoch"] == 3
    assert snap["overall"] == "NOT_READY"


def test_sync_legacy_offline_matches_readiness_epoch(ws1_env):
    sync_legacy_ws_offline_evidence(connection_epoch=5, reconnect_count=1)
    st = load_worker_status()
    assert st["ws"]["connection_epoch"] == 5
    raw = st.get("private_ws_readiness") or {}
    assert int(raw.get("connection_epoch") or 0) in (0, 5)


async def _heartbeat_noop(self, ws: Any, *, epoch: int) -> None:
    return None


def test_abnormal_closure_reconnects_inside_run_with_backoff(ws1_env, monkeypatch):
    import research_charts.hlm_worker_ws_v1 as ws_mod

    sleep_delays: list[float] = []

    real_sleep = ws_mod.asyncio.sleep

    async def _fake_sleep(sec: float) -> None:
        sleep_delays.append(float(sec))
        if sec >= 5:
            return None
        await real_sleep(0)

    monkeypatch.setattr(ws_mod.asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(ws_mod.HlmWorkerWsClient, "_heartbeat_loop", _heartbeat_noop)

    attempt = {"n": 0}
    ctx = MagicMock()

    def _connect(_url: str) -> Any:
        attempt["n"] += 1
        if attempt["n"] == 1:
            return _CloseAfterControlWs(_control_script())
        return _FakeWs(_control_script())

    ctx.__aenter__ = lambda: (_connect(""), _connect(""))
    ctx.__aexit__ = lambda *a: None

    class _ConnectCM:
        def __init__(self, url: str) -> None:
            self._url = url
            self._inner = _connect(url)

        async def __aenter__(self) -> Any:
            return await self._inner.__aenter__()

        async def __aexit__(self, *args: object) -> None:
            return await self._inner.__aexit__(*args)

    import websockets

    monkeypatch.setattr(websockets, "connect", lambda url: _ConnectCM(url))

    received: list[dict[str, Any]] = []
    client = HlmWorkerWsClient(received.append)

    async def _run() -> None:
        await client.run(probe_seconds=0.35)

    asyncio.run(_run())
    assert client.reconnect_count >= 1
    assert sleep_delays and sleep_delays[0] == min(5 * client.reconnect_count, 60)


def test_control_timeout_stays_in_inner_reconnect_loop(ws1_env, monkeypatch):
    import research_charts.hlm_worker_ws_v1 as ws_mod

    class _HungAuthWs(_FakeWs):
        async def recv(self) -> str:
            await asyncio.sleep(2.0)
            return "{}"

    sleep_delays: list[float] = []

    real_sleep = ws_mod.asyncio.sleep
    client_holder: dict[str, HlmWorkerWsClient] = {}

    async def _fake_sleep(sec: float) -> None:
        sleep_delays.append(float(sec))
        if sec >= 5:
            st = load_worker_status()
            assert st["ws"]["authenticated"] is False
            assert st["ws"]["connected"] is False
            client_holder["client"].running = False
            return None
        await real_sleep(0)

    monkeypatch.setattr(ws_mod.asyncio, "sleep", _fake_sleep)
    monkeypatch.setattr(ws_mod.HlmWorkerWsClient, "_heartbeat_loop", _heartbeat_noop)

    import websockets

    monkeypatch.setattr(websockets, "connect", lambda _url: _HungAuthWs(_control_script()))

    client = HlmWorkerWsClient(lambda _m: None)
    client_holder["client"] = client

    async def _run() -> None:
        await asyncio.wait_for(client.run(probe_seconds=30.0), timeout=3.0)

    asyncio.run(_run())
    assert client.reconnect_count >= 1
    assert sleep_delays