"""Close Rest V1 — automatic create + native amend (isolated, no exchange writes)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_TRIGGER_ALREADY_CROSSED,
    TP_ACTIVE,
    merge_lifecycle,
)
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_close_rest_trigger_v1 import (
    CLOSE_REST_ENTRY_FACTOR,
    initial_close_rest_trigger,
)


@pytest.fixture(autouse=True)
def _audit_guards(monkeypatch):
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")


def test_initial_close_rest_trigger_factor():
    sym = "DOGEUSDT"
    entry = Decimal("0.04308")
    trig = Decimal(initial_close_rest_trigger(symbol=sym, confirmed_hedge_entry_price=entry))
    expected = entry * CLOSE_REST_ENTRY_FACTOR
    assert trig < entry
    assert abs(trig - expected) < Decimal("0.0001")


def test_close_rest_gate_off_skips(monkeypatch):
    monkeypatch.delenv("HLM_CLOSE_REST_EXECUTION_ENABLED", raising=False)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    doc = {
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {"first_tp_done": True, "tp_ack": True, "tp_state": TP_ACTIVE},
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=Decimal("0.04308"))
    out = process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-x-live",
        session_doc=doc,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=MagicMock(),
        partial_tp_fill_confirmed=True,
    )
    assert out.get("skipped") is True
    assert out.get("reason") == "close_rest_execution_gate_off"


def test_partial_tp_fill_creates_one_close_rest(monkeypatch):
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")

    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    submits: list[dict] = []

    def _submit(prep: dict) -> dict:
        submits.append(prep)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "cr-oid-1"},
            "order_id": "cr-oid-1",
            "request_body": prep.get("body"),
        }

    entry = Decimal("0.04308")
    preview = {
        "strategy": {
            "close_rest_offset_pct": "-0.3",
            "close_rest_offset_pct_semantics": "signed_v2",
        }
    }
    live_sid = "hlm-dogeusdt-x-live"
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": live_sid,
        "trade_generation": 1,
        "hedge_close_25_fill_confirmed": True,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "hedge_state": "HEDGE_FILLED",
            "hedge_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price": format(entry, "f"),
            "confirmed_hedge_entry_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price_source": "rest_execution_vwap",
            "confirmed_hedge_entry_final": True,
            "confirmed_hedge_entry_trade_generation": 1,
            "confirmed_hedge_entry_live_setup_id": live_sid,
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=entry)
    trig_s = initial_close_rest_trigger(
        symbol="DOGEUSDT",
        confirmed_hedge_entry_price=entry,
        strategy=preview["strategy"],
    )
    new_row = {
        "orderId": "cr-oid-1",
        "side": "Buy",
        "positionIdx": 2,
        "reduceOnly": True,
        "qty": "100",
        "triggerPrice": trig_s,
    }
    om = MagicMock()
    om.fetch_open_orders.side_effect = [[], [new_row], [new_row]]

    class _Exec:
        def _om_or_load(self):
            return om

    out = process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-x-live",
        session_doc=doc,
        accounting=acc,
        executor=_Exec(),
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04200"),
        preview=preview,
    )
    assert out.get("skipped") is False
    assert len(submits) == 1
    body = submits[0]["body"]
    assert body["side"] == "Buy"
    assert body["reduceOnly"] is True
    assert body["closeOnTrigger"] is True
    assert int(body["triggerDirection"]) == 1
    assert body["qty"] == "100"
    lc = doc["hedge_lifecycle_p1hfg"]
    assert lc.get("close_rest_state") == CLOSE_REST_ACTIVE
    assert lc.get("close_rest_order_id") == "cr-oid-1"
    bind = (out.get("close_rest_events") or [{}])[0].get("close_rest_bind") or {}
    if bind.get("bound"):
        assert doc["order_map"][CLOSE_REST_AUTO_LINE_REF]["order_id"] == "cr-oid-1"


def test_close_rest_bind_materializes_real_chart_line(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(tmp_path / "preview"))

    from research_charts.hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE, EXECUTION_STATUS_DRAFT
    from research_charts.hlm_live_close_rest_bind_v1 import bind_close_rest_after_create
    from research_charts.hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_REST_REAL
    from research_charts.tests.test_hlm_real_automatic_chart_binding_v1 import _Drawing, _workspace

    cr_d = _Drawing(
        "d-cr",
        {
            "hedge_action": "hedge_close_rest",
            "execution_status": EXECUTION_STATUS_DRAFT,
            "owner": "HLM_REAL",
            "hlm_exit_kind": KIND_HEDGE_CLOSE_REST_REAL,
        },
        price=0.043,
    )
    ws = _workspace(cr_d)
    live_sid = "hlm-dogeusdt-x-live"
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": live_sid,
        "action_lines": [
            {
                "hedge_action": "hedge_close_rest",
                "live_line_ref": CLOSE_REST_AUTO_LINE_REF,
                "sim_drawing_id": "d-cr",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.04300",
            }
        ],
        "revision": 1,
    }
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": live_sid,
        "entry_order_link_generation": 1,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"close_rest_state": CLOSE_REST_ACTIVE},
    }

    row = {
        "orderId": "cr-oid-2",
        "triggerPrice": "0.04300",
        "side": "Buy",
        "positionIdx": 2,
        "reduceOnly": True,
        "qty": "100",
    }

    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_bind_v1.fetch_open_order_rows",
        lambda *_a, **_k: [row],
    )
    out = bind_close_rest_after_create(
        session_doc=session,
        live_line_ref=CLOSE_REST_AUTO_LINE_REF,
        expected_qty=Decimal("100"),
        expected_trigger=Decimal("0.04300"),
        executor=MagicMock(),
        symbol="DOGEUSDT",
        open_orders_before=[{"orderId": "before-placeholder"}],
        preview=preview,
        trigger_direction="up",
        workspace=ws,
    )
    assert out.get("bound") is True
    assert out.get("drawing_sync", {}).get("metadata_updated") is True
    line = next(l for l in preview["action_lines"] if l.get("hedge_action") == "hedge_close_rest")
    assert line.get("exchange_status") == EXECUTION_STATUS_ACTIVE
    did = str(line.get("sim_drawing_id") or "")
    assert did
    meta = ws.drawings.get_drawing(did).metadata
    assert meta.get("hlm_exit_kind") == KIND_HEDGE_CLOSE_REST_REAL
    assert meta.get("hlm_exchange_order_id") == "cr-oid-2"


def test_automatic_close_rest_submits_without_public_ticker(monkeypatch):
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")

    def _ticker_forbidden(*_a, **_k):
        raise AssertionError("automatic close_rest must not fetch public ticker")

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        _ticker_forbidden,
    )

    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    entry = Decimal("0.04308")
    live_sid = "hlm-dogeusdt-x-live"
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": live_sid,
        "trade_generation": 1,
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "hedge_state": "HEDGE_FILLED",
            "hedge_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price": format(entry, "f"),
            "confirmed_hedge_entry_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price_source": "rest_execution_vwap",
            "confirmed_hedge_entry_final": True,
            "confirmed_hedge_entry_trade_generation": 1,
            "confirmed_hedge_entry_live_setup_id": live_sid,
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=entry)
    trig = Decimal(initial_close_rest_trigger(symbol="DOGEUSDT", confirmed_hedge_entry_price=entry, offset_pct_raw="-0.3"))
    submit = MagicMock(
        return_value={
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "cr-oid"},
        }
    )
    out = process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-x-live",
        session_doc=doc,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=submit,
        partial_tp_fill_confirmed=True,
        last_price=trig + Decimal("0.001"),
    )
    assert submit.call_count == 1
    assert out.get("deferred") is not True
    assert doc["hedge_lifecycle_p1hfg"].get("close_rest_state") != CLOSE_REST_TRIGGER_ALREADY_CROSSED
    assert out.get("actual_exchange_writes") == 1


def test_trigger_already_crossed_blocks(monkeypatch):
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")

    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    entry = Decimal("0.04308")
    live_sid = "hlm-dogeusdt-x-live"
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": live_sid,
        "trade_generation": 1,
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "hedge_state": "HEDGE_FILLED",
            "hedge_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price": format(entry, "f"),
            "confirmed_hedge_entry_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price_source": "rest_execution_vwap",
            "confirmed_hedge_entry_final": True,
            "confirmed_hedge_entry_trade_generation": 1,
            "confirmed_hedge_entry_live_setup_id": live_sid,
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=entry)
    trig = Decimal(initial_close_rest_trigger(symbol="DOGEUSDT", confirmed_hedge_entry_price=entry, offset_pct_raw="-0.3"))
    out = process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-x-live",
        session_doc=doc,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=MagicMock(),
        partial_tp_fill_confirmed=True,
        last_price=trig + Decimal("0.001"),
    )
    assert doc["hedge_lifecycle_p1hfg"].get("close_rest_state") == CLOSE_REST_TRIGGER_ALREADY_CROSSED
    assert out.get("skipped") is False
    assert out.get("actual_exchange_writes") == 0


def test_native_close_rest_amend_confirms(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_CLOSE_REST_NATIVE_AMEND", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")

    from research_charts.hlm_live_close_rest_native_amend_v1 import execute_close_rest_native_trigger_amend

    class _OM:
        def __init__(self):
            self.amend_calls = 0

        def fetch_open_orders(self, symbol, category="linear"):
            return [
                {
                    "orderId": "cr-1",
                    "triggerPrice": "0.04300",
                    "side": "Buy",
                    "positionIdx": 2,
                    "reduceOnly": True,
                    "qty": "100",
                }
            ]

    class _Executor:
        def __init__(self):
            self._om = _OM()

        def _om_or_load(self):
            return self._om

        def submit_hedge_conditional_trigger_amend(self, **kwargs):
            self._om.amend_calls += 1
            return {
                "ok": True,
                "actual_exchange_writes": 1,
                "confirm": {"confirmed": True, "trigger_price_exchange": kwargs["trigger_price"]},
            }

    sess = SimpleNamespace(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-x-live",
        exec_root=tmp_path,
        executor=_Executor(),
        _order_map={},
        _persist=MagicMock(),
    )
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-x-live",
        "order_map": {
            CLOSE_REST_AUTO_LINE_REF: {
                "order_id": "cr-1",
                "confirmed_trigger_price": "0.04300",
                "close_rest_qty": "100",
                "chart_kind": "hedge_close_rest_real",
            }
        },
        "hedge_lifecycle_p1hfg": {
            "close_rest_state": CLOSE_REST_ACTIVE,
            "close_rest_submitted_qty": "100",
            "close_rest_order_id": "cr-1",
        },
    }
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_real_session(doc, root=tmp_path)
    line = {"hedge_action": "hedge_close_rest", "trigger_direction": "up", "trigger_price_exchange": "0.04300"}
    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_amend_preflight_v1.fetch_live_price_snapshot",
        lambda sym: SimpleNamespace(last_price=Decimal("0.04200"), mark_price=None, fresh_last_price=lambda: Decimal("0.04200")),
    )
    out = execute_close_rest_native_trigger_amend(
        sess,
        live_line_ref=CLOSE_REST_AUTO_LINE_REF,
        line=line,
        new_trigger="0.04350",
        mapped_order_id="cr-1",
    )
    assert out.get("ok") is True
    assert out.get("actual_exchange_writes") == 1
    from research_charts.hlm_live_real_store_v1 import load_real_session

    reloaded = load_real_session("DOGEUSDT", "hlm-dogeusdt-x-live", root=tmp_path) or {}
    assert reloaded["hedge_lifecycle_p1hfg"].get("close_rest_manual_trigger") is True