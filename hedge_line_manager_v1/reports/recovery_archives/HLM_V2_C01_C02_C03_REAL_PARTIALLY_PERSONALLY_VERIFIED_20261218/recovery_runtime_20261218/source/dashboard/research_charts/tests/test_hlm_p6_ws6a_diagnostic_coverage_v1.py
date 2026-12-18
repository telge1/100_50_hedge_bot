"""P6-WS-6A — diagnostic identities for mismatch, S9, amend prices, overlay restore."""

from __future__ import annotations

import json

import pytest

from research_charts.hlm_central_state_snapshot_v1 import S9_EXIT_RECONCILIATION
from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    central_trace_path,
    flush_execution_trace_for_tests,
    resolve_trace_dir,
)
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP, _assert_drawing_setup_matches_preview
from research_charts.hlm_live_entry_amend_confirm_v1 import confirm_entry_limit_amend
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_live_real_initial_tp_authorization_v1 import initial_long_tp_worker_writes_authorized
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import evaluate_trade_coordinator


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    clear_position_authority_store()
    yield tmp_path
    clear_position_authority_store()


def _rows(symbol="DOGEUSDT", live_setup_id="obs-diag-live") -> list[dict]:
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=symbol, live_setup_id=live_setup_id)
    fallback = resolve_trace_dir() / "hlm_e2e_execution_trace.jsonl"
    rows: list[dict] = []
    for p in (path, fallback):
        if p.is_file():
            rows.extend(json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip())
    return rows


def test_hedge_setup_mismatch_records_drawing_identities(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="hlm-expected-live")
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-expected-live",
        "hedge_setup_id": "hlm-expected",
        "trade_generation": 18,
        "real_session_active": True,
        "action_lines": [],
    }
    meta = {
        "hedge_action": "hedge_open_50",
        "owner": HLM_LIVE_PREVIEW_OWNERSHIP,
        "hedge_setup_id": "hlm-wrong-live",
    }
    with pytest.raises(HlmHedgeValidationError, match="hedge setup mismatch on drawing"):
        _assert_drawing_setup_matches_preview(meta, preview, sim_drawing_id="draw-9")
    rows = [r for r in _rows("DOGEUSDT", "hlm-expected-live") if r.get("event_type") == "drawing_setup_mismatch"]
    assert rows
    payload = rows[-1]["payload"]
    assert payload["drawing_id"] == "draw-9"
    assert payload["drawing_setup_id"] == "hlm-wrong-live"
    assert payload["expected_setup_id"] == "hlm-expected-live"
    assert payload["live_setup_id"] == "hlm-expected-live"
    assert payload["trade_generation"] == 18
    assert payload["preview_vs_real"] == "REAL"
    assert payload["rejection_reason"] == "hedge setup mismatch on drawing"


def test_s9_coordinator_blockers_are_traced(env, monkeypatch):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-diag-live")
    monkeypatch.setattr(
        "research_charts.hlm_trade_coordinator_v1.build_central_state_snapshot",
        lambda *_a, **_k: {"main_state": S9_EXIT_RECONCILIATION},
    )
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "obs-diag-live",
        "trade_generation": 18,
        "real_session_active": True,
        "position_authority": {"long_state": "unknown", "short_state": "unknown"},
    }
    out = evaluate_trade_coordinator(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id="obs-diag-live",
        accounting_long=0,
        accounting_short=0,
        open_orders=[],
    )
    assert out["main_state"] == S9_EXIT_RECONCILIATION
    rows = [r for r in _rows() if r.get("event_type") == "coordinator_evaluation"]
    assert rows
    payload = rows[-1]["payload"]
    assert payload["s9_state"] is True
    assert payload["s9_blockers"]
    assert all("reason" in b for b in payload["s9_blockers"])
    gates = [r for r in _rows() if r.get("event_type") == "coordinator_write_gate"]
    _ = gates


def test_native_amend_requested_versus_confirmed_price(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-diag-live")
    open_row = {
        "orderId": "oid-am",
        "orderLinkId": "link-am",
        "orderStatus": "New",
        "price": "0.05378",
        "qty": "200",
        "leavesQty": "200",
    }

    class _OM:
        def fetch_open_orders(self, *_a, **_k):
            return [open_row]

    out = confirm_entry_limit_amend(
        _OM(),
        symbol="DOGEUSDT",
        order_id="oid-am",
        order_link_id="link-am",
        expected_price="0.05378",
        expected_qty="200",
        open_orders=[open_row],
        timeout=0.2,
    )
    assert out.get("price_confirmed") is True
    rows = [r for r in _rows() if r.get("event_type") == "native_amend_price"]
    assert rows
    payload = rows[-1]["payload"]
    assert payload["requested_price"] == payload["confirmed_price"]
    assert payload["requested_price"]


def test_browser_refresh_overlay_restore_is_traced(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="hlm-dogeusdt-ws5a-live")
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-ws5a-live",
        "trade_generation": 18,
        "entry_order_link_generation": 1,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "entry-oid-ws5a",
                "order_link_id": setup_order_link_id("hlm-dogeusdt-ws5a", "live-entry", generation=1),
            }
        },
    }
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {"long": [{"size": "500", "avgPrice": "0.04711", "positionIdx": 1}], "short": []},
            "positions_read": {"ok": True},
        },
    )
    ov = build_real_market_entry_fill_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-ws5a",
        session=sess,
        preview={"strategy": {"entry_type": "Market"}},
    )
    assert ov is not None
    rows = [
        r
        for r in _rows("DOGEUSDT", "hlm-dogeusdt-ws5a-live")
        if r.get("event_type") in ("overlay_restore", "overlay_delivery")
    ]
    assert rows
    assert rows[-1]["payload"]["restore_source"] == "browser_session_refresh"


def test_initial_tp_eligibility_is_traced(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-diag-live")
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "obs-diag-live",
        "trade_generation": 18,
        "real_session_active": True,
        "dynamic_exits_armed": True,
    }
    out = initial_long_tp_worker_writes_authorized(
        session_doc=sess,
        symbol="DOGEUSDT",
        live_setup_id="obs-diag-live",
        accounting=None,
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview={"strategy": {"initial_long_tp_price": "0.06"}},
        setup_id="obs-diag",
    )
    assert out.get("authorized") is False
    assert out.get("reason") == "dynamic_exits_armed"
    rows = [r for r in _rows() if r.get("event_type") == "initial_long_tp_decision"]
    assert rows
    payload = rows[-1]["payload"]
    assert payload["eligible"] is False
    assert payload["submitted"] is False
    assert payload["reason"] == "dynamic_exits_armed"
