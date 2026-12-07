"""P2C FINAL cancel authorization integrity — math, REST recovery, binding, productive paths."""

from __future__ import annotations

import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_cancel_authorization_v1 import (
    AUTH_VERSION,
    evaluate_opening_hedge_cancel_authorization,
    validate_hedge_cancel_authorization,
)
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_open_cancel_v1 import execute_open_hedge_cancel_batch, plan_open_hedge_cancels
from research_charts.hlm_live_flat_position_reconcile_v1 import assess_flat_release_eligibility
from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_long_exit_evidence_v1 import (
    clear_long_exit_evidence_store,
    get_long_exit_evidence,
    record_ws_long_entry_fill,
    record_ws_long_exit_fill,
)
from research_charts.hlm_long_exit_rest_recovery_v1 import recover_long_exit_evidence_from_order_manager
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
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
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1.real_execution_armed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._blocked_by_exchange_write_guard",
        lambda _n: None,
    )
    yield tmp_path


def _session(setup: str = "hlm-doge-integrity", gen: int = 1) -> dict:
    link = compact_order_link_id(setup, "hedge-open-50", generation=gen)
    entry_link = compact_order_link_id(setup, "live-entry", generation=gen)
    return {
        "live_setup_id": f"{setup}-live",
        "trade_generation": gen,
        "entry_submit_status": "ORDER_CONFIRMED",
        "real_session_active": True,
        "order_map": {
            "hedge-50": {"order_id": "oid-h", "order_link_id": link},
            "live-entry": {"order_id": "oid-entry", "order_link_id": entry_link},
        },
    }


def _preview():
    return {
        "symbol": "DOGEUSDT",
        "strategy": {"planned_long_qty": "500"},
        "action_lines": [
            {"live_line_ref": "hedge-50", "hedge_action": "hedge_open_50", "trigger_direction": "down"},
        ],
    }


def _open_orders(session: dict) -> list[dict]:
    row = session["order_map"]["hedge-50"]
    return [{"orderId": row["order_id"], "orderLinkId": row["order_link_id"], "orderStatus": "Untriggered"}]


def test_integrity_multi_entry_and_exit_partial_fills_full_exit(env):
    setup = "hlm-multi-fill"
    sid = f"{setup}-live"
    record_ws_long_entry_fill(
        symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1, exec_id="e1", entry_qty=Decimal("300")
    )
    record_ws_long_entry_fill(
        symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1, exec_id="e2", entry_qty=Decimal("200")
    )
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=1,
        exec_id="x1",
        exit_qty=Decimal("200"),
        long_qty_before=Decimal("500"),
        observation_timestamp=1000.0,
    )
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=1,
        exec_id="x2",
        exit_qty=Decimal("300"),
        long_qty_before=Decimal("300"),
        observation_timestamp=1001.0,
    )
    ev = get_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1)
    assert ev is not None
    assert Decimal(ev["entry_qty_total"]) == Decimal("500")
    assert Decimal(ev["exit_qty_total"]) == Decimal("500")
    assert Decimal(ev["reference_long_qty"]) == Decimal("500")
    assert ev["full_exit_confirmed"] is True
    assert set(ev["exec_ids"]) == {"e1", "e2", "x1", "x2"}


def test_integrity_rest_recovery_via_order_manager_fetch_execution_list(env):
    setup = "hlm-rest-rec"
    sid = f"{setup}-live"
    session = _session(setup)
    entry_link = session["order_map"]["live-entry"]["order_link_id"]
    close_link = compact_order_link_id(setup, "long-tp", generation=1)
    om = MagicMock()
    om.fetch_execution_list_result.return_value = {
        "ok": True,
        "list": [
        {
            "execId": "rest-ex-1",
            "execQty": "300",
            "side": "Sell",
            "positionIdx": 1,
            "orderLinkId": close_link,
            "execTime": "2000000000000",
        },
        {
            "execId": "rest-ex-2",
            "execQty": "200",
            "side": "Sell",
            "positionIdx": 1,
            "orderLinkId": close_link,
            "execTime": "2000000001000",
        },
        ],
        "nextPageCursor": None,
    }
    om.fetch_order_history.return_value = [
        {"cumExecQty": "500", "orderLinkId": entry_link, "updatedTime": "1000000000000", "positionIdx": 1}
    ]
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1, session_doc=session
    )
    assert raw.get("ok") is True
    assert raw.get("full_exit_confirmed") is True
    ev = get_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1)
    assert ev and Decimal(ev["exit_qty_total"]) == Decimal("500")

    ex = HlmLiveRealExecutor(order_manager=om)
    hook = ex.recover_long_exit_evidence_for_hlm(
        symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1, session_doc=session
    )
    assert hook.get("ok") is True


def test_integrity_f_hedge_short_buy_close_not_long_exit(env):
    from research_charts.hlm_long_exit_rest_recovery_v1 import _is_long_exit_execution

    setup = "hlm-hedge-close"
    close_link = compact_order_link_id(setup, "hedge-close-25", generation=1)
    assert (
        _is_long_exit_execution(
            {"side": "Buy", "positionIdx": 2, "orderLinkId": close_link},
            setup_id=setup,
            position_idx=2,
        )
        is False
    )
    assert (
        _is_long_exit_execution(
            {"side": "Sell", "positionIdx": 1, "orderLinkId": compact_order_link_id(setup, "long-tp", generation=1)},
            setup_id=setup,
            position_idx=1,
        )
        is True
    )


def test_integrity_auth_binds_order_ids_and_blocks_mismatch(env):
    setup = "hlm-bind"
    session = _session(setup)
    rec = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    seed_full_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], trade_generation=1)
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=_preview(),
        open_orders=_open_orders(session),
        reconcile=rec,
    )
    assert auth and auth.get("version") == AUTH_VERSION
    plan = plan_open_hedge_cancels(
        session_doc=session, open_orders=_open_orders(session), setup_id=setup, preview=_preview()
    )
    assert validate_hedge_cancel_authorization(
        auth, symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], session_doc=session, cancel_plan=plan
    )
    tampered = dict(auth)
    tampered["authorized_order_ids"] = ["foreign-order"]
    assert not validate_hedge_cancel_authorization(
        tampered, symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], session_doc=session, cancel_plan=plan
    )


def test_integrity_l_cancel_then_flat_reconcile_eligible(env):
    setup = "hlm-flat-l"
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
        open_orders=[],
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 1
    snap = {
        "ok": True,
        "long_qty": 0,
        "short_qty": 0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
    }
    assert assess_flat_release_eligibility(session=session, exchange_snapshot=snap)["ok"] is True


def test_integrity_m_long0_short_positive_blocks_flat_release(env):
    session = _session()
    snap = {"ok": True, "long_qty": 0, "short_qty": 100, "open_orders_total": 0, "entry_open_matches": 0}
    out = assess_flat_release_eligibility(session=session, exchange_snapshot=snap)
    assert out["ok"] is False
    assert out["reason"] == "position_not_flat"


def test_integrity_n_rehedge_productive_path_with_authority_and_cancel(env):
    setup = "hlm-rehedge-flow"
    session = _session(setup)
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {
            "ok": True,
            "long": [],
            "short": [{"size": "50", "positionIdx": 2, "symbol": "DOGEUSDT"}],
        },
        "positions_read": {
            "ok": True,
            "transport_status": "success",
            "observation_timestamp": time.time(),
        },
    }
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=1,
        exec_id="rehedge-flow-exit",
        exit_qty=Decimal("500"),
        long_qty_before=Decimal("500"),
        observation_timestamp=4000.0,
    )
    out = process_rehedge_coordination_tick_v1(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=_preview(),
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("50")),
        executor=ex,
        open_orders=_open_orders(session),
        submit_qty_amend_fn=None,
        cancel_close_rest_fn=None,
    )
    assert ex.reconcile_positions.called
    assert out.get("hedge_cancel_authorization", {}).get("allowed") is True
    assert out.get("actual_exchange_writes") == 1
    auth = out["hedge_cancel_authorization"].get("authorization")
    assert auth.get("authorized_order_ids") == ["oid-h"]


def test_integrity_ws_evidence_timestamps_and_exec_ids(env):
    setup = "hlm-ws-meta"
    sid = f"{setup}-live"
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=3,
        exec_id="ws-meta-77",
        exit_qty=Decimal("400"),
        long_qty_before=Decimal("400"),
        observation_timestamp=4242.0,
        received_timestamp=4243.0,
    )
    ev = get_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=sid, trade_generation=3)
    assert ev["trade_generation"] == 3
    assert "ws-meta-77" in ev["exec_ids"]
    assert float(ev["latest_observation_timestamp"]) == 4242.0


def test_integrity_direct_batch_rejects_auth_plan_mismatch(env):
    setup = "hlm-batch-mismatch"
    session = _session(setup)
    plan = plan_open_hedge_cancels(
        session_doc=session, open_orders=_open_orders(session), setup_id=setup, preview=_preview()
    )
    auth = {
        "version": AUTH_VERSION,
        "allowed": True,
        "symbol": "DOGEUSDT",
        "live_setup_id": session["live_setup_id"],
        "trade_generation": 1,
        "authorized_order_ids": ["wrong"],
        "authorized_order_link_ids": [],
    }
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
        hedge_cancel_authorization=auth,
    )
    assert out.get("actual_exchange_writes") == 0
    ex.cancel_setup_order.assert_not_called()