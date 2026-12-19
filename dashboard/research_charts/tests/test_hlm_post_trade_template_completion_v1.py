"""Post-trade template completion — flat reconcile session/chart cleanup (G2–G5)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from hlm.reconciliation.flat_position_lifecycle import (
    FLAT_OUTCOME,
    FLAT_RECONCILE_STATUS,
    _archive_obsolete_preview_lines_after_confirmed_flat,
    _archive_terminal_dynamic_exit_session_state,
    needs_flat_position_lifecycle_reconcile,
)
from research_charts.hlm_live_drawing_ownership_release_v1 import HEDGE_ACTIONS_OWNERSHIP_LIFECYCLE
from research_charts.hlm_live_flat_position_reconcile_v1 import reconcile_flat_position_lifecycle_session
from research_charts.hlm_live_pending_entry_v1 import pending_entry_session_active
from research_charts.hlm_live_preview_strategy_editable_v1 import (
    partial_tp_preview_strategy_editable,
    rehedge_preview_strategy_editable,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


def _flat_snap(**kw):
    base = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    base.update(kw)
    return base


def _active_session(**kw):
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-pttc-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": 2,
        "order_map": {"live_entry": {"order_id": "ex-1", "order_link_id": "h:test:g2"}},
        "dynamic_exits_armed": True,
        "setup_completed": True,
        "applied_exit_revision": 7,
        "exit_legs": {"long_tp": {"armed": True}},
        "manual_exit_overrides": {"short_sl": {"price": "0.04"}},
    }
    sess.update(kw)
    return sess


def test_g2_dynamic_exit_fields_cleared_with_history():
    session = _active_session()
    _archive_terminal_dynamic_exit_session_state(session)
    assert session.get("dynamic_exits_armed") is False
    assert session.get("setup_completed") is False
    assert "exit_legs" not in session
    assert "manual_exit_overrides" not in session
    assert session.get("applied_exit_revision") is None
    recs = session.get("terminal_exit_leg_records") or []
    assert recs and recs[-1].get("outcome") == FLAT_OUTCOME
    assert recs[-1].get("exit_legs")


def test_g3_all_close_rest_preview_lines_archived():
    session = {
        "symbol": "DOGEUSDT",
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "real_session_active": False,
        "pending_entry_session_active": False,
    }
    preview = {
        "symbol": "DOGEUSDT",
        "real_session_active": False,
        "pending_entry_session_active": False,
        "revision": 1,
        "action_lines": [
            {"live_line_ref": "cr-bound", "hedge_action": "hedge_close_rest", "sim_drawing_id": "d-cr"},
            {"live_line_ref": "L1", "hedge_action": "hedge_open_50", "sim_drawing_id": "d-open"},
        ],
        "archived_action_lines": [],
    }
    _archive_obsolete_preview_lines_after_confirmed_flat(preview, session)
    names = {str(ln.get("hedge_action") or "") for ln in preview.get("action_lines") or []}
    assert "hedge_close_rest" not in names
    assert any(
        a.get("hedge_action") == "hedge_close_rest"
        and a.get("pre_start_archive_reason") == "post_trade_close_rest_retired"
        for a in preview.get("archived_action_lines") or []
    )


def test_g4_initial_long_tp_in_ownership_lifecycle():
    assert "initial_long_tp" in HEDGE_ACTIONS_OWNERSHIP_LIFECYCLE


def test_g5_preview_strategy_editable_after_flat_reconcile():
    flat_doc = {
        "real_session_active": False,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "entry_submit_inflight": False,
        "entry_amend_inflight": False,
    }
    assert partial_tp_preview_strategy_editable(flat_doc)
    assert rehedge_preview_strategy_editable(flat_doc)


def test_pending_entry_blocks_flat_reconcile_need():
    from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

    sess = _active_session(
        real_session_active=True,
        entry_submit_status="SUBMIT_PENDING",
        order_map={LIVE_ENTRY_REF: {"order_id": "pending-1"}},
    )
    assert pending_entry_session_active(sess)
    assert not needs_flat_position_lifecycle_reconcile(sess)


def test_owned_cancel_before_flat_release(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session

    sym, sid = "DOGEUSDT", "hlm-doge-pttc-live"
    session = _active_session()
    save_real_session(session, root=iso["real_exec"])
    cancel_calls: list[dict] = []

    def _fake_cancel(executor, *, symbol, setup_id, live_setup_id):
        cancel_calls.append({"symbol": symbol, "setup_id": setup_id, "live_setup_id": live_setup_id})
        return {"ok": True, "actual_exchange_writes": 1}

    from hlm.reconciliation.reconciliation_runtime_ports import install_reconciliation_runtime_ports

    install_reconciliation_runtime_ports(cancel_all_setup_orders_real=_fake_cancel)
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.prefetch_exchange_snapshot",
        lambda *a, **k: _flat_snap(open_orders_total=0),
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._authoritative_exchange_flat_evidence",
        lambda *a, **k: True,
    )

    out = reconcile_flat_position_lifecycle_session(
        symbol=sym,
        live_setup_id=sid,
        session=session,
        executor=MagicMock(),
        exec_root=iso["real_exec"],
        exchange_snapshot=_flat_snap(open_orders_total=2),
        operator="test_cancel_gate",
    )
    assert cancel_calls, "expected owned-order cancel when open orders block release"
    assert out.get("owned_order_cancel", {}).get("ok") is True
    assert out.get("released")
    after = load_real_session(sym, sid, root=iso["real_exec"])
    assert after.get("real_session_active") is False


def test_trading_box_flat_retired_planned_only():
    from research_charts.hlm_trading_box_v2_authority_v1 import build_trading_box_v2_authoritative

    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [
            {"hedge_action": "hedge_open_50", "live_line_ref": "o", "trigger_price_exchange": "0.05"},
            {"hedge_action": "hedge_close_25", "live_line_ref": "t", "trigger_price_exchange": "0.04"},
            {"hedge_action": "re_hedge_50", "live_line_ref": "r", "trigger_price_exchange": "0.06"},
        ],
    }
    session = {
        "real_session_active": False,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "order_map": {
            "x": {"hedge_action": "hedge_open_50", "order_id": "old", "execution_status": "ACTIVE"}
        },
    }
    box = build_trading_box_v2_authoritative(preview, session_doc=session)
    assert box["phase"] == "flat_retired"
    assert "hedge_close_rest" not in box["cards"]
    assert box["cards"]["hedge_open_50"]["status"] == "vorbereitet"


def test_flat_reconcile_clears_dynamic_exit_via_release(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session

    sym, sid = "DOGEUSDT", "hlm-doge-pttc-live"
    session = _active_session()
    save_real_session(session, root=iso["real_exec"])
    out = reconcile_flat_position_lifecycle_session(
        symbol=sym,
        live_setup_id=sid,
        session=session,
        executor=MagicMock(),
        exec_root=iso["real_exec"],
        exchange_snapshot=_flat_snap(),
        operator="test_g2_release",
    )
    assert out.get("released")
    after = load_real_session(sym, sid, root=iso["real_exec"])
    assert after.get("real_session_active") is False
    assert after.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert not after.get("dynamic_exits_armed")
    assert "exit_legs" not in after
    assert (after.get("terminal_exit_leg_records") or [])[-1].get("exit_legs")