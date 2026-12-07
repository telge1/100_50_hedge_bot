"""HLM execution trace — isolated end-to-end timeline (no exchange writes)."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    central_trace_path,
    flush_execution_trace_for_tests,
    maybe_wrap_order_manager_for_trace,
    trace_api_roundtrip,
    trace_ingest_frontend_batch,
    trace_session_persist,
    trace_ws_message_raw,
)
from research_charts.hlm_fast_execution_v1 import ingest_ws_message
from research_charts.hlm_hedge_cancel_position_confirm_v1 import resolve_long_position_for_hedge_tick
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    yield tmp_path


def test_full_timeline_single_trace_id(env):
    trace_id = "hlm-tr-e2e-isolated"
    sym = "DOGEUSDT"
    sid = "hlm-dogeusdt-t-live"
    bind_trace_context(trace_id=trace_id, symbol=sym, live_setup_id=sid)

    trace_ingest_frontend_batch(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "trace_id": trace_id,
            "events": [
                {
                    "stage": "chart",
                    "event_type": "drag_release",
                    "payload": {
                        "old_price": "0.10",
                        "new_price": "0.11",
                        "api_payload": {"trigger_price": "0.11"},
                        "confirmed_price": "0.11",
                    },
                }
            ],
        }
    )

    trace_api_roundtrip(
        endpoint="POST /api/research/hlm/live/preview/drag",
        body={"symbol": sym, "live_setup_id": sid, "trace_id": trace_id, "trigger_price": "0.11"},
        fn=lambda: {"ok": True, "preview": {"revision": 2}},
        symbol=sym,
        live_setup_id=sid,
    )

    class _FakeOM:
        def _get(self, path: str, params=None, timeout: int = 10, **kwargs):
            return {"retCode": 0, "result": {"list": []}}

        def _post(self, path: str, body: str, timeout: int = 10):
            return {"retCode": 0, "result": {"orderId": "e2e-1"}}

        def fetch_positions(self, symbol: str, category: str = "linear"):
            return self._get("/v5/position/list", {"category": category, "symbol": symbol})

    om = maybe_wrap_order_manager_for_trace(_FakeOM())
    om.fetch_positions(sym)

    class _Executor:
        def reconcile_positions(self, *, symbol: str) -> dict:
            return {
                "ok": True,
                "positions": {"ok": True, "long": [], "short": []},
            }

    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "entry_submit_status": "ENTRY_POSITION_FLAT_RECONCILED",
        "order_map": {},
        "accounting": {"long_qty": "0", "short_qty": "0"},
    }
    resolve_long_position_for_hedge_tick(
        symbol=sym,
        session_doc=session,
        preview={"action_lines": []},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=_Executor(),
    )

    ws_exec = {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": sym,
                "execId": "e2e-exec-1",
                "orderId": "o-e2e-1",
                "orderLinkId": "hlm-dogeusdt-t-live:live_entry",
                "side": "Buy",
                "execQty": "100",
                "execPrice": "0.11",
                "execType": "Trade",
                "execTime": "1700000000001",
                "positionIdx": 1,
                "execFee": "0.01",
                "feeCurrency": "USDT",
            }
        ],
    }
    trace_ws_message_raw({"topic": "order.linear", "data": [{"symbol": sym, "orderId": "1", "orderStatus": "Filled"}]})
    ingest_ws_message(ws_exec, seen_exec_ids=set())

    prev = dict(session)
    session["entry_submit_status"] = "ENTRY_POSITION_FLAT_RECONCILED"
    session["accounting"] = {"long_qty": "0", "short_qty": "0"}
    real_root = env / "real"
    real_root.mkdir(parents=True, exist_ok=True)
    save_real_session(session, root=real_root)

    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=sym, live_setup_id=sid)
    assert path.is_file(), "central trace jsonl missing"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows, "trace empty"
    trace_ids = {r.get("trace_id") for r in rows}
    assert trace_id in trace_ids
    types = {r.get("event_type") for r in rows}
    stages = {r.get("stage") for r in rows}
    for required_type in (
        "drag_release",
        "api_request",
        "api_response",
        "bybit_request",
        "bybit_response",
        "positions_normalize",
        "cancel_position_assessment",
        "ws_order_raw",
        "session_saved",
    ):
        assert required_type in types, f"missing event_type {required_type}"
    assert types & {"ws_execution_parsed", "ws_parser_rejected"}, "ws parser stage missing"
    assert "bybit_rest" in stages
    assert "bybit_ws_raw" in stages
    assert "ws_parser" in stages
    assert "session_persist" in stages
    _ = prev