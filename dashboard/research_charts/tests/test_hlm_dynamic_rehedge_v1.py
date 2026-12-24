"""Dynamic Re-Hedge V1 — isolated (HLM_AUDIT_READ_ONLY, no exchange)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_scope_v1 import hedge_scope_allows_automatic_rehedge
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    REHEDGE_ACTIVE,
    REHEDGE_QTY_AMEND_CONFIRMED,
    TP_ACTIVE,
)
from research_charts.hlm_live_rehedge_coordination_v1 import (
    detect_over_hedge,
    plan_close_rest_cancel_for_rehedge_fill,
    process_rehedge_coordination_tick_v1,
)
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_live_rehedge_gate_v1 import rehedge_execution_enabled
from research_charts.hlm_live_rehedge_qty_amend_v1 import process_rehedge_qty_amend_v1
from research_charts.hlm_live_rehedge_qty_v1 import initial_rehedge_qty, required_rehedge_qty
from research_charts.hlm_live_rehedge_validation_v1 import validate_rehedge_line_placement
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def rh_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    yield tmp_path


def _rh_session_base() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "accounting": {"long_qty": "400", "short_qty": "200"},
    }


def _preview():
    return {
        "action_lines": [
            {"hedge_action": "hedge_close_25", "live_line_ref": "tp1", "trigger_price_exchange": "0.04400", "trigger_direction": "down"},
            {"hedge_action": "re_hedge_50", "live_line_ref": "rh1", "trigger_price_exchange": "0.04300", "trigger_direction": "down"},
        ]
    }


def test_gates_default_off(monkeypatch):
    monkeypatch.delenv("HLM_REHEDGE_EXECUTION_ENABLED", raising=False)
    assert rehedge_execution_enabled() is False


def test_scope_allows_automatic_rehedge_when_gate_on(rh_env, monkeypatch):
    assert hedge_scope_allows_automatic_rehedge() is True
    monkeypatch.delenv("HLM_REHEDGE_EXECUTION_ENABLED", raising=False)
    assert hedge_scope_allows_automatic_rehedge() is False


def test_initial_rehedge_qty_100_at_long400_short200():
    lc = {"tp_state": TP_ACTIVE, "tp_ack": True, "tp_submitted_qty": "100"}
    doc = {"order_map": {"tp1": {"hedge_action": "hedge_close_25", "partial_tp_qty": "100"}}}
    plan = initial_rehedge_qty(
        symbol="DOGEUSDT",
        long_qty=Decimal("400"),
        short_qty=Decimal("200"),
        lifecycle=lc,
        session_doc=doc,
    )
    assert plan["ok"] is True
    assert plan["qty"] == Decimal("100")


def test_required_rehedge_qty_200_after_close_rest():
    plan = required_rehedge_qty(
        symbol="DOGEUSDT",
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
        order_map={"rh1": {"hedge_action": "re_hedge_50", "order_id": "rh-oid", "rehedge_qty": "100"}},
        open_orders=[{"orderId": "rh-oid", "side": "Sell", "qty": "100", "reduceOnly": False, "orderStatus": "New"}],
        exclude_rehedge_order_id="rh-oid",
    )
    assert plan["ok"] is True
    assert plan["qty"] == Decimal("200")


def test_rehedge_must_be_below_partial_tp():
    bad = validate_rehedge_line_placement(preview={"action_lines": [
        {"hedge_action": "hedge_close_25", "trigger_price_exchange": "0.04300"},
        {"hedge_action": "re_hedge_50", "trigger_price_exchange": "0.04400"},
    ]})
    assert bad["ok"] is False


def test_hedge_fill_partial_tp_creates_rehedge(rh_env, monkeypatch):
    captured = []

    def _submit(prep):
        captured.append(prep)
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"conditional_confirmed": True, "order_id": "rh-new"}}

    ticker_calls = {"n": 0}

    def _ticker_forbidden(*_a, **_k):
        ticker_calls["n"] += 1
        raise AssertionError("automatic rehedge must not fetch public ticker")

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        _ticker_forbidden,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: [{"orderId": "rh-new", "side": "Sell", "qty": "100", "triggerPrice": "0.04300", "reduceOnly": False}],
    )
    doc = {
        **_rh_session_base(),
        "order_map": {"tp1": {"hedge_action": "hedge_close_25", "order_id": "pt-1", "partial_tp_qty": "100"}},
        "hedge_lifecycle_p1hfg": {
            "hedge_cum_filled_qty": "200",
            "hedge_state": "HEDGE_FILLED",
            "first_tp_done": False,
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "tp_submitted_qty": "100",
            "tp_order_id": "pt-1",
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200"))
    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=_preview(),
        accounting=acc,
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
    )
    assert ticker_calls["n"] == 0
    assert out.get("skipped") is False
    assert captured and captured[0]["body"]["qty"] == "100"
    assert doc["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_ACTIVE


def test_close_rest_fill_triggers_qty_amend(rh_env, monkeypatch):
    amend_calls = []

    def _amend(body):
        amend_calls.append(body)
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True, "qty_exchange": "200"}}

    doc = {
        **_rh_session_base(),
        "accounting": {"long_qty": "400", "short_qty": "0"},
        "order_map": {
            "rh1": {"hedge_action": "re_hedge_50", "order_id": "rh-1", "rehedge_qty": "100"},
        },
        "hedge_lifecycle_p1hfg": {
            "rehedge_state": REHEDGE_ACTIVE,
            "rehedge_order_id": "rh-1",
            "rehedge_submitted_qty": "100",
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
            "first_tp_done": True,
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0"))
    out = process_rehedge_qty_amend_v1(
        symbol="DOGEUSDT",
        session_doc=doc,
        preview=_preview(),
        accounting=acc,
        executor=MagicMock(),
        submit_qty_amend_fn=_amend,
        force_after_close_rest=True,
    )
    assert amend_calls[0]["qty"] == "200"
    assert doc["hedge_lifecycle_p1hfg"]["rehedge_qty_amend_state"] == REHEDGE_QTY_AMEND_CONFIRMED


def _close_rest_cancel_case(
    *,
    trade_generation=60,
    rehedge_order=True,
    rehedge_status="Filled",
    rehedge_is_filled=True,
    rehedge_generation=60,
    short_qty="200",
    close_rest_state=CLOSE_REST_ACTIVE,
):
    doc = {
        "symbol": "DOGEUSDT",
        "trade_generation": trade_generation,
        "order_map": {"close_rest_auto_v1": {"order_id": "cr-1", "hedge_action": "hedge_close_rest"}},
    }
    if rehedge_order:
        doc["order_map"]["rh1"] = {
            "hedge_action": "re_hedge_50",
            "order_id": "rh-1",
            "exchange_status": rehedge_status,
            "is_filled": rehedge_is_filled,
            "generation": rehedge_generation,
        }
    lc = {
        "hedge_cum_filled_qty": "200",
        "hedge_state": "HEDGE_FILLED",
        "close_rest_state": close_rest_state,
        "close_rest_order_id": "cr-1",
    }
    return doc, lc, Decimal(short_qty)


def test_rehedge_fill_cancels_close_rest_plan():
    doc, lc, short_qty = _close_rest_cancel_case()
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=doc,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=short_qty,
    )
    assert plan["pending_count"] == 1
    assert plan["pending_cancels"][0]["live_line_ref"] == "close_rest_auto_v1"
    assert plan["pending_cancels"][0]["order_id"] == "cr-1"


def test_close_rest_cancel_skips_without_rehedge_proof():
    doc, lc, short_qty = _close_rest_cancel_case(rehedge_order=False)
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=doc,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=short_qty,
    )
    assert plan["pending_count"] == 0
    assert plan["pending_cancels"] == []


def test_close_rest_cancel_skips_on_partial_rehedge_fill():
    doc, lc, short_qty = _close_rest_cancel_case(rehedge_status="PartiallyFilled", rehedge_is_filled=False)
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=doc,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=short_qty,
    )
    assert plan["pending_count"] == 0
    assert plan["pending_cancels"] == []


def test_close_rest_cancel_skips_on_rehedge_generation_mismatch():
    doc, lc, short_qty = _close_rest_cancel_case(rehedge_generation=61)
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=doc,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=short_qty,
    )
    assert plan["pending_count"] == 0
    assert plan["pending_cancels"] == []


def test_close_rest_cancel_skips_when_hedge_below_target():
    doc, lc, short_qty = _close_rest_cancel_case(short_qty="100")
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=doc,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=short_qty,
    )
    assert plan["pending_count"] == 0
    assert plan["pending_cancels"] == []


def test_close_rest_cancel_skips_when_close_rest_filled():
    doc, lc, short_qty = _close_rest_cancel_case(close_rest_state=CLOSE_REST_FILLED)
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=doc,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=short_qty,
    )
    assert plan["pending_count"] == 0
    assert plan["pending_cancels"] == []


def test_over_hedge_blocks():
    crit = detect_over_hedge(symbol="DOGEUSDT", long_qty=Decimal("400"), short_qty=Decimal("250"), lifecycle={})
    assert crit and crit["code"] == "OVER_HEDGE"


def test_unknown_rehedge_no_auto_recreate(rh_env):
    doc = {"hedge_lifecycle_p1hfg": {"rehedge_state": "REHEDGE_UNKNOWN"}}
    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100")),
        executor=None,
        submit_rehedge_fn=MagicMock(),
    )
    assert out.get("reason") == "rehedge_unknown_no_recreate"


def test_coordination_close_rest_fill_qty_amend(rh_env):
    doc = {
        **_rh_session_base(),
        "accounting": {"long_qty": "400", "short_qty": "0"},
        "order_map": {"rh1": {"hedge_action": "re_hedge_50", "order_id": "rh-1", "rehedge_qty": "100"}},
        "hedge_lifecycle_p1hfg": {
            "rehedge_state": REHEDGE_ACTIVE,
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
            "first_tp_done": True,
        },
    }

    def _amend(body):
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True}}

    out = process_rehedge_coordination_tick_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=_preview(),
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0")),
        executor=MagicMock(),
        open_orders=[],
        submit_qty_amend_fn=_amend,
        cancel_close_rest_fn=None,
    )
    assert int(out.get("actual_exchange_writes") or 0) == 1


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_rehedge_cycle_credit_idempotent_two_fills(rh_env, primary_side):
    from research_charts.hlm_hedge_lifecycle_v1 import REHEDGE_FILLED, merge_lifecycle
    from research_charts.hlm_logical_order_link_v1 import LOGICAL_IDENTITIES_KEY

    entry_gen = 63
    if primary_side == "long":
        long_q, short_q = Decimal("400"), Decimal("200")
    else:
        long_q, short_q = Decimal("200"), Decimal("400")
    preview = {"primary_side": primary_side}

    def _doc(*, cycle: int, ref: str, link: str, oid: str, link_gen: int) -> dict:
        return {
            "trade_generation": 63,
            "entry_order_link_generation": entry_gen,
            "primary_side": primary_side,
            "exchange_lifecycle_confirmations": {
                "re_hedge_50": {
                    "exchange_fill_confirmed": True,
                    "accounting_complete": True,
                    "order_status": "Filled",
                    "order_id": oid,
                    "trade_generation": 63,
                }
            },
            "order_map": {
                ref: {
                    "hedge_action": "re_hedge_50",
                    "order_id": oid,
                    "order_link_id": link,
                }
            },
            LOGICAL_IDENTITIES_KEY: {
                ref: {
                    "hedge_action": "re_hedge_50",
                    "order_link_id": link,
                    "order_link_generation": link_gen,
                    "trade_generation": 63,
                }
            },
            "hedge_lifecycle_p1hfg": {
                "first_tp_done": True,
                "rehedge_state": REHEDGE_FILLED,
                "rehedge_order_id": oid,
                "rehedge_order_link_id": link,
                "rehedge_cycle_gen": cycle,
                "hedge_state": "HEDGE_FILLED",
                "hedge_cum_filled_qty": "200",
            },
        }

    def _coord(doc: dict) -> None:
        process_rehedge_coordination_tick_v1(
            symbol="DOGEUSDT",
            live_setup_id="hlm-doge-live",
            session_doc=doc,
            preview=preview,
            accounting=SimpleNamespace(long_qty=long_q, short_qty=short_q),
            executor=None,
            open_orders=[],
            submit_qty_amend_fn=None,
            cancel_close_rest_fn=None,
        )

    doc1 = _doc(cycle=0, ref="rh1", link="rehedge-link-cycle0", oid="rh-oid-0", link_gen=entry_gen)
    _coord(doc1)
    assert int(merge_lifecycle(doc1).get("rehedge_cycle_gen") or 0) == 1
    _coord(doc1)
    assert int(merge_lifecycle(doc1).get("rehedge_cycle_gen") or 0) == 1

    doc2 = _doc(cycle=1, ref="rh2", link="rehedge-link-cycle1", oid="rh-oid-1", link_gen=entry_gen + 1)
    _coord(doc2)
    assert int(merge_lifecycle(doc2).get("rehedge_cycle_gen") or 0) == 2


def test_rehedge_cycle_no_credit_without_logical_identity(rh_env):
    from research_charts.hlm_hedge_lifecycle_v1 import REHEDGE_FILLED, merge_lifecycle

    doc = {
        "trade_generation": 63,
        "entry_order_link_generation": 63,
        "exchange_lifecycle_confirmations": {
            "re_hedge_50": {
                "exchange_fill_confirmed": True,
                "accounting_complete": True,
                "order_status": "Filled",
                "order_id": "rh-stale",
                "trade_generation": 63,
            }
        },
        "order_map": {
            "rh1": {"hedge_action": "re_hedge_50", "order_id": "rh-stale", "order_link_id": "stale-link"}
        },
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "rehedge_state": REHEDGE_FILLED,
            "rehedge_order_id": "rh-stale",
            "rehedge_order_link_id": "stale-link",
            "rehedge_cycle_gen": 0,
            "hedge_state": "HEDGE_FILLED",
            "hedge_cum_filled_qty": "200",
        },
    }
    process_rehedge_coordination_tick_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview={},
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=None,
        open_orders=[],
        submit_qty_amend_fn=None,
        cancel_close_rest_fn=None,
    )
    assert int(merge_lifecycle(doc).get("rehedge_cycle_gen") or 0) == 0