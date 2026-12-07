"""Re-hedge staging after partial TP ACK (parallel intent, Fix 03 blocker)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_state_snapshot_v1 import CONFIRMED_ACTIVE
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, REHEDGE_ACTIVE, TP_ACTIVE
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_CLOSE_25,
    ACTION_RE_HEDGE_50,
    require_coordinator_write_authorization,
    stage_pending_intent_for_write,
)


@pytest.fixture(autouse=True)
def _enforcement(monkeypatch):
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")


def _mutate_session(sym, sid, mutator, base_doc=None, **kwargs):
    doc = dict(base_doc or {})
    mutator(doc)
    return doc


def _preview() -> dict:
    return {
        "action_lines": [
            {
                "live_line_ref": "tp-ref",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.05506",
                "trigger_direction": "up",
            },
            {
                "live_line_ref": "rh-ref",
                "hedge_action": "re_hedge_50",
                "trigger_price_exchange": "0.05480",
                "trigger_direction": "down",
            },
        ]
    }


def _session_doc(**over) -> dict:
    base = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-test-live",
        "trade_generation": 1,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "accounting": {"long_qty": "400", "short_qty": "200"},
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "400",
            "observed_rest_short_qty": "200",
            "snapshot_timestamp": 9_999_999_999.0,
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-test-live",
            "trade_generation": 1,
        },
        "pending_intent": {
            "action_id": "pi-tp-1",
            "action": ACTION_HEDGE_CLOSE_25,
            "status": "acked",
        },
        "order_map": {"tp-ref": {"order_id": "tp-oid-1", "hedge_action": "hedge_close_25"}},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "tp_order_id": "tp-oid-1",
            "tp_submitted_qty": "100",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "200",
        },
    }
    base.update(over)
    return base


def test_stage_rehedge_while_partial_tp_intent_acked(monkeypatch):
    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.mutate_real_session", _mutate_session)
    doc = _session_doc()
    gate = require_coordinator_write_authorization(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        action=ACTION_RE_HEDGE_50,
        accounting_long=Decimal("400"),
        accounting_short=Decimal("200"),
        open_orders=[],
        preview=_preview(),
        source_path="test_rehedge_after_tp_ack",
    )
    assert gate.get("authorized"), gate
    staged = stage_pending_intent_for_write(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        action=ACTION_RE_HEDGE_50,
        action_id=str(gate["action_id"]),
    )
    assert staged["action"] == ACTION_RE_HEDGE_50


def test_e2e_fake_om_partial_tp_trading_stop_open_order():
    from research_charts.tests.test_hlm_final_e2e_functional_acceptance_v1 import _FinalE2EFakeOM, _SYM
    from research_charts.hlm_live_partial_tp_order_resolve_v1 import is_partial_tp_order_candidate

    om = _FinalE2EFakeOM()
    om.set_short_take_profit(symbol=_SYM, tp_price=0.05506, position_size=100.0, position_idx=2)
    rows = om.fetch_open_orders(_SYM)
    assert any(
        is_partial_tp_order_candidate(
            r,
            symbol=_SYM,
            expected_qty=Decimal("100"),
            expected_trigger=Decimal("0.05506"),
        )
        for r in rows
    )


def test_process_automatic_rehedge_after_tp_bind(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: type("P", (), {"last_price": Decimal("0.05550"), "mark_price": Decimal("0.05550")})(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: [
            {
                "orderId": "rh-new",
                "side": "Sell",
                "qty": "100",
                "triggerPrice": "0.05480",
                "reduceOnly": False,
                "orderStatus": "Untriggered",
                "positionIdx": 2,
            }
        ],
    )
    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.mutate_real_session", _mutate_session)
    doc = _session_doc(entry_order_link_generation=1)
    captured: list = []

    def _submit(prep):
        captured.append(prep)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "rh-new"},
        }

    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        session_doc=doc,
        preview=_preview(),
        accounting=MagicMock(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
    )
    assert out.get("skipped") is False, out
    assert captured, "re-hedge submit expected"
    assert doc["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_ACTIVE