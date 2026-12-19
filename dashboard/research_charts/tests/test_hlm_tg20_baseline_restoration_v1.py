"""TG20 baseline restoration — sim-lane drawings, LIVE chart assign, full-hedge preview + START gate."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_entry_preparation_v1 import validate_hedge_config  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import SYNC_SYNCED, assess_preview_sync  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import real_chart_assign  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview  # noqa: E402
from research_charts.hlm_safe_reset_setup_v1 import safe_reset_setup  # noqa: E402
from research_charts.hlm_setup_lane_v1 import LANE_LIVE, classify_drawing_lane  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_SYM = "DOGEUSDT"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}
_STRATEGY_LINES = [
    ("hedge_open_50", 0.04532, "down"),
    ("hedge_close_25", 0.04475, "down"),
    ("re_hedge_50", 0.04407, "down"),
]
_INITIAL_LONG_TP = ("initial_long_tp", 0.04452, "up")


@pytest.fixture
def tg20_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._live_exchange_gate_reads_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_status_v1.load_worker_status",
        lambda: {
            "worker_online": True,
            "ws": {"connected": True, "authenticated": True},
            "last_execution_fault": None,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        lambda _sym: Decimal("0.04600"),
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    ws = reset_workspace_for_tests()
    safe_reset_setup(ws, {"symbol": _SYM, "confirm": True})
    return {"ws": ws, "preview_root": preview}


def _draw_sim_action(ws, action: str, price: float, direction: str) -> str:
    d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction)
    ws.persist_drawings()
    return d.drawing_id


def test_tg20_sim_lane_assign_chart_assign_persists_full_hedge_preview(tg20_env):
    """RESET → sim-lane hedge tags → LIVE chart assign (no pre-stamped LIVE fixtures) → prepare."""
    ws = tg20_env["ws"]
    preview_root = tg20_env["preview_root"]
    drawing_ids: dict[str, str] = {}
    for action, price, direction in _STRATEGY_LINES:
        did = _draw_sim_action(ws, action, price, direction)
        drawing_ids[action] = did
        out = real_chart_assign(
            ws,
            {
                "symbol": _SYM,
                "drawing_id": did,
                "hedge_action": action,
                "trigger_direction": direction,
            },
            preview_root=preview_root,
        )
        assert out.get("ok") is True
        chart_sync = out.get("chart_sync") or {}
        assert chart_sync.get("ok") is True, chart_sync
        meta = dict(ws.drawings.get_drawing(did).metadata or {})
        assert classify_drawing_lane(meta) == LANE_LIVE

    tp_action, tp_price, tp_dir = _INITIAL_LONG_TP
    tp_did = _draw_sim_action(ws, tp_action, tp_price, tp_dir)
    drawing_ids[tp_action] = tp_did
    tp_out = real_chart_assign(
        ws,
        {
            "symbol": _SYM,
            "drawing_id": tp_did,
            "hedge_action": tp_action,
            "trigger_direction": tp_dir,
        },
        preview_root=preview_root,
    )
    assert tp_out.get("ok") is True
    assert classify_drawing_lane(dict(ws.drawings.get_drawing(tp_did).metadata or {})) == LANE_LIVE

    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "500",
            "entry_type": "Market",
            "readiness_variant": "B",
            "force_refresh": False,
        },
    )
    preview = prep["preview"]
    sid = preview["live_setup_id"]
    stored = load_preview(_SYM, sid, root=preview_root)
    assert stored is not None
    actions = {str(ln.get("hedge_action")) for ln in preview.get("action_lines") or []}
    assert actions == {"hedge_open_50", "hedge_close_25", "re_hedge_50"}
    assert preview["strategy"].get("initial_long_tp_price") == "0.04452"
    ok, reasons = validate_hedge_config(preview)
    assert ok, reasons
    assess = assess_preview_sync(ws, preview, symbol=_SYM)
    assert assess["status"] == SYNC_SYNCED
    assert "action_line_count_mismatch" not in (assess.get("reasons") or [])
    assert "PREVIEW_SIM_SYNC_STALE" not in (prep["validation"].get("exchange_blockers") or [])


def test_market_entry_overlay_confirmed_position_reference():
    from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
    from research_charts.hlm_live_terminal_order_chart_v1 import overlay_is_confirmed_position_reference

    session = {
        "symbol": _SYM,
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 20,
        "real_session_active": True,
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 20,
            "long_qty": "500",
            "short_qty": "250",
            "long_avg": "0.0485",
        },
        "order_map": {"live-entry": {"confirmed_limit_price": "0.0485", "trade_generation": 20}},
    }
    row = build_real_market_entry_fill_overlay(
        symbol=_SYM,
        setup_id="hlm-dogeusdt-baee881d-live",
        session=session,
        preview={"strategy": {"entry_type": "Market", "planned_long_qty": "500"}},
    )
    assert row is not None
    assert overlay_is_confirmed_position_reference(row)
    assert row["metadata"]["representation"] == "position_reference"
    assert row["metadata"]["position_qty"] == "500"


def test_full_hedge_validation_requires_three_strategy_legs():
    preview = {
        "strategy": {"preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "a",
                "sim_drawing_id": "d1",
            }
        ],
    }
    ok, reasons = validate_hedge_config(preview)
    assert not ok
    assert "full_hedge_incomplete_strategy" in reasons