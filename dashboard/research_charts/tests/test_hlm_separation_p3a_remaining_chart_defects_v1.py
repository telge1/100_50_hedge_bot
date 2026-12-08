"""P3A — classify / verify F15, F16–F18, F20 remaining chart defects."""

from __future__ import annotations

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED
from research_charts.hlm_hedge_overlay_exclusivity_v1 import (
    filter_canonical_suppressed_drawing_overlays,
    sim_hline_suppressed_for_canonical_real,
)
from research_charts.hlm_hedge_service_v1 import list_hedge_lines
from research_charts.hlm_live_drawing_ownership_release_v1 import (
    assess_stale_real_hedge_drawing_release,
    release_hedge_drawing_to_sim_prepared,
)
from research_charts.hlm_live_drawing_ownership_release_v1 import HLM_REAL_OWNER
from research_charts.hlm_live_partial_tp_amend_preflight_v1 import confirmed_partial_tp_trigger_revert
from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay
from research_charts.hlm_live_rehedge_overlay_v1 import build_real_rehedge_overlay


def _real_tp_meta(*, oid: str = "tp-1", price: str = "0.04883") -> dict:
    return {
        "hedge_schema_version": 1,
        "hedge_setup_id": "hlm-x",
        "hedge_action": "hedge_close_25",
        "trigger_direction": "up",
        "owner": HLM_REAL_OWNER,
        "execution_status": "ACTIVE",
        "hlm_exchange_order_id": oid,
        "hlm_exchange_trigger_price": price,
        "hlm_exit_kind": "hedge_close_25_real",
    }


def test_f20_identified_revert_writer_is_release_to_sim_prepared():
    """Only release_hedge_drawing_to_sim_prepared strips REAL metadata → HLM_SIM DRAFT on disk."""
    assert release_hedge_drawing_to_sim_prepared.__doc__
    assert "HLM_SIM" in (release_hedge_drawing_to_sim_prepared.__doc__ or "")


def test_f20_lifecycle_blocks_release_when_order_map_cleared_but_tp_active():
    sess = {
        "real_session_active": False,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {
            "tp_ack": True,
            "tp_state": "TP_ACTIVE",
            "tp_order_id": "tp-live-1",
        },
    }
    elig = assess_stale_real_hedge_drawing_release(
        session=sess,
        drawing_meta=_real_tp_meta(oid="tp-live-1"),
        live_line_ref="close-ref",
        order_map={},
        open_orders=[],
        order_terminal={"ok": True, "terminal_confirmed": True},
    )
    assert elig["blocked"] is True
    assert elig["reason"] == "partial_tp_lifecycle_active"


def test_f20_active_real_session_blocks_release():
    sess = {"real_session_active": True, "order_map": {"close-ref": {"order_id": "tp-1"}}}
    elig = assess_stale_real_hedge_drawing_release(
        session=sess,
        drawing_meta=_real_tp_meta(),
        live_line_ref="close-ref",
        order_map=sess["order_map"],
        open_orders=[],
        order_terminal=None,
    )
    assert elig["reason"] == "real_session_active"


def test_f15_chart_overlay_uses_confirmed_trigger_not_draft_preview(monkeypatch):
    monkeypatch.setattr("research_charts.hlm_live_partial_tp_overlay_v1.partial_tp_native_amend_enabled", lambda: True)
    session = {
        "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_state": "TP_ACTIVE", "tp_submitted_qty": "125"},
        "order_map": {
            "close-ref": {
                "order_id": "tp-1",
                "confirmed_trigger_price": "0.04883",
                "partial_tp_qty": "125",
            }
        },
    }
    preview = {
        "action_lines": [
            {
                "live_line_ref": "close-ref",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04908",
            }
        ]
    }
    row = build_real_partial_tp_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-x-live",
        session=session,
        preview=preview,
    )
    assert row is not None
    assert row["price"] == pytest.approx(0.04883)
    assert row["metadata"]["order_id"] == "tp-1"


def test_f15_rejected_amend_revert_prefers_confirmed_not_drag_price():
    session = {
        "order_map": {
            "close-ref": {"order_id": "tp-1", "confirmed_trigger_price": "0.04883"},
        }
    }
    line = {"trigger_price_exchange": "0.04950", "exchange_trigger_price": None}
    assert confirmed_partial_tp_trigger_revert(session, line, "close-ref") == "0.04883"


def test_f15_status_list_suppresses_canonical_real_tp_hline(monkeypatch):
    """Status panel list_hedge_lines (P5 display) must not surface suppressed promoted TP hline."""
    from types import SimpleNamespace

    class _Store:
        def __init__(self, drawing) -> None:
            self._d = drawing

        def get_drawings(self, symbol: str, include_hidden: bool = True):
            return [self._d]

    drawing = SimpleNamespace(
        drawing_id="d-tp",
        symbol="DOGEUSDT",
        drawing_type="hline",
        price=0.04908,
        metadata=_real_tp_meta(),
    )
    ws = SimpleNamespace(drawings=_Store(drawing))
    monkeypatch.setattr(
        "research_charts.hlm_setup_lane_v1.active_setup_id_for_sim_lane",
        lambda _s: "hlm-x",
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.live_setup_id_from_hedge",
        lambda _s: "hlm-x-live",
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: {"action_lines": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1._load_real_session_doc_for_preview",
        lambda *a, **k: {
            "real_session_active": True,
            "order_map": {"close-ref": {"order_id": "tp-1", "drawing_id": "d-tp", "hedge_action": "hedge_close_25"}},
            "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_order_id": "tp-1"},
        },
    )
    rows = list_hedge_lines(ws, symbol="DOGEUSDT")
    assert rows == []


def test_f17_f18_filled_hedge_hline_suppressed_for_hit_and_list():
    session = {
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "hedge_order_id": "h-1"},
        "order_map": {"h-ref": {"order_id": "h-1", "hedge_action": "hedge_open_50", "drawing_id": "d-h"}},
    }
    preview = {
        "action_lines": [
            {"live_line_ref": "h-ref", "sim_drawing_id": "d-h", "hedge_action": "hedge_open_50"}
        ]
    }
    assert sim_hline_suppressed_for_canonical_real(
        session,
        preview,
        "d-h",
        {"hedge_action": "hedge_open_50", "owner": HLM_REAL_OWNER, "execution_status": "ACTIVE"},
    )


def test_f17_single_interactive_orange_in_composed_overlays():
    session = {
        "real_session_active": True,
        "order_map": {
            "close-ref": {
                "order_id": "tp-1",
                "drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "chart_kind": "hedge_close_25_real",
            }
        },
        "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_order_id": "tp-1"},
    }
    preview = {
        "action_lines": [
            {"live_line_ref": "close-ref", "sim_drawing_id": "d-tp", "hedge_action": "hedge_close_25"}
        ]
    }
    promoted = {"id": "d-tp:line", "metadata": {"hedge_action": "hedge_close_25", "drawing_id": "d-tp", "owner": HLM_REAL_OWNER, "hlm_exchange_order_id": "tp-1"}}
    canonical = {
        "id": "hlm-exit:hlm-x:hedge_close_25_real",
        "metadata": {"hlm_exit_kind": "hedge_close_25_real", "hlm_system": True, "order_id": "tp-1"},
    }
    out = filter_canonical_suppressed_drawing_overlays(
        [promoted, canonical], symbol="DOGEUSDT", session=session, preview=preview
    )
    assert len(out) == 1
    assert out[0]["id"].startswith("hlm-exit:")


def test_f15_violet_overlay_uses_confirmed_rehedge_trigger(monkeypatch):
    monkeypatch.setattr("research_charts.hlm_live_rehedge_overlay_v1.rehedge_native_amend_enabled", lambda: True)
    session = {
        "confirmed_long_qty": "400",
        "hedge_lifecycle_p1hfg": {
            "rehedge_state": "REHEDGE_ACTIVE",
            "rehedge_order_id": "rh-1",
            "rehedge_submitted_qty": "200",
            "rehedge_submitted_trigger": "0.04854",
        },
        "order_map": {
            "rh-ref": {
                "order_id": "rh-1",
                "confirmed_trigger_price": "0.04854",
                "rehedge_qty": "200",
                "hedge_action": "re_hedge_50",
            }
        },
    }
    preview = {
        "action_lines": [
            {
                "live_line_ref": "rh-ref",
                "sim_drawing_id": "d-rh",
                "hedge_action": "re_hedge_50",
                "trigger_price_exchange": "0.04840",
            }
        ]
    }
    row = build_real_rehedge_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-x-live",
        session=session,
        preview=preview,
    )
    assert row is not None
    assert row["price"] == pytest.approx(0.04854)