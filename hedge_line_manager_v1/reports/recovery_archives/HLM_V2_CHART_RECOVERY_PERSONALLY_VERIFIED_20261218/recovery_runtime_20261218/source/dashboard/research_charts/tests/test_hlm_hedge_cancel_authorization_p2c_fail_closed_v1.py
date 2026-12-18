"""P2C fail-closed acceptance — negative paths A–J."""

from __future__ import annotations

import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_cancel_authorization_v1 import (
    AUTH_VERSION,
    confirm_hedge_cancel_at_write_boundary,
    evaluate_opening_hedge_cancel_authorization,
    position_authority_usable_for_cancel,
)
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_open_cancel_v1 import execute_open_hedge_cancel_batch, plan_open_hedge_cancels
from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
from research_charts.hlm_long_exit_evidence_v1 import (
    clear_long_exit_evidence_store,
    get_long_exit_evidence,
    ingest_rest_execution_rows,
    record_ws_long_entry_fill,
    record_ws_long_exit_fill,
)
from research_charts.hlm_long_exit_rest_recovery_v1 import recover_long_exit_evidence_from_order_manager
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.hlm_position_authority_v1 import CONFLICTING, clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import build_open_hedge_cancel_authorization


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


def _session(setup: str = "hlm-fc", gen: int = 1) -> dict:
    link = compact_order_link_id(setup, "hedge-open-50", generation=gen)
    entry = compact_order_link_id(setup, "live-entry", generation=gen)
    return {
        "live_setup_id": f"{setup}-live",
        "trade_generation": gen,
        "entry_submit_status": "ORDER_CONFIRMED",
        "real_session_active": True,
        "order_map": {
            "hedge-50": {"order_id": "oid-h", "order_link_id": link},
            "live-entry": {"order_id": "oid-e", "order_link_id": entry},
        },
    }


def _preview():
    return {
        "symbol": "DOGEUSDT",
        "action_lines": [{"live_line_ref": "hedge-50", "hedge_action": "hedge_open_50"}],
    }


def _open_orders(session: dict) -> list[dict]:
    row = session["order_map"]["hedge-50"]
    return [{"orderId": row["order_id"], "orderLinkId": row["order_link_id"], "orderStatus": "Untriggered"}]


def _rest_flat_bundle(setup: str, *, conflicts: list[str] | None = None, long_state: str | None = None):
    rec = {
        "ok": True,
        "positions": {"ok": True, "long": [], "short": []},
        "positions_read": {
            "ok": True,
            "transport_status": "success",
            "observation_timestamp": time.time(),
        },
    }
    bundle = ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        trade_generation=1,
        reconcile=rec,
    )
    if conflicts:
        bundle["conflicts"] = list(conflicts)
        bundle["long_state"] = long_state or CONFLICTING
    return bundle, rec


def _om_with_entry_and_exits(
    setup: str,
    *,
    entry_cum: str | None,
    exits: list[dict],
    entry_time_ms: int = 1_000_000,
):
    om = MagicMock()
    entry_link = compact_order_link_id(setup, "live-entry", generation=1)
    om.fetch_order_history.return_value = (
        [
            {
                "cumExecQty": entry_cum,
                "orderLinkId": entry_link,
                "updatedTime": str(entry_time_ms),
                "positionIdx": 1,
            }
        ]
        if entry_cum
        else []
    )
    om.fetch_execution_list_result.return_value = {"ok": True, "list": exits, "nextPageCursor": None}
    return om


def test_a_no_entry_history_exit100_no_full_exit(env):
    setup = "hlm-fc-a"
    om = _om_with_entry_and_exits(setup, entry_cum=None, exits=[{"execId": "x1", "execQty": "100", "side": "Sell", "positionIdx": 1}])
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=f"{setup}-live", trade_generation=1, session_doc=_session(setup)
    )
    assert raw.get("ok") is False
    ev = get_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=f"{setup}-live", trade_generation=1)
    assert not ev or not ev.get("full_exit_confirmed")


def test_b_entry500_exit100_no_full_exit(env):
    setup = "hlm-fc-b"
    close = compact_order_link_id(setup, "long-tp", generation=1)
    om = _om_with_entry_and_exits(
        setup,
        entry_cum="500",
        exits=[{"execId": "x1", "execQty": "100", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "2000000"}],
        entry_time_ms=1_000_000,
    )
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=f"{setup}-live", trade_generation=1, session_doc=_session(setup)
    )
    assert raw.get("ok") is False
    assert not raw.get("full_exit_confirmed")


def test_c_entry500_exit200_plus_100_no_full_exit(env):
    setup = "hlm-fc-c"
    close = compact_order_link_id(setup, "long-tp", generation=1)
    om = _om_with_entry_and_exits(
        setup,
        entry_cum="500",
        exits=[
            {"execId": "x1", "execQty": "200", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "2000000"},
            {"execId": "x2", "execQty": "100", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "2000001"},
        ],
    )
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=f"{setup}-live", trade_generation=1, session_doc=_session(setup)
    )
    assert raw.get("ok") is False


def test_d_entry500_exit200_100_200_full_exit(env):
    setup = "hlm-fc-d"
    close = compact_order_link_id(setup, "long-tp", generation=1)
    om = _om_with_entry_and_exits(
        setup,
        entry_cum="500",
        exits=[
            {"execId": "x1", "execQty": "200", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "2000000"},
            {"execId": "x2", "execQty": "100", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "2000001"},
            {"execId": "x3", "execQty": "200", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "2000002"},
        ],
    )
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=f"{setup}-live", trade_generation=1, session_doc=_session(setup)
    )
    assert raw.get("ok") is True
    assert raw.get("full_exit_confirmed") is True


def test_e_historical_exit_before_entry_no_recovery(env):
    setup = "hlm-fc-e"
    close = compact_order_link_id(setup, "long-tp", generation=1)
    om = _om_with_entry_and_exits(
        setup,
        entry_cum="500",
        exits=[{"execId": "old", "execQty": "500", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "500000"}],
        entry_time_ms=2_000_000,
    )
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=f"{setup}-live", trade_generation=1, session_doc=_session(setup)
    )
    assert raw.get("ok") is False
    assert raw.get("reason") == "no_scoped_long_exit_executions"


def test_f_missing_exec_id_not_recorded(env):
    setup = "hlm-fc-f"
    sid = f"{setup}-live"
    ingest_rest_execution_rows(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=1,
        rows=[{"exec_id": "", "exit_qty": Decimal("500"), "reference_long_qty": Decimal("500")}],
        reference_long_qty=Decimal("500"),
    )
    assert get_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1) is None


def test_g_stale_authorization_blocks_cancel_write(env):
    setup = "hlm-fc-g"
    session = _session(setup)
    bundle, rec = _rest_flat_bundle(setup)
    session["position_authority"] = bundle
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=1,
        exec_id="g-exit",
        exit_qty=Decimal("500"),
        long_qty_before=Decimal("500"),
        observation_timestamp=8000.0,
    )
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=_preview(),
        open_orders=_open_orders(session),
        reconcile=rec,
    )
    assert auth
    auth["issued_at"] = time.time() - 500
    plan = plan_open_hedge_cancels(session_doc=session, open_orders=_open_orders(session), setup_id=setup, preview=_preview())
    ok, reason = confirm_hedge_cancel_at_write_boundary(
        auth,
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        cancel_plan=plan,
        position_authority=bundle,
    )
    assert ok is False
    assert reason == "authorization_stale"


def test_h_conflicting_authority_blocks_cancel(env):
    setup = "hlm-fc-h"
    session = _session(setup)
    bundle, rec = _rest_flat_bundle(setup, conflicts=["accounting_long_mismatch"], long_state=CONFLICTING)
    assert position_authority_usable_for_cancel(bundle)[0] is False
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=1,
        exec_id="h-ex",
        exit_qty=Decimal("500"),
        long_qty_before=Decimal("500"),
        observation_timestamp=8000.0,
    )
    auth = evaluate_opening_hedge_cancel_authorization(
        source_path="test",
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        position_authority=bundle,
        cancel_plan=plan_open_hedge_cancels(
            session_doc=session, open_orders=_open_orders(session), setup_id=setup, preview=_preview()
        ),
    )
    assert auth.get("allowed") is False


def test_i_stale_rehedge_authority_reconciled(env):
    setup = "hlm-fc-i"
    session = _session(setup)
    session["position_authority"] = {
        "source": "rest_position_snapshot",
        "data_validity": "valid",
        "freshness": "stale",
        "long_state": "STALE",
        "observed_rest_long_qty": "0",
        "snapshot_timestamp": 1.0,
    }
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [], "short": [{"size": "50", "positionIdx": 2, "symbol": "DOGEUSDT"}]},
        "positions_read": {
            "ok": True,
            "transport_status": "success",
            "observation_timestamp": time.time(),
        },
    }
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=1,
        exec_id="i-ex",
        exit_qty=Decimal("500"),
        long_qty_before=Decimal("500"),
        observation_timestamp=8000.0,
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
    assert session["position_authority"].get("freshness") == "fresh"


def test_j_partial_ws_plus_rest_no_double_count(env):
    setup = "hlm-fc-j"
    sid = f"{setup}-live"
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        trade_generation=1,
        exec_id="shared",
        exit_qty=Decimal("300"),
        long_qty_before=Decimal("500"),
        observation_timestamp=5000.0,
    )
    record_ws_long_entry_fill(
        symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1, exec_id="ent", entry_qty=Decimal("500")
    )
    close = compact_order_link_id(setup, "long-tp", generation=1)
    om = _om_with_entry_and_exits(
        setup,
        entry_cum="500",
        exits=[
            {"execId": "shared", "execQty": "300", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "5000000"},
            {"execId": "rest2", "execQty": "200", "side": "Sell", "positionIdx": 1, "orderLinkId": close, "execTime": "5000001"},
        ],
    )
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1, session_doc=_session(setup)
    )
    assert raw.get("full_exit_confirmed") is True
    ev = get_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=sid, trade_generation=1)
    assert Decimal(ev["exit_qty_total"]) == Decimal("500")


def test_productive_p1hfg_cancel_requires_fresh_write_confirmation(env):
    setup = "hlm-fc-p1"
    session = _session(setup)
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [], "short": []},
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
    record_ws_long_entry_fill(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=1,
        exec_id="en",
        entry_qty=Decimal("500"),
        observation_timestamp=7_000.0,
    )
    record_ws_long_exit_fill(
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        trade_generation=1,
        exec_id="ex",
        exit_qty=Decimal("500"),
        long_qty_before=Decimal("500"),
        observation_timestamp=8_000.0,
    )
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
    assert session.get("position_authority", {}).get("freshness") == "fresh"