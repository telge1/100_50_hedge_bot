"""Filled partial TP — presentation retirement (drawing filter + Trading Box), not collection."""

from __future__ import annotations

from decimal import Decimal

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE, TP_FILLED, merge_lifecycle
from research_charts.hlm_hedge_overlay_exclusivity_v1 import (
    filter_canonical_suppressed_drawing_overlays,
    sim_hline_suppressed_for_canonical_real,
)
from research_charts.hlm_live_terminal_order_chart_v1 import partial_tp_drawing_retired
from research_charts.hlm_trading_box_v2_authority_v1 import build_trading_box_v2_authoritative
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


def _preview(*, tp_ref: str = "ll-tp", did: str = "d-tp", tp_px: str = "0.04755") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-test-live",
        "revision": 3,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [
            {"live_line_ref": "ll-ho", "sim_drawing_id": "d-ho", "hedge_action": "hedge_open_50", "trigger_price_exchange": "0.04771"},
            {
                "live_line_ref": tp_ref,
                "sim_drawing_id": did,
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": tp_px,
            },
            {"live_line_ref": "ll-rh", "sim_drawing_id": "d-rh", "hedge_action": "re_hedge_50", "trigger_price_exchange": "0.04740"},
        ],
    }


def _sim_line(*, did: str, action: str, price: float = 0.04755) -> dict:
    return {
        "id": f"{did}:line",
        "type": "line",
        "kind": "horizontal",
        "symbol": "DOGEUSDT",
        "price": price,
        "metadata": {
            "drawing_id": did,
            "hedge_action": action,
            "owner": "HLM_SIM",
        },
        "visible": True,
    }


def test_pre_start_partial_tp_not_suppressed_for_collection() -> None:
    sess = {
        "real_session_active": True,
        "trade_generation": 38,
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "tp_state": TP_FILLED, "first_tp_done": True},
        "hedge_close_25_fill_confirmed": True,
        "order_map": {
            "ll-tp": {
                "hedge_action": "hedge_close_25",
                "exchange_status": "FILLED",
                "prior_order_id": "tp-old",
                "confirmed_trigger_price": "0.04755",
            }
        },
    }
    prev = _preview()
    meta = {"hedge_action": "hedge_close_25", "owner": "HLM_SIM"}
    assert not sim_hline_suppressed_for_canonical_real(sess, prev, "d-tp", meta)
    assert partial_tp_drawing_retired(sess, meta=meta, preview=prev)


def test_filled_partial_tp_drawing_filtered_from_chart_overlays() -> None:
    sess = {
        "real_session_active": True,
        "trade_generation": 38,
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "tp_state": TP_FILLED, "tp_filled_qty": "100", "first_tp_done": True},
        "order_map": {
            "ll-tp": {
                "hedge_action": "hedge_close_25",
                "exchange_status": "FILLED",
                "prior_order_id": "69320734",
                "confirmed_trigger_price": "0.04755",
            }
        },
    }
    prev = _preview()
    overlays = [
        _sim_line(did="d-ho", action="hedge_open_50", price=0.04771),
        _sim_line(did="d-tp", action="hedge_close_25"),
        _sim_line(did="d-rh", action="re_hedge_50", price=0.04740),
    ]
    out = filter_canonical_suppressed_drawing_overlays(overlays, symbol="DOGEUSDT", session=sess, preview=prev)
    actions = {str((o.get("metadata") or {}).get("hedge_action")) for o in out}
    assert "hedge_close_25" not in actions
    assert "re_hedge_50" in actions


def test_trading_box_shows_filled_not_prepared_after_archive() -> None:
    sess = {
        "real_session_active": True,
        "trade_generation": 38,
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            "hedge_state": HEDGE_FILLED,
            "tp_state": TP_FILLED,
            "tp_filled_qty": "100",
            "first_tp_done": True,
        },
        "order_map": {
            "ll-tp": {
                "hedge_action": "hedge_close_25",
                "exchange_status": "FILLED",
                "prior_order_id": "tp-old",
                "confirmed_trigger_price": "0.04755",
                "partial_tp_qty": "100",
            }
        },
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=sess)
    card = box["cards"]["hedge_close_25"]
    assert card["status_phase"] == "filled"
    assert card["status"] == "ausgeführt"
    assert card.get("trigger_price") == "0.04755"


def test_active_partial_tp_still_visible_after_rehedge_new_bind() -> None:
    sess = {
        "real_session_active": True,
        "trade_generation": 38,
        "entry_order_link_generation": 38,
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            "hedge_state": HEDGE_FILLED,
            "tp_state": TP_ACTIVE,
            "tp_order_id": "tp-new",
            "tp_ack": True,
            "tp_submitted_qty": "100",
            "first_tp_done": True,
        },
        "order_map": {
            "ll-tp": {
                "hedge_action": "hedge_close_25",
                "order_id": "tp-new",
                "exchange_status": "ACTIVE",
                "confirmed_trigger_price": "0.04759",
                "partial_tp_qty": "100",
            }
        },
    }
    prev = _preview(tp_px="0.04759")
    assert not partial_tp_drawing_retired(sess, meta={"hedge_action": "hedge_close_25"}, preview=prev)
    assert sim_hline_suppressed_for_canonical_real(
        sess, prev, "d-tp", {"hedge_action": "hedge_close_25", "owner": "HLM_SIM"}
    )
    box = build_trading_box_v2_authoritative(prev, session_doc=sess)
    assert box["cards"]["hedge_close_25"]["status_phase"] == "active"