"""Partial TP (hedge_close_25) manual reuse after prior fill."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_state_snapshot_v1 import (
    S5_HEDGE_CONFIRMED,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
    partial_tp_order_bound,
    partial_tp_fill_confirmed,
)
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE, TP_FILLED, merge_lifecycle
from research_charts.hlm_hedge_targets_v1 import partial_close_25_qty
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_partial_tp_reuse_v1 import (
    archive_filled_partial_tp_for_reuse,
    partial_tp_in_flight,
    partial_tp_manual_reuse_eligible,
)
from research_charts.hlm_live_qty_state_v1 import resolve_action_qty
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_CLOSE_25,
    ACTION_HEDGE_CLOSE_REST,
    evaluate_trade_coordinator,
)


def _snap(*, short: str, c25_fill: bool = True) -> LiveExchangeSnapshot:
    return LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="MOCK",
        variant="A",
        long_qty=Decimal("400"),
        short_qty=Decimal(short),
        long_avg=None,
        short_avg=Decimal("0.05"),
        planned_q0=Decimal("400"),
        open_orders=[],
        hedge_close_25_fill_confirmed=c25_fill,
    )


def test_initial_partial_tp_qty_unchanged_requires_half_hedge():
    snap = _snap(short="200", c25_fill=False)
    out = resolve_action_qty(hedge_action="hedge_close_25", trigger_direction="down", snap=snap)
    assert out.ok is True
    assert out.qty == partial_close_25_qty(Decimal("400"))


def test_initial_partial_tp_blocked_without_half_hedge():
    snap = _snap(short="100", c25_fill=False)
    out = resolve_action_qty(hedge_action="hedge_close_25", trigger_direction="down", snap=snap)
    assert out.ok is False
    assert out.error == "close_25_requires_full_50_hedge"


def test_reuse_caps_remaining_hedge_leg_after_fill():
    snap = _snap(short="100", c25_fill=True)
    out = resolve_action_qty(hedge_action="hedge_close_25", trigger_direction="down", snap=snap)
    assert out.ok is True
    assert out.qty == Decimal("100")
    assert out.rule == "min(0.25*q0,remaining_hedge)"


def test_reuse_requires_mirrored_trigger_for_long_primary():
    snap = _snap(short="100", c25_fill=True)
    out = resolve_action_qty(hedge_action="hedge_close_25", trigger_direction="up", snap=snap)
    assert out.ok is False
    assert out.error == "partial_tp_reuse_requires_mirrored_trigger"


def test_reuse_rejects_no_hedge_leg():
    snap = _snap(short="0", c25_fill=True)
    out = resolve_action_qty(hedge_action="hedge_close_25", trigger_direction="down", snap=snap)
    assert out.ok is False
    assert out.error == "no_remaining_hedge_leg"


def test_archive_filled_partial_tp_releases_binding():
    session = {
        "hedge_close_25_fill_confirmed": True,
        "order_map": {
            "tp-ref": {
                "order_id": "tp-old",
                "hedge_action": "hedge_close_25",
                "partial_tp_qty": "100",
            }
        },
    }
    lc = {**merge_lifecycle({}), "first_tp_done": True, "tp_state": TP_FILLED, "tp_order_id": "tp-old"}
    arch = archive_filled_partial_tp_for_reuse(session_doc=session, lifecycle=lc)
    assert arch["archived"] == 1
    assert session["order_map"]["tp-ref"].get("order_id") is None
    assert session["order_map"]["tp-ref"]["prior_order_id"] == "tp-old"
    assert lc.get("tp_order_id") is None
    assert lc["tp_ack"] is False
    assert len(session.get("partial_tp_fill_history") or []) == 1


def test_partial_tp_order_bound_false_after_fill_terminal():
    doc = {
        "hedge_lifecycle_p1hfg": {"tp_state": TP_FILLED, "tp_order_id": "x"},
        "order_map": {"tp-ref": {"order_id": "x", "hedge_action": "hedge_close_25"}},
    }
    assert partial_tp_order_bound(doc) is False


def _coord_session(**over) -> dict:
    base = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-test-live",
        "trade_generation": 1,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "accounting": {"long_qty": "400", "short_qty": "100"},
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "400",
            "observed_rest_short_qty": "100",
            "snapshot_timestamp": 9_999_999_999.0,
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-test-live",
            "trade_generation": 1,
        },
    }
    base.update(over)
    return base


@pytest.fixture
def coord_env(tmp_path, monkeypatch):
    from research_charts.hlm_bybit_read_coalesce_v1 import clear_preview_read_cache
    from research_charts.hlm_position_authority_v1 import clear_position_authority_store

    clear_position_authority_store()
    clear_preview_read_cache()
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_SHADOW", "1")
    yield {}
    clear_position_authority_store()
    clear_preview_read_cache()


def test_coordinator_allows_reuse_in_s7(coord_env):
    session = _coord_session(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            **merge_lifecycle({}),
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "200",
            "first_tp_done": True,
            "tp_state": TP_FILLED,
        },
    )
    out = evaluate_trade_coordinator(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        open_orders=[],
    )
    assert out["main_state"] == S7_PARTIAL_TP_COMPLETE
    allowed = {a["action"] for a in out.get("allowed_actions") or []}
    assert ACTION_HEDGE_CLOSE_25 in allowed
    assert ACTION_HEDGE_CLOSE_REST in allowed


def test_coordinator_denies_reuse_when_tp_in_flight(coord_env):
    session = _coord_session(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            **merge_lifecycle({}),
            "first_tp_done": True,
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
        },
        order_map={"tp-ref": {"order_id": "tp-1", "hedge_action": "hedge_close_25"}},
    )
    out = evaluate_trade_coordinator(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        open_orders=[],
    )
    blocked = {(b["action"], b["reason"]) for b in out.get("blocked_actions") or []}
    assert (ACTION_HEDGE_CLOSE_25, "partial_tp_already_in_flight") in blocked


def test_manual_reuse_eligible_helper():
    session = {
        "hedge_close_25_fill_confirmed": True,
        "trade_generation": 1,
        "hedge_close_25_fill_confirmed_generation": 1,
    }
    lc = {
        **merge_lifecycle({}),
        "hedge_state": HEDGE_FILLED,
        "hedge_cum_filled_qty": "200",
        "first_tp_done": True,
        "tp_state": TP_FILLED,
    }
    assert partial_tp_fill_confirmed(session_doc=session, lifecycle=lc)
    assert partial_tp_manual_reuse_eligible(session_doc=session, lifecycle=lc, short_qty=Decimal("50"))
    assert not partial_tp_in_flight(lc)


def test_manual_reuse_ineligible_without_hedge_cycle(coord_env):
    session = {"hedge_close_25_fill_confirmed": True, "trade_generation": 1}
    lc = {**merge_lifecycle({}), "first_tp_done": True, "tp_state": TP_FILLED}
    assert not partial_tp_fill_confirmed(session_doc=session, lifecycle=lc)
    assert not partial_tp_manual_reuse_eligible(session_doc=session, lifecycle=lc, short_qty=Decimal("50"))


def test_manual_reuse_ineligible_when_tp_in_flight(coord_env):
    session = {
        "hedge_close_25_fill_confirmed": True,
        "trade_generation": 1,
        "hedge_close_25_fill_confirmed_generation": 1,
    }
    lc = {
        **merge_lifecycle({}),
        "hedge_state": HEDGE_FILLED,
        "hedge_cum_filled_qty": "200",
        "first_tp_done": True,
        "tp_state": TP_ACTIVE,
        "tp_ack": True,
    }
    assert partial_tp_in_flight(lc)
    assert not partial_tp_manual_reuse_eligible(session_doc=session, lifecycle=lc, short_qty=Decimal("50"))