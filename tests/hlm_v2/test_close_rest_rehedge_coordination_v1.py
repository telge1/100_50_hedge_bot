"""Close Rest / Re-Hedge coordination — fill authority and stale-exposure guards (Corrections 2)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    HEDGE_FILLED,
    REHEDGE_ACTIVE,
    TP_FILLED,
    merge_lifecycle,
)
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_rehedge_coordination_v1 import (
    plan_close_rest_cancel_for_rehedge_fill,
    process_rehedge_coordination_tick_v1,
)
from research_charts.tests.test_hlm_exit_order_coordination_v1 import _preview


def _cycle_doc(*, short_pa: str = "100", cr_oid: str = "cr-1", rh_oid: str = "rh-1", tg: int = 5) -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-test-live",
        "trade_generation": tg,
        "hedge_close_25_fill_confirmed": True,
        "hedge_close_25_fill_confirmed_generation": tg,
        "position_authority": {
            "freshness": "fresh",
            "current_long_qty": "400",
            "current_short_qty": short_pa,
            "trade_generation": tg,
        },
        "order_map": {
            CLOSE_REST_AUTO_LINE_REF: {
                "order_id": cr_oid,
                "hedge_action": "hedge_close_rest",
            },
            "rh1": {
                "order_id": rh_oid,
                "hedge_action": "re_hedge_50",
            },
        },
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "tp_state": TP_FILLED,
            "hedge_state": HEDGE_FILLED,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "close_rest_order_id": cr_oid,
            "rehedge_state": REHEDGE_ACTIVE,
        },
    }


def _seed_rehedge_fill(doc: dict) -> None:
    tg = int(doc.get("trade_generation") or 0)
    doc.setdefault("exchange_lifecycle_confirmations", {})["re_hedge_50"] = {
        "exchange_fill_confirmed": True,
        "trade_generation": tg,
    }
    row = dict((doc.get("order_map") or {}).get("rh1") or {})
    row["exchange_status"] = "Filled"
    doc.setdefault("order_map", {})["rh1"] = row


@pytest.fixture
def coord_env(monkeypatch, tmp_path):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    yield


def test_stale_full_hedge_accounting_no_premature_cr_cancel(coord_env):
    """Stale worker accounting 200 with PA short 100 — no Close Rest cancel without re-hedge fill."""
    doc = _cycle_doc(short_pa="100")
    lc = merge_lifecycle(doc)
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=doc,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=Decimal("200"),
        preview=_preview(),
    )
    assert plan.get("pending_count") == 0


def test_rehedge_ack_only_no_close_rest_cancel(coord_env):
    doc = _cycle_doc(short_pa="200")
    lc = merge_lifecycle(doc)
    doc["order_map"]["rh1"]["exchange_status"] = "Untriggered"
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=doc,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=Decimal("200"),
        preview=_preview(),
    )
    assert plan.get("pending_count") == 0


def test_confirmed_rehedge_fill_cancels_close_rest(coord_env):
    doc = _cycle_doc(short_pa="200")
    _seed_rehedge_fill(doc)
    lc = merge_lifecycle(doc)
    cancels: list[str] = []

    def _cancel(row):
        cancels.append(str(row.get("order_id")))
        return {"ok": True, "terminal_confirmed": True, "actual_exchange_writes": 1}

    out = process_rehedge_coordination_tick_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        open_orders=[],
        submit_qty_amend_fn=lambda _: {"ok": True, "skipped": True},
        cancel_close_rest_fn=_cancel,
    )
    assert cancels == ["cr-1"]
    assert int(out.get("actual_exchange_writes") or 0) >= 1
    assert merge_lifecycle(doc)["close_rest_state"] == "CLOSE_REST_CANCELLED"


def test_close_rest_fill_triggers_rehedge_qty_amend_path(coord_env):
    from research_charts.hlm_live_exit_order_coordination_v1 import process_exit_order_coordination_v1

    doc = _cycle_doc(short_pa="0")
    lc = merge_lifecycle(doc)
    lc["close_rest_state"] = "CLOSE_REST_FILLED"
    lc["close_rest_done"] = True
    doc["hedge_lifecycle_p1hfg"] = lc
    amend_calls: list[str] = []

    def _amend(body):
        amend_calls.append(str(body.get("qty")))
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True}}

    process_exit_order_coordination_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0")),
        executor=MagicMock(),
        open_orders=[],
        close_rest_fill_confirmed=True,
        submit_rehedge_qty_amend_fn=_amend,
    )
    assert amend_calls