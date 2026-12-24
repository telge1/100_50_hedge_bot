"""Partial TP native amend candidate — resolve, bind, overlay, amend (fake exchange)."""

from __future__ import annotations

import json
import os
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager


@pytest.fixture(autouse=True)
def _clear_exchange_write_forbid(monkeypatch):
    for key in ("HLM_FORBID_LIVE_EXCHANGE_WRITES", "HLM_AUDIT_READ_ONLY", "HLM_DIAGNOSTIC_READ_ONLY"):
        monkeypatch.delenv(key, raising=False)
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("HLM_TEST_ISOLATION_ACTIVE") == "1":
        monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


def _partial_tp_row(*, oid: str = "ptp-1", trig: str = "0.04400", qty: str = "100") -> dict:
    return {
        "orderId": oid,
        "symbol": "DOGEUSDT",
        "side": "Buy",
        "positionIdx": 2,
        "reduceOnly": True,
        "orderStatus": "Untriggered",
        "triggerPrice": trig,
        "qty": qty,
        "orderType": "Market",
    }


def _short_primary_partial_tp_row(*, oid: str = "ptp-short-1", trig: str = "0.04400", qty: str = "100") -> dict:
    return {
        "orderId": oid,
        "symbol": "DOGEUSDT",
        "side": "Sell",
        "positionIdx": 1,
        "reduceOnly": True,
        "orderStatus": "Untriggered",
        "triggerPrice": trig,
        "qty": qty,
        "orderType": "Market",
    }


def test_resolve_new_partial_tp_order_short_primary_long_leg():
    from research_charts.hlm_live_partial_tp_order_resolve_v1 import resolve_new_partial_tp_order

    before: list = []
    after = [_short_primary_partial_tp_row(oid="ptp-short-new", trig="0.04500", qty="50")]
    out = resolve_new_partial_tp_order(
        symbol="DOGEUSDT",
        open_orders_before=before,
        open_orders_after=after,
        expected_qty=Decimal("50"),
        expected_trigger=Decimal("0.04500"),
        expected_side="Sell",
        expected_position_idx=1,
    )
    assert out.get("ok") is True
    assert out["order_id"] == "ptp-short-new"


def test_resolve_rejects_wrong_side_or_position_idx():
    from research_charts.hlm_live_partial_tp_order_resolve_v1 import resolve_new_partial_tp_order

    row = _short_primary_partial_tp_row(oid="ptp-short-new", trig="0.04500", qty="50")
    out = resolve_new_partial_tp_order(
        symbol="DOGEUSDT",
        open_orders_before=[],
        open_orders_after=[row],
        expected_qty=Decimal("50"),
        expected_trigger=Decimal("0.04500"),
        expected_side="Buy",
        expected_position_idx=2,
    )
    assert out.get("ok") is False
    assert out.get("reason") == "partial_tp_order_not_found"


def test_resolve_new_partial_tp_order_diff():
    from research_charts.hlm_live_partial_tp_order_resolve_v1 import resolve_new_partial_tp_order

    before = [_partial_tp_row(oid="other")]
    after = before + [_partial_tp_row(oid="ptp-new", trig="0.04500", qty="50")]
    out = resolve_new_partial_tp_order(
        symbol="DOGEUSDT",
        open_orders_before=before,
        open_orders_after=after,
        expected_qty=Decimal("50"),
        expected_trigger=Decimal("0.04500"),
    )
    assert out.get("ok") is True
    assert out["order_id"] == "ptp-new"
    assert out["match_source"] == "open_orders_diff"


def test_resolve_ambiguous_blocked():
    from research_charts.hlm_live_partial_tp_order_resolve_v1 import resolve_new_partial_tp_order

    before: list = []
    after = [
        _partial_tp_row(oid="a", trig="0.04500", qty="50"),
        _partial_tp_row(oid="b", trig="0.04500", qty="50"),
    ]
    out = resolve_new_partial_tp_order(
        symbol="DOGEUSDT",
        open_orders_before=before,
        open_orders_after=after,
        expected_qty=Decimal("50"),
        expected_trigger=Decimal("0.04500"),
    )
    assert out.get("ok") is False
    assert out.get("reason") == "partial_tp_order_ambiguous"


def test_bind_partial_tp_polls_delayed_open_order(monkeypatch):
    calls = {"n": 0}

    class _DelayedOM(BybitOrderManager):
        def __init__(self) -> None:
            super().__init__("", "")

        def fetch_open_orders(self, symbol, category="linear"):
            calls["n"] += 1
            if calls["n"] < 3:
                return []
            return [_partial_tp_row()]

    monkeypatch.setattr("research_charts.hlm_live_partial_tp_bind_v1.time.sleep", lambda _s: None)
    ex = MagicMock()
    ex._om_or_load = lambda: _DelayedOM()
    ex.reconcile_positions = MagicMock(return_value={})
    session: dict = {"entry_order_link_generation": 1, "order_map": {}, "hedge_lifecycle_p1hfg": {}}
    line = {"hedge_action": "hedge_close_25", "sim_drawing_id": "d-tp"}
    preview = {"action_lines": [line], "revision": 1, "symbol": "DOGEUSDT", "live_setup_id": "x-live"}
    from research_charts.hlm_live_partial_tp_bind_v1 import bind_partial_tp_after_create

    out = bind_partial_tp_after_create(
        session_doc=session,
        preview=preview,
        live_line_ref="close-ref",
        line=line,
        expected_qty=Decimal("100"),
        expected_trigger=Decimal("0.04400"),
        executor=ex,
        symbol="DOGEUSDT",
        open_orders_before=[],
    )
    assert out.get("bound") is True
    assert calls["n"] >= 3
    assert line.get("exchange_status") == "ACTIVE"
    assert line.get("exchange_order_id") == "ptp-1"


def test_bind_partial_tp_after_create(monkeypatch, tmp_path):
    class _OM(BybitOrderManager):
        def __init__(self) -> None:
            super().__init__("", "")
            self._rows = [_partial_tp_row()]

        def fetch_open_orders(self, symbol, category="linear"):
            return list(self._rows)

    om = _OM()
    ex = MagicMock()
    ex._om_or_load = lambda: om
    ex.reconcile_positions = MagicMock(return_value={})

    session: dict = {"entry_order_link_generation": 3, "order_map": {}, "hedge_lifecycle_p1hfg": {}}
    line = {"hedge_action": "hedge_close_25", "sim_drawing_id": "d-tp"}
    preview = {"action_lines": [line]}
    from research_charts.hlm_live_partial_tp_bind_v1 import bind_partial_tp_after_create

    out = bind_partial_tp_after_create(
        session_doc=session,
        preview=preview,
        live_line_ref="close-ref",
        line=line,
        expected_qty=Decimal("100"),
        expected_trigger=Decimal("0.04400"),
        executor=ex,
        symbol="DOGEUSDT",
        open_orders_before=[],
    )
    assert out.get("bound") is True
    assert session["order_map"]["close-ref"]["order_id"] == "ptp-1"
    assert session["order_map"]["close-ref"]["chart_kind"] == "hedge_close_25_real"
    assert session["hedge_lifecycle_p1hfg"]["tp_order_id"] == "ptp-1"
    assert line.get("exchange_status") == "ACTIVE"


def test_partial_tp_amend_gate_off_blocks_preflight(monkeypatch):
    monkeypatch.delenv("HLM_PARTIAL_TP_NATIVE_AMEND", raising=False)
    from research_charts.hlm_live_partial_tp_amend_preflight_v1 import partial_tp_amend_preflight

    out = partial_tp_amend_preflight(
        symbol="DOGEUSDT",
        session={"hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_state": "TP_ACTIVE"}, "order_map": {"r": {"order_id": "x"}}},
        line={"trigger_direction": "up"},
        live_line_ref="r",
        new_trigger_raw=Decimal("0.046"),
    )
    assert out.get("ok") is False
    assert out.get("reason") == "real_partial_tp_amend_blocked_no_safe_path"


class _TriggerAmendOM(BybitOrderManager):
    def __init__(self, rows: list[dict]) -> None:
        super().__init__("", "")
        self._open = rows
        self.amend_calls: list[dict] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body)
        if path == "/v5/order/amend":
            self.amend_calls.append(data)
            oid = str(data.get("orderId") or "")
            tp = data.get("triggerPrice")
            for row in self._open:
                if str(row.get("orderId")) == oid and tp is not None:
                    row["triggerPrice"] = str(tp)
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_open_orders(self, symbol, category="linear"):
        return list(self._open)


def test_native_partial_tp_amend_confirms(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path / "exec"))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(tmp_path / "preview"))
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")

    from research_charts.hlm_live_partial_tp_native_amend_v1 import execute_partial_tp_native_trigger_amend
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
    from research_charts.hlm_live_real_store_v1 import save_real_session

    sym = "DOGEUSDT"
    sid = "hlm-t-live"
    (tmp_path / "exec").mkdir(parents=True, exist_ok=True)
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": True,
            "entry_order_link_generation": 1,
            "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_state": "TP_ACTIVE", "tp_submitted_qty": "100"},
            "order_map": {
                "close-ref": {
                    "order_id": "ptp-1",
                    "confirmed_trigger_price": "0.04400",
                    "chart_kind": "hedge_close_25_real",
                    "partial_tp_qty": "100",
                }
            },
        },
        root=tmp_path / "exec",
    )

    om = _TriggerAmendOM([_partial_tp_row(trig="0.04400")])
    ex = HlmLiveRealExecutor(order_manager=om)
    sess = MagicMock()
    sess.symbol = sym
    sess.live_setup_id = sid
    sess.exec_root = tmp_path / "exec"
    sess.executor = ex
    sess.preview = {"action_lines": [{"live_line_ref": "close-ref", "trigger_direction": "up"}]}
    sess._persist = MagicMock()

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot
    import time

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda _s: LivePriceSnapshot(
            symbol="DOGEUSDT",
            last_price=Decimal("0.04000"),
            mark_price=None,
            source="test",
            fetched_at=time.time(),
        ),
    )

    out = execute_partial_tp_native_trigger_amend(
        sess,
        live_line_ref="close-ref",
        line={"trigger_direction": "up", "trigger_price_exchange": "0.04400"},
        new_trigger="0.04550",
        mapped_order_id="ptp-1",
    )
    assert out.get("ok") is True
    assert out.get("actual_exchange_writes") == 1
    assert len(om.amend_calls) == 1
    assert om.amend_calls[0].get("triggerPrice") == "0.04550"
    assert om._open[0]["triggerPrice"] == "0.04550"


def test_build_real_partial_tp_overlay_locked_without_gate(monkeypatch):
    monkeypatch.delenv("HLM_PARTIAL_TP_NATIVE_AMEND", raising=False)
    from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay

    row = build_real_partial_tp_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-x-live",
        session={
            "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_state": "TP_ACTIVE", "tp_submitted_qty": "100"},
            "order_map": {
                "c": {
                    "order_id": "ptp-1",
                    "confirmed_trigger_price": "0.044",
                    "chart_kind": "hedge_close_25_real",
                }
            },
        },
        preview={
            "action_lines": [
                {"hedge_action": "hedge_close_25", "live_line_ref": "c", "trigger_price_exchange": "0.044"}
            ]
        },
    )
    assert row is not None
    meta = row.get("metadata") or {}
    assert meta.get("hlm_exit_kind") == "hedge_close_25_real"
    assert meta.get("draggable") is False
    assert meta.get("locked") is True


def test_build_real_partial_tp_overlay_draggable_when_bound(monkeypatch):
    monkeypatch.setenv("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
    from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay

    row = build_real_partial_tp_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d-live",
        session={
            "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_state": "TP_ACTIVE", "tp_submitted_qty": "125"},
            "order_map": {
                "ll-tp": {
                    "order_id": "772e008f-ccef-4c28-93c4-9679c8226ee2",
                    "drawing_id": "d-fff89be50f08",
                    "confirmed_trigger_price": "0.04767",
                    "hedge_action": "hedge_close_25",
                    "chart_kind": "hedge_close_25_real",
                }
            },
        },
        preview={
            "action_lines": [
                {"hedge_action": "hedge_close_25", "live_line_ref": "stale-ref", "trigger_price_exchange": "0.04760"}
            ]
        },
    )
    assert row is not None
    meta = row.get("metadata") or {}
    assert meta.get("order_id") == "772e008f-ccef-4c28-93c4-9679c8226ee2"
    assert meta.get("exchange_order_id") == "772e008f-ccef-4c28-93c4-9679c8226ee2"
    assert meta.get("drawing_id") == "d-fff89be50f08"
    assert meta.get("live_line_ref") == "ll-tp"
    assert meta.get("draggable") is True
    assert meta.get("locked") is False


def test_build_real_partial_tp_overlay_unresolved_without_order_id(monkeypatch):
    monkeypatch.setenv("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
    from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay

    row = build_real_partial_tp_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-x-live",
        session={
            "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_state": "TP_ACTIVE"},
            "order_map": {"ll-tp": {"hedge_action": "hedge_close_25", "chart_kind": "hedge_close_25_real"}},
        },
        preview={
            "action_lines": [
                {"hedge_action": "hedge_close_25", "live_line_ref": "ll-tp", "trigger_price_exchange": "0.04767"}
            ]
        },
    )
    assert row is not None
    meta = row.get("metadata") or {}
    assert meta.get("draggable") is False
    assert meta.get("locked") is True
    assert meta.get("execution_status") == "UNRESOLVED"
    assert not meta.get("order_id")


def test_append_real_partial_tp_overlay_single_canonical_id(monkeypatch):
    monkeypatch.setenv("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    from research_charts.hlm_live_partial_tp_overlay_v1 import append_real_partial_tp_overlay

    sym = "DOGEUSDT"
    sess = {
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_state": "TP_ACTIVE", "tp_submitted_qty": "125"},
        "order_map": {
            "ll-tp": {
                "order_id": "tp-order-1",
                "drawing_id": "d-tp-bind",
                "confirmed_trigger_price": "0.04767",
                "hedge_action": "hedge_close_25",
                "chart_kind": "hedge_close_25_real",
            }
        },
    }
    preview = {
        "action_lines": [
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "ll-tp",
                "trigger_price_exchange": "0.04767",
                "sim_drawing_id": "d-tp-bind",
            }
        ]
    }
    monkeypatch.setattr("research_charts.hlm_live_gate_v1.live_preview_enabled", lambda: True)
    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.setup_id_for_symbol", lambda _s: "hlm-drag-test")
    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.load_real_session", lambda _sym, _sid: sess)
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda _sym, _sid, root=None: preview,
    )
    monkeypatch.setattr("research_charts.hlm_live_store_v1.resolve_live_preview_dir", lambda: None)
    base: list = []
    out1 = append_real_partial_tp_overlay(base, symbol=sym)
    out2 = append_real_partial_tp_overlay(out1, symbol=sym)
    canonical = [o for o in out2 if (o.get("metadata") or {}).get("hlm_exit_kind") == "hedge_close_25_real"]
    assert len(canonical) == 1
    assert canonical[0].get("metadata", {}).get("order_id") == "tp-order-1"
    assert canonical[0].get("metadata", {}).get("draggable") is True