"""P4 trade coordinator — shadow decisions and matrix transitions."""

from __future__ import annotations

import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_state_snapshot_v1 import (
    S5_HEDGE_CONFIRMED,
    S6_PARTIAL_TP_PENDING,
    S7_PARTIAL_TP_COMPLETE,
    S9_EXIT_RECONCILIATION,
    S10_COMPLETED,
)
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    TP_FILLED,
)
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_CLOSE_25,
    ACTION_HEDGE_CLOSE_REST,
    ACTION_HEDGE_OPEN_50,
    ACTION_OPENING_HEDGE_CANCEL,
    ACTION_RE_HEDGE_50,
    ACTION_WAIT,
    compare_coordinator_shadow,
    evaluate_trade_coordinator,
    infer_legacy_primary_action_from_p1hfg_out,
    run_trade_coordinator_shadow_for_p1hfg,
)


def _session(**over) -> dict:
    base = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "p4-coord-live",
        "trade_generation": 1,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "accounting": {"long_qty": "500", "short_qty": "250"},
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "250",
            "snapshot_timestamp": 9_999_999_999.0,
            "symbol": "DOGEUSDT",
            "live_setup_id": "p4-coord-live",
            "trade_generation": 1,
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        },
    }
    base.update(over)
    return base


def _preview() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "live_setup_id": "p4-coord-live",
        "strategy": {"planned_long_qty": "500", "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "hedge-50",
                "sim_drawing_id": "d-open-50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.1",
            },
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "hedge-25",
                "sim_drawing_id": "d-close-25",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.11",
            },
        ],
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_SHADOW", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    return {}


def test_s3_recommends_hedge_open(env):
    doc = _session(
        accounting={"long_qty": "500", "short_qty": "0"},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "0",
            "snapshot_timestamp": 9_999_999_999.0,
        },
        hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": "HEDGE_PREPARED", "hedge_cum_filled_qty": "0"},
    )
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        accounting_long=Decimal("500"),
        accounting_short=Decimal("0"),
        open_orders=[],
    )
    assert out["primary_next_action"] == ACTION_HEDGE_OPEN_50


def test_s5_recommends_partial_tp(env):
    doc = _session()
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        accounting_long=Decimal("500"),
        accounting_short=Decimal("250"),
        open_orders=[],
    )
    assert out["main_state"] == S5_HEDGE_CONFIRMED
    assert out["primary_next_action"] == ACTION_HEDGE_CLOSE_25


def test_s6_rehedge_after_tp_ack_blocks_close_rest(env):
    doc = _session(
        order_map={"hedge-25": {"order_id": "tp-order-1", "hedge_action": "hedge_close_25"}},
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "first_tp_done": True,
            "tp_order_id": "tp-order-1",
            "rehedge_state": None,
        },
    )
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        open_orders=[],
    )
    assert out["main_state"] == S6_PARTIAL_TP_PENDING
    assert out["primary_next_action"] == ACTION_RE_HEDGE_50
    blocked = {b["action"] for b in out["blocked_actions"]}
    assert ACTION_HEDGE_CLOSE_REST in blocked


def test_s7_close_rest_only_after_partial_tp_fill(env):
    doc = _session(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
        },
    )
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        open_orders=[],
    )
    assert out["main_state"] == S7_PARTIAL_TP_COMPLETE
    assert out["primary_next_action"] == ACTION_HEDGE_CLOSE_REST
    allowed = {a["action"] for a in out.get("allowed_actions") or []}
    assert ACTION_HEDGE_CLOSE_25 in allowed


def test_s9_cancel_policy(env):
    now = time.time()
    doc = _session(
        accounting={"long_qty": "0", "short_qty": "50"},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "50",
            "snapshot_timestamp": now,
            "symbol": "DOGEUSDT",
            "live_setup_id": "p4-coord-live",
            "trade_generation": 1,
        },
    )
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        accounting_long=Decimal("0"),
        accounting_short=Decimal("50"),
        open_orders=[],
    )
    assert out["main_state"] == S9_EXIT_RECONCILIATION
    assert out["primary_next_action"] == ACTION_OPENING_HEDGE_CANCEL


def test_s10_blocks_new_orders(env):
    doc = _session(
        setup_completed=True,
        real_session_active=False,
        hlm_main_state=S10_COMPLETED,
        accounting={"long_qty": "0", "short_qty": "0"},
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "0",
            "data_validity": "valid",
            "source": "rest_position_snapshot",
            "freshness": "fresh",
            "snapshot_timestamp": 9_999_999_999.0,
        },
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "tp_state": TP_FILLED,
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
            "hedge_cum_filled_qty": "250",
        },
    )
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        open_orders=[],
    )
    assert out["main_state"] == S10_COMPLETED
    assert out["primary_next_action"] == ACTION_WAIT


def test_pending_intent_blocks_duplicate(env):
    doc = _session(
        pending_intent={"action_id": "pi-1", "action": ACTION_HEDGE_OPEN_50, "status": "pending"},
        hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": "HEDGE_PREPARED", "hedge_cum_filled_qty": "0"},
        accounting={"long_qty": "500", "short_qty": "0"},
        position_authority={
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "0",
            "data_validity": "valid",
            "source": "rest_position_snapshot",
            "freshness": "fresh",
            "snapshot_timestamp": 9_999_999_999.0,
        },
    )
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        accounting_long=Decimal("500"),
        accounting_short=Decimal("0"),
        open_orders=[],
    )
    blocked = [b for b in out["blocked_actions"] if b["action"] == ACTION_HEDGE_OPEN_50]
    assert blocked


def test_isolated_flow_shadow_on_p1hfg_tick(env, monkeypatch):
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    session = _session(
        hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": HEDGE_FILLED, "hedge_cum_filled_qty": "250"},
    )
    ex = MagicMock()
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        setup_id="p4-coord",
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("250")),
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0}),
        submit_tp_fn=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0}),
    )
    shadow = out.get("trade_coordinator_shadow") or {}
    assert shadow.get("version")
    assert shadow.get("shadow_comparison") is not None
    assert int(shadow.get("writes_performed_by_coordinator") or 0) == 0
    assert int(out.get("actual_exchange_writes") or 0) == 0


def test_shadow_compare_mismatch_visible(env):
    coord = evaluate_trade_coordinator(
        session_doc=_session(),
        symbol="DOGEUSDT",
        live_setup_id="p4-coord-live",
        open_orders=[],
    )
    cmp_wrong = compare_coordinator_shadow(coordinator=coord, legacy_primary_action=ACTION_HEDGE_OPEN_50)
    assert cmp_wrong["mismatch"] is True
    legacy = infer_legacy_primary_action_from_p1hfg_out(
        {"tp_events": [{"ok": True}], "actual_exchange_writes": 1}
    )
    assert legacy == ACTION_HEDGE_CLOSE_25