"""Close Rest % offset — parse, trigger math, preview persist, manual amend guard."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import TP_ACTIVE, merge_lifecycle
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_close_rest_offset_v1 import (
    close_rest_offset_status,
    close_rest_offset_status_for_preview,
    close_rest_trigger_from_hedge_open,
    parse_close_rest_offset_percent,
)
from research_charts.hlm_live_close_rest_trigger_v1 import initial_close_rest_trigger
from research_charts.hlm_live_preview_sync_v1 import apply_prepare_strategy_to_preview

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture(autouse=True)
def _doge_meta():
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)


def test_parse_without_plus_below():
    p = parse_close_rest_offset_percent("0.3")
    assert p["ok"] is True
    assert p["direction"] == "below"
    assert p["percent_magnitude"] == Decimal("0.3")


def test_parse_with_plus_above():
    p = parse_close_rest_offset_percent("+0.2")
    assert p["ok"] is True
    assert p["direction"] == "above"
    assert p["display"] == "+0.2"


def test_parse_comma_decimal():
    p = parse_close_rest_offset_percent("0,3")
    assert p["ok"] is True
    assert p["percent_magnitude"] == Decimal("0.3")


def test_parse_zero_exact_open():
    trig = close_rest_trigger_from_hedge_open(
        symbol="DOGEUSDT",
        hedge_open_price=Decimal("0.04370"),
        offset_raw="0",
    )
    assert trig["ok"] is True
    assert trig["trigger_price"] == "0.04370"


@pytest.mark.parametrize(
    ("offset_raw", "expected"),
    [
        ("0.3", "0.04249"),
        ("0.2", "0.04253"),
        ("0", "0.04262"),
        ("+0.2", "0.04271"),
        ("+0.3", "0.04275"),
    ],
)
def test_close_rest_trigger_preview_acceptance_matrix(offset_raw, expected):
    st = close_rest_offset_status(
        symbol="DOGEUSDT",
        offset_raw=offset_raw,
        hedge_open_price="0.04262",
    )
    assert st["ok"] is True
    assert st["trigger_preview"] == expected


def test_close_rest_status_chart_fallback_when_preview_lines_empty():
    drawing = SimpleNamespace(
        drawing_id="sim-open-1",
        drawing_type="hline",
        price=0.04262,
        metadata={
            "hedge_action": "hedge_open_50",
            "trigger_direction": "down",
            "owner": "HLM_SIM",
        },
    )
    drawings = MagicMock()
    drawings.get_drawings.return_value = [drawing]
    session = SimpleNamespace(drawings=drawings)
    preview = {
        "symbol": "DOGEUSDT",
        "strategy": {"close_rest_offset_pct": "0.3"},
        "action_lines": [],
    }
    st = close_rest_offset_status_for_preview(preview, session=session)
    assert st["ok"] is True
    assert st["trigger_preview"] == "0.04249"


def test_calc_below_hedge_open():
    trig = close_rest_trigger_from_hedge_open(
        symbol="DOGEUSDT",
        hedge_open_price=Decimal("0.04370"),
        offset_raw="0.2",
    )
    assert trig["ok"] is True
    assert Decimal(trig["trigger_price"]) < Decimal("0.04370")


def test_calc_above_hedge_open():
    trig = close_rest_trigger_from_hedge_open(
        symbol="DOGEUSDT",
        hedge_open_price=Decimal("0.04370"),
        offset_raw="+0.2",
    )
    assert trig["ok"] is True
    assert Decimal(trig["trigger_price"]) > Decimal("0.04370")


def test_tick_rounding():
    trig = initial_close_rest_trigger(
        symbol="DOGEUSDT",
        confirmed_hedge_entry_price=Decimal("0.043333"),
        offset_pct_raw="0.3",
    )
    assert trig.endswith("0") or trig  # exchange scale 5
    assert Decimal(trig) == Decimal(trig).quantize(Decimal("0.00001"))


def test_invalid_input():
    bad = parse_close_rest_offset_percent("abc")
    assert bad["ok"] is False


def test_preview_persist_offset():
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "strategy": {"planned_long_qty": "400", "entry_type": "Limit"},
        "action_lines": [
            {"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04370"},
        ],
    }
    changed = apply_prepare_strategy_to_preview(
        preview,
        {"planned_long_qty": "400", "entry_type": "Limit", "close_rest_offset_pct": "+0.25"},
        session=None,
    )
    assert changed is True
    assert preview["strategy"]["close_rest_offset_pct"] == "+0.25"
    st = close_rest_offset_status_for_preview(preview)
    assert st["ok"] is True
    assert st["trigger_preview"] is not None
    assert Decimal(st["trigger_preview"]) > Decimal("0.04370")


def test_create_uses_preview_offset_above(monkeypatch):
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_execution_v1.fetch_live_price_snapshot",
        lambda _sym: SimpleNamespace(last_price=Decimal("0.040"), mark_price=Decimal("0.040")),
    )

    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    entry = Decimal("0.04370")
    preview = {"strategy": {"close_rest_offset_pct": "+0.2"}}
    doc = {
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "confirmed_hedge_entry_price": format(entry, "f"),
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=entry)
    captured: list[str] = []

    def _submit(prep):
        captured.append(str(prep.get("trigger_price") or prep.get("body", {}).get("triggerPrice") or ""))
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"conditional_confirmed": True, "order_id": "cr-1"}}

    process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        accounting=acc,
        executor=MagicMock(),
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        preview=preview,
    )
    expect = close_rest_trigger_from_hedge_open(symbol="DOGEUSDT", hedge_open_price=entry, offset_raw="+0.2")["trigger_price"]
    assert captured and captured[0] == expect
    assert Decimal(captured[0]) > entry


def test_manual_amend_not_overwritten_by_offset(monkeypatch):
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")

    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    manual_trig = "0.04450"
    doc = {
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "close_rest_manual_trigger": True,
            "close_rest_submitted_trigger": manual_trig,
            "confirmed_hedge_entry_price": "0.04370",
        },
    }
    preview = {
        "strategy": {"close_rest_offset_pct": "0.3"},
        "action_lines": [{"hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04370"}],
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=Decimal("0.04370"))

    def _submit(_prep):
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"conditional_confirmed": True, "order_id": "x"}}

    out = process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        accounting=acc,
        executor=MagicMock(),
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        preview=preview,
    )
    assert out.get("skipped") is False
    submits = out.get("close_rest_events") or []
    # trigger in prepare path uses manual — check lifecycle unchanged
    lc = doc["hedge_lifecycle_p1hfg"]
    assert lc.get("close_rest_submitted_trigger") == manual_trig