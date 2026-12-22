"""Trading Box V2 — server-authoritative cards."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.reconciliation.flat_position_lifecycle import FLAT_RECONCILE_STATUS
from research_charts.hlm_trading_box_v2_authority_v1 import (
    build_trading_box_v2_authoritative,
    close_rest_trading_box_panel,
)


def _preview(**kw):
    base = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-tb-live",
        "revision": 3,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [
            {
                "live_line_ref": "o1",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.04950",
                "exchange_status": "DRAFT",
            },
            {
                "live_line_ref": "t1",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04880",
                "exchange_status": "DRAFT",
            },
            {
                "live_line_ref": "r1",
                "hedge_action": "re_hedge_50",
                "trigger_price_exchange": "0.04920",
                "exchange_status": "DRAFT",
            },
        ],
    }
    base.update(kw)
    return base


def test_planned_preview_cards_vorbereitet():
    box = build_trading_box_v2_authoritative(_preview(), session_doc=None)
    assert box["phase"] == "planned"
    assert box["cards"]["hedge_open_50"]["status"] == "vorbereitet"
    assert box["cards"]["hedge_open_50"]["remaining_qty"] == "200"
    assert "hedge_close_rest" not in box["cards"]


def test_hedge_open_pending_zero_cum_filled_uses_order_map_qty():
    """TG46-class: hedge_cum_filled_qty '0' must not mask authoritative order qty."""
    session = {
        "symbol": "DOGEUSDT",
        "real_session_active": True,
        "trade_generation": 46,
        "order_map": {
            "ll-hedge": {
                "hedge_action": "hedge_open_50",
                "order_id": "2540a0ed-73c6-4dac-a63a-f7fb41f6929b",
                "generation": 46,
                "confirmed_trigger_price": "0.04692",
                "execution_status": "ACTIVE",
                "qty": "250",
            }
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_cum_filled_qty": "0",
            "hedge_submitted_qty": "250",
        },
    }
    box = build_trading_box_v2_authoritative(_preview(strategy={"planned_long_qty": "500"}), session_doc=session)
    card = box["cards"]["hedge_open_50"]
    assert card["remaining_qty"] == "250"
    assert card["status"] == "aktiv"


def test_hedge_open_partial_fill_keeps_cum_filled_qty():
    session = {
        "real_session_active": True,
        "trade_generation": 4,
        "order_map": {
            "ll-hedge": {
                "hedge_action": "hedge_open_50",
                "order_id": "ex-partial",
                "generation": 4,
                "execution_status": "ACTIVE",
                "qty": "250",
            }
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PARTIALLY_FILLED",
            "hedge_cum_filled_qty": "125",
            "hedge_submitted_qty": "250",
        },
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    assert box["cards"]["hedge_open_50"]["remaining_qty"] == "125"


def test_real_active_uses_order_map_exchange_price():
    session = {
        "symbol": "DOGEUSDT",
        "real_session_active": True,
        "trade_generation": 3,
        "order_map": {
            "ll-open": {
                "hedge_action": "hedge_open_50",
                "order_id": "ex-1",
                "generation": 3,
                "confirmed_trigger_price": "0.04900",
                "execution_status": "ACTIVE",
            }
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER"},
    }
    prev = _preview(
        action_lines=[
            {
                "live_line_ref": "o1",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.04950",
                "exchange_status": "DRAFT",
            }
        ]
    )
    box = build_trading_box_v2_authoritative(prev, session_doc=session)
    assert box["phase"] == "real_active"
    card = box["cards"]["hedge_open_50"]
    assert card["trigger_price"] == "0.04900"
    assert card["status"] == "aktiv"
    assert card["exchange_order_id"] == "ex-1"


def test_filled_lifecycle_never_active():
    session = {
        "real_session_active": True,
        "trade_generation": 2,
        "order_map": {
            "ll-tp": {
                "hedge_action": "hedge_close_25",
                "order_id": "tp-1",
                "generation": 2,
                "execution_status": "ACTIVE",
            }
        },
        "hedge_lifecycle_p1hfg": {"tp_state": "TP_FILLED", "tp_filled_qty": "100"},
    }
    prev = _preview()
    box = build_trading_box_v2_authoritative(prev, session_doc=session)
    assert box["cards"]["hedge_close_25"]["status"] == "ausgeführt"
    assert box["cards"]["hedge_close_25"]["status_phase"] == "filled"


def test_prior_generation_only_preserves_planned_preview():
    session = {
        "real_session_active": True,
        "trade_generation": 4,
        "order_map": {
            "old": {
                "hedge_action": "hedge_open_50",
                "order_id": "old-oid",
                "generation": 2,
                "confirmed_trigger_price": "0.04000",
                "execution_status": "ACTIVE",
                "qty": "999",
            },
        },
        "hedge_lifecycle_p1hfg": {},
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    card = box["cards"]["hedge_open_50"]
    assert card["status"] == "vorbereitet"
    assert card["status_phase"] == "planned"
    assert card["trigger_price"] == "0.04950"
    assert card["remaining_qty"] == "200"
    assert "exchange_order_id" not in card


def test_future_generation_only_not_bound():
    session = {
        "real_session_active": True,
        "trade_generation": 4,
        "order_map": {
            "future": {
                "hedge_action": "hedge_open_50",
                "order_id": "future-oid",
                "generation": 5,
                "confirmed_trigger_price": "0.06000",
                "execution_status": "ACTIVE",
                "qty": "111",
            },
        },
        "hedge_lifecycle_p1hfg": {},
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    card = box["cards"]["hedge_open_50"]
    assert card["status"] == "vorbereitet"
    assert card["trigger_price"] == "0.04950"
    assert "exchange_order_id" not in card


def test_legacy_order_map_row_without_generation_binds_current():
    session = {
        "real_session_active": True,
        "trade_generation": 4,
        "order_map": {
            "legacy": {
                "hedge_action": "hedge_open_50",
                "order_id": "legacy-oid",
                "confirmed_trigger_price": "0.04888",
                "execution_status": "ACTIVE",
                "qty": "201",
            },
        },
        "hedge_lifecycle_p1hfg": {},
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    card = box["cards"]["hedge_open_50"]
    assert card["exchange_order_id"] == "legacy-oid"
    assert card["trigger_price"] == "0.04888"
    assert card["remaining_qty"] == "201"
    assert card["status"] == "aktiv"
    assert card["status_phase"] == "active"


def test_order_map_prefers_current_trade_generation():
    session = {
        "real_session_active": True,
        "trade_generation": 4,
        "order_map": {
            "old": {
                "hedge_action": "hedge_open_50",
                "order_id": "old-oid",
                "generation": 2,
                "confirmed_trigger_price": "0.04000",
                "execution_status": "ACTIVE",
            },
            "new": {
                "hedge_action": "hedge_open_50",
                "order_id": "new-oid",
                "generation": 4,
                "confirmed_trigger_price": "0.04999",
                "execution_status": "ACTIVE",
            },
        },
        "hedge_lifecycle_p1hfg": {},
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    assert box["cards"]["hedge_open_50"]["exchange_order_id"] == "new-oid"
    assert box["cards"]["hedge_open_50"]["trigger_price"] == "0.04999"


def test_flat_retired_strategy_preview_only_no_close_rest():
    session = {
        "real_session_active": False,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "trade_generation": 5,
        "order_map": {
            "stale": {
                "hedge_action": "hedge_open_50",
                "order_id": "stale-1",
                "generation": 4,
                "execution_status": "ACTIVE",
            }
        },
    }
    prev = _preview()
    box = build_trading_box_v2_authoritative(prev, session_doc=session)
    assert box["phase"] == "flat_retired"
    assert "hedge_close_rest" not in box["cards"]
    assert box["cards"]["hedge_open_50"]["status"] == "vorbereitet"
    assert "exchange_order_id" not in box["cards"]["hedge_open_50"]


def test_close_rest_visibility_active_card():
    vis = {
        "phase": "active",
        "exchange_confirmed_active": True,
        "exchange_order_id": "cr-1",
        "confirmed_trigger_price": "0.05100",
        "remaining_short_qty": "100",
        "lifecycle_state": "CLOSE_REST_ACTIVE",
    }
    box = build_trading_box_v2_authoritative(
        _preview(),
        session_doc={"real_session_active": True, "trade_generation": 1},
        close_rest_visibility=vis,
    )
    cr = box["cards"]["hedge_close_rest"]
    assert cr["status"] == "aktiv"
    assert cr["trigger_price"] == "0.05100"
    panel = close_rest_trading_box_panel(vis)
    assert panel["visible"] is True
    assert panel["status_label_de"] == "aktiv"