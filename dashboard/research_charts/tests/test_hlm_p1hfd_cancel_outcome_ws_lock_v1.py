"""P1HF-D — cancel outcome UX, WS telemetry, worker lock priority (fake exchange only)."""

from __future__ import annotations

import json
import threading
import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_cancel_outcome_v1 import (
    CANCEL_OUTCOME_CANCELLED,
    CANCEL_OUTCOME_FILLED,
    CANCEL_OUTCOME_UNKNOWN,
    enrich_cancel_response,
    map_terminal_to_cancel_outcome,
)
from research_charts.hlm_fast_execution_v1 import ingest_ws_message
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_cancel_v1 import apply_entry_cancel_terminal_outcome
from research_charts.hlm_live_worker_queue_v1 import lock_for, serialized_setup
from research_charts.hlm_live_ws_entry_fill_v1 import match_execution_to_owned_session, reset_entry_fill_accumulators
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_ws_execution_telemetry_v1 import reset_for_tests, snapshot


@pytest.fixture(autouse=True)
def _telemetry_reset():
    reset_for_tests()
    reset_entry_fill_accumulators()
    yield
    reset_for_tests()


def test_map_terminal_outcomes_distinct():
    assert map_terminal_to_cancel_outcome(terminal_outcome="cancelled_no_fill", terminal_meta={}) == CANCEL_OUTCOME_CANCELLED
    assert map_terminal_to_cancel_outcome(terminal_outcome="filled", terminal_meta={"long_qty": "200"}) == CANCEL_OUTCOME_FILLED
    assert map_terminal_to_cancel_outcome(terminal_outcome="open", terminal_meta={}) == "still_open"
    assert map_terminal_to_cancel_outcome(terminal_outcome="unknown", terminal_meta={}) == CANCEL_OUTCOME_UNKNOWN


def test_enrich_filled_never_shows_cancel_success():
    out = enrich_cancel_response(
        {"ok": True, "terminal_outcome": "filled", "terminal_meta": {"long_qty": "200"}},
        cancel_exchange_result={
            "cancel_ack": False,
            "terminal_confirmed": True,
            "last_post_error": {"retCode": 110001, "retMsg": "order not exists"},
        },
    )
    assert out["cancel_outcome"] == CANCEL_OUTCOME_FILLED
    assert out["show_cancel_success"] is False
    assert out["overlay_purge_allowed"] is True
    assert out["user_message_key"] == "cancel_aborted_order_filled"


def test_enrich_unknown_blocks_overlay_purge():
    out = enrich_cancel_response(
        {"ok": False, "blocked": True, "terminal_outcome": "unknown"},
        cancel_exchange_result={"cancel_ack": True, "terminal_confirmed": True},
    )
    assert out["cancel_outcome"] == CANCEL_OUTCOME_UNKNOWN
    assert out["overlay_purge_allowed"] is False
    assert out["show_cancel_success"] is False


def test_ws_match_by_order_id_without_order_link_id():
    sid = "hlm-dogeusdt-p1hfd-live"
    setup = sid.replace("-live", "")
    gen = 13
    link = setup_order_link_id(setup, "live-entry", generation=gen)
    doc = {
        "entry_order_link_generation": gen,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "live-oid-13", "order_link_id": link}},
    }
    seen: set[str] = set()
    msg = {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": "exec-fast-1",
                "orderId": "live-oid-13",
                "orderLinkId": "",
                "side": "Buy",
                "execType": "Trade",
                "execQty": "200",
                "execPrice": "0.05581",
                "execTime": "1700000005000",
                "positionIdx": 1,
            }
        ],
    }
    parsed = ingest_ws_message(msg, seen_exec_ids=seen)
    assert len(parsed) == 1
    verdict = match_execution_to_owned_session(parsed[0], symbol="DOGEUSDT", live_setup_id=sid, doc=doc)
    assert verdict["matched"] is True
    telem = snapshot()["counters"]
    assert telem.get("parsed_executions", 0) >= 1


def test_apply_cancel_filled_outcome_g13_pattern(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    sid = "hlm-dogeusdt-p1hfd-live"
    setup = sid.replace("-live", "")
    link = setup_order_link_id(setup, "live-entry", generation=13)
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "entry_order_link_generation": 13,
        "pending_entry_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-g13", "order_link_id": link}},
    }
    hist = {
        "orderId": "oid-g13",
        "orderLinkId": link,
        "orderStatus": "Filled",
        "cumExecQty": "200",
        "leavesQty": "0",
        "qty": "200",
    }
    om = MagicMock()
    om.fetch_open_orders.return_value = []
    om.fetch_order_history.return_value = [hist]

    def _reconcile_positions(symbol):
        return {"positions": {"ok": True, "long": [{"positionIdx": 1, "size": "200"}], "short": []}}

    executor = MagicMock()
    executor.reconcile_positions = _reconcile_positions
    executor._om_or_load.return_value = om

    cancel_res = {
        "cancel_ack": False,
        "terminal_confirmed": True,
        "terminal": {"terminal_confirmed": True, "status": "Filled", "cumExecQty": "200"},
        "actual_exchange_writes": 0,
        "last_post_error": {"retCode": 110001, "retMsg": "order not exists or too late to cancel"},
    }
    exec_root = tmp_path / "exec"
    exec_root.mkdir(parents=True, exist_ok=True)
    out = apply_entry_cancel_terminal_outcome(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        live_line_ref=LIVE_ENTRY_REF,
        session=session,
        preview=None,
        preview_root=None,
        exec_root=exec_root,
        executor=executor,
        cancel_exchange_result=cancel_res,
    )
    assert out["ok"] is True
    assert out["cancel_outcome"] == CANCEL_OUTCOME_FILLED
    assert out["show_cancel_success"] is False
    assert session.get("real_session_active") is True


def test_nonblocking_reconcile_defers_when_interactive_holds_lock():
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-lock-live"
    held = threading.Event()
    release = threading.Event()
    results: list[str] = []

    def interactive():
        with serialized_setup(sym, sid, blocking=True):
            held.set()
            release.wait(timeout=5)

    def background():
        held.wait(timeout=5)
        with serialized_setup(sym, sid, blocking=False) as acquired:
            results.append("busy" if not acquired else "ran")
            release.set()

    t1 = threading.Thread(target=interactive)
    t2 = threading.Thread(target=background)
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)
    assert results == ["busy"]