"""Epoch-scoped private WS heartbeat — production reconnect incident reproduction."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from typing import Any

import pytest

from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed
from research_charts.hlm_private_ws_readiness_v1 import (
    assert_ready_for_primary_entry,
    heartbeat_is_valid,
    mark_exchange_sync_complete,
    patch_readiness,
    readiness_blockers,
    readiness_from_status,
    record_epoch_heartbeat_ping_sent,
    record_epoch_heartbeat_pong,
    record_epoch_heartbeat_pong_deadline_expired,
)
from research_charts.hlm_autonomous_worker_v1 import stop_autonomous_worker
from research_charts.hlm_private_ws_service_v1 import ensure_private_ws
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_status_v1 import save_worker_status
from research_charts.hlm_worker_ws_v1 import (
    BYBIT_DOCUMENTED_PONG_EXAMPLE,
    HlmWorkerWsClient,
    _is_pong_message,
    hlm_ws_topics,
)

_DOCUMENTED_PONG = {
    "retCode": 0,
    "retMsg": "OK",
    "op": "pong",
    "data": ["1711002002529"],
    "connId": "cnt5leec0hvan15eukcg-2v",
}


class _IdleThenPongWs:
    """Auth/subscribe upfront; recv blocks until app ping, then returns documented pong."""

    def __init__(self, inbound: deque[str]) -> None:
        self._initial = deque(inbound)
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg.get("op") == "ping":
            await self._queue.put(json.dumps(_DOCUMENTED_PONG))

    async def recv(self) -> str:
        if self._initial:
            return self._initial.popleft()
        return await asyncio.wait_for(self._queue.get(), timeout=30.0)

    async def __aenter__(self) -> _IdleThenPongWs:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None


class _NeverPongWs(_IdleThenPongWs):
    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)


def _control_script() -> deque[str]:
    out: deque[str] = deque()
    out.append(json.dumps({"success": True, "op": "auth"}))
    out.append(json.dumps({"success": True, "op": "subscribe", "conn_id": "fake"}))
    return out


@pytest.fixture
def hb_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "hb")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "0")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "0")
    monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "0")
    monkeypatch.setenv("HLM_PRIVATE_WS_PING_INTERVAL_SEC", "0.12")
    monkeypatch.setenv("HLM_PRIVATE_WS_RECV_TIMEOUT_SEC", "0.08")
    monkeypatch.setenv("HLM_PRIVATE_WS_PING_RESPONSE_SEC", "0.25")
    monkeypatch.setenv("HLM_PRIVATE_WS_ENSURE_WAIT_SEC", "4")
    monkeypatch.setattr("research_charts.hlm_worker_ws_v1._load_credentials", lambda: ("k", "s"))
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.on_private_ws_subscribed_sync",
        lambda **kw: mark_exchange_sync_complete(connection_epoch=int(kw["connection_epoch"]), symbols=[]),
    )
    stop_autonomous_worker()
    yield paths
    stop_autonomous_worker()


def _ready_baseline_epoch(*, epoch: int = 1, instance: str | None = "inst-a") -> None:
    patch_readiness(
        {
            "connection_epoch": epoch,
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "execution_full_subscribed": True,
            "exchange_synced": True,
            "heartbeat_ok": True,
            "heartbeat_evidence_epoch": epoch,
            "heartbeat_connection_instance_id": instance,
            "heartbeat_pong_deadline_mono": None,
        }
    )


def test_a_initial_connection_not_ready_until_first_valid_pong(hb_env):
    patch_readiness(
        {
            "connection_epoch": 1,
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "exchange_synced": True,
            "heartbeat_evidence_epoch": 0,
            "heartbeat_ok": False,
        }
    )
    snap = readiness_from_status()
    assert snap.get("overall") == "NOT_READY"
    assert "heartbeat_not_ok" in readiness_blockers(snap)
    import time

    # First ping only — still no epoch pong evidence.

    record_epoch_heartbeat_ping_sent(
        connection_epoch=1,
        connection_instance_id="inst-a",
        ping_at="2026-12-12T10:00:00Z",
        pong_deadline_mono=time.monotonic() + 5.0,
    )
    snap = readiness_from_status()
    assert heartbeat_is_valid(snap) is False
    assert snap.get("overall") == "NOT_READY"
    record_epoch_heartbeat_pong(connection_epoch=1, connection_instance_id="inst-a")
    snap = readiness_from_status()
    assert heartbeat_is_valid(snap) is True
    assert snap.get("overall") == "READY"


def test_b_established_ready_stays_ready_while_pong_pending(hb_env):
    import time

    _ready_baseline_epoch(epoch=2, instance="inst-b")
    record_epoch_heartbeat_ping_sent(
        connection_epoch=2,
        connection_instance_id="inst-b",
        ping_at="2026-12-12T10:00:20Z",
        pong_deadline_mono=time.monotonic() + 8.0,
    )
    snap = readiness_from_status()
    assert heartbeat_is_valid(snap) is True
    assert snap.get("overall") == "READY"
    assert "heartbeat_not_ok" not in readiness_blockers(snap)


def test_c_valid_pong_maintains_ready(hb_env):
    _ready_baseline_epoch(epoch=3, instance="inst-c")
    record_epoch_heartbeat_pong(connection_epoch=3, connection_instance_id="inst-c")
    snap = readiness_from_status()
    assert snap.get("overall") == "READY"
    assert heartbeat_is_valid(snap) is True


def test_d_missing_pong_past_deadline_not_ready(hb_env):
    import time

    _ready_baseline_epoch(epoch=4, instance="inst-d")
    record_epoch_heartbeat_ping_sent(
        connection_epoch=4,
        connection_instance_id="inst-d",
        ping_at="2026-12-12T10:00:20Z",
        pong_deadline_mono=time.monotonic() - 0.01,
    )
    snap = readiness_from_status()
    assert heartbeat_is_valid(snap) is False
    assert snap.get("overall") == "NOT_READY"
    record_epoch_heartbeat_pong_deadline_expired(connection_epoch=4, connection_instance_id="inst-d")
    assert readiness_from_status().get("overall") == "NOT_READY"


def test_e_obsolete_epoch_ping_does_not_touch_readiness(hb_env):
    _ready_baseline_epoch(epoch=5, instance="inst-e")
    import time

    record_epoch_heartbeat_ping_sent(
        connection_epoch=4,
        connection_instance_id="inst-e",
        ping_at="2026-12-12T10:00:20Z",
        pong_deadline_mono=time.monotonic() + 8.0,
    )
    snap = readiness_from_status()
    assert snap.get("connection_epoch") == 5
    assert heartbeat_is_valid(snap) is True
    assert snap.get("overall") == "READY"


def test_documented_bybit_pong_and_legacy_variants():
    assert _is_pong_message(_DOCUMENTED_PONG) is True
    assert _is_pong_message(BYBIT_DOCUMENTED_PONG_EXAMPLE) is True
    assert _is_pong_message({"success": True, "ret_msg": "pong", "op": "ping"}) is True
    assert _is_pong_message({"retCode": 1, "op": "pong", "retMsg": "ERR"}) is False


def test_a_incident_idle_recv_survives_then_ready(hb_env, monkeypatch):
    save_worker_status(
        {
            "private_ws_readiness": {
                "connection_epoch": 12,
                "last_ping_at": "2026-12-12T08:55:41Z",
                "last_pong_at": "2026-12-12T08:39:22Z",
                "heartbeat_ok": True,
                "heartbeat_evidence_epoch": 1,
                "connected": False,
                "overall": "NOT_READY",
            }
        }
    )
    fake_holder: dict[str, Any] = {}

    def _fake_connect(_url: str):
        fake_holder["ws"] = _IdleThenPongWs(_control_script())

        class _Mgr:
            async def __aenter__(self):
                return fake_holder["ws"]

            async def __aexit__(self, *a):
                return None

        return _Mgr()

    monkeypatch.setattr("websockets.connect", _fake_connect)
    received: list[dict] = []
    client = HlmWorkerWsClient(received.append)

    async def _run() -> None:
        task = asyncio.create_task(client.run(probe_seconds=1.2))
        await asyncio.sleep(1.15)
        client.running = False
        await asyncio.wait_for(task, timeout=3)

    asyncio.run(_run())

    snap = readiness_from_status()
    assert snap.get("connection_epoch", 0) >= 1
    assert heartbeat_is_valid(snap) is True, snap
    assert snap.get("overall") == "READY"
    assert snap.get("heartbeat_evidence_epoch") == snap.get("connection_epoch")
    assert str(snap.get("last_pong_at") or "") > "2026-12-12T08:39:22Z"


def test_f_missing_pong_triggers_not_ready(hb_env, monkeypatch):
    monkeypatch.setenv("HLM_PRIVATE_WS_PING_RESPONSE_SEC", "0.12")
    monkeypatch.setenv("HLM_PRIVATE_WS_PING_INTERVAL_SEC", "0.05")

    def _fake_connect(_url: str):
        class _Mgr:
            async def __aenter__(self):
                return _NeverPongWs(_control_script())

            async def __aexit__(self, *a):
                return None

        return _Mgr()

    monkeypatch.setattr("websockets.connect", _fake_connect)
    client = HlmWorkerWsClient(lambda _m: None)

    async def _run() -> None:
        task = asyncio.create_task(client.run(probe_seconds=0.7))
        await asyncio.sleep(0.75)
        client.running = False
        await asyncio.wait_for(task, timeout=4)

    asyncio.run(_run())
    snap = readiness_from_status()
    assert snap.get("overall") == "NOT_READY"
    assert heartbeat_is_valid(snap) is False
    assert client._hb.outstanding_ping_mono is not None or client.reconnect_count >= 1


def test_c_stale_epoch_pong_does_not_validate_current_connection(hb_env):
    received: list[dict] = []
    client = HlmWorkerWsClient(received.append)
    client.connection_epoch = 2
    client._hb.reset_for_epoch(2)
    client._hb.register_ping_sent(ping_mono=100.0)
    client._record_pong(_DOCUMENTED_PONG, epoch=1, receive_mono=100.05)
    assert client._hb.heartbeat_ok is False

    client._hb.register_ping_sent(ping_mono=200.0)
    client._record_pong(_DOCUMENTED_PONG, epoch=2, receive_mono=200.02)
    assert client._hb.heartbeat_ok is True
    patch_readiness({"connection_epoch": 2})
    record_epoch_heartbeat_pong(connection_epoch=2, connection_instance_id=client.connection_instance_id)
    snap = readiness_from_status()
    assert heartbeat_is_valid(snap) is True


def test_d_disarmed_start_still_blocked(hb_env, monkeypatch):
    assert real_execution_armed() is False
    patch_readiness(
        {
            "connection_epoch": 3,
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "execution_full_subscribed": True,
            "exchange_synced": True,
            "heartbeat_ok": True,
            "heartbeat_evidence_epoch": 3,
        }
    )
    gate = assert_ready_for_primary_entry()
    assert gate.get("skipped") == "real_execution_not_armed"


def test_ensure_response_distinguishes_ready_vs_accepted(hb_env, monkeypatch):
    monkeypatch.setattr("research_charts.hlm_autonomous_worker_v1.start_autonomous_worker_background", lambda: None)
    monkeypatch.setattr("research_charts.hlm_private_ws_service_v1.request_private_ws_connection", lambda **kw: None)
    patch_readiness(
        {
            "connection_epoch": 1,
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "exchange_synced": True,
            "heartbeat_ok": False,
        }
    )
    out = ensure_private_ws(wait_timeout_sec=0.3, reason="test")
    assert out.get("ensure_accepted") is True
    assert out.get("ready") is False
    assert out.get("overall") == "NOT_READY"
    assert out.get("ok") is True


def test_subscribe_topics_three_without_fast_exec(hb_env):
    assert hlm_ws_topics() == ("position.linear", "order.linear", "execution.linear")