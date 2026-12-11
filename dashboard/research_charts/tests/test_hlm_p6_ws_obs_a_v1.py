"""P6-WS OBS-A — correlation, modes, connection events, queue overflow, single raw dump."""

from __future__ import annotations

import json
from collections import deque

import pytest

from research_charts.hlm_autonomous_worker_v1 import MESSAGE_QUEUE, enqueue_ws_message
from research_charts.hlm_execution_trace_obs_v1 import (
    OBS_ENVELOPE_KEY,
    attach_receiver_envelope,
    emit_raw_private_message_once,
    get_obs,
    message_without_obs,
    record_bounded_deque_append,
    reset_obs_runtime_for_tests,
)
from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    central_trace_path,
    execution_trace_mode,
    flush_execution_trace_for_tests,
    resolve_trace_dir,
    sanitize_for_trace,
    trace_emit,
    trace_is_active,
    trace_metrics_snapshot,
    trace_ws_message_raw,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    reset_obs_runtime_for_tests()
    MESSAGE_QUEUE.clear()
    yield tmp_path
    MESSAGE_QUEUE.clear()
    reset_obs_runtime_for_tests()


def _rows(path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_normal_is_standard_compatible_alias(monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "NORMAL")
    assert execution_trace_mode() == "NORMAL"
    assert trace_is_active()


def test_debug_mode_distinct(monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "DEBUG")
    assert execution_trace_mode() == "DEBUG"


def test_unknown_mode_stays_off(monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "VERBOSE")
    assert execution_trace_mode() == "OFF"


def test_envelope_preserves_exchange_id_separately():
    raw = {"id": "exch-99", "topic": "order.linear", "data": [{"orderId": "o1"}, {"orderId": "o2"}]}
    wrapped = attach_receiver_envelope(raw, connection_epoch=7, connection_instance_id="inst-a")
    obs = get_obs(wrapped)
    assert wrapped["id"] == "exch-99"
    assert obs["exchange_message_id"] == "exch-99"
    assert obs["message_correlation_id"].startswith("hlm-mc-7-")
    assert obs["message_correlation_id"] != "exch-99"
    assert obs["data_row_count"] == 2
    assert wrapped["data"][0]["orderId"] == "o1"
    again = attach_receiver_envelope(wrapped, connection_epoch=8)
    assert get_obs(again)["message_correlation_id"] == obs["message_correlation_id"]


def test_raw_emitted_once_at_receiver(env):
    msg = {
        "id": "bybit-1",
        "topic": "execution.linear",
        "data": [{"execId": "e1", "symbol": "DOGEUSDT"}],
    }
    wrapped = attach_receiver_envelope(msg, connection_epoch=1)
    emit_raw_private_message_once(wrapped)
    emit_raw_private_message_once(wrapped)
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="hlm-doge-t-live")
    emit_raw_private_message_once(wrapped)
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id="hlm-doge-t-live")
    fallback = resolve_trace_dir() / "hlm_e2e_execution_trace.jsonl"
    rows = _rows(path) + _rows(fallback)
    raws = [r for r in rows if r.get("event_type") in ("ws_execution_raw", "ws_order_raw", "ws_position_raw")]
    assert len(raws) == 1
    payload_msg = raws[0]["payload"].get("message") or {}
    assert OBS_ENVELOPE_KEY not in payload_msg
    assert payload_msg.get("id") == "bybit-1"


def test_wallet_not_dumped_in_full(env):
    msg = {"topic": "wallet", "data": [{"coin": "USDT"}]}
    wrapped = attach_receiver_envelope(msg, connection_epoch=1)
    emit_raw_private_message_once(wrapped)
    flush_execution_trace_for_tests()
    fallback = resolve_trace_dir() / "hlm_e2e_execution_trace.jsonl"
    rows = _rows(fallback)
    assert not any("wallet" in str(r.get("payload") or {}).lower() and r.get("event_type", "").endswith("_raw") for r in rows)


def test_auth_args_redacted():
    leaked = sanitize_for_trace({"op": "auth", "args": ["api-key-value", 123, "deadbeefsignature"]})
    assert leaked["args"] == "<redacted>"
    assert "api-key-value" not in json.dumps(leaked)


def test_queue_overflow_identifies_evicted_not_incoming(env, monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "NORMAL")
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-a-live")
    dq: deque = deque(maxlen=2)
    a = attach_receiver_envelope({"id": "a", "topic": "order.linear", "data": []}, connection_epoch=1)
    b = attach_receiver_envelope({"id": "b", "topic": "order.linear", "data": []}, connection_epoch=1)
    c = attach_receiver_envelope({"id": "c", "topic": "position.linear", "data": []}, connection_epoch=1)
    record_bounded_deque_append(dq, a, queue_name="MESSAGE_QUEUE", capacity=2)
    record_bounded_deque_append(dq, b, queue_name="MESSAGE_QUEUE", capacity=2)
    record_bounded_deque_append(dq, c, queue_name="MESSAGE_QUEUE", capacity=2)
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id="obs-a-live")
    rows = _rows(path) + _rows(resolve_trace_dir() / "hlm_e2e_execution_trace.jsonl")
    overflow = [r for r in rows if r.get("event_type") == "queue_overflow"]
    assert overflow, f"metrics={trace_metrics_snapshot()} files={list(resolve_trace_dir().glob('*'))}"
    payload = overflow[-1]["payload"]
    assert payload["evicted"]["exchange_message_id"] == "a"
    assert payload["incoming"]["exchange_message_id"] == "c"
    assert payload["evicted"]["exchange_message_id"] != payload["incoming"]["exchange_message_id"]
    dropped = [r for r in rows if r.get("event_type") == "message_processing_outcome"]
    assert any(r["payload"].get("reason") == "queue_dropped" for r in dropped)


def test_correlation_survives_engine_ingest(env):
    engine = HlmWorkerEngine()
    wrapped = attach_receiver_envelope(
        {"id": "ex-7", "topic": "position.linear", "data": [{"symbol": "DOGEUSDT", "positionIdx": 1, "size": "0"}]},
        connection_epoch=3,
    )
    cid = get_obs(wrapped)["message_correlation_id"]
    engine.ingest_ws_message(wrapped)
    assert get_obs(wrapped)["message_correlation_id"] == cid
    assert wrapped["id"] == "ex-7"


def test_enqueue_does_not_alter_bybit_id(env):
    msg = {"id": "keep-me", "topic": "order.linear", "data": [{"orderId": "x"}]}
    enqueue_ws_message(msg)
    assert MESSAGE_QUEUE
    queued = MESSAGE_QUEUE[-1]
    assert queued["id"] == "keep-me"
    assert get_obs(queued)["exchange_message_id"] == "keep-me"
    assert get_obs(queued)["message_correlation_id"] != "keep-me"


def test_heartbeat_debug_hidden_in_normal(env, monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "NORMAL")
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-a-live")
    trace_emit(stage="worker", event_type="ws_heartbeat", payload={"kind": "ping_sent"})
    trace_emit(stage="worker", event_type="ws_heartbeat_timeout", payload={"kind": "pong_deadline"})
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id="obs-a-live")
    types = {r.get("event_type") for r in _rows(path)}
    assert "ws_heartbeat" not in types
    assert "ws_heartbeat_timeout" in types


def test_idle_timeout_is_debug_not_heartbeat_timeout(env, monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "DEBUG")
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-a-live")
    trace_emit(stage="worker", event_type="ws_idle_recv_timeout", payload={"heartbeat_ok": True})
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id="obs-a-live")
    types = {r.get("event_type") for r in _rows(path)}
    assert "ws_idle_recv_timeout" in types


def test_message_without_obs_strips_envelope():
    wrapped = attach_receiver_envelope({"id": "1", "topic": "order.linear"}, connection_epoch=1)
    stripped = message_without_obs(wrapped)
    assert OBS_ENVELOPE_KEY not in stripped
    assert stripped["id"] == "1"


def test_trace_file_mode_0600(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="sid-live")
    trace_emit(stage="worker", event_type="ws_disconnected", payload={"reason": "test"})
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id="sid-live")
    assert path.is_file()
    assert path.stat().st_mode & 0o077 == 0


def test_metrics_include_high_water_and_coverage(env):
    snap = trace_metrics_snapshot()
    assert "queue_high_water" in snap
    assert "dropped_critical" in snap
    assert "coverage_degraded" in snap
