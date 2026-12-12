"""Private WS connects and reaches READY while REAL writes are disabled (panel-first ensure)."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from typing import Any

import pytest

from research_charts.hlm_autonomous_worker_v1 import start_autonomous_worker_background, stop_autonomous_worker
from research_charts.hlm_hedge_execution_gate_v1 import hedge_execution_status
from research_charts.hlm_live_gate_v1 import HlmLiveExecutionForbidden
from research_charts.hlm_live_p6_real_gate_v1 import assert_p6_exchange_writes_forbidden, real_execution_armed
from research_charts.hlm_private_ws_readiness_v1 import EXEC_FAST_TOPIC, readiness_from_status
from research_charts.hlm_private_ws_service_v1 import ensure_private_ws
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_status_v1 import save_worker_status
from research_charts.hlm_worker_ws_v1 import HlmWorkerWsClient, hlm_ws_topics


class _FakeWs:
    def __init__(self, inbound: deque[str]) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        for raw in inbound:
            self._queue.put_nowait(raw)
        self.sent: list[dict[str, Any]] = []

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg.get("op") == "ping":
            await self._queue.put(
                json.dumps({"success": True, "ret_msg": "pong", "op": "ping", "conn_id": "fake"})
            )

    async def recv(self) -> str:
        return await self._queue.get()

    async def __aenter__(self) -> _FakeWs:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


@pytest.fixture
def disarmed_ws_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "0")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "0")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "0")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WS_ENABLED", "1")
    monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_PRIVATE_WS_PING_INTERVAL_SEC", "0.12")
    monkeypatch.setenv("HLM_PRIVATE_WS_RECV_TIMEOUT_SEC", "0.25")
    monkeypatch.setenv("HLM_PRIVATE_WS_ENSURE_WAIT_SEC", "6")
    monkeypatch.setattr(
        "research_charts.hlm_worker_ws_v1._load_credentials",
        lambda: ("k", "s"),
    )
    # Stale prior-deployment ws evidence (must not satisfy READY without a live reconnect).
    save_worker_status(
        {
            "ws": {
                "connected": True,
                "authenticated": True,
                "subscriptions": {
                    EXEC_FAST_TOPIC: True,
                    "execution.linear": True,
                    "position.linear": True,
                    "order.linear": True,
                },
                "last_event_at": "2026-12-11T13:00:24Z",
            },
            "private_ws_readiness": {
                "connection_epoch": 0,
                "connected": True,
                "authenticated": True,
                "position_subscribed": True,
                "order_subscribed": True,
                "exchange_synced": True,
                "overall": "READY",
            },
        }
    )
    stop_autonomous_worker()
    yield paths
    stop_autonomous_worker()


def test_disarmed_panel_ensure_private_ws_ready_three_topics_no_exchange_writes(disarmed_ws_env, monkeypatch):
    assert real_execution_armed() is False
    assert hedge_execution_status()["hedge_execution_writes_allowed"] is False

    inbound: deque[str] = deque(
        [
            json.dumps({"success": True, "op": "auth", "conn_id": "fake"}),
            json.dumps({"success": True, "op": "subscribe", "conn_id": "fake"}),
        ]
    )
    holders: dict[str, Any] = {}

    def _connect(_url: str) -> _FakeWs:
        ws = _FakeWs(inbound)
        holders["ws"] = ws
        return ws

    import websockets

    monkeypatch.setattr(websockets, "connect", _connect)
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.on_private_ws_subscribed_sync",
        lambda **kw: __import__(
            "research_charts.hlm_private_ws_readiness_v1", fromlist=["patch_readiness"]
        ).patch_readiness({"exchange_synced": True, "sync_conflict": False}),
    )

    start_autonomous_worker_background()
    out = ensure_private_ws(symbol="DOGEUSDT", wait_timeout_sec=5.0, reason="panel_open")
    snap = readiness_from_status()

    assert out.get("ready") is True or snap.get("overall") == "READY"
    assert out.get("overall") == "READY"
    assert snap["authenticated"] is True
    assert snap["position_subscribed"] is True
    assert snap["order_subscribed"] is True
    assert snap["execution_full_subscribed"] is True
    assert snap.get("execution_fast_subscribed") is False
    assert int(snap.get("connection_epoch") or 0) > 0
    assert snap.get("heartbeat_ok") is True
    assert snap.get("exchange_synced") is True

    topics = list(hlm_ws_topics())
    assert topics == ["position.linear", "order.linear", "execution.linear"]
    fake_ws: _FakeWs = holders["ws"]
    sub_msgs = [m for m in fake_ws.sent if m.get("op") == "subscribe"]
    assert sub_msgs
    assert sub_msgs[0].get("args") == topics

    with pytest.raises(HlmLiveExecutionForbidden):
        assert_p6_exchange_writes_forbidden()

    from research_charts.hlm_private_ws_readiness_v1 import assert_ready_for_primary_entry

    entry_gate = assert_ready_for_primary_entry()
    assert entry_gate.get("skipped") == "real_execution_not_armed"