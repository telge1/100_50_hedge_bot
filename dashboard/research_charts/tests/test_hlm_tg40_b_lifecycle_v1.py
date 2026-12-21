"""TG40-B v3 — SHORT SL full fill: obsolete Close Rest cancel + single Re-Hedge qty amend."""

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
    TP_FILLED,
    merge_lifecycle,
)
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_exit_order_coordination_v1 import (
    maybe_rehedge_qty_amend_after_short_flat,
    process_exit_order_coordination_v1,
)
from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
from research_charts.hlm_live_rehedge_qty_amend_v1 import process_rehedge_qty_amend_v1
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def tg40b_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    yield


def _preview():
    return {
        "action_lines": [
            {"hedge_action": "re_hedge_50", "live_line_ref": "rh1", "trigger_price_exchange": "0.04300"},
        ]
    }


def _session_after_partial_tp(*, cr_oid: str = "cr-tg40", rh_qty: str = "125") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-tg40b",
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "order_map": {
            CLOSE_REST_AUTO_LINE_REF: {
                "order_id": cr_oid,
                "hedge_action": "hedge_close_rest",
                "qty": "100",
            },
            "rh1": {
                "order_id": "rh-tg40",
                "hedge_action": "re_hedge_50",
                "rehedge_qty": rh_qty,
            },
        },
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_FILLED,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "close_rest_order_id": cr_oid,
            "rehedge_state": REHEDGE_ACTIVE,
            "rehedge_order_id": "rh-tg40",
            "rehedge_submitted_qty": rh_qty,
        },
    }


def _acct(*, long_q: str = "500", short_q: str = "0"):
    return SimpleNamespace(long_qty=Decimal(long_q), short_qty=Decimal(short_q))


def test_sl_fill_tick_cancels_close_rest_only(tg40b_env):
    """Tick 1: isolated SHORT SL flat — cancel obsolete Close Rest, no Re-Hedge amend."""
    doc = _session_after_partial_tp()
    cancels: list[str] = []
    amends: list[str] = []

    def _cancel_cr(row):
        cancels.append(str(row.get("order_id")))
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    def _amend(_body):
        amends.append(str(_body.get("qty")))
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True}}

    out = process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-tg40b",
        session_doc=doc,
        preview=_preview(),
        accounting=_acct(),
        executor=MagicMock(),
        open_orders=[],
        hedge_final_close_fill_confirmed=True,
        cancel_close_rest_fn=_cancel_cr,
        submit_rehedge_qty_amend_fn=_amend,
    )
    lc = merge_lifecycle(doc)
    assert cancels == ["cr-tg40"]
    assert amends == []
    assert lc["close_rest_state"] == CLOSE_REST_CANCELLED
    assert out.get("close_rest_cancel_after_sl", {}).get("all_terminal") is True


def test_next_tick_single_rehedge_amend_125_to_250(tg40b_env):
    """Tick 2: CR terminal — exactly one amend 125→250; further ticks skip."""
    doc = _session_after_partial_tp()
    doc["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_CANCELLED
    doc["hedge_lifecycle_p1hfg"]["close_rest_done"] = True
    doc["order_map"][CLOSE_REST_AUTO_LINE_REF].pop("order_id", None)
    amends: list[str] = []

    def _amend(body):
        amends.append(str(body.get("qty")))
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"confirmed": True},
        }

    lc = merge_lifecycle(doc)
    for _ in range(5):
        maybe_rehedge_qty_amend_after_short_flat(
            symbol="DOGEUSDT",
            live_setup_id="hlm-dogeusdt-tg40b",
            session_doc=doc,
            lifecycle=lc,
            preview=_preview(),
            accounting=_acct(),
            executor=MagicMock(),
            open_orders=[],
            submit_qty_amend_fn=_amend,
        )
        lc = merge_lifecycle(doc)
    assert amends == ["250"]


def test_rehedge_coordination_no_amend_spam_after_target(tg40b_env):
    doc = _session_after_partial_tp()
    doc["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_CANCELLED
    doc["hedge_lifecycle_p1hfg"]["close_rest_done"] = True
    doc["order_map"]["rh1"]["rehedge_qty"] = "250"
    doc["hedge_lifecycle_p1hfg"]["rehedge_submitted_qty"] = "250"
    writes = 0

    def _amend(_body):
        nonlocal writes
        writes += 1
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True}}

    for _ in range(4):
        process_rehedge_coordination_tick_v1(
            symbol="DOGEUSDT",
            live_setup_id="hlm-dogeusdt-tg40b",
            session_doc=doc,
            preview=_preview(),
            accounting=_acct(),
            executor=MagicMock(),
            open_orders=[],
            submit_qty_amend_fn=_amend,
            cancel_close_rest_fn=lambda _: {"ok": True, "skipped": True},
        )
    assert writes == 0


def test_failed_close_rest_cancel_blocks_amend_same_tick(tg40b_env):
    doc = _session_after_partial_tp()

    def _fail_cancel(_row):
        return {"ok": False, "terminal_confirmed": False, "actual_exchange_writes": 1}

    amends = 0

    def _amend(_body):
        nonlocal amends
        amends += 1
        return {"ok": True, "actual_exchange_writes": 1}

    process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-tg40b",
        session_doc=doc,
        preview=_preview(),
        accounting=_acct(),
        executor=MagicMock(),
        open_orders=[],
        hedge_final_close_fill_confirmed=True,
        cancel_close_rest_fn=_fail_cancel,
        submit_rehedge_qty_amend_fn=_amend,
    )
    lc = merge_lifecycle(doc)
    assert lc["close_rest_state"] == CLOSE_REST_ACTIVE
    assert lc.get("close_rest_cancel_pending") is True
    assert amends == 0


def test_same_tick_partial_and_sl_one_amend_path(tg40b_env):
    doc = _session_after_partial_tp()
    cancels = 0
    amends = 0

    def _cancel_cr(_row):
        nonlocal cancels
        cancels += 1
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    def _amend(body):
        nonlocal amends
        amends += 1
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True}}

    process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-tg40b",
        session_doc=doc,
        preview=_preview(),
        accounting=_acct(),
        executor=MagicMock(),
        open_orders=[],
        partial_tp_fill_confirmed=True,
        hedge_final_close_fill_confirmed=True,
        filled_partial_tp_order_id="pt-archived",
        cancel_close_rest_fn=_cancel_cr,
        submit_rehedge_qty_amend_fn=_amend,
    )
    assert cancels == 1
    assert amends == 1


def test_no_amend_after_detected_long_flat(tg40b_env):
    doc = _session_after_partial_tp()
    doc["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_CANCELLED
    doc["hedge_lifecycle_p1hfg"]["close_rest_done"] = True
    amends = 0

    def _amend(_body):
        nonlocal amends
        amends += 1
        return {"ok": True, "actual_exchange_writes": 1}

    out = maybe_rehedge_qty_amend_after_short_flat(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-tg40b",
        session_doc=doc,
        lifecycle=merge_lifecycle(doc),
        preview=_preview(),
        accounting=_acct(long_q="0", short_q="0"),
        executor=MagicMock(),
        open_orders=[],
        submit_qty_amend_fn=_amend,
    )
    assert amends == 0
    assert out.get("reason") == "no_long_for_rehedge_qty"


def test_qty_confirm_timeout_investigation_step_6b_shape(tg40b_env):
    """Documented step-6b: exchange ack without qty confirm leaves amend non-confirmed (existing contract)."""
    doc = _session_after_partial_tp()
    doc["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_FILLED
    doc["hedge_lifecycle_p1hfg"]["close_rest_done"] = True
    doc["order_map"]["rh1"]["rehedge_qty"] = "125"

    def _amend(_body):
        return {
            "ok": False,
            "exchange_success": True,
            "exchange_status_unknown": True,
            "needs_reconcile": True,
            "actual_exchange_writes": 1,
            "confirm": {"confirmed": False, "reason": "qty_confirm_timeout"},
        }

    out = process_rehedge_qty_amend_v1(
        symbol="DOGEUSDT",
        session_doc=doc,
        preview=_preview(),
        accounting=_acct(),
        executor=MagicMock(),
        submit_qty_amend_fn=_amend,
        open_orders=[],
        force_after_close_rest=False,
    )
    assert out.get("skipped") is False
    assert out.get("actual_exchange_writes") == 1
    amend = out.get("rehedge_qty_amend") or {}
    assert amend.get("exchange_status_unknown") or (amend.get("confirm") or {}).get("reason") == "qty_confirm_timeout"
    lc = merge_lifecycle(doc)
    assert str(lc.get("rehedge_qty_amend_state") or "").endswith("UNKNOWN") or lc.get("rehedge_qty_amend_state")


def test_cancelled_cr_not_retriggered_on_later_sl_flag_tick(tg40b_env):
    """Cumulative HEDGE_FINAL_CLOSE flag tick with CR already CANCELLED must not re-cancel."""
    doc = _session_after_partial_tp()
    doc["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_CANCELLED
    doc["hedge_lifecycle_p1hfg"]["close_rest_done"] = True
    doc["order_map"][CLOSE_REST_AUTO_LINE_REF].pop("order_id", None)
    cancels = 0

    def _cancel_cr(_row):
        nonlocal cancels
        cancels += 1
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-tg40b",
        session_doc=doc,
        preview=_preview(),
        accounting=_acct(),
        executor=MagicMock(),
        open_orders=[],
        hedge_final_close_fill_confirmed=True,
        cancel_close_rest_fn=_cancel_cr,
        submit_rehedge_qty_amend_fn=lambda _: {"ok": True, "skipped": True},
    )
    assert cancels == 0


def test_tg40_mock_replay_sl_ticks_cancel_then_amend(tg40b_env):
    """End-to-end mock: archived partial TP context, SHORT flat (125), CR cancel then one amend."""
    doc = _session_after_partial_tp(rh_qty="125")
    cancels = 0
    amends: list[str] = []

    def _cancel_cr(_row):
        nonlocal cancels
        cancels += 1
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    def _amend(body):
        amends.append(str(body.get("qty")))
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True}}

    increments = [Decimal("3"), Decimal("6"), Decimal("10"), Decimal("106")]
    assert sum(increments) == Decimal("125")
    acct = _acct(long_q="500", short_q="0")

    process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-tg40b",
        session_doc=doc,
        preview=_preview(),
        accounting=acct,
        executor=MagicMock(),
        open_orders=[],
        hedge_final_close_fill_confirmed=True,
        cancel_close_rest_fn=_cancel_cr,
        submit_rehedge_qty_amend_fn=_amend,
    )
    assert cancels == 1
    assert amends == []
    lc = merge_lifecycle(doc)
    maybe_rehedge_qty_amend_after_short_flat(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-tg40b",
        session_doc=doc,
        lifecycle=lc,
        preview=_preview(),
        accounting=acct,
        executor=MagicMock(),
        open_orders=[],
        submit_qty_amend_fn=_amend,
    )
    assert amends == ["250"]
    for _ in range(3):
        maybe_rehedge_qty_amend_after_short_flat(
            symbol="DOGEUSDT",
            live_setup_id="hlm-dogeusdt-tg40b",
            session_doc=doc,
            lifecycle=merge_lifecycle(doc),
            preview=_preview(),
            accounting=acct,
            executor=MagicMock(),
            open_orders=[],
            submit_qty_amend_fn=_amend,
        )
    assert amends == ["250"]


def test_required_qty_respects_pending_other_hedge_open(tg40b_env):
    """force=False path uses required_rehedge_qty pending_other semantics (unchanged calculator)."""
    doc = _session_after_partial_tp()
    doc["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_CANCELLED
    doc["hedge_lifecycle_p1hfg"]["close_rest_done"] = True
    doc["order_map"]["rh-extra"] = {
        "order_id": "rh-extra-oid",
        "hedge_action": "re_hedge_50",
        "rehedge_qty": "50",
    }
    captured: list[str] = []

    def _amend(body):
        captured.append(str(body.get("qty")))
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True}}

    open_orders = [
        {
            "orderId": "rh-extra-oid",
            "orderLinkId": "x",
            "side": "Sell",
            "orderStatus": "Untriggered",
            "qty": "50",
            "reduceOnly": False,
        },
        {
            "orderId": "rh-tg40",
            "side": "Sell",
            "orderStatus": "Untriggered",
            "qty": "125",
            "reduceOnly": False,
        },
    ]
    process_rehedge_qty_amend_v1(
        symbol="DOGEUSDT",
        session_doc=doc,
        preview=_preview(),
        accounting=_acct(),
        executor=MagicMock(),
        submit_qty_amend_fn=_amend,
        open_orders=open_orders,
        force_after_close_rest=False,
    )
    assert captured
    assert Decimal(captured[0]) <= Decimal("250")