"""HLM execution trace — mode, sanitization, async JSONL (isolated)."""

from __future__ import annotations

import json
import time
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_execution_trace_v1 import (
    central_trace_path,
    execution_trace_mode,
    maybe_wrap_order_manager_for_trace,
    sanitize_for_trace,
    trace_api_roundtrip,
    flush_execution_trace_for_tests,
    trace_ingest_frontend_batch,
    trace_is_active,
    trace_metrics_snapshot,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    yield tmp_path


def test_mode_off_by_default(monkeypatch):
    monkeypatch.delenv("HLM_EXECUTION_TRACE_MODE", raising=False)
    assert execution_trace_mode() == "OFF"
    assert not trace_is_active()


def test_sanitize_redacts_secrets():
    out = sanitize_for_trace({"api_key": "x", "sign": "y", "orderId": "1"})
    assert out["api_key"] == "<redacted>"
    assert out["sign"] == "<redacted>"
    assert out["orderId"] == "1"


def test_frontend_batch_writes_central_jsonl(env):
    body = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-t-live",
        "trace_id": "hlm-tr-test",
        "events": [
            {
                "stage": "chart",
                "event_type": "operator_action",
                "payload": {"action": "PREPARE_LONG", "long_qty": "500"},
            }
        ],
    }
    out = trace_ingest_frontend_batch(body)
    assert out["ok"]
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id="hlm-dogeusdt-t-live")
    assert path.is_file()
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(r.get("event_type") == "operator_action" for r in rows)


def test_api_roundtrip_emits_request_response(env):
    out = trace_api_roundtrip(
        endpoint="POST /api/research/hlm/live/start",
        body={"symbol": "DOGEUSDT", "live_setup_id": "hlm-dogeusdt-t-live"},
        fn=lambda: {"ok": True, "actual_exchange_writes": 0},
    )
    assert out["ok"]
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol="DOGEUSDT", live_setup_id="hlm-dogeusdt-t-live")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    types = {r.get("event_type") for r in rows}
    assert "api_request" in types
    assert "api_response" in types


def test_order_manager_wrap_traces_rest(env):
    om = MagicMock()
    om._post.return_value = {"retCode": 0, "result": {"orderId": "1"}}
    wrapped = maybe_wrap_order_manager_for_trace(om)
    wrapped._post("/v5/order/create", '{"a":1}')
    assert om._post.called
    assert trace_metrics_snapshot()["enqueued"] >= 2