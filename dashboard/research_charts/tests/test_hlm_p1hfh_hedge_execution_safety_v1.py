"""P1HF-H — long-without-hedge safety, cancel lifecycle, panel status (fake exchange)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import (
    HEDGE_TRIGGER_ALREADY_CROSSED,
    net_initial_hedge_open_qty,
)
from research_charts.hlm_hedge_open_cancel_v1 import (
    HEDGE_CANCEL_CONFIRMED,
    HEDGE_CANCEL_UNKNOWN,
    LONG_FLAT_HEDGE_RACE,
    assess_long_flat_hedge_race,
    execute_open_hedge_cancel_batch,
    plan_open_hedge_cancels,
)
from research_charts.hlm_hedge_panel_status_v1 import build_hedge_panel_status
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def p1hfh_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        "DOGEUSDT",
        {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield tmp_path


def _preview(*, q0: str = "400") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "live_setup_id": "hlm-dogeusdt-t-live",
        "strategy": {"planned_long_qty": q0, "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "live_line_ref": "hedge-50",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.09",
                "sim_drawing_id": "d1",
            },
            {
                "live_line_ref": "close-25",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.11",
                "sim_drawing_id": "d2",
            },
        ],
    }


def test_a_long_unfilled_zero_hedge_writes(p1hfh_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda p, b: LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="T",
            variant="B",
            long_qty=Decimal("0"),
            short_qty=Decimal("0"),
            long_avg=None,
            short_avg=None,
            planned_q0=Decimal("400"),
            open_orders=[],
            last_price=Decimal("0.15"),
        ),
    )
    submits: list[str] = []
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        preview=_preview(),
        session_doc={},
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        submit_hedge_fn=lambda live_line_ref: submits.append(live_line_ref) or {"ok": True, "actual_exchange_writes": 1},
    )
    assert out["reason"] == "no_confirmed_long"
    assert out["actual_exchange_writes"] == 0
    assert submits == []


def test_b_partial_long_hedge_cap_50_percent(p1hfh_env):
    snap = LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="T",
        variant="B",
        long_qty=Decimal("200"),
        short_qty=Decimal("0"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("400"),
        open_orders=[],
    )
    plan = net_initial_hedge_open_qty(long_qty=Decimal("200"), short_qty=Decimal("0"), snap=snap, order_map={})
    assert plan["qty"] == Decimal("100")


def test_c_long_closed_before_hedge_submit(p1hfh_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda p, b: LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="T",
            variant="B",
            long_qty=Decimal("0"),
            short_qty=Decimal("0"),
            long_avg=None,
            short_avg=None,
            planned_q0=Decimal("400"),
            open_orders=[],
            last_price=Decimal("0.15"),
        ),
    )
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        preview=_preview(),
        session_doc={"entry_cancelled": True},
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 1},
    )
    assert out["actual_exchange_writes"] == 0


def test_d_long_flat_cancel_batch_confirmed(p1hfh_env):
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import (
        build_open_hedge_cancel_authorization,
        seed_full_long_exit_evidence,
    )

    session = {
        "live_setup_id": f"{setup}-live",
        "trade_generation": 1,
        "order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}},
    }
    open_orders = [{"orderId": "oid-h", "orderLinkId": link, "orderStatus": "Untriggered", "side": "Sell"}]
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    seed_full_long_exit_evidence(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        trade_generation=1,
    )
    rec = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=_preview(),
        open_orders=open_orders,
        reconcile=rec,
    )
    out = execute_open_hedge_cancel_batch(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=_preview(),
        open_orders=open_orders,
        executor=ex,
        allow_exchange_writes=True,
        hedge_cancel_authorization=auth,
    )
    assert out["actual_exchange_writes"] == 1
    assert out["cancel_state"] == HEDGE_CANCEL_CONFIRMED
    assert "hedge-50" not in session["order_map"]
    ex.cancel_setup_order.assert_called_once()


def test_d_cancel_diagnostic_only_when_gate_off(p1hfh_env, monkeypatch):
    monkeypatch.delenv("HLM_HEDGE_EXECUTION_ENABLED", raising=False)
    assert hedge_execution_writes_allowed() is False
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {"order_map": {"hedge-50": {"order_id": "x", "order_link_id": link}}}
    out = execute_open_hedge_cancel_batch(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=_preview(),
        open_orders=[{"orderId": "x", "orderLinkId": link}],
        executor=MagicMock(),
    )
    assert out["skipped_writes"] is True
    assert out["actual_exchange_writes"] == 0


def test_e_long_flat_race_detected():
    race = assess_long_flat_hedge_race(
        long_qty=Decimal("0"),
        short_qty=Decimal("50"),
        pending_cancel_count=0,
    )
    assert race["code"] == LONG_FLAT_HEDGE_RACE


def test_f_long_reduced_recomputes_hedge_target(p1hfh_env):
    snap = LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="T",
        variant="B",
        long_qty=Decimal("150"),
        short_qty=Decimal("40"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("400"),
        open_orders=[],
    )
    plan = net_initial_hedge_open_qty(long_qty=Decimal("150"), short_qty=Decimal("40"), snap=snap, order_map={})
    assert plan["ok"] is True
    assert plan["qty"] == Decimal("35")


def test_g_automatic_hedge_open_not_blocked_by_snap_last_price(p1hfh_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda p, b: LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="T",
            variant="B",
            long_qty=Decimal("400"),
            short_qty=Decimal("0"),
            long_avg=None,
            short_avg=None,
            planned_q0=Decimal("400"),
            open_orders=[],
            last_price=Decimal("0.08"),
        ),
    )
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        preview=_preview(),
        session_doc={},
        accounting=MagicMock(long_qty=Decimal("400"), short_qty=Decimal("0")),
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 99},
    )
    assert out["lifecycle"]["hedge_state"] != HEDGE_TRIGGER_ALREADY_CROSSED
    assert out["actual_exchange_writes"] == 99


def test_cancel_unknown_no_blind_retry_flag(p1hfh_env):
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import (
        build_open_hedge_cancel_authorization,
        seed_full_long_exit_evidence,
    )

    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {
        "live_setup_id": f"{setup}-live",
        "trade_generation": 1,
        "order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}},
    }
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": False,
        "terminal_confirmed": False,
        "actual_exchange_writes": 1,
        "terminal": {"status": "Unknown"},
    }
    seed_full_long_exit_evidence(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        trade_generation=1,
    )
    rec = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=_preview(),
        open_orders=[{"orderId": "oid-h", "orderLinkId": link}],
        reconcile=rec,
    )
    out = execute_open_hedge_cancel_batch(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=_preview(),
        open_orders=[{"orderId": "oid-h", "orderLinkId": link}],
        executor=ex,
        allow_exchange_writes=True,
        hedge_cancel_authorization=auth,
    )
    assert out["cancel_results"][0].get("no_blind_retry") is True
    assert out["cancel_state"] == HEDGE_CANCEL_UNKNOWN


def test_panel_gate_off_label(p1hfh_env, monkeypatch):
    monkeypatch.delenv("HLM_HEDGE_EXECUTION_ENABLED", raising=False)
    st = build_hedge_panel_status(session_doc={}, hedge_configured=True, entry_only=False)
    assert st["primary_key"] == "hedge_execution_disabled"
    assert "deaktiviert" in st["primary_label"].lower()


def test_panel_no_false_tp_success_without_ack(p1hfh_env):
    session = {
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_FILLED",
            "tp_state": "TP_SUBMITTING",
            "first_tp_done": False,
            "tp_ack": False,
        }
    }
    st = build_hedge_panel_status(session_doc=session, long_qty=Decimal("100"), hedge_configured=True)
    assert st["primary_key"] == "partial_tp_pending_ack"
    assert st["exchange_confirmed"]["partial_tp_ack"] is False


def test_panel_short_without_long_critical(p1hfh_env):
    session = {
        "hedge_lifecycle_p1hfg": {
            "critical": {"code": "SHORT_WITHOUT_LONG"},
            "blockers": ["SHORT_WITHOUT_LONG"],
        }
    }
    st = build_hedge_panel_status(session_doc=session, long_qty=0, short_qty=50, hedge_configured=True)
    assert st["severity"] == "critical"
    assert st["primary_key"] == "short_without_long"


def test_plan_ownership_generation(p1hfh_env):
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=2)
    plan = plan_open_hedge_cancels(
        session_doc={
            "entry_order_link_generation": 2,
            "order_map": {"hedge-50": {"order_link_id": link, "order_id": "1"}},
        },
        open_orders=[{"orderLinkId": link, "orderId": "1", "orderStatus": "New"}],
        setup_id=setup,
        preview=_preview(),
    )
    assert plan["pending_count"] == 1
    assert plan["pending_cancels"][0]["ownership_ok"] is True
    assert plan["pending_cancels"][0]["entry_generation"] == 2