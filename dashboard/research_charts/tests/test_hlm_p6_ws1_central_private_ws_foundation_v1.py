"""P6-WS-1 — central private WebSocket foundation (fake WS, direction-neutral)."""

from __future__ import annotations

import asyncio
import json
import threading
from collections import deque
from typing import Any
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_autonomous_worker_v1 import (
    request_autonomous_private_ws_start,
    start_autonomous_worker_background,
    stop_autonomous_worker,
)
from research_charts.hlm_direction_ws_contract_v1 import (
    LONG_PRIMARY_WS,
    PHYSICAL_LONG_POSITION_IDX,
    PHYSICAL_SHORT_POSITION_IDX,
    SHORT_PRIMARY_WS,
    readiness_must_ignore_strategy_fields,
)
from research_charts.hlm_private_ws_readiness_v1 import (
    assert_ready_for_primary_entry,
    invalidate_readiness_for_epoch,
    patch_readiness,
    readiness_from_status,
)
from research_charts.hlm_private_ws_service_v1 import ensure_private_ws, on_private_ws_subscribed_sync
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_ws_v1 import HlmWorkerWsClient, ping_message


class _FakeWs:
    def __init__(self, inbound: deque[str]) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        for raw in inbound:
            self._queue.put_nowait(raw)
        self.sent: list[dict[str, Any]] = []
        self._ping_count = 0

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg.get("op") == "ping":
            self._ping_count += 1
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
def p6ws1_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WS_ENABLED", "1")
    monkeypatch.setenv("HLM_WS_FAST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_PRIVATE_WS_PING_INTERVAL_SEC", "0.15")
    monkeypatch.setenv("HLM_PRIVATE_WS_RECV_TIMEOUT_SEC", "0.2")
    monkeypatch.setenv("HLM_PRIVATE_WS_ENSURE_WAIT_SEC", "3")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_worker_ws_v1._load_credentials",
        lambda: ("k", "s"),
    )
    stop_autonomous_worker()
    yield paths
    stop_autonomous_worker()


def _enqueue_control_script(
    *,
    interleave_position: bool = False,
) -> deque[str]:
    out: deque[str] = deque()
    if interleave_position:
        out.append(
            json.dumps(
                {
                    "topic": "position.linear",
                    "data": [
                        {
                            "symbol": "DOGEUSDT",
                            "positionIdx": PHYSICAL_LONG_POSITION_IDX,
                            "size": "100",
                            "entryPrice": "0.05",
                            "side": "Buy",
                        },
                        {
                            "symbol": "DOGEUSDT",
                            "positionIdx": PHYSICAL_SHORT_POSITION_IDX,
                            "size": "50",
                            "entryPrice": "0.051",
                            "side": "Sell",
                        },
                    ],
                }
            )
        )
    out.append(json.dumps({"success": True, "op": "auth", "conn_id": "fake"}))
    out.append(json.dumps({"success": True, "op": "subscribe", "conn_id": "fake"}))
    return out


def test_direction_contract_matches_s2_indices():
    assert LONG_PRIMARY_WS.primary_position_idx == PHYSICAL_LONG_POSITION_IDX
    assert LONG_PRIMARY_WS.hedge_position_idx == PHYSICAL_SHORT_POSITION_IDX
    assert SHORT_PRIMARY_WS.primary_position_idx == PHYSICAL_SHORT_POSITION_IDX
    assert SHORT_PRIMARY_WS.hedge_position_idx == PHYSICAL_LONG_POSITION_IDX


def test_readiness_snapshot_has_no_strategy_fields(p6ws1_env):
    patch_readiness(
        {
            "connection_epoch": 1,
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "heartbeat_ok": True,
            "heartbeat_evidence_epoch": 1,
            "exchange_synced": True,
        }
    )
    snap = readiness_from_status()
    assert readiness_must_ignore_strategy_fields(snap) is True
    assert snap["overall"] == "READY"


def test_primary_entry_blocked_when_not_ready(p6ws1_env, monkeypatch):
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    patch_readiness({"overall": "NOT_READY", "connected": False})
    gate = assert_ready_for_primary_entry()
    assert gate.get("ok") is False
    assert gate.get("reason") == "private_ws_not_ready"


def test_fake_ws_auth_subscribe_interleaved_position(p6ws1_env, monkeypatch):
    inbound = _enqueue_control_script(interleave_position=True)
    received: list[dict[str, Any]] = []

    def _connect(_url: str):
        return _FakeWs(inbound)

    import websockets

    monkeypatch.setattr(websockets, "connect", _connect)
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.on_private_ws_subscribed_sync",
        lambda **kw: {"ok": True, "symbols": [], "skipped": "test"},
    )

    client = HlmWorkerWsClient(received.append)

    async def _run() -> None:
        await client.run(probe_seconds=0.6)

    asyncio.run(_run())
    assert any(m.get("topic") == "position.linear" for m in received)
    snap = readiness_from_status()
    assert snap["authenticated"] is True
    assert snap["position_subscribed"] is True
    assert snap["order_subscribed"] is True


def test_ping_updates_heartbeat(p6ws1_env, monkeypatch):
    inbound = _enqueue_control_script()
    import websockets

    holder: dict[str, Any] = {}

    def _connect(_url: str) -> _FakeWs:
        ws = _FakeWs(inbound)
        holder["ws"] = ws
        return ws

    monkeypatch.setattr(websockets, "connect", _connect)
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.on_private_ws_subscribed_sync",
        lambda **kw: patch_readiness({"exchange_synced": True, "sync_conflict": False}),
    )

    received: list[dict[str, Any]] = []
    client = HlmWorkerWsClient(received.append)

    async def _run() -> None:
        await client.run(probe_seconds=1.2)

    asyncio.run(_run())
    snap = readiness_from_status()
    fake_ws: _FakeWs = holder["ws"]
    assert any(m.get("op") == "ping" for m in fake_ws.sent)
    assert snap.get("last_pong_at")


def test_reconnect_invalidates_prior_epoch_readiness(p6ws1_env):
    patch_readiness(
        {
            "connection_epoch": 1,
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "heartbeat_ok": True,
            "exchange_synced": True,
            "overall": "READY",
        }
    )
    invalidate_readiness_for_epoch(connection_epoch=2, reason="reconnect")
    snap = readiness_from_status()
    assert snap["connection_epoch"] == 2
    assert snap["overall"] == "NOT_READY"


def test_concurrent_ensure_single_inflight(p6ws1_env, monkeypatch):
    calls = {"n": 0}

    def _req(**kw: Any) -> bool:
        calls["n"] += 1
        return True

    monkeypatch.setattr("research_charts.hlm_private_ws_service_v1.request_private_ws_connection", _req)

    results: list[dict[str, Any]] = []

    def _go() -> None:
        results.append(ensure_private_ws(symbol="DOGEUSDT", wait_timeout_sec=0.5))

    t1 = threading.Thread(target=_go)
    t2 = threading.Thread(target=_go)
    start_autonomous_worker_background()
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)
    assert calls["n"] == 1


def test_ws_start_request_survives_direction_change(p6ws1_env):
    start_autonomous_worker_background()
    request_autonomous_private_ws_start(reason="panel_open")
    assert request_autonomous_private_ws_start(reason="direction_short_selected") is True
    from research_charts.hlm_autonomous_worker_v1 import private_ws_start_requested

    assert private_ws_start_requested() is True


def test_rest_sync_accepts_both_physical_legs(p6ws1_env, monkeypatch):
    fetched: list[str] = []

    def _pos(sym: str) -> dict[str, Any]:
        fetched.append(f"pos:{sym}")
        return {
            "ok": True,
            "long": [{"positionIdx": 1, "size": "10"}],
            "short": [{"positionIdx": 2, "size": "5"}],
        }

    def _ord(sym: str) -> dict[str, Any]:
        fetched.append(f"ord:{sym}")
        return {"ok": True, "orders": []}

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _ord)
    on_private_ws_subscribed_sync(connection_epoch=3, symbol="DOGEUSDT")
    assert "pos:DOGEUSDT" in fetched
    assert "ord:DOGEUSDT" in fetched
    snap = readiness_from_status()
    assert snap["exchange_synced"] is True


def test_long_primary_and_short_primary_same_readiness_contract(p6ws1_env):
    """Strategy direction does not alter shared readiness fields (S2 idx contract)."""
    for contract in (LONG_PRIMARY_WS, SHORT_PRIMARY_WS):
        patch_readiness(
            {
                "connection_epoch": 1,
                "connected": True,
                "authenticated": True,
                "position_subscribed": True,
                "order_subscribed": True,
                "heartbeat_ok": True,
                "heartbeat_evidence_epoch": 1,
                "exchange_synced": True,
            }
        )
        snap = readiness_from_status()
        assert snap["overall"] == "READY"
        assert contract.primary_position_idx in (1, 2)
        assert readiness_must_ignore_strategy_fields(snap)


def test_autonomous_worker_starts_for_active_session_recovery(p6ws1_env, monkeypatch, tmp_path):
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    exec_dir = tmp_path / "exec"
    exec_dir.mkdir(parents=True)
    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.resolve_real_exec_dir", lambda: exec_dir)
    monkeypatch.setattr("research_charts.hlm_autonomous_session_scan_v1.resolve_real_exec_dir", lambda: exec_dir)
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-dogeusdt-recover-live",
            "real_session_active": True,
        },
        root=exec_dir,
    )
    from research_charts.hlm_autonomous_session_scan_v1 import iter_owned_real_sessions
    from research_charts.hlm_autonomous_worker_v1 import _immediate_private_ws_recovery_required, private_ws_start_requested

    assert list(iter_owned_real_sessions(root=exec_dir))
    from research_charts.hlm_autonomous_session_scan_v1 import count_owned_sessions
    from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed

    assert real_execution_armed() is True
    assert count_owned_sessions(root=exec_dir)["active_sessions"] == 1
    assert _immediate_private_ws_recovery_required() is True
    start_autonomous_worker_background()
    assert private_ws_start_requested() is True