"""Dec 15 chart baseline behavioral contracts (non-browser, server + workspace)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2] / "dashboard"
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import align_workspace_drawing_to_preview_line  # noqa: E402
from research_charts.hlm_live_store_v1 import save_preview  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_SYM = "DOGEUSDT"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture(autouse=True)
def _prime_instrument_meta():
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)


@pytest.fixture
def baseline_chart_env(monkeypatch, tmp_path):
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
    pools = tmp_path / "pools"
    pools.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(pools))
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.assert_live_execution_locked",
        lambda: None,
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    ws = reset_workspace_for_tests()
    return {"ws": ws, "preview_root": preview}


def _preview_line(*, drawing_id: str, price: str, primary_side: str) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": "hlm-dogeusdt-test-live",
        "preview_id": "hlm-prev-baseline",
        "revision": 4,
        "primary_side": primary_side,
        "live_armed": False,
        "status": "PREVIEW",
        "strategy": {
            "planned_long_qty": "400",
            "entry_type": "Market",
            "close_rest_offset_pct": "0.3",
        },
        "action_lines": [
            {
                "live_line_ref": "ll-baseline-tp",
                "sim_drawing_id": drawing_id,
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": price,
                "trigger_price_raw": price,
                "exchange_status": "DRAFT",
            }
        ],
    }


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_assign_rebind_workspace_to_preview_authoritative_price(baseline_chart_env, primary_side):
    ws = baseline_chart_env["ws"]
    d = ws._trp["make_hline"](symbol=_SYM, price=float("0.04308"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_25", trigger_direction="up")
    preview = _preview_line(drawing_id=d.drawing_id, price="0.04331", primary_side=primary_side)
    sync = align_workspace_drawing_to_preview_line(ws, preview, drawing_id=d.drawing_id, symbol=_SYM)
    assert sync.get("ok") is True
    assert ws.drawings.get_drawing(d.drawing_id).price == pytest.approx(0.04331, rel=0, abs=1e-5)


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_deliberate_preview_drag_mutates_price_without_stale_geometry_block(baseline_chart_env, primary_side):
    """Dec 15 contract: no stale_chart_geometry rejection on prepared-local drag."""
    ws = baseline_chart_env["ws"]
    root = baseline_chart_env["preview_root"]
    d = ws._trp["make_hline"](symbol=_SYM, price=float("0.04331"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_25", trigger_direction="up")
    preview = _preview_line(drawing_id=d.drawing_id, price="0.04331", primary_side=primary_side)
    save_preview(preview, root=root)
    out = preview_drag_update_price(
        ws,
        preview,
        {
            "symbol": _SYM,
            "sim_drawing_id": d.drawing_id,
            "trigger_price": "0.04308",
            "revision": preview["revision"],
            "hedge_action": "hedge_close_25",
            "chart_drag_start_price": "0.04308",
        },
        preview_root=root,
    )
    assert out.get("ok") is True, out
    assert out.get("error") != "stale_chart_geometry"
    updated = out.get("updated_line") or {}
    assert str(updated.get("trigger_price_exchange") or "") == "0.04308"