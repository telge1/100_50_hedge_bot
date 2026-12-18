"""REAL amend intent completion — confirmed native amends finalize pending_intent to completed."""

from __future__ import annotations

import time
from decimal import Decimal

import pytest

from research_charts.hlm_central_state_snapshot_v1 import S2_ENTRY_PENDING, S4_HEDGE_PENDING, S8_HEDGE_CYCLE_ACTIVE
from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_FILLED, HEDGE_PENDING_TRIGGER, REHEDGE_ACTIVE
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_ENTRY_LIMIT_AMEND,
    ACTION_HEDGE_OPEN_50,
    ACTION_ORDER_TRIGGER_AMEND,
    ACTION_REHEDGE_QTY_AMEND,
    HlmPendingIntentConflictError,
    finalize_pending_intent_from_submit_out,
    require_coordinator_write_authorization,
    stage_pending_intent_for_write,
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    yield tmp_path


def _base_session(**over) -> dict:
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "amend-pi-live",
        "trade_generation": 1,
        "state_revision": 1,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "0",
            "snapshot_timestamp": time.time(),
        },
        "accounting": {"long_qty": "500", "short_qty": "0"},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_PENDING_TRIGGER,
            "hedge_cum_filled_qty": "0",
        },
        "order_map": {"hedge-50": {"order_id": "hedge-oid-stable"}},
        "hlm_main_state": S4_HEDGE_PENDING,
    }
    doc.update(over)
    return doc


def _confirmed_submit(action: str, order_id: str) -> dict:
    if action == ACTION_ENTRY_LIMIT_AMEND:
        return {
            "ok": True,
            "order_id": order_id,
            "price_confirmed": True,
            "confirm": {"price_confirmed": True},
            "actual_exchange_writes": 1,
        }
    if action == ACTION_ORDER_TRIGGER_AMEND:
        return {
            "ok": True,
            "order_id": order_id,
            "confirm": {"confirmed": True, "trigger_price_exchange": "0.04827"},
            "actual_exchange_writes": 1,
        }
    if action == ACTION_REHEDGE_QTY_AMEND:
        return {
            "ok": True,
            "order_id": order_id,
            "confirm": {"confirmed": True},
            "actual_exchange_writes": 1,
        }
    raise ValueError(action)


def _session_for_action(action: str) -> dict:
    oid = "hedge-oid-stable"
    if action == ACTION_ENTRY_LIMIT_AMEND:
        return _base_session(
            real_session_active=False,
            hlm_main_state=S2_ENTRY_PENDING,
            entry_submit_status="EXCHANGE_ACCEPTED",
            accounting={"long_qty": "0", "short_qty": "0"},
            order_map={"live-entry": {"order_id": "entry-oid-stable"}},
            hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": "HEDGE_PREPARED", "hedge_cum_filled_qty": "0"},
        )
    if action == ACTION_ORDER_TRIGGER_AMEND:
        return _base_session()
    if action == ACTION_REHEDGE_QTY_AMEND:
        return _base_session(
            hlm_main_state=S8_HEDGE_CYCLE_ACTIVE,
            accounting={"long_qty": "500", "short_qty": "250"},
            position_authority={
                "source": "rest_position_snapshot",
                "data_validity": "valid",
                "freshness": "fresh",
                "long_state": CONFIRMED_ACTIVE,
                "short_state": CONFIRMED_ACTIVE,
                "observed_rest_long_qty": "500",
                "observed_rest_short_qty": "250",
                "snapshot_timestamp": time.time(),
            },
            hedge_lifecycle_p1hfg={
                "schema": "p1hfg_v1",
                "hedge_state": "HEDGE_FILLED",
                "hedge_cum_filled_qty": "250",
                "close_rest_state": CLOSE_REST_FILLED,
                "close_rest_done": True,
                "rehedge_state": REHEDGE_ACTIVE,
                "first_tp_done": True,
            },
            order_map={"rehedge-auto": {"order_id": oid, "rehedge_qty": "250"}},
        )
    raise ValueError(action)


def _order_id_for_action(action: str) -> str:
    if action == ACTION_ENTRY_LIMIT_AMEND:
        return "entry-oid-stable"
    if action == ACTION_ORDER_TRIGGER_AMEND:
        return "hedge-oid-stable"
    if action == ACTION_REHEDGE_QTY_AMEND:
        return "hedge-oid-stable"
    raise ValueError(action)


@pytest.mark.parametrize(
    "action",
    [
        ACTION_ENTRY_LIMIT_AMEND,
        ACTION_ORDER_TRIGGER_AMEND,
        ACTION_REHEDGE_QTY_AMEND,
    ],
)
def test_three_confirmed_amends_complete_pending_intent_and_allow_restage(env, action):
    sym = "DOGEUSDT"
    sid = "amend-pi-live"
    order_id = _order_id_for_action(action)
    doc = _session_for_action(action)

    for n in range(3):
        action_id = f"tc-{action}-{n}"
        stage_pending_intent_for_write(
            session_doc=doc,
            symbol=sym,
            live_setup_id=sid,
            action=action,
            action_id=action_id,
        )
        if doc.get("pending_intent"):
            doc["pending_intent"]["order_id"] = order_id
            doc["pending_intent"]["trade_generation"] = doc.get("trade_generation", 1)

        submit = _confirmed_submit(action, order_id)
        pi = finalize_pending_intent_from_submit_out(
            session_doc=doc,
            symbol=sym,
            live_setup_id=sid,
            action=action,
            submit_out=submit,
            action_id=action_id,
        )
        assert pi is not None
        assert pi.get("status") == "completed"
        assert pi.get("outcome") == "amend_confirmed"
        assert str(pi.get("action_id")) == action_id
        assert submit["order_id"] == order_id


def test_stuck_acked_blocks_next_amend_reservation(env):
    doc = _session_for_action(ACTION_ORDER_TRIGGER_AMEND)
    doc["pending_intent"] = {
        "schema": "p3_pending_intent_v1",
        "action": ACTION_ORDER_TRIGGER_AMEND,
        "action_id": "tc-ORDER_TRIGGER_AMEND-stuck",
        "status": "acked",
        "trade_generation": 1,
        "order_id": "hedge-oid-stable",
    }
    with pytest.raises(HlmPendingIntentConflictError, match="pending_intent_in_flight"):
        stage_pending_intent_for_write(
            session_doc=doc,
            symbol="DOGEUSDT",
            live_setup_id="amend-pi-live",
            action=ACTION_ORDER_TRIGGER_AMEND,
            action_id="tc-ORDER_TRIGGER_AMEND-next",
        )


def test_rest_ack_without_confirm_does_not_complete_amend(env):
    doc = _session_for_action(ACTION_ENTRY_LIMIT_AMEND)
    action_id = "tc-ENTRY_LIMIT_AMEND-rest-only"
    stage_pending_intent_for_write(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="amend-pi-live",
        action=ACTION_ENTRY_LIMIT_AMEND,
        action_id=action_id,
    )
    pi = finalize_pending_intent_from_submit_out(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="amend-pi-live",
        action=ACTION_ENTRY_LIMIT_AMEND,
        submit_out={"ok": True, "order_id": "entry-oid-stable", "confirm": {}},
        action_id=action_id,
    )
    assert pi.get("status") == "unknown"
    assert pi.get("outcome") == "amend_unconfirmed"


def test_unknown_amend_submit_stays_unknown(env):
    doc = _session_for_action(ACTION_ORDER_TRIGGER_AMEND)
    auth = require_coordinator_write_authorization(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="amend-pi-live",
        action=ACTION_ORDER_TRIGGER_AMEND,
        accounting_long=Decimal("500"),
        accounting_short=Decimal("0"),
        open_orders=[],
    )
    pi = finalize_pending_intent_from_submit_out(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="amend-pi-live",
        action=ACTION_ORDER_TRIGGER_AMEND,
        submit_out={
            "ok": False,
            "exchange_status_unknown": True,
            "order_id": "hedge-oid-stable",
        },
        action_id=auth["action_id"],
    )
    assert pi.get("status") == "unknown"
    assert pi.get("outcome") == "unknown_reconciliation_required"


def test_mismatched_order_id_does_not_finalize(env):
    doc = _session_for_action(ACTION_ORDER_TRIGGER_AMEND)
    doc["pending_intent"] = {
        "schema": "p3_pending_intent_v1",
        "action": ACTION_ORDER_TRIGGER_AMEND,
        "action_id": "tc-ORDER_TRIGGER_AMEND-x",
        "status": "pending",
        "order_id": "hedge-oid-stable",
        "trade_generation": 1,
    }
    pi = finalize_pending_intent_from_submit_out(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="amend-pi-live",
        action=ACTION_ORDER_TRIGGER_AMEND,
        submit_out=_confirmed_submit(ACTION_ORDER_TRIGGER_AMEND, "other-order"),
        action_id="tc-ORDER_TRIGGER_AMEND-x",
    )
    assert pi.get("status") == "pending"


def test_three_coordinator_authorized_trigger_amends_after_completion(env):
    """Integration: completed PI must not block authorize + restage (REAL E5 pattern)."""
    sym, sid = "DOGEUSDT", "amend-pi-live"
    doc = _session_for_action(ACTION_ORDER_TRIGGER_AMEND)
    order_id = _order_id_for_action(ACTION_ORDER_TRIGGER_AMEND)

    for n in range(3):
        auth = require_coordinator_write_authorization(
            session_doc=doc,
            symbol=sym,
            live_setup_id=sid,
            action=ACTION_ORDER_TRIGGER_AMEND,
            accounting_long=Decimal("500"),
            accounting_short=Decimal("0"),
            open_orders=[],
        )
        assert auth.get("authorized"), auth
        action_id = str(auth["action_id"])
        if doc.get("pending_intent"):
            doc["pending_intent"]["order_id"] = order_id
            doc["pending_intent"]["trade_generation"] = 1

        pi = finalize_pending_intent_from_submit_out(
            session_doc=doc,
            symbol=sym,
            live_setup_id=sid,
            action=ACTION_ORDER_TRIGGER_AMEND,
            submit_out=_confirmed_submit(ACTION_ORDER_TRIGGER_AMEND, order_id),
            action_id=action_id,
        )
        assert pi.get("status") == "completed"
        assert pi.get("outcome") == "amend_confirmed"


def test_conditional_create_still_acks_not_completed(env):
    doc = _base_session()
    stage_pending_intent_for_write(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="amend-pi-live",
        action=ACTION_HEDGE_OPEN_50,
        action_id="tc-HEDGE_OPEN_50-test",
    )
    pi = finalize_pending_intent_from_submit_out(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="amend-pi-live",
        action=ACTION_HEDGE_OPEN_50,
        submit_out={"ok": True, "confirm": {"conditional_confirmed": True}},
        action_id="tc-HEDGE_OPEN_50-test",
    )
    assert pi.get("status") == "acked"
    assert pi.get("outcome") == "exchange_ack"