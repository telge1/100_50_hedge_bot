"""Partial TP vs Close Rest obsolete-cancel — TG5-aligned coordination (Correction 1)."""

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
    yield


def test_partial_tp_remaining_short_cr_not_cancelled(coord_env):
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