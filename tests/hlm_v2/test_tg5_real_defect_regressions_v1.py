"""TG5 REAL defect regressions — Close Rest after Partial TP; flat cleanup with stale accounting."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    REHEDGE_ACTIVE,
    TP_FILLED,
    merge_lifecycle,
)
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_exit_order_coordination_v1 import (
    HEDGE_CLOSE_REST_ACTION,
    process_exit_order_coordination_v1,
)
from research_charts.tests.test_hlm_exit_order_coordination_v1 import _preview


@pytest.fixture
def coord_env(monkeypatch, tmp_path):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    yield {"tmp": tmp_path}


def test_tg5_partial_tp_remaining_short_cr_not_cancelled(coord_env):
    """Partial TP with remaining SHORT 125 — Close Rest stays active (no obsolete cancel)."""
    cr_oid = "456e34f7-82a2-4257-a55a-5c477d146049"
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 5,
        "order_map": {
            CLOSE_REST_AUTO_LINE_REF: {
                "order_id": cr_oid,
                "order_link_id": "h:bb600d70:7f775dc7",
                "hedge_action": HEDGE_CLOSE_REST_ACTION,
                "qty": "125",
            },
        },
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_FILLED,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "close_rest_order_id": cr_oid,
            "rehedge_state": REHEDGE_ACTIVE,
        },
    }
    cancels: list[str] = []

    def _cancel_cr(row):
        cancels.append(str(row.get("order_id")))
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    book = [
        {
            "orderId": cr_oid,
            "orderLinkId": "h:bb600d70:7f775dc7",
            "orderStatus": "Untriggered",
            "side": "Buy",
            "reduceOnly": True,
        }
    ]
    out = process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("125")),
        executor=MagicMock(),
        open_orders=book,
        partial_tp_fill_confirmed=True,
        filled_partial_tp_order_id="6f663027-16f1-415a-af80-499e3a0d6554",
        cancel_close_rest_fn=_cancel_cr,
    )
    lc = merge_lifecycle(doc)
    assert cancels == []
    assert lc["close_rest_state"] == CLOSE_REST_ACTIVE
    assert "close_rest_cancel" not in out
    assert out.get("close_rest_qty_reconcile", {}).get("reason") in (
        "close_rest_qty_current",
        None,
    ) or out.get("close_rest_qty_reconcile", {}).get("skipped") is True


def test_partial_tp_full_hedge_flat_still_cancels_close_rest(coord_env):
    """When Partial TP fully closes hedge leg — obsolete Close Rest cancel preserved."""
    cr_oid = "cr-full-flat"
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "trade_generation": 5,
        "order_map": {
            CLOSE_REST_AUTO_LINE_REF: {"order_id": cr_oid, "hedge_action": HEDGE_CLOSE_REST_ACTION},
        },
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_FILLED,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "close_rest_order_id": cr_oid,
        },
    }
    cancels: list[str] = []

    def _cancel_cr(row):
        cancels.append(str(row.get("order_id")))
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("0")),
        executor=MagicMock(),
        open_orders=[],
        partial_tp_fill_confirmed=True,
        cancel_close_rest_fn=_cancel_cr,
        submit_rehedge_qty_amend_fn=lambda _: {"ok": True, "skipped": True},
    )
    assert cancels == [cr_oid]


def test_tg5_post_dual_flat_orphan_rehedge(coord_env, monkeypatch, tmp_path):
    """Stale accounting 500/125, REST 0/0 — flat gate passes; long-exit cleanup cancels re-hedge."""
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")

    from hlm.reconciliation.flat_position_lifecycle import assess_flat_release_eligibility
    from research_charts.hlm_hedge_open_cancel_v1 import process_long_exit_order_cleanup_tick
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import seed_full_long_exit_evidence

    rehedge_oid = "08802474-7126-4c2a-b43b-cd4b9825f0f8"
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 5,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "needs_flat_position_lifecycle_reconcile": True,
        "order_map": {
            "ll-rehedge": {
                "order_id": rehedge_oid,
                "order_link_id": "h:bb600d70:830a6c6c",
                "hedge_action": "re_hedge_50",
            },
        },
        "position_authority": {
            "long_state": "CONFIRMED_FLAT",
            "short_state": "CONFIRMED_FLAT",
            "current_long_qty": "0",
            "current_short_qty": "0",
            "conflicts": ["accounting_long_mismatch", "accounting_short_mismatch"],
            "accounting_observed_long_qty": "500",
            "accounting_observed_short_qty": "125",
            "freshness": "fresh",
            "source": "rest_position_snapshot",
            "trade_generation": 5,
        },
    }
    exchange_snapshot = {
        "ok": True,
        "symbol": "DOGEUSDT",
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    worker_acct = {"long_qty": "0", "short_qty": "0"}
    elig = assess_flat_release_eligibility(
        session=session,
        exchange_snapshot=exchange_snapshot,
        position_authority=session["position_authority"],
        worker_accounting=worker_acct,
    )
    assert elig.get("ok") is True
    assert elig.get("reason") == "flat_confirmed"

    seed_full_long_exit_evidence(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        trade_generation=5,
        long_qty_before="500",
    )
    open_orders = [
        {
            "orderId": rehedge_oid,
            "orderLinkId": "h:bb600d70:830a6c6c",
            "orderStatus": "Untriggered",
            "side": "Sell",
            "reduceOnly": False,
        }
    ]
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import build_open_hedge_cancel_authorization

    rec = {"ok": True, "positions": {"ok": True, "long": [], "short": []}}
    auth = build_open_hedge_cancel_authorization(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        session_doc=session,
        preview=_preview(),
        open_orders=open_orders,
        reconcile=rec,
        executor=ex,
    )
    assert auth is not None and auth.get("allowed")
    pa_clean = dict(session["position_authority"])
    pa_clean["conflicts"] = []
    cleanup = process_long_exit_order_cleanup_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        setup_id="hlm-dogeusdt-baee881d",
        session_doc=session,
        preview=_preview(),
        executor=ex,
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        position_authority=pa_clean,
        allow_exchange_writes=True,
    )
    assert cleanup.get("full_exit_confirmed")
    assert cleanup.get("actual_exchange_writes") == 1
    ex.cancel_setup_order.assert_called_once()


def test_flat_release_still_blocked_on_genuine_pa_conflict(coord_env):
    from hlm.reconciliation.flat_position_lifecycle import assess_flat_release_eligibility

    session = {"symbol": "DOGEUSDT", "live_setup_id": "hlm-dogeusdt-baee881d-live"}
    pa = {
        "long_state": "CONFIRMED_FLAT",
        "short_state": "CONFIRMED_FLAT",
        "current_long_qty": "0",
        "current_short_qty": "0",
        "conflicts": ["rest_snapshot_timestamp_regression"],
    }
    snap = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    out = assess_flat_release_eligibility(
        session=session,
        exchange_snapshot=snap,
        position_authority=pa,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out.get("ok") is False
    assert out.get("reason") == "position_authority_conflict"