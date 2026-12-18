"""REAL hedge overlay exclusivity — SIM assign hline must not compete with hedge_open_real."""

from __future__ import annotations

from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_hedge_overlay_exclusivity_v1 import (
    overlay_conflicts_with_real_hedge_open,
    real_hedge_open_overlay_active,
    strip_conflicting_hedge_drawing_overlays,
)
from research_charts.hlm_live_hedge_overlay_v1 import append_real_hedge_open_overlay


def _sim_hline(drawing_id: str = "d-sim-hedge") -> dict:
    return {
        "id": f"{drawing_id}:line",
        "type": "line",
        "kind": "horizontal",
        "price": 0.05362,
        "metadata": {
            "drawing_id": drawing_id,
            "drawing_type": "hline",
            "hedge_action": "hedge_open_50",
            "owner": "HLM_SIM",
        },
    }


def _session(setup: str = "hlm-dogeusdt-baee881d") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{setup}-live",
        "real_session_active": True,
        "order_map": {
            "ll-hedge-1": {
                "order_id": "cf9277e6-614a-4ea8-b537-99ccabeca869",
                "confirmed_trigger_price": "0.05362",
                "hedge_action": "hedge_open_50",
                "chart_kind": "hedge_open_real",
                "drawing_id": "d-sim-hedge",
            }
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": "cf9277e6-614a-4ea8-b537-99ccabeca869",
        },
    }


def _preview() -> dict:
    return {
        "action_lines": [
            {
                "live_line_ref": "ll-hedge-1",
                "sim_drawing_id": "d-sim-hedge",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.05362",
                "exchange_status": "ACTIVE",
                "exchange_order_id": "cf9277e6-614a-4ea8-b537-99ccabeca869",
            }
        ]
    }


def test_real_hedge_binding_detected():
    bind = real_hedge_open_overlay_active(_session(), _preview())
    assert bind is not None
    assert bind["order_id"] == "cf9277e6-614a-4ea8-b537-99ccabeca869"
    assert bind["sim_drawing_id"] == "d-sim-hedge"


def test_strip_sim_hline_when_real_bound():
    setup = "hlm-dogeusdt-baee881d"
    close_line = _sim_hline("d-other-close")
    close_line["metadata"]["hedge_action"] = "hedge_close_25"
    overlays = [_sim_hline(), close_line]
    out = strip_conflicting_hedge_drawing_overlays(
        overlays,
        hedge_setup_id=setup,
        session=_session(setup),
        preview=_preview(),
    )
    ids = {o.get("id") for o in out}
    assert "d-sim-hedge:line" not in ids
    assert "d-other-close:line" in ids


def test_overlay_conflict_helper():
    setup = "hlm-dogeusdt-baee881d"
    bind = real_hedge_open_overlay_active(_session(setup), _preview())
    assert overlay_conflicts_with_real_hedge_open(_sim_hline(), hedge_setup_id=setup, bind=bind)


def test_append_real_hedge_strips_sim_hline(monkeypatch):
    setup = "hlm-dogeusdt-baee881d"
    sid = f"{setup}-live"
    monkeypatch.setattr("research_charts.hlm_live_gate_v1.live_preview_enabled", lambda: True)
    monkeypatch.setattr(
        "research_charts.hlm_setup_registry_v1.setup_id_for_symbol",
        lambda sym: setup,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda sym, live, **kw: _session(setup),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda sym, live, root=None, **kw: _preview(),
    )
    real_id = overlay_id(setup, "hedge_open_real")
    merged = append_real_hedge_open_overlay([_sim_hline()], symbol="DOGEUSDT")
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in merged}
    assert "hedge_open_real" in kinds
    assert "d-sim-hedge:line" not in {o.get("id") for o in merged}
    assert any(o.get("id") == real_id for o in merged)