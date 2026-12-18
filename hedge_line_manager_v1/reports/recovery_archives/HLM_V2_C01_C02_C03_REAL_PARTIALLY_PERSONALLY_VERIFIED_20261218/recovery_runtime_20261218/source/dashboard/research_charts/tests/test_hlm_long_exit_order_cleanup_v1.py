"""Long-exit automatic order cleanup — orphan re-hedge and full-exit gate."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_open_cancel_v1 import plan_open_hedge_cancels, process_long_exit_order_cleanup_tick
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import (
    build_open_hedge_cancel_authorization,
    seed_full_long_exit_evidence,
)
from research_charts.tests.test_hlm_p1hfh_hedge_execution_safety_v1 import _preview


_SETUP = "hlm-dogeusdt-baee881d"
_SID = f"{_SETUP}-live"


@pytest.fixture
def env(monkeypatch, tmp_path):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    yield {"tmp": tmp_path}


def test_plan_includes_orphan_rehedge_without_order_map(env):
    setup = _SETUP
    orphan_id = "92b8bc7f"
    link = compact_order_link_id(setup, "re-hedge-50", generation=3)
    open_orders = [
        {
            "orderId": orphan_id,
            "orderLinkId": link,
            "orderStatus": "Untriggered",
            "side": "Sell",
            "reduceOnly": False,
        }
    ]
    plan = plan_open_hedge_cancels(
        session_doc={"live_setup_id": _SID, "order_map": {}, "trade_generation": 1},
        open_orders=open_orders,
        setup_id=setup,
        preview=_preview(),
        open_orders_snapshot_ok=True,
    )
    assert plan["pending_count"] == 1
    row = plan["pending_cancels"][0]
    assert row["order_id"] == orphan_id
    assert row.get("exchange_orphan") is True
    assert row["hedge_action"] == "re_hedge_50"


def test_long_exit_cleanup_cancels_orphan_rehedge_real_session_shape(env):
    setup = _SETUP
    orphan_id = "92b8bc7f"
    link = compact_order_link_id(setup, "re-hedge-50", generation=3)
    open_orders = [
        {
            "orderId": orphan_id,
            "orderLinkId": link,
            "orderStatus": "Untriggered",
            "side": "Sell",
            "reduceOnly": False,
        }
    ]
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": _SID,
        "trade_generation": 1,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": "REHEDGE_ACTIVE"},
    }
    seed_full_long_exit_evidence(
        symbol="DOGEUSDT",
        live_setup_id=_SID,
        trade_generation=1,
        long_qty_before="400",
    )
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    rec = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=_SID,
        session_doc=session,
        preview=_preview(),
        open_orders=open_orders,
        reconcile=rec,
        executor=ex,
    )
    assert auth is not None
    out = process_long_exit_order_cleanup_tick(
        symbol="DOGEUSDT",
        live_setup_id=_SID,
        setup_id=setup,
        session_doc=session,
        preview=_preview(),
        executor=ex,
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        position_authority=session.get("position_authority"),
        allow_exchange_writes=True,
    )
    assert out.get("full_exit_confirmed")
    assert out["actual_exchange_writes"] == 1
    ex.cancel_setup_order.assert_called_once()
    kw = ex.cancel_setup_order.call_args.kwargs
    assert kw.get("order_id") == orphan_id


def test_p1hfg_does_not_block_cleanup_on_short_without_long_when_exit_confirmed(env):
    setup = _SETUP
    link = compact_order_link_id(setup, "re-hedge-50", generation=2)
    open_orders = [
        {"orderId": "92b8bc7f", "orderLinkId": link, "orderStatus": "Untriggered", "side": "Sell", "reduceOnly": False}
    ]
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": _SID,
        "trade_generation": 2,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
    }
    seed_full_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=_SID, trade_generation=2)
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True},
    }
    ex.reconcile_positions.return_value = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}

    accounting = MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0"))
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=_SID,
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=accounting,
        executor=ex,
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
        allow_cancel_writes=True,
    )
    assert out.get("critical") is None or out.get("long_exit_order_cleanup", {}).get("full_exit_confirmed")
    assert int(out.get("actual_exchange_writes") or 0) >= 1
    assert ex.cancel_setup_order.called


def test_no_cleanup_when_full_exit_not_confirmed(env):
    setup = _SETUP
    session = {"live_setup_id": _SID, "trade_generation": 3, "order_map": {}}
    out = process_long_exit_order_cleanup_tick(
        symbol="DOGEUSDT",
        live_setup_id=_SID,
        setup_id=setup,
        session_doc=session,
        preview=_preview(),
        executor=MagicMock(),
        open_orders=[],
        open_orders_snapshot_ok=True,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        position_authority=None,
        allow_exchange_writes=True,
    )
    assert out.get("skipped")
    assert out.get("reason") == "full_long_exit_not_confirmed"