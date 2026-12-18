"""False long-flat hedge cancel guard + trigger ladder (isolated, fake exchange)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_cancel_position_confirm_v1 import (
    CONFIRMED_LONG_ACTIVE,
    CONFIRMED_LONG_FLAT,
    POSITION_READ_FAILED,
    POSITION_STALE,
    resolve_long_position_for_hedge_tick,
)
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_open_cancel_v1 import execute_open_hedge_cancel_batch
from research_charts.hlm_hedge_trigger_ladder_v1 import (
    INVALID_HEDGE_TRIGGER_LADDER,
    long_hedge_trigger_ladder_blockers,
)
from research_charts.hlm_live_readiness_v1 import compute_preview_blockers
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setattr("research_charts.hlm_hedge_execution_v1.hedge_auto_placement_allowed", lambda _p: True)
    monkeypatch.setattr("research_charts.hlm_hedge_execution_v1.is_entry_only_preview", lambda _p: False)
    yield tmp_path


def _preview(*, q0: str = "500") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "bias": "LONG",
        "revision": 1,
        "live_setup_id": "hlm-dogeusdt-t-live",
        "strategy": {"planned_long_qty": q0, "preparation_mode": "full_hedge"},
        "readiness": {"variant": "A", "data_source": "BYBIT_READONLY"},
        "action_lines": [
            {
                "live_line_ref": "hedge-50",
                "sim_drawing_id": "d-open",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04613",
            },
            {
                "live_line_ref": "close-25",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04592",
            },
            {
                "live_line_ref": "re-50",
                "sim_drawing_id": "d-re",
                "hedge_action": "re_hedge_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04538",
            },
        ],
    }


def test_g26_stale_zero_long_blocks_hedge_cancel(env, monkeypatch):
    setup = "hlm-dogeusdt-baee881d"
    link = compact_order_link_id(setup, "hedge-open-50", generation=26)
    session = {
        "live_setup_id": f"{setup}-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            "hedge-50": {"order_id": "fe0c0cca-a1e2-4201-a3b4-5505819b5534", "order_link_id": link},
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": "fe0c0cca-a1e2-4201-a3b4-5505819b5534"},
    }
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": []},
    }
    ex.cancel_setup_order = MagicMock()
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
    )
    assert out.get("long_position_state") == POSITION_STALE
    assert out.get("reason", "").startswith("hedge_cancel_blocked")
    assert out.get("actual_exchange_writes") == 0
    ex.cancel_setup_order.assert_not_called()


def test_confirmed_long_flat_still_cancels(env):
    from research_charts.hlm_long_exit_evidence_v1 import clear_long_exit_evidence_store

    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import seed_full_long_exit_evidence

    clear_long_exit_evidence_store()
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {
        "live_setup_id": f"{setup}-live",
        "entry_submit_status": "ORDER_CONFIRMED",
        "trade_generation": 1,
        "order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}},
    }
    seed_full_long_exit_evidence(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        trade_generation=1,
        long_qty_before="500",
    )
    open_orders = [{"orderId": "oid-h", "orderLinkId": link, "orderStatus": "Untriggered", "side": "Sell"}]
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [], "short": []},
    }
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 1
    assert out.get("hedge_cancel_authorization", {}).get("allowed") is True
    ex.cancel_setup_order.assert_called_once()


def test_worker_long_hint_avoids_stale_cancel(env, monkeypatch):
    assess = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"entry_submit_status": "ORDER_CONFIRMED"},
        preview=_preview(),
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "0", "source": "worker_position_probe"},
        executor=MagicMock(),
    )
    assert assess["state"] == CONFIRMED_LONG_ACTIVE
    assert assess["long_qty"] == Decimal("500")


def test_rest_read_failure_blocks_cancel(env):
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {"hedge-50": {"order_id": "x", "order_link_id": link}},
    }
    ex = MagicMock()
    ex.reconcile_positions.side_effect = RuntimeError("network")
    assess = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc=session,
        preview=_preview(),
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    assert assess["state"] == POSITION_READ_FAILED
    assert not assess["allow_hedge_open_cancel"]


def test_invalid_trigger_ladder_blocks_start_preview(env):
    bad = _preview()
    bad["action_lines"][1]["trigger_price_exchange"] = "0.04700"
    blockers = long_hedge_trigger_ladder_blockers(bad)
    assert INVALID_HEDGE_TRIGGER_LADDER in blockers
    blk = compute_preview_blockers(bad)
    assert INVALID_HEDGE_TRIGGER_LADDER in blk["exchange_blockers"]


def test_valid_trigger_ladder_ok(env):
    blockers = long_hedge_trigger_ladder_blockers(_preview())
    assert blockers == []


def test_native_amend_path_unchanged_submit_still_called(env, monkeypatch):
    """Regression: active long + mapped hedge still reaches submit path (not cancel)."""
    from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot

    snap = LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="T",
        variant="B",
        long_qty=Decimal("500"),
        short_qty=Decimal("0"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("500"),
        open_orders=[],
        last_price=Decimal("0.05"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda p, b: snap,
    )
    submits: list[str] = []
    session = {
        "entry_submit_status": "ORDER_CONFIRMED",
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PREPARED"},
        "order_map": {},
    }
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("0")),
        submit_hedge_fn=lambda live_line_ref: submits.append(live_line_ref)
        or {"ok": True, "actual_exchange_writes": 1},
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "0"},
    )
    assert out.get("long_position_state") == CONFIRMED_LONG_ACTIVE
    assert out.get("reason") != "no_confirmed_long"
    assert submits == ["hedge-50"]


def test_execute_cancel_batch_requires_p2c_authorization(env):
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {"order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}}}
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    out = execute_open_hedge_cancel_batch(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=_preview(),
        open_orders=[{"orderId": "oid-h", "orderLinkId": link, "orderStatus": "Untriggered"}],
        executor=ex,
        allow_exchange_writes=True,
    )
    assert out["actual_exchange_writes"] == 0
    assert out["cancel_results"][0].get("reason") == "hedge_cancel_authorization_missing_or_invalid"
    ex.cancel_setup_order.assert_not_called()


def _authorized_cancel_batch(session, preview, open_orders, ex):
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import (
        build_open_hedge_cancel_authorization,
        seed_full_long_exit_evidence,
    )

    setup = session["live_setup_id"].replace("-live", "")
    session.setdefault("trade_generation", 1)
    seed_full_long_exit_evidence(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=session["trade_generation"],
    )
    rec = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=preview,
        open_orders=open_orders,
        reconcile=rec,
    )
    assert auth is not None
    return execute_open_hedge_cancel_batch(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=preview,
        open_orders=open_orders,
        executor=ex,
        allow_exchange_writes=True,
        hedge_cancel_authorization=auth,
    )


def test_execute_cancel_batch_with_authorization_writes(env):
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {
        "live_setup_id": f"{setup}-live",
        "trade_generation": 1,
        "order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}},
    }
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    out = _authorized_cancel_batch(
        session,
        _preview(),
        [{"orderId": "oid-h", "orderLinkId": link, "orderStatus": "Untriggered"}],
        ex,
    )
    assert out["actual_exchange_writes"] == 1