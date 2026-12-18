"""Final preview sync — initial_long_tp on chart must not stale LIVE action_lines."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_close_rest_offset_v1 import close_rest_offset_status  # noqa: E402
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import (  # noqa: E402
    SYNC_SYNCED,
    assess_preview_sync,
    rebind_preview_action_lines_from_chart,
)
from research_charts.hlm_live_service_v1 import live_prepare  # noqa: E402
from research_charts.hlm_live_store_v1 import resolve_live_preview_dir  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}


@pytest.fixture
def four_line_env(monkeypatch, tmp_path):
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
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    ids: dict[str, str] = {}

    def _add(action: str, price: float, direction: str) -> str:
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(
            ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction, drawing_lane="live"
        )
        ws.persist_drawings()
        ids[action] = d.drawing_id
        return d.drawing_id

    _add("initial_long_tp", 0.04452, "up")
    _add("hedge_close_25", 0.04475, "down")
    _add("hedge_open_50", 0.04532, "down")
    _add("re_hedge_50", 0.04407, "down")
    return {"ws": ws, "ids": ids, "preview_root": preview}


def test_sync_synced_with_initial_long_tp_on_chart_only(four_line_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: Decimal("0.04600"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.fetch_live_price_snapshot",
        lambda _sym: type("P", (), {"last_price": Decimal("0.04600"), "mark_price": Decimal("0.04600")})(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    ws = four_line_env["ws"]
    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04650",
            "force_refresh": False,
        },
    )
    preview = prep["preview"]
    assert len(preview["action_lines"]) == 3
    assert preview["strategy"].get("initial_long_tp_price") == "0.04452"
    assess = assess_preview_sync(ws, preview, symbol="DOGEUSDT")
    assert assess["status"] == SYNC_SYNCED
    assert "action_line_count_mismatch" not in (assess.get("reasons") or [])
    assert "sim_drawing_id_replaced_or_added" not in (assess.get("reasons") or [])
    assert "PREVIEW_SIM_SYNC_STALE" not in (prep["validation"].get("exchange_blockers") or [])

    rebind_preview_action_lines_from_chart(ws, preview, symbol="DOGEUSDT")
    open_line = next(ln for ln in preview["action_lines"] if ln["hedge_action"] == "hedge_open_50")
    drag_out = preview_drag_update_price(
        ws,
        preview,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": open_line["sim_drawing_id"],
            "trigger_price": "0.04532",
            "revision": preview["revision"],
        },
        preview_root=resolve_live_preview_dir(),
    )
    assert drag_out.get("ok") is True
    cr = drag_out.get("close_rest_offset") or {}
    assert cr.get("trigger_preview") == "0.04518"
    st = close_rest_offset_status(
        symbol="DOGEUSDT",
        offset_raw="0.3",
        hedge_open_price="0.04532",
    )
    assert st["trigger_preview"] == "0.04518"