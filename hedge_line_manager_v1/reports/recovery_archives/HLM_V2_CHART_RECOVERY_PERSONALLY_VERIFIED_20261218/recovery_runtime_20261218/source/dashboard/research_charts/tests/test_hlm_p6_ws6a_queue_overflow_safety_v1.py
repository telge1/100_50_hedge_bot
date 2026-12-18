"""P6-WS-6A — inbound MESSAGE_QUEUE overflow invalidates sync and blocks primary entry."""

from __future__ import annotations

from collections import deque

import pytest

from research_charts.hlm_execution_trace_obs_v1 import (
    attach_receiver_envelope,
    record_bounded_deque_append,
    reset_obs_runtime_for_tests,
)
from research_charts.hlm_execution_trace_v1 import bind_trace_context, flush_execution_trace_for_tests
from research_charts.hlm_private_ws_readiness_v1 import (
    assert_ready_for_primary_entry,
    mark_exchange_sync_complete,
    note_inbound_trading_message_overflow,
    patch_readiness,
    readiness_blockers,
    readiness_from_status,
)
from research_charts.hlm_worker_status_v1 import utc_now
from research_charts.hlm_private_ws_service_v1 import recover_after_message_queue_overflow
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")

    class _NoStartThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            return None

    import research_charts.hlm_private_ws_service_v1 as svc

    monkeypatch.setattr(svc.threading, "Thread", _NoStartThread)
    svc._OVERFLOW_RUNNING = False
    svc._OVERFLOW_PENDING_GEN = 0
    reset_obs_runtime_for_tests()
    yield tmp_path
    reset_obs_runtime_for_tests()


def _ready_flags(**extra):
    now = utc_now()
    body = {
        "connected": True,
        "authenticated": True,
        "position_subscribed": True,
        "order_subscribed": True,
        "heartbeat_ok": True,
        "exchange_synced": True,
        "sync_conflict": False,
        "message_queue_overflow_unresolved": False,
        "last_ping_at": now,
        "last_pong_at": now,
    }
    body.update(extra)
    return patch_readiness(body)


def test_message_queue_overflow_records_evicted_and_blocks_primary_entry(env, monkeypatch):
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    _ready_flags()
    assert assert_ready_for_primary_entry().get("ok") is True
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="ovf-live")
    dq: deque = deque(maxlen=2)
    a = attach_receiver_envelope(
        {"id": "ex-a", "topic": "execution.linear", "data": [{"symbol": "DOGEUSDT", "execId": "e-a"}]},
        connection_epoch=3,
    )
    b = attach_receiver_envelope(
        {"id": "ex-b", "topic": "order.linear", "data": [{"symbol": "DOGEUSDT", "orderId": "o-b"}]},
        connection_epoch=3,
    )
    c = attach_receiver_envelope(
        {"id": "ex-c", "topic": "position.linear", "data": [{"symbol": "DOGEUSDT", "positionIdx": 1, "size": "1"}]},
        connection_epoch=3,
    )
    record_bounded_deque_append(dq, a, queue_name="MESSAGE_QUEUE", capacity=2)
    record_bounded_deque_append(dq, b, queue_name="MESSAGE_QUEUE", capacity=2)
    evicted = record_bounded_deque_append(dq, c, queue_name="MESSAGE_QUEUE", capacity=2)
    assert evicted is a
    snap = readiness_from_status()
    assert snap["message_queue_overflow_unresolved"] is True
    assert snap["exchange_synced"] is False
    assert snap["overall"] == "NOT_READY"
    assert "message_queue_overflow" in readiness_blockers(snap)
    ident = (snap.get("last_message_queue_overflow") or {}).get("evicted") or {}
    assert ident.get("exchange_message_id") == "ex-a"
    assert ident.get("message_correlation_id")
    gate = assert_ready_for_primary_entry()
    assert gate.get("ok") is False
    assert gate.get("blocked") is True


def test_stale_sync_cannot_clear_newer_overflow(env, monkeypatch):
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    _ready_flags()
    note_inbound_trading_message_overflow(
        evicted_identity={"kind": "ws_message", "exchange_message_id": "old"},
        symbols=["DOGEUSDT"],
    )
    snap = readiness_from_status()
    gen = int(snap["message_queue_overflow_generation"])
    mark_exchange_sync_complete(connection_epoch=1, symbols=["DOGEUSDT"], overflow_generation=gen - 1)
    snap2 = readiness_from_status()
    assert snap2["message_queue_overflow_unresolved"] is True
    assert snap2["overall"] == "NOT_READY"
    mark_exchange_sync_complete(connection_epoch=1, symbols=["DOGEUSDT"], overflow_generation=gen)
    snap3 = readiness_from_status()
    assert snap3["message_queue_overflow_unresolved"] is False
    assert snap3["exchange_synced"] is True
    assert snap3["overall"] == "READY"


def test_overflow_recovery_uses_canonical_rest_once(env, monkeypatch):
    _ready_flags()
    note_inbound_trading_message_overflow(
        evicted_identity={"kind": "ws_message", "exchange_message_id": "lost-1"},
        symbols=["DOGEUSDT"],
    )
    gen = int(readiness_from_status()["message_queue_overflow_generation"])
    calls = {"pos": 0, "ord": 0}

    def _pos(symbol):
        calls["pos"] += 1
        return {"ok": True, "symbol": symbol, "long": [], "short": []}

    def _ord(symbol):
        calls["ord"] += 1
        return {"ok": True, "symbol": symbol, "orders": []}

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _ord)
    monkeypatch.setattr("research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions", lambda: [])
    out = recover_after_message_queue_overflow(overflow_generation=gen, symbols=["DOGEUSDT"])
    assert out.get("ok") is True
    assert calls["pos"] == 1
    assert calls["ord"] == 1
    assert readiness_from_status()["message_queue_overflow_unresolved"] is False


def test_wake_overflow_does_not_invalidate_exchange_sync(env):
    _ready_flags()
    dq: deque = deque(maxlen=1)
    a = ("DOGEUSDT", "sid-a", {"exec_id": "w1"})
    b = ("DOGEUSDT", "sid-b", {"exec_id": "w2"})
    record_bounded_deque_append(dq, a, queue_name="WAKE_QUEUE", capacity=1, left=True)
    record_bounded_deque_append(dq, b, queue_name="WAKE_QUEUE", capacity=1, left=True)
    snap = readiness_from_status()
    assert snap["message_queue_overflow_unresolved"] is False
    assert snap["overall"] == "READY"


def test_duplicate_overflow_recovery_jobs_are_suppressed(env, monkeypatch):
    import research_charts.hlm_private_ws_service_v1 as svc

    started = []

    class _T:
        def __init__(self, target=None, name=None, daemon=None):
            started.append(name)
            self._target = target

        def start(self):
            return None

    monkeypatch.setattr(svc.threading, "Thread", _T)
    svc._OVERFLOW_RUNNING = False
    svc._OVERFLOW_PENDING_GEN = 0
    svc.schedule_message_queue_overflow_recovery(overflow_generation=1, symbols=["DOGEUSDT"])
    svc.schedule_message_queue_overflow_recovery(overflow_generation=1, symbols=["DOGEUSDT"])
    assert started == ["hlm-ws-overflow-resync"]
    svc._OVERFLOW_RUNNING = False
    svc._OVERFLOW_PENDING_GEN = 0


def test_trace_writer_drop_does_not_change_trading_authorization(env, monkeypatch):
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    _ready_flags()
    import research_charts.hlm_execution_trace_v1 as tr

    monkeypatch.setattr(tr, "_MAX_QUEUE", 0)
    from research_charts.hlm_execution_trace_v1 import trace_emit

    bind_trace_context(symbol="DOGEUSDT", live_setup_id="ovf-live")
    trace_emit(stage="worker", event_type="ws_heartbeat_timeout", payload={"n": 1})
    flush_execution_trace_for_tests()
    snap = readiness_from_status()
    assert snap["overall"] == "READY"
    assert assert_ready_for_primary_entry().get("ok") is True
