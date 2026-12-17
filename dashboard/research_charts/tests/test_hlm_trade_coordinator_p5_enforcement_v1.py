"""P5 coordinator enforcement — gated writes on productive P1HFG paths."""

from __future__ import annotations

import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_state_snapshot_v1 import S4_HEDGE_PENDING, S8_HEDGE_CYCLE_ACTIVE
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    HEDGE_SUBMITTING,
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    TP_ACTIVE,
    TP_FILLED,
)
from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_CLOSE_REST_CANCEL,
    ACTION_HEDGE_CLOSE_25,
    ACTION_HEDGE_OPEN_50,
    ACTION_MAIN_LONG_OPEN,
    ACTION_REHEDGE_QTY_AMEND,
    ACTION_RE_HEDGE_50,
    ACTION_WAIT,
    evaluate_trade_coordinator,
    require_coordinator_write_authorization,
    trade_coordinator_enforcement_enabled,
)


def _session(**over) -> dict:
    base = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "p5-coord-live",
        "trade_generation": 1,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "accounting": {"long_qty": "500", "short_qty": "250"},
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "250",
            "snapshot_timestamp": time.time(),
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        },
    }
    base.update(over)
    return base


def _seed_rehedge_exchange_fill(
    doc: dict,
    *,
    rh_ref: str = "rehedge-50",
    rh_oid: str = "rh-1",
) -> None:
    tg = int(doc.get("trade_generation") or 1)
    doc.setdefault("exchange_lifecycle_confirmations", {})["re_hedge_50"] = {
        "exchange_fill_confirmed": True,
        "trade_generation": tg,
        "order_id": rh_oid,
    }
    omap = dict(doc.get("order_map") or {})
    row = dict(omap.get(rh_ref) or {})
    row["hedge_action"] = "re_hedge_50"
    row["order_id"] = rh_oid
    row["exchange_status"] = "Filled"
    omap[rh_ref] = row
    doc["order_map"] = omap


def _s8_close_rest_active_doc(
    *,
    long_q: str,
    short_q: str,
    short_primary: bool = False,
    rehedge_state: str = REHEDGE_ACTIVE,
) -> dict:
    preview_side = {"primary_side": "short"} if short_primary else {}
    lifecycle = {
        "schema": "p1hfg_v1",
        "hedge_state": HEDGE_FILLED,
        "hedge_cum_filled_qty": "250",
        "tp_state": TP_FILLED,
        "first_tp_done": True,
        "close_rest_state": CLOSE_REST_ACTIVE,
        "rehedge_state": rehedge_state,
        "close_rest_order_id": "cr-1",
    }
    return _session(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg=lifecycle,
        order_map={
            "close_rest_auto_v1": {"order_id": "cr-1", "hedge_action": "hedge_close_rest"},
            "rehedge-50": {"hedge_action": "re_hedge_50"},
        },
        accounting={"long_qty": long_q, "short_qty": short_q},
        position_authority={
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": long_q,
            "observed_rest_short_qty": short_q,
            "snapshot_timestamp": time.time(),
        },
        **preview_side,
    )


def _preview() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "live_setup_id": "p5-coord-live",
        "strategy": {"planned_long_qty": "500", "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "hedge-50",
                "sim_drawing_id": "d-open",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.1",
            },
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "hedge-25",
                "sim_drawing_id": "d-tp",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.11",
            },
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "rehedge-50",
                "sim_drawing_id": "d-rh",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.09",
            },
        ],
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    from research_charts.hlm_bybit_read_coalesce_v1 import clear_preview_read_cache
    from research_charts.hlm_position_authority_v1 import clear_position_authority_store

    clear_position_authority_store()
    clear_preview_read_cache()
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_SHADOW", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    from research_charts.hlm_instrument_precision_v1 import prime_instrument_cache

    prime_instrument_cache(
        "DOGEUSDT",
        {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield {}
    clear_position_authority_store()
    clear_preview_read_cache()


def test_s2_denies_duplicate_entry_submit(env):
    doc = _session(
        entry_submit_status="EXCHANGE_ACCEPTED",
        accounting={"long_qty": "0", "short_qty": "0"},
        hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": "HEDGE_PREPARED", "hedge_cum_filled_qty": "0"},
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "0",
            "data_validity": "valid",
            "freshness": "fresh",
            "source": "rest_position_snapshot",
            "snapshot_timestamp": time.time(),
        },
    )
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        open_orders=[],
    )
    assert out["primary_next_action"] == ACTION_WAIT
    auth = require_coordinator_write_authorization(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        action=ACTION_MAIN_LONG_OPEN,
        open_orders=[],
    )
    assert not auth.get("authorized")


def test_s4_denies_second_hedge_open(env):
    doc = _session(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_SUBMITTING,
            "hedge_cum_filled_qty": "0",
            "hedge_order_id": "h-1",
        },
        accounting={"long_qty": "500", "short_qty": "0"},
    )
    out = evaluate_trade_coordinator(session_doc=doc, symbol="DOGEUSDT", live_setup_id="p5-coord-live", open_orders=[])
    assert out["main_state"] == S4_HEDGE_PENDING
    assert out["primary_next_action"] == ACTION_WAIT
    auth = require_coordinator_write_authorization(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        action=ACTION_HEDGE_OPEN_50,
        accounting_long=Decimal("500"),
        open_orders=[],
    )
    assert not auth.get("authorized")


def test_s8_scenario_close_rest_cancel_primary(env):
    doc = _s8_close_rest_active_doc(long_q="500", short_q="250")
    _seed_rehedge_exchange_fill(doc)
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        accounting_long=Decimal("500"),
        accounting_short=Decimal("250"),
        open_orders=[],
        preview=_preview(),
    )
    assert out["main_state"] == S8_HEDGE_CYCLE_ACTIVE
    assert out["primary_next_action"] == ACTION_CLOSE_REST_CANCEL


@pytest.mark.parametrize(
    ("short_primary", "long_q", "short_q", "fill_confirmed", "expect_cancel"),
    [
        pytest.param(False, "500", "100", False, False, id="long_no_fill_below_target"),
        pytest.param(False, "500", "250", False, False, id="long_no_fill_at_target"),
        pytest.param(False, "500", "100", True, False, id="long_fill_below_target"),
        pytest.param(False, "500", "250", True, True, id="long_fill_at_target"),
        pytest.param(True, "100", "400", False, False, id="short_no_fill_below_target"),
        pytest.param(True, "200", "400", False, False, id="short_no_fill_at_target"),
        pytest.param(True, "100", "400", True, False, id="short_fill_below_target"),
        pytest.param(True, "200", "400", True, True, id="short_fill_at_target"),
    ],
)
def test_s8_close_rest_cancel_rehedge_fill_matrix(
    env,
    short_primary: bool,
    long_q: str,
    short_q: str,
    fill_confirmed: bool,
    expect_cancel: bool,
):
    doc = _s8_close_rest_active_doc(long_q=long_q, short_q=short_q, short_primary=short_primary)
    preview = _preview()
    if short_primary:
        preview = {**preview, "primary_side": "short"}
    if fill_confirmed:
        _seed_rehedge_exchange_fill(doc)
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        accounting_long=Decimal(long_q),
        accounting_short=Decimal(short_q),
        open_orders=[],
        preview=preview,
    )
    assert out["main_state"] == S8_HEDGE_CYCLE_ACTIVE
    if expect_cancel:
        assert out["primary_next_action"] == ACTION_CLOSE_REST_CANCEL
    else:
        assert out["primary_next_action"] != ACTION_CLOSE_REST_CANCEL
        allowed = {row.get("action") for row in out.get("allowed_actions") or []}
        assert ACTION_CLOSE_REST_CANCEL not in allowed


def test_s8_scenario_rehedge_qty_amend_primary(env):
    doc = _session(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_FILLED,
            "close_rest_done": True,
            "rehedge_state": REHEDGE_ACTIVE,
            "rehedge_order_id": "rh-1",
        },
        order_map={"rehedge-50": {"order_id": "rh-1", "hedge_action": "hedge_open_50"}},
        accounting={"long_qty": "500", "short_qty": "0"},
    )
    out = evaluate_trade_coordinator(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        accounting_long=Decimal("500"),
        accounting_short=Decimal("0"),
        open_orders=[],
    )
    assert out["primary_next_action"] == ACTION_REHEDGE_QTY_AMEND


def test_enforcement_blocks_hedge_submit_without_authorization(env, monkeypatch):
    assert trade_coordinator_enforcement_enabled()
    session = _session(
        accounting={"long_qty": "500", "short_qty": "0"},
        hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": "HEDGE_PREPARED", "hedge_cum_filled_qty": "0"},
    )
    submit_hedge = MagicMock(return_value={"ok": True, "actual_exchange_writes": 1})
    _long_probe = lambda **kw: {  # noqa: E731
        "state": "CONFIRMED_ACTIVE",
        "long_qty": Decimal("500"),
        "short_qty": Decimal("0"),
        "position_authority": session["position_authority"],
    }
    # Patch contract import site — process_p1hfg_tick resolves via position_authority_contract_v1.
    monkeypatch.setattr(
        "research_charts.hlm_position_authority_contract_v1.resolve_long_position_for_hedge_tick",
        _long_probe,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda p, b: type(
            "S",
            (),
            {
                "long_qty": Decimal("500"),
                "short_qty": Decimal("0"),
                "last_price": Decimal("0.12"),
                "mark_price": Decimal("0.12"),
                "open_orders": [],
            },
        )(),
    )
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        setup_id="p5-coord",
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("0")),
        executor=MagicMock(),
        open_orders=[],
        submit_hedge_fn=submit_hedge,
        submit_tp_fn=MagicMock(),
    )
    submit_hedge.assert_called_once()
    session["pending_intent"] = {
        "action_id": "pi-block",
        "action": ACTION_HEDGE_OPEN_50,
        "status": "pending",
    }
    submit_hedge.reset_mock()
    process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        setup_id="p5-coord",
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("0")),
        executor=MagicMock(),
        open_orders=[],
        submit_hedge_fn=submit_hedge,
        submit_tp_fn=MagicMock(),
    )
    submit_hedge.assert_not_called()


def test_isolated_tick_partial_tp_then_rehedge_same_tick(env, monkeypatch):
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    session = _session(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        },
    )
    tp_submit = MagicMock(return_value={"ok": True, "actual_exchange_writes": 0, "confirm": {"ok": True}})
    rh_submit = MagicMock(return_value={"ok": True, "actual_exchange_writes": 0, "confirm": {"ok": True}})
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        setup_id="p5-coord",
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("250")),
        executor=MagicMock(),
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=MagicMock(),
        submit_tp_fn=tp_submit,
        submit_rehedge_fn=rh_submit,
    )
    assert tp_submit.called
    assert out.get("trade_coordinator_shadow", {}).get("version")


def test_coordination_enforcement_close_rest_cancel(env):
    session = _session(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_ACTIVE,
            "rehedge_state": REHEDGE_FILLED,
            "close_rest_order_id": "cr-99",
        },
        order_map={
            "close_rest_auto_v1": {"order_id": "cr-99", "hedge_action": "hedge_close_rest"},
            "rehedge-50": {"hedge_action": "re_hedge_50", "order_id": "rh-99"},
        },
    )
    _seed_rehedge_exchange_fill(session, rh_ref="rehedge-50", rh_oid="rh-99")
    cancel_fn = MagicMock(return_value={"ok": True, "actual_exchange_writes": 0, "terminal_confirmed": True})
    out = process_rehedge_coordination_tick_v1(
        symbol="DOGEUSDT",
        live_setup_id="p5-coord-live",
        session_doc=session,
        preview=_preview(),
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("250")),
        executor=MagicMock(),
        open_orders=[],
        submit_qty_amend_fn=MagicMock(),
        cancel_close_rest_fn=cancel_fn,
    )
    assert cancel_fn.called
    assert int(out.get("actual_exchange_writes") or 0) == 0