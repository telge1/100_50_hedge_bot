"""P2C minimal final patch — snapshot age, manual exit, per-write boundary."""

from __future__ import annotations

import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_cancel_authorization_v1 import (
    SNAPSHOT_MAX_AGE_SEC,
    evaluate_opening_hedge_cancel_authorization,
    position_authority_usable_for_cancel,
)
from research_charts.hlm_hedge_open_cancel_v1 import execute_open_hedge_cancel_batch, plan_open_hedge_cancels
from research_charts.hlm_long_exit_evidence_v1 import (
    clear_long_exit_evidence_store,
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
    with_positions_read_for_tests,
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    clear_position_authority_store()
    clear_long_exit_evidence_store()
    yield tmp_path


def _bundle(*, setup: str, ts: float, gen: int = 1, sym: str = "DOGEUSDT"):
    rec = with_positions_read_for_tests(
        {
            "ok": True,
            "positions": {"ok": True, "long": [], "short": []},
            "positions_read": {"ok": True, "transport_status": "success", "observation_timestamp": ts},
        }
    )
    return ingest_rest_reconcile(
        symbol=sym,
        live_setup_id=f"{setup}-live",
        trade_generation=gen,
        reconcile=rec,
    )


def test_stale_snapshot_timestamp_rejected_despite_freshness_label(env):
    now = time.time()
    bundle = _bundle(setup="hlm-mp-stale", ts=now - SNAPSHOT_MAX_AGE_SEC - 5.0)
    assert bundle["freshness"] == "fresh"
    ok, reason = position_authority_usable_for_cancel(
        bundle,
        symbol="DOGEUSDT",
        live_setup_id="hlm-mp-stale-live",
        trade_generation=1,
        decision_time=now,
    )
    assert ok is False
    assert reason == "position_authority_snapshot_too_old"


def test_new_auth_on_old_snapshot_rejected_at_write(env):
    setup = "hlm-mp-auth-old"
    now = time.time()
    old_bundle = _bundle(setup=setup, ts=now - SNAPSHOT_MAX_AGE_SEC - 3.0)
    session = {"live_setup_id": f"{setup}-live", "trade_generation": 1}
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session["order_map"] = {"hedge-50": {"order_id": "oid-h", "order_link_id": link}}
    plan = plan_open_hedge_cancels(
        session_doc=session,
        open_orders=[{"orderId": "oid-h", "orderLinkId": link, "orderStatus": "Untriggered"}],
        setup_id=setup,
        preview={"action_lines": [{"live_line_ref": "hedge-50", "hedge_action": "hedge_open_50"}]},
    )
    seed_full_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], trade_generation=1)
    auth_eval = evaluate_opening_hedge_cancel_authorization(
        source_path="test",
        symbol="DOGEUSDT",
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        position_authority=old_bundle,
        cancel_plan=plan,
    )
    assert auth_eval.get("allowed") is False
    assert auth_eval.get("blocked_reason") == "position_authority_snapshot_too_old"


def test_wrong_setup_generation_identity_rejected(env):
    now = time.time()
    bundle = _bundle(setup="hlm-mp-id", ts=now)
    ok, reason = position_authority_usable_for_cancel(
        bundle,
        symbol="DOGEUSDT",
        live_setup_id="other-live",
        trade_generation=1,
        decision_time=now,
    )
    assert ok is False
    assert reason == "position_authority_setup_mismatch"
    ok2, reason2 = position_authority_usable_for_cancel(
        bundle,
        symbol="DOGEUSDT",
        live_setup_id="hlm-mp-id-live",
        trade_generation=9,
        decision_time=now,
    )
    assert ok2 is False
    assert reason2 == "position_authority_generation_mismatch"


def test_manual_exit_without_entry_anchor_rejected(env):
    setup = "hlm-mp-manual-no"
    session = {
        "live_setup_id": f"{setup}-live",
        "trade_generation": 1,
        "order_map": {},
    }
    om = MagicMock()
    om.fetch_order_history.return_value = [{"cumExecQty": "500", "positionIdx": 1}]
    om.fetch_execution_list_result.return_value = {
        "ok": True,
        "list": [
            {
                "execId": "manual-1",
                "execQty": "500",
                "side": "Sell",
                "positionIdx": 1,
                "execTime": "2000000",
            }
        ],
        "nextPageCursor": None,
    }
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=f"{setup}-live", trade_generation=1, session_doc=session
    )
    assert raw.get("ok") is False


def test_manual_exit_after_entry_anchor_accepted(env):
    setup = "hlm-mp-manual-ok"
    session = {
        "live_setup_id": f"{setup}-live",
        "trade_generation": 1,
        "order_map": {
            "live-entry": {
                "order_link_id": compact_order_link_id(setup, "live-entry", generation=1),
            }
        },
    }
    entry_link = session["order_map"]["live-entry"]["order_link_id"]
    om = MagicMock()
    om.fetch_order_history.return_value = [
        {"cumExecQty": "500", "orderLinkId": entry_link, "updatedTime": "1000000", "positionIdx": 1}
    ]
    om.fetch_execution_list_result.return_value = {
        "ok": True,
        "list": [
            {
                "execId": "manual-ok",
                "execQty": "500",
                "side": "Sell",
                "positionIdx": 1,
                "execTime": "2000000",
            }
        ],
        "nextPageCursor": None,
    }
    raw = recover_long_exit_evidence_from_order_manager(
        om, symbol="DOGEUSDT", live_setup_id=f"{setup}-live", trade_generation=1, session_doc=session
    )
    assert raw.get("full_exit_confirmed") is True


def test_evidence_change_blocks_second_cancel_write(env):
    setup = "hlm-mp-two"
    link1 = compact_order_link_id(setup, "hedge-open-50", generation=1)
    link2 = compact_order_link_id(setup, "re-hedge-50", generation=1)
    session = {
        "live_setup_id": f"{setup}-live",
        "trade_generation": 1,
        "order_map": {
            "h1": {"order_id": "oid-1", "order_link_id": link1},
            "h2": {"order_id": "oid-2", "order_link_id": link2},
        },
    }
    open_orders = [
        {"orderId": "oid-1", "orderLinkId": link1, "orderStatus": "Untriggered"},
        {"orderId": "oid-2", "orderLinkId": link2, "orderStatus": "Untriggered"},
    ]
    preview = {
        "action_lines": [
            {"live_line_ref": "h1", "hedge_action": "hedge_open_50"},
            {"live_line_ref": "h2", "hedge_action": "re_hedge_50"},
        ]
    }
    rec = with_positions_read_for_tests({"ok": True, "positions": {"ok": True, "long": [], "short": []}})
    seed_full_long_exit_evidence(symbol="DOGEUSDT", live_setup_id=session["live_setup_id"], trade_generation=1)
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=session["live_setup_id"],
        session_doc=session,
        preview=preview,
        open_orders=open_orders,
        reconcile=rec,
    )
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }

    call_count = {"n": 0}

    def _cancel(**_kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            clear_long_exit_evidence_store()
            record_ws_long_exit_fill(
                symbol="DOGEUSDT",
                live_setup_id=session["live_setup_id"],
                trade_generation=1,
                exec_id="mutated-exit-only",
                exit_qty=Decimal("100"),
                long_qty_before=Decimal("500"),
                observation_timestamp=time.time() - 5.0,
            )
        return ex.cancel_setup_order.return_value

    ex.cancel_setup_order.side_effect = lambda **_kw: _cancel()
    out = execute_open_hedge_cancel_batch(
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
    assert out.get("actual_exchange_writes") == 1
    blocked = [r for r in out.get("cancel_results") or [] if r.get("blocked")]
    assert len(blocked) == 1