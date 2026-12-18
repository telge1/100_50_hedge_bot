"""P2C unified opening-hedge cancel authorization — productive path tests."""

from __future__ import annotations

import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_open_cancel_v1 import execute_open_hedge_cancel_batch
from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
from research_charts.hlm_long_exit_evidence_v1 import (
    clear_long_exit_evidence_store,
    get_long_exit_evidence,
    record_rest_long_exit_recovery,
    record_ws_long_exit_fill,
)
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_position_authority_integration_v1 import update_position_authority_from_hints, ws_position_leg_hint
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import (
    build_open_hedge_cancel_authorization,
    seed_full_long_exit_evidence,
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    clear_position_authority_store()
    clear_long_exit_evidence_store()
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setattr("research_charts.hlm_hedge_execution_v1.hedge_auto_placement_allowed", lambda _p: True)
    monkeypatch.setattr("research_charts.hlm_hedge_execution_v1.is_entry_only_preview", lambda _p: False)
    monkeypatch.setattr("research_charts.hlm_live_rehedge_coordination_v1.rehedge_execution_enabled", lambda: True)
    yield tmp_path


def _preview():
    return {
        "symbol": "DOGEUSDT",
        "strategy": {"planned_long_qty": "500", "preparation_mode": "full_hedge"},
        "action_lines": [
            {"live_line_ref": "hedge-50", "hedge_action": "hedge_open_50", "trigger_direction": "down", "trigger_price_exchange": "0.04"},
        ],
    }


def _session(setup: str = "hlm-dogeusdt-t", gen: int = 1) -> dict:
    link = compact_order_link_id(setup, "hedge-open-50", generation=gen)
    return {
        "live_setup_id": f"{setup}-live",
        "trade_generation": gen,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}},
    }


def _open_orders(session: dict) -> list[dict]:
    row = session["order_map"]["hedge-50"]
    return [{"orderId": row["order_id"], "orderLinkId": row["order_link_id"], "orderStatus": "Untriggered", "side": "Sell"}]


def test_a_accounting_zero_rest_long500_no_cancel(env):
    setup = "hlm-dogeusdt-a"
    session = _session(setup)
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "500", "positionIdx": 1}], "short": []},
    }
    ex.cancel_setup_order = MagicMock()
    seed_full_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], trade_generation=1)
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=_open_orders(session),
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes", 0) == 0
    ex.cancel_setup_order.assert_not_called()


def test_b_rest_http503_no_cancel(env):
    setup = "hlm-dogeusdt-b"
    session = _session(setup)
    ex = MagicMock()
    ex.reconcile_positions.return_value = {"ok": False, "positions": None, "reason": "http_error"}
    ex.cancel_setup_order = MagicMock()
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=_open_orders(session),
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes", 0) == 0
    ex.cancel_setup_order.assert_not_called()


def test_c_rest_zero_without_exit_evidence_no_cancel(env):
    setup = "hlm-dogeusdt-c"
    session = _session(setup)
    ex = MagicMock()
    ex.reconcile_positions.return_value = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    ex.cancel_setup_order = MagicMock()
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=_open_orders(session),
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 0
    assert out.get("hedge_cancel", {}).get("blocked") or "stale" in str(out.get("reason", "")).lower()
    ex.cancel_setup_order.assert_not_called()


def test_d_full_exit_rest_zero_one_authorized_cancel(env):
    setup = "hlm-dogeusdt-d"
    session = _session(setup)
    ex = MagicMock()
    ex.reconcile_positions.return_value = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    seed_full_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], trade_generation=1)
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=_open_orders(session),
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 1
    ex.cancel_setup_order.assert_called_once()


def test_e_partial_long_exit_no_cancel(env):
    setup = "hlm-dogeusdt-e"
    session = _session(setup)
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=1,
        exec_id="partial-1",
        exit_qty=Decimal("200"),
        long_qty_before=Decimal("500"),
    )
    rec = {"ok": True, "positions": {"ok": True, "long": [{"size": "300", "positionIdx": 1}], "short": []}}
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=_preview(),
        open_orders=_open_orders(session),
        reconcile=rec,
    )
    assert auth is None


def test_g_old_generation_exit_no_cancel(env):
    setup = "hlm-dogeusdt-g"
    session = _session(setup, gen=2)
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=1,
        exec_id="old-gen",
        exit_qty=Decimal("500"),
        long_qty_before=Decimal("500"),
    )
    rec = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=_preview(),
        open_orders=_open_orders(session),
        reconcile=rec,
    )
    assert auth is None


def test_h_rest_recovery_cancel(env):
    from research_charts.hlm_long_exit_evidence_v1 import (
        get_long_exit_evidence,
        record_ws_long_entry_fill,
        record_ws_long_exit_fill,
    )

    setup = "hlm-dogeusdt-h"
    session = _session(setup)
    ex = MagicMock()

    def _recover(**_kw):
        record_ws_long_exit_fill(
            symbol="DOGEUSDT",
            live_setup_id=session["live_setup_id"],
            trade_generation=1,
            exec_id="rest-exit-1",
            exit_qty=Decimal("500"),
            long_qty_before=Decimal("500"),
            observation_timestamp=2_000_000.0,
        )
        record_ws_long_entry_fill(
            symbol="DOGEUSDT",
            live_setup_id=session["live_setup_id"],
            trade_generation=1,
            exec_id="rest-entry-1",
            entry_qty=Decimal("500"),
            observation_timestamp=1_500_000.0,
        )
        ev = get_long_exit_evidence(
            symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], trade_generation=1
        )
        return {**(ev or {}), "ok": True}

    ex.recover_long_exit_evidence_for_hlm = _recover
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [], "short": []},
        "positions_read": {
            "ok": True,
            "transport_status": "success",
            "observation_timestamp": time.time(),
        },
    }
    clear_long_exit_evidence_store()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=_open_orders(session),
        open_orders_snapshot_ok=True,
    )
    assert get_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], trade_generation=1)
    assert out.get("hedge_cancel_authorization", {}).get("allowed") is True


def test_i_ws_and_rest_same_exec_not_double_counted(env):
    setup = "hlm-dogeusdt-i"
    sid = f"{setup}-live"
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=1,
        exec_id="same-id",
        exit_qty=Decimal("500"),
        long_qty_before=Decimal("500"),
    )
    record_rest_long_exit_recovery(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=1,
        exec_id="same-id",
        exit_qty=Decimal("500"),
        reference_long_qty=Decimal("500"),
    )
    ev = get_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1)
    assert Decimal(ev["exit_qty_total"]) == Decimal("500")


def test_j_direct_batch_without_auth_zero_writes(env):
    setup = "hlm-dogeusdt-j"
    session = _session(setup)
    ex = MagicMock()
    out = execute_open_hedge_cancel_batch(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=_preview(),
        open_orders=_open_orders(session),
        executor=ex,
        allow_exchange_writes=True,
    )
    assert out.get("actual_exchange_writes") == 0
    ex.cancel_setup_order.assert_not_called()


def test_k_rehedge_accounting_only_blocked(env):
    session = _session("hlm-dogeusdt-k")
    out = process_rehedge_coordination_tick_v1(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=_preview(),
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=MagicMock(),
        open_orders=_open_orders(session),
        submit_qty_amend_fn=None,
        cancel_close_rest_fn=None,
    )
    assert out.get("hedge_cancel_authorization", {}).get("allowed") is False


def test_ws_leg_explicit_zero_distinct_from_unknown(env):
    import time

    now = time.time()
    bundle = update_position_authority_from_hints(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=3,
        ws_position_hint=ws_position_leg_hint(
            leg="long",
            qty=None,
            explicit_zero=True,
            observation_timestamp=now,
            received_timestamp=now,
        ),
    )
    assert bundle["current_long_qty"] == "0"
    assert bundle["freshness"] == "hint_only"
    bundle2 = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="s-live",
        trade_generation=3,
        reconcile={
            "ok": True,
            "positions": [_row()],
            "positions_read": {"ok": True, "transport_status": "success", "observation_timestamp": 2000.0},
        },
    )
    assert bundle2["freshness"] == "fresh"


def _row():
    return {"symbol": "DOGEUSDT", "positionIdx": 1, "size": "500", "side": "Buy"}