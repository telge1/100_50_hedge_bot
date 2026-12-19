"""Phase 4b.3 — dashboard API ↔ V2 chart line manager (isolated)."""

from __future__ import annotations

import os
from decimal import Decimal

import pytest

from hlm.chart.dashboard_api_bridge import (
    apply_operator_drag_via_writer,
    build_trading_box_v2,
    dashboard_chart_api_integration_enabled,
    signed_close_rest_offset_for_preview,
    stamp_close_rest_signed_v2_on_strategy,
)
from hlm.chart.exchange_projection import ChartPricePrecision
from hlm.chart.reset import CentralChartLineManagerReset
from hlm.chart.close_rest_binding import close_rest_trigger_from_executed_hedge
from hlm.strategy.close_rest import CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2

_PREC = ChartPricePrecision(tick_size=Decimal("0.00001"), price_decimal_places=5)


@pytest.fixture(autouse=True)
def _enable_v2_dashboard_integration(monkeypatch):
    monkeypatch.setenv("HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION", "1")
    assert dashboard_chart_api_integration_enabled()


@pytest.mark.parametrize(
    "raw,expected_trigger",
    [
        ("+0.3", "0.04965"),
        ("-0.3", "0.04935"),
        ("0.3", "0.04965"),
    ],
)
def test_signed_v2_stamp_on_strategy_long_short_parity(raw, expected_trigger):
    for side in ("long", "short"):
        strat = {"planned_long_qty": "400", "close_rest_offset_pct": raw}
        assert stamp_close_rest_signed_v2_on_strategy(strat)
        assert strat["close_rest_offset_pct_semantics"] == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2
        preview = {"symbol": "DOGEUSDT", "live_setup_id": f"live-{side}", "primary_side": side, "strategy": strat}
        off = signed_close_rest_offset_for_preview(preview)
        assert off is not None
        calc = close_rest_trigger_from_executed_hedge(
            hedge_executed_price="0.04950",
            signed_offset_pct=off,
            precision=_PREC,
        )
        assert calc["ok"] is True
        assert calc["trigger_price_exchange"] == expected_trigger


def test_trading_box_v2_four_cards_from_read_model():
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "live-1",
        "revision": 3,
        "primary_side": "long",
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [
            {
                "live_line_ref": "a",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.04950",
                "exchange_status": "DRAFT",
            },
            {
                "live_line_ref": "b",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04880",
                "exchange_status": "DRAFT",
            },
            {
                "live_line_ref": "c",
                "hedge_action": "re_hedge_50",
                "trigger_price_exchange": "0.04920",
                "exchange_status": "DRAFT",
            },
            {
                "live_line_ref": "d",
                "hedge_action": "hedge_close_rest",
                "trigger_price_exchange": "0.04965",
                "exchange_status": "DRAFT",
            },
        ],
    }
    box = build_trading_box_v2(preview)
    cards = box["cards"]
    assert set(cards) == {"hedge_open_50", "hedge_close_25", "re_hedge_50", "hedge_close_rest"}
    assert cards["hedge_close_rest"]["trigger_price"] == "0.04965"
    assert cards["hedge_open_50"]["remaining_qty"] == "200"


def test_live_get_payload_includes_trading_box_v2_when_preview(monkeypatch):
    """live_get attach is exercised via integration module (service wires attach on GET)."""
    from dashboard.research_charts.hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload

    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "live-x",
        "revision": 1,
        "primary_side": "long",
        "strategy": {"planned_long_qty": "100"},
        "action_lines": [],
    }
    payload: dict = {"ok": True, "preview": preview}
    attach_trading_box_v2_payload(payload, preview=preview)
    assert "trading_box_v2" in payload
    assert payload["trading_box_v2"]["read_model"] == "chart_lines_from_preview+session"


def test_operator_drag_single_writer_path():
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "live-drag",
        "revision": 2,
        "primary_side": "long",
        "action_lines": [
            {
                "live_line_ref": "ll-1",
                "hedge_action": "hedge_open_50",
                "trigger_price_raw": "0.04900",
                "trigger_price_exchange": "0.04900",
                "exchange_status": "DRAFT",
            }
        ],
    }
    line = preview["action_lines"][0]
    out = apply_operator_drag_via_writer(
        preview=preview,
        line=line,
        body={"revision": 2, "trigger_price": "0.04950"},
        precision=_PREC,
    )
    assert out["ok"] is True
    assert preview["revision"] == 3
    assert line["trigger_price_exchange"] == "0.04950"


def test_reset_stale_rehydrate_rejected():
    reset = CentralChartLineManagerReset()
    from hlm.chart.dashboard_api_bridge import reject_stale_preview_payload, scope_from_preview

    scope = scope_from_preview({"symbol": "DOGEUSDT", "live_setup_id": "new-live", "trade_generation": 1, "primary_side": "long"})
    stale = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "old-live",
        "revision": 0,
        "action_lines": [{"hedge_action": "hedge_open_50", "live_line_ref": "x"}],
    }
    reason = reject_stale_preview_payload(scope=scope, watermark=0, incoming=stale)
    assert reason is not None


def test_apply_prepare_strategy_stamps_signed_v2():
    os.environ["HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION"] = "1"
    from research_charts.hlm_live_preview_sync_v1 import apply_prepare_strategy_to_preview

    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "x",
        "revision": 1,
        "primary_side": "long",
        "strategy": {"planned_long_qty": "400", "entry_type": "Market"},
        "action_lines": [],
    }
    changed = apply_prepare_strategy_to_preview(
        preview,
        {"symbol": "DOGEUSDT", "planned_long_qty": "400", "close_rest_offset_pct": "-0.3"},
        session=None,
    )
    assert changed
    assert preview["strategy"]["close_rest_offset_pct_semantics"] == CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2
    assert preview["strategy"]["close_rest_offset_pct"] == "-0.3"