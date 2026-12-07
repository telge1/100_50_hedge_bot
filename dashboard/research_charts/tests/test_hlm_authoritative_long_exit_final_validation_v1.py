"""Production-near WS → persist → hedge-cancel validation (isolated transport)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_autonomous_worker_v1 import inject_ws_message_for_tests, reset_seen_exec_ids_for_tests
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS, reconcile_flat_position_lifecycle_session
from research_charts.hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir, save_real_session
from research_charts.hlm_live_ws_entry_fill_v1 import reset_entry_fill_accumulators
from research_charts.hlm_order_ownership_v1 import compact_order_link_id, setup_order_link_id
from research_charts.hlm_authoritative_long_exit_evidence_v1 import reset_long_exit_accumulators
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    reset_entry_fill_accumulators()
    reset_long_exit_accumulators()
    reset_seen_exec_ids_for_tests()
    yield tmp_path


def _preview(*, setup: str, q0: str = "500") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "bias": "LONG",
        "revision": 1,
        "live_setup_id": f"{setup}-live",
        "strategy": {"planned_long_qty": q0, "preparation_mode": "full_hedge"},
        "readiness": {"variant": "A", "data_source": "BYBIT_READONLY"},
        "action_lines": [
            {
                "live_line_ref": "hedge-50",
                "sim_drawing_id": "d-open",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.0498",
            },
            {
                "live_line_ref": "close-25",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04592",
            },
        ],
    }


def _session_doc(*, setup: str, gen: int = 1) -> dict:
    entry_link = setup_order_link_id(setup, "live-entry", generation=gen)
    hedge_link = compact_order_link_id(setup, "hedge-open-50", generation=gen)
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{setup}-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": gen,
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "entry-oid", "order_link_id": entry_link},
            "hedge-50": {"order_id": "hedge-oid-1", "order_link_id": hedge_link},
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": "hedge-oid-1",
        },
    }


def _exec_ws(*, exec_id: str, side: str, qty: str, link: str, oid: str, pidx: int, exec_time: str):
    return {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": exec_id,
                "orderId": oid,
                "orderLinkId": link,
                "side": side,
                "execType": "Trade",
                "execQty": qty,
                "execPrice": "0.05",
                "execTime": exec_time,
                "positionIdx": pidx,
            }
        ],
    }


def _flat_positions():
    return {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": []},
    }


def test_a_entry_ws_then_stale_rest_hedge_on_book_zero_cancel(env):
    setup = "hlm-dogeusdt-vala"
    sid = f"{setup}-live"
    preview = _preview(setup=setup)
    doc = _session_doc(setup=setup)
    save_real_session(doc)
    entry_link = doc["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="en1",
            side="Buy",
            qty="500",
            link=entry_link,
            oid="entry-oid",
            pidx=1,
            exec_time="1700000001000",
        )
    )
    hedge_link = doc["order_map"]["hedge-50"]["order_link_id"]
    hedge_open = [{"orderId": "hedge-oid-1", "orderLinkId": hedge_link, "orderStatus": "Untriggered"}]
    ex = MagicMock()
    ex.reconcile_positions.return_value = _flat_positions()
    ex.cancel_setup_order = MagicMock()
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=setup,
        preview=preview,
        session_doc=load_real_session("DOGEUSDT", sid) or doc,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=hedge_open,
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 0
    ex.cancel_setup_order.assert_not_called()


def test_b_long_close_ws_persisted_cancel_then_flat(env):
    setup = "hlm-dogeusdt-valb"
    sid = f"{setup}-live"
    preview = _preview(setup=setup)
    doc = _session_doc(setup=setup)
    save_real_session(doc)
    entry_link = doc["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="en1",
            side="Buy",
            qty="500",
            link=entry_link,
            oid="entry-oid",
            pidx=1,
            exec_time="1700000001000",
        )
    )
    close_link = compact_order_link_id(setup, "main-long-close", generation=1)
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="ex1",
            side="Sell",
            qty="500",
            link=close_link,
            oid="close-oid",
            pidx=1,
            exec_time="1700000005000",
        )
    )
    reloaded = load_real_session("DOGEUSDT", sid)
    assert reloaded and reloaded.get("authoritative_long_exit_evidence", {}).get("confirmed")
    hedge_link = doc["order_map"]["hedge-50"]["order_link_id"]
    ex = MagicMock()
    ex.reconcile_positions.return_value = _flat_positions()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    session = reloaded or doc
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=setup,
        preview=preview,
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[{"orderId": "hedge-oid-1", "orderLinkId": hedge_link, "orderStatus": "Untriggered"}],
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 1
    flat_snap = {
        "ok": True,
        "symbol": "DOGEUSDT",
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    flat = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        session=session,
        executor=ex,
        exchange_snapshot=flat_snap,
        strict_entry_fill_proof=False,
    )
    assert flat.get("released")
    assert session.get("entry_submit_status") == FLAT_RECONCILE_STATUS


def test_c_actual_entry_400_full_close_400_authorizes_cancel(env):
    setup = "hlm-dogeusdt-valc"
    sid = f"{setup}-live"
    preview = _preview(setup=setup, q0="500")
    doc = _session_doc(setup=setup)
    doc["promoted_long_qty"] = "400"
    save_real_session(doc)
    entry_link = doc["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="en-partial",
            side="Buy",
            qty="400",
            link=entry_link,
            oid="entry-oid",
            pidx=1,
            exec_time="1700000001000",
        )
    )
    close_link = compact_order_link_id(setup, "main-long-close", generation=1)
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="ex-partial",
            side="Sell",
            qty="400",
            link=close_link,
            oid="close-oid",
            pidx=1,
            exec_time="1700000006000",
        )
    )
    reloaded = load_real_session("DOGEUSDT", sid)
    exit_ev = (reloaded or {}).get("authoritative_long_exit_evidence") or {}
    assert exit_ev.get("confirmed")
    assert exit_ev.get("entry_qty") == "400"
    assert exit_ev.get("cum_exit_qty") == "400"
    hedge_link = doc["order_map"]["hedge-50"]["order_link_id"]
    ex = MagicMock()
    ex.reconcile_positions.return_value = _flat_positions()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=setup,
        preview=preview,
        session_doc=reloaded or doc,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[{"orderId": "hedge-oid-1", "orderLinkId": hedge_link, "orderStatus": "Untriggered"}],
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 1


def test_d_hedge_open_sell_idx2_not_long_exit(env):
    setup = "hlm-dogeusdt-vald"
    doc = _session_doc(setup=setup)
    save_real_session(doc)
    entry_link = doc["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="en1",
            side="Buy",
            qty="500",
            link=entry_link,
            oid="entry-oid",
            pidx=1,
            exec_time="1700000001000",
        )
    )
    hedge_link = doc["order_map"]["hedge-50"]["order_link_id"]
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="hs1",
            side="Sell",
            qty="250",
            link=hedge_link,
            oid="hedge-oid-1",
            pidx=2,
            exec_time="1700000004000",
        )
    )
    reloaded = load_real_session("DOGEUSDT", f"{setup}-live")
    assert not (reloaded or {}).get("authoritative_long_exit_evidence")


def test_e_ws_partial_then_history_completes_exit(env):
    setup = "hlm-dogeusdt-vale"
    sid = f"{setup}-live"
    preview = _preview(setup=setup)
    doc = _session_doc(setup=setup)
    save_real_session(doc)
    entry_link = doc["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="en1",
            side="Buy",
            qty="500",
            link=entry_link,
            oid="entry-oid",
            pidx=1,
            exec_time="1700000001000",
        )
    )
    close_link = compact_order_link_id(setup, "main-long-close", generation=1)
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="ex-part",
            side="Sell",
            qty="200",
            link=close_link,
            oid="close-a",
            pidx=1,
            exec_time="1700000004000",
        )
    )
    ex = MagicMock()
    ex.fetch_order_history.return_value = [
        {
            "orderId": "close-b",
            "orderLinkId": close_link,
            "symbol": "DOGEUSDT",
            "side": "Sell",
            "positionIdx": 1,
            "orderStatus": "Filled",
            "cumExecQty": "300",
            "updatedTime": "1700000007000",
        }
    ]
    ex.reconcile_positions.return_value = _flat_positions()
    hedge_link = doc["order_map"]["hedge-50"]["order_link_id"]
    session = load_real_session("DOGEUSDT", sid) or doc
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=setup,
        preview=preview,
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[{"orderId": "hedge-oid-1", "orderLinkId": hedge_link, "orderStatus": "Untriggered"}],
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 1


def test_f_restart_loads_persisted_exit_evidence(env):
    setup = "hlm-dogeusdt-valf"
    sid = f"{setup}-live"
    preview = _preview(setup=setup)
    doc = _session_doc(setup=setup)
    save_real_session(doc)
    entry_link = doc["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="en1",
            side="Buy",
            qty="500",
            link=entry_link,
            oid="entry-oid",
            pidx=1,
            exec_time="1700000001000",
        )
    )
    close_link = compact_order_link_id(setup, "main-long-close", generation=1)
    inject_ws_message_for_tests(
        _exec_ws(
            exec_id="ex1",
            side="Sell",
            qty="500",
            link=close_link,
            oid="close-oid",
            pidx=1,
            exec_time="1700000005000",
        )
    )
    fresh = load_real_session("DOGEUSDT", sid)
    assert fresh and fresh.get("authoritative_entry_fill_evidence")
    assert fresh.get("authoritative_long_exit_evidence", {}).get("confirmed")
    reset_long_exit_accumulators()
    ex = MagicMock()
    ex.reconcile_positions.return_value = _flat_positions()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    worker_view = load_real_session("DOGEUSDT", sid) or fresh
    hedge_link = worker_view["order_map"]["hedge-50"]["order_link_id"]
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=setup,
        preview=preview,
        session_doc=worker_view,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[{"orderId": "hedge-oid-1", "orderLinkId": hedge_link, "orderStatus": "Untriggered"}],
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 1


def test_g_new_generation_ignores_old_exit_evidence(env):
    setup = "hlm-dogeusdt-valg"
    sid = f"{setup}-live"
    preview = _preview(setup=setup)
    doc = _session_doc(setup=setup, gen=2)
    doc["authoritative_long_exit_evidence"] = {
        "confirmed": True,
        "generation": 1,
        "entry_qty": "500",
        "cum_exit_qty": "500",
        "exec_ids": ["old"],
        "last_exec_time_ms": 9_000_000_000_000,
        "via": "stale",
    }
    doc["authoritative_entry_fill_evidence"] = {
        "generation": 1,
        "cum_exec_qty": "500",
        "exec_time_ms": 1_000,
    }
    save_real_session(doc)
    ex = MagicMock()
    ex.reconcile_positions.return_value = _flat_positions()
    ex.cancel_setup_order = MagicMock()
    session = load_real_session("DOGEUSDT", sid) or doc
    hedge_link = session["order_map"]["hedge-50"]["order_link_id"]
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=setup,
        preview=preview,
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[{"orderId": "hedge-oid-1", "orderLinkId": hedge_link, "orderStatus": "Untriggered"}],
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 0
    ex.cancel_setup_order.assert_not_called()