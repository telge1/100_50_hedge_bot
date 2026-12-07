"""Pre-live trace completion — coordinator gate, pending intent, confirmations (isolated)."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from research_charts.hlm_central_state_snapshot_v1 import S3_LONG_CONFIRMED
from research_charts.hlm_execution_trace_v1 import (
    central_trace_path,
    flush_execution_trace_for_tests,
    trace_metrics_snapshot,
)
from research_charts.hlm_live_entry_create_confirm_v1 import confirm_entry_limit_create
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_OPEN_50,
    finalize_pending_intent_from_submit_out,
    require_coordinator_write_authorization,
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    yield tmp_path


def _rows(env, sym: str, sid: str) -> list[dict]:
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=sym, live_setup_id=sid)
    assert path.is_file(), "trace file missing"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _session(sym: str, sid: str) -> dict:
    setup = sid.replace("-live", "")
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 1,
        "state_revision": 1,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "hlm_main_state": S3_LONG_CONFIRMED,
        "accounting": {"long_qty": "400", "short_qty": "0"},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PREPARED"},
        "order_map": {},
    }


def test_coordinator_write_gate_and_pending_intent_in_session_trace(env, tmp_path, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-trace-live"
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path / "ud"))
    (tmp_path / "ud").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ud" / "hlm_symbol_setups.json").write_text(
        json.dumps({sym: sid.replace("-live", "")}),
        encoding="utf-8",
    )
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path = lambda: tmp_path / "ud" / "hlm_symbol_setups.json"
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.resolve_real_exec_dir",
        lambda: tmp_path / "real",
    )
    (tmp_path / "real").mkdir(parents=True, exist_ok=True)

    doc = _session(sym, sid)
    auth = require_coordinator_write_authorization(
        session_doc=doc,
        symbol=sym,
        live_setup_id=sid,
        action=ACTION_HEDGE_OPEN_50,
        accounting_long=Decimal("400"),
        accounting_short=Decimal("0"),
        open_orders=[],
    )
    assert auth.get("authorized") is True
    action_id = auth.get("action_id")
    assert action_id

    finalize_pending_intent_from_submit_out(
        session_doc=doc,
        symbol=sym,
        live_setup_id=sid,
        action=ACTION_HEDGE_OPEN_50,
        submit_out={"ok": True, "confirm": {"conditional_confirmed": True}},
        action_id=action_id,
    )

    rows = _rows(env, sym, sid)
    types = {r.get("event_type") for r in rows}
    assert "coordinator_write_gate" in types
    assert "pending_intent_transition" in types
    gate = next(r for r in rows if r.get("event_type") == "coordinator_write_gate")
    assert gate.get("action_id") == action_id
    assert gate["payload"]["authorized"] is True
    assert gate["payload"]["requested_action"] == ACTION_HEDGE_OPEN_50

    saved = next(r for r in rows if r.get("event_type") == "session_saved")
    after_pi = (saved.get("payload") or {}).get("after") or {}
    assert after_pi.get("pending_intent") is not None
    assert after_pi["pending_intent"].get("action_id") == action_id
    assert trace_metrics_snapshot()["written"] >= 3


def test_order_create_confirm_trace_event(env):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-t-live"
    from research_charts.hlm_execution_trace_v1 import bind_trace_context

    bind_trace_context(symbol=sym, live_setup_id=sid)

    class _Om:
        def fetch_open_orders(self, symbol, category="linear"):
            return [
                {
                    "symbol": sym,
                    "orderId": "oid-1",
                    "orderLinkId": "hlm:test:live-entry:g1",
                    "orderStatus": "New",
                    "side": "Buy",
                    "positionIdx": 1,
                    "price": "0.05589",
                    "qty": "400",
                    "leavesQty": "400",
                }
            ]

    out = confirm_entry_limit_create(
        _Om(),
        symbol=sym,
        order_id="oid-1",
        order_link_id="hlm:test:live-entry:g1",
        expected_price="0.05589",
        expected_qty="400",
        open_orders=_Om().fetch_open_orders(sym),
        timeout=0.1,
    )
    assert out.get("create_confirmed")
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=sym, live_setup_id=sid)
    assert path.is_file(), f"missing trace at {path}"
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    assert any(r.get("event_type") == "order_create_confirmed" for r in rows)