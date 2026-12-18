"""P3 — canonical REAL Partial TP / Re-Hedge exit overlays (one interactive line per active order)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED
from research_charts.hlm_hedge_overlay_exclusivity_v1 import (
    filter_canonical_suppressed_drawing_overlays,
    real_partial_tp_binding,
    real_rehedge_binding,
    sim_hline_suppressed_for_canonical_real,
    strip_conflicting_rehedge_drawing_overlays,
)
from research_charts.hlm_live_drawing_ownership_release_v1 import HLM_REAL_OWNER
from research_charts.hlm_live_partial_tp_overlay_v1 import (
    append_real_partial_tp_overlay,
    build_real_partial_tp_overlay,
)
from research_charts.hlm_live_rehedge_gate_v1 import RE_HEDGE_REAL_KIND
from research_charts.hlm_live_rehedge_overlay_v1 import append_real_rehedge_overlay, build_real_rehedge_overlay


def _tp_session(setup: str = "hlm-dogeusdt-p3") -> dict:
    return {
        "real_session_active": True,
        "order_map": {
            "close-ref": {
                "order_id": "tp-ex-1",
                "hedge_action": "hedge_close_25",
                "drawing_id": "d-tp-promoted",
                "confirmed_trigger_price": "0.04883",
                "partial_tp_qty": "125",
                "chart_kind": "hedge_close_25_real",
            }
        },
        "hedge_lifecycle_p1hfg": {
            "tp_ack": True,
            "tp_order_id": "tp-ex-1",
            "tp_state": "TP_ACTIVE",
            "tp_submitted_qty": "125",
        },
    }


def _tp_preview() -> dict:
    return {
        "action_lines": [
            {
                "live_line_ref": "close-ref",
                "sim_drawing_id": "d-tp-promoted",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04908",
            }
        ]
    }


def _rh_session(setup: str = "hlm-dogeusdt-p3") -> dict:
    return {
        "real_session_active": True,
        "confirmed_long_qty": "400",
        "order_map": {
            "rh-ref": {
                "order_id": "rh-ex-1",
                "hedge_action": "re_hedge_50",
                "drawing_id": "d-rh-promoted",
                "confirmed_trigger_price": "0.04854",
                "rehedge_qty": "200",
                "chart_kind": RE_HEDGE_REAL_KIND,
            }
        },
        "hedge_lifecycle_p1hfg": {
            "rehedge_state": "REHEDGE_ACTIVE",
            "rehedge_order_id": "rh-ex-1",
            "rehedge_submitted_qty": "200",
            "rehedge_submitted_trigger": "0.04854",
        },
    }


def _rh_preview() -> dict:
    return {
        "action_lines": [
            {
                "live_line_ref": "rh-ref",
                "sim_drawing_id": "d-rh-promoted",
                "hedge_action": "re_hedge_50",
                "trigger_price_exchange": "0.04850",
            }
        ]
    }


def test_partial_tp_binding_uses_order_map_drawing_id():
    bind = real_partial_tp_binding(_tp_session(), _tp_preview())
    assert bind is not None
    assert bind["sim_drawing_id"] == "d-tp-promoted"
    assert bind["representation"] == "hlm_exit_overlay"


def test_promoted_real_partial_tp_hline_suppressed_by_order_id():
    meta = {
        "hedge_action": "hedge_close_25",
        "owner": HLM_REAL_OWNER,
        "hlm_exchange_order_id": "tp-ex-1",
        "drawing_id": "d-tp-promoted",
    }
    assert sim_hline_suppressed_for_canonical_real(_tp_session(), _tp_preview(), "d-tp-promoted", meta)


def test_promoted_real_rehedge_hline_suppressed_by_order_id():
    meta = {
        "hedge_action": "re_hedge_50",
        "owner": HLM_REAL_OWNER,
        "hlm_exchange_order_id": "rh-ex-1",
        "drawing_id": "d-rh-promoted",
    }
    assert sim_hline_suppressed_for_canonical_real(_rh_session(), _rh_preview(), "d-rh-promoted", meta)


def test_filter_leaves_single_orange_exit_overlay():
    setup = "hlm-dogeusdt-p3"
    real_id = overlay_id(setup, "hedge_close_25_real")
    promoted = {
        "id": "d-tp-promoted:line",
        "metadata": {
            "hedge_action": "hedge_close_25",
            "drawing_id": "d-tp-promoted",
            "owner": HLM_REAL_OWNER,
            "hlm_exchange_order_id": "tp-ex-1",
        },
    }
    canonical = {
        "id": real_id,
        "metadata": {
            "hlm_exit_kind": "hedge_close_25_real",
            "hedge_action": "hedge_close_25",
            "hlm_system": True,
            "drawing_id": "d-tp-promoted",
            "order_id": "tp-ex-1",
        },
    }
    out = filter_canonical_suppressed_drawing_overlays(
        [promoted, canonical],
        symbol="DOGEUSDT",
        session=_tp_session(setup),
        preview=_tp_preview(),
    )
    ids = [o.get("id") for o in out]
    assert real_id in ids
    assert "d-tp-promoted:line" not in ids
    assert len([i for i in ids if "hedge_close_25" in str(i)]) == 1


def test_build_partial_tp_overlay_uses_exchange_trigger_not_draft_line(monkeypatch):
    monkeypatch.setattr("research_charts.hlm_live_partial_tp_overlay_v1.partial_tp_native_amend_enabled", lambda: True)
    row = build_real_partial_tp_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-p3-live",
        session=_tp_session(),
        preview=_tp_preview(),
    )
    assert row is not None
    assert row["price"] == pytest.approx(0.04883)
    meta = row["metadata"]
    assert meta.get("order_id") == "tp-ex-1"
    assert meta.get("limit_qty") == "125"
    assert meta.get("draggable") is True


def test_append_real_rehedge_emits_canonical_violet_not_promoted_hline(monkeypatch):
    setup = "hlm-dogeusdt-p3"
    monkeypatch.setattr("research_charts.hlm_live_gate_v1.live_preview_enabled", lambda: True)
    monkeypatch.setattr("research_charts.hlm_live_rehedge_overlay_v1.rehedge_execution_enabled", lambda: True)
    monkeypatch.setattr("research_charts.hlm_live_rehedge_overlay_v1.rehedge_native_amend_enabled", lambda: True)
    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.setup_id_for_symbol", lambda _s: setup)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda sym, live, **kw: _rh_session(setup),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda sym, live, root=None, **kw: _rh_preview(),
    )
    promoted = {
        "id": "d-rh-promoted:line",
        "metadata": {
            "hedge_action": "re_hedge_50",
            "drawing_id": "d-rh-promoted",
            "owner": HLM_REAL_OWNER,
            "hlm_exchange_order_id": "rh-ex-1",
        },
    }
    real_id = overlay_id(setup, RE_HEDGE_REAL_KIND)
    out = append_real_rehedge_overlay([promoted], symbol="DOGEUSDT")
    ids = {o.get("id") for o in out}
    assert real_id in ids
    assert "d-rh-promoted:line" not in ids
    violet = next(o for o in out if o.get("id") == real_id)
    assert violet["metadata"]["order_id"] == "rh-ex-1"
    assert violet["metadata"]["draggable"] is True


def test_strip_conflicting_rehedge_drawing_overlays():
    setup = "hlm-dogeusdt-p3"
    overlays = [
        {"id": "d-rh-promoted:line", "metadata": {"hedge_action": "re_hedge_50", "drawing_id": "d-rh-promoted"}},
        {"id": overlay_id(setup, RE_HEDGE_REAL_KIND), "metadata": {"hlm_exit_kind": RE_HEDGE_REAL_KIND}},
    ]
    out = strip_conflicting_rehedge_drawing_overlays(
        overlays,
        hedge_setup_id=setup,
        session=_rh_session(setup),
        preview=_rh_preview(),
    )
    assert "d-rh-promoted:line" not in {o.get("id") for o in out}


def test_rehedge_binding_representation_is_exit_overlay():
    bind = real_rehedge_binding(_rh_session(), _rh_preview())
    assert bind is not None
    assert bind["representation"] == "hlm_exit_overlay"


def test_hedge_filled_no_open_overlay_and_tp_can_compose(monkeypatch):
    setup = "hlm-dogeusdt-p3"
    session = _tp_session(setup)
    session["hedge_lifecycle_p1hfg"]["hedge_state"] = HEDGE_FILLED
    session["order_map"]["hedge-ref"] = {
        "order_id": "h-done",
        "hedge_action": "hedge_open_50",
        "drawing_id": "d-hedge",
    }
    preview = {
        "action_lines": _tp_preview()["action_lines"]
        + [
            {
                "live_line_ref": "hedge-ref",
                "sim_drawing_id": "d-hedge",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.05",
            }
        ]
    }
    from research_charts.hlm_live_hedge_overlay_v1 import build_real_hedge_open_overlay

    assert build_real_hedge_open_overlay(
        symbol="DOGEUSDT",
        setup_id=f"{setup}-live",
        session=session,
        preview=preview,
    ) is None
    tp_row = build_real_partial_tp_overlay(
        symbol="DOGEUSDT",
        setup_id=f"{setup}-live",
        session=session,
        preview=preview,
    )
    assert tp_row is not None