"""Exit order coordination — Partial TP vs Close Rest vs Re-Hedge (no exchange writes)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_CANCELLED,
    CLOSE_REST_FILLED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    TP_FILLED,
    merge_lifecycle,
    persist_lifecycle,
)
from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_exit_order_coordination_v1 import (
    cancel_obsolete_partial_tp_sibling,
    close_rest_terminal_allows_rehedge_amend,
    process_exit_order_coordination_v1,
    reconcile_active_close_rest_qty,
)
from research_charts.hlm_live_rehedge_coordination_v1 import execute_close_rest_cancel_for_rehedge
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def coord_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    yield


def _preview():
    return {
        "action_lines": [
            {"hedge_action": "hedge_close_25", "live_line_ref": "tp1", "trigger_price_exchange": "0.04400"},
            {"hedge_action": "re_hedge_50", "live_line_ref": "rh1", "trigger_price_exchange": "0.04300"},
        ]
    }


def _session_cr_pt(*, cr_oid: str = "cr-1", pt_oid: str = "pt-1") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-test-live",
        "real_session_active": True,
        "accounting": {"long_qty": "400", "short_qty": "100"},
        "hedge_close_25_fill_confirmed": True,
        "order_map": {
            CLOSE_REST_AUTO_LINE_REF: {
                "order_id": cr_oid,
                "hedge_action": "hedge_close_rest",
                "qty": "100",
            },
            "tp1": {
                "order_id": pt_oid,
                "hedge_action": "hedge_close_25",
                "partial_tp_qty": "100",
            },
            "rh1": {
                "order_id": "rh-1",
                "hedge_action": "re_hedge_50",
                "rehedge_qty": "100",
            },
        },
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "tp_order_id": pt_oid,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "close_rest_order_id": cr_oid,
            "rehedge_state": REHEDGE_ACTIVE,
        },
    }


def test_a_partial_tp_fill_cancels_close_rest_not_fake_filled(coord_env):
    """A — reused Partial TP flat short: Close Rest → CANCELLED, not FILLED."""
    doc = _session_cr_pt()
    cancels: list[str] = []

    def _cancel_cr(row):
        cancels.append(str(row.get("order_id")))
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    out = process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0")),
        executor=MagicMock(),
        open_orders=[],
        partial_tp_fill_confirmed=True,
        filled_partial_tp_order_id="pt-1",
        cancel_close_rest_fn=_cancel_cr,
        cancel_partial_tp_fn=MagicMock(),
        submit_rehedge_qty_amend_fn=lambda _: {"ok": True, "skipped": True},
    )
    lc = merge_lifecycle(doc)
    assert cancels == ["cr-1"]
    assert lc["close_rest_state"] == CLOSE_REST_CANCELLED
    assert lc.get("close_rest_superseded_by_partial_tp") is True
    assert lc["close_rest_state"] != CLOSE_REST_FILLED
    assert out.get("close_rest_cancel", {}).get("all_terminal") is True


def test_b_close_rest_fill_cancels_obsolete_partial_tp(coord_env):
    """B — Close Rest fills first → obsolete Partial TP cancelled."""
    doc = _session_cr_pt()
    pt_cancelled: list[str] = []

    def _cancel_pt(row):
        pt_cancelled.append(str(row.get("order_id")))
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0")),
        executor=MagicMock(),
        open_orders=[],
        close_rest_fill_confirmed=True,
        cancel_partial_tp_fn=_cancel_pt,
        submit_rehedge_qty_amend_fn=lambda _: {"ok": True, "actual_exchange_writes": 1},
    )
    lc = merge_lifecycle(doc)
    assert lc["close_rest_state"] == CLOSE_REST_FILLED
    assert "pt-1" in pt_cancelled
    assert doc["order_map"]["tp1"].get("order_id") is None


def test_c_rehedge_full_cancels_obsolete_partial_tp(coord_env):
    """C — full 50% hedge restored while Close Rest still active → cancel stale Partial TP."""
    doc = _session_cr_pt()
    doc["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_ACTIVE
    pt_calls: list[str] = []

    def _cancel_pt(row):
        pt_calls.append(str(row.get("order_id")))
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    out = process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        open_orders=[],
        cancel_partial_tp_fn=_cancel_pt,
    )
    assert pt_calls == ["pt-1"]
    assert out.get("partial_tp_cancel_rehedge")


def _session_cr_s8(*, cr_oid: str = "cr-1") -> dict:
    doc = _session_cr_pt(cr_oid=cr_oid)
    doc["real_session_active"] = True
    doc["trade_generation"] = 23
    lc = doc["hedge_lifecycle_p1hfg"]
    lc["tp_state"] = TP_FILLED
    lc["tp_ack"] = True
    lc["first_tp_done"] = True
    lc["hedge_state"] = "HEDGE_FILLED"
    lc["hedge_cum_filled_qty"] = "250"
    return doc


def test_d_close_rest_qty_amend_blocked_in_s6_partial_tp_pending(coord_env):
    """S6 — coordinator blocks CLOSE_REST_QTY_AMEND while partial TP is still active."""
    doc = _session_cr_pt()
    lc = merge_lifecycle(doc)
    amends: list[str] = []

    def _amend(body):
        amends.append(str(body.get("qty")))
        return {"ok": True, "actual_exchange_writes": 1}

    out = reconcile_active_close_rest_qty(
        symbol="DOGEUSDT",
        session_doc=doc,
        lifecycle=lc,
        short_qty=Decimal("80"),
        long_qty=Decimal("400"),
        submit_qty_amend_fn=_amend,
        open_orders=[{"orderId": "cr-1", "orderStatus": "New", "qty": "100"}],
    )
    assert amends == []
    assert out.get("reason") == "coordinator_close_rest_qty_amend_not_allowed"


def test_d_close_rest_qty_resized_in_s8_hedge_cycle_active(coord_env):
    """S8 — active Close Rest qty tracks remaining short when coordinator allows amend."""
    doc = _session_cr_s8()
    lc = merge_lifecycle(doc)
    amends: list[str] = []

    def _amend(body):
        amends.append(str(body.get("qty")))
        return {"ok": True, "actual_exchange_writes": 1}

    reconcile_active_close_rest_qty(
        symbol="DOGEUSDT",
        session_doc=doc,
        lifecycle=lc,
        short_qty=Decimal("80"),
        long_qty=Decimal("400"),
        submit_qty_amend_fn=_amend,
        open_orders=[{"orderId": "cr-1", "orderStatus": "New", "qty": "100"}],
    )
    assert amends == ["80"]
    assert doc["order_map"][CLOSE_REST_AUTO_LINE_REF]["qty"] == "80"


def test_e_cancel_after_fill_leaves_close_rest_active(coord_env):
    """E/F — cancel failure does not terminalize Close Rest as FILLED."""
    doc = _session_cr_pt()
    lc = merge_lifecycle(doc)
    persist_lifecycle(doc, lc)

    def _fail_cancel(_row):
        return {"ok": False, "terminal_confirmed": False, "error": "order_already_filled"}

    execute_close_rest_cancel_for_rehedge(
        symbol="DOGEUSDT",
        session_doc=doc,
        executor=None,
        cancel_fn=_fail_cancel,
        plan={"pending_cancels": [{"order_id": "cr-1"}], "pending_count": 1},
    )
    lc = merge_lifecycle(doc)
    assert lc["close_rest_state"] == CLOSE_REST_ACTIVE
    assert lc.get("close_rest_cancel_pending") is True


def test_f_close_rest_execution_no_fake_fill_on_short_flat(coord_env):
    """G companion — short flat with active Close Rest does not mark FILLED locally."""
    doc = {
        "hedge_close_25_fill_confirmed": True,
        "order_map": {CLOSE_REST_AUTO_LINE_REF: {"order_id": "cr-1", "hedge_action": "hedge_close_rest"}},
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "tp_ack": True,
            "close_rest_state": CLOSE_REST_ACTIVE,
        },
    }
    out = process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0")),
        executor=None,
        submit_close_rest_fn=MagicMock(),
        partial_tp_fill_confirmed=False,
    )
    assert merge_lifecycle(doc)["close_rest_state"] == CLOSE_REST_ACTIVE
    assert out.get("close_rest_sibling_reconcile_required") is True


def test_g_cancelled_close_rest_allows_rehedge_amend():
    """Terminal Close Rest includes CANCELLED for amend eligibility."""
    assert close_rest_terminal_allows_rehedge_amend({"close_rest_state": CLOSE_REST_CANCELLED}) is True
    assert close_rest_terminal_allows_rehedge_amend({"close_rest_state": CLOSE_REST_ACTIVE}) is False


def test_h_partial_tp_cancel_clears_binding_for_later_cycle(coord_env):
    """H — obsolete Partial TP binding cleared after confirmed cancel."""
    doc = _session_cr_pt()
    lc = merge_lifecycle(doc)

    cancel_obsolete_partial_tp_sibling(
        symbol="DOGEUSDT",
        session_doc=doc,
        lifecycle=lc,
        cancel_fn=lambda _r: {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1},
        open_orders=[],
        reason="rehedge_restored_full_hedge",
    )
    persist_lifecycle(doc, lc)
    assert doc["order_map"]["tp1"].get("order_id") is None
    assert lc.get("tp_order_id") is None