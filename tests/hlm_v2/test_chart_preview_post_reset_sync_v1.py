"""Post-reset chart ↔ preview synchronization guards (focused, non-browser)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2] / "dashboard"
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_live_chart_preview_stale_geometry_guard_v1 import (  # noqa: E402
    assess_stale_chart_drag_commit,
)
from research_charts.hlm_live_real_chart_sync_v1 import align_workspace_drawing_to_preview_line  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price  # noqa: E402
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
def chart_sync_env(monkeypatch, tmp_path):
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
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    ws = reset_workspace_for_tests()
    return {"ws": ws, "preview_root": preview}


@pytest.mark.parametrize(
    "auth,req,start,draw,expect_block",
    [
        ("0.04331", "0.04331", "0.04308", "0.04308", False),
        ("0.04331", "0.04308", "0.04308", "0.04331", True),
        ("0.04331", "0.04308", "0.04308", "0.04308", True),
        ("0.04331", "0.04335", "0.04308", "0.04331", False),
        ("0.04331", "0.04308", None, "0.04308", True),
    ],
)
def test_stale_geometry_guard_matrix(auth, req, start, draw, expect_block):
    block = assess_stale_chart_drag_commit(
        symbol=_SYM,
        authoritative_preview_exchange=Decimal(auth),
        request_exchange=Decimal(req),
        workspace_drawing_exchange=Decimal(draw) if draw else None,
        chart_drag_start_exchange=Decimal(start) if start else None,
    )
    if expect_block:
        assert block is not None
        assert block.get("error") == "stale_chart_geometry"
        assert block.get("revert_price") == auth
    else:
        assert block is None


def _preview_with_partial_tp(*, drawing_id: str, price: str, primary_side: str = "long") -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": "hlm-dogeusdt-test-live",
        "preview_id": "hlm-prev-testepoch",
        "setup_reset_epoch": "epoch-post-reset",
        "revision": 4,
        "primary_side": primary_side,
        "action_lines": [
            {
                "live_line_ref": "ll-test-partial-tp",
                "sim_drawing_id": drawing_id,
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": price,
                "trigger_price_raw": price,
            }
        ],
    }


def test_assign_realigns_stale_workspace_drawing_to_preview(chart_sync_env):
    ws = chart_sync_env["ws"]
    d = ws._trp["make_hline"](symbol=_SYM, price=float("0.04308"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_25", trigger_direction="up")
    preview = _preview_with_partial_tp(drawing_id=d.drawing_id, price="0.04331")
    sync = align_workspace_drawing_to_preview_line(ws, preview, drawing_id=d.drawing_id, symbol=_SYM)
    assert sync.get("ok") is True
    assert sync.get("previous_drawing_exchange") == "0.04308"
    assert ws.drawings.get_drawing(d.drawing_id).price == pytest.approx(0.04331, rel=0, abs=1e-5)


@pytest.mark.skip(
    reason="HLM_V2_CHART_BASELINE_RESTORE_DEC16_DEACTIVATED: stale-geometry drag block removed with Dec 15 preview_drag"
)
@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_drag_rejects_stale_partial_tp_commit(chart_sync_env, primary_side):
    ws = chart_sync_env["ws"]
    root = chart_sync_env["preview_root"]
    d = ws._trp["make_hline"](symbol=_SYM, price=float("0.04331"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_25", trigger_direction="up")
    preview = _preview_with_partial_tp(drawing_id=d.drawing_id, price="0.04331", primary_side=primary_side)
    blocked = preview_drag_update_price(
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
    assert blocked.get("ok") is False
    assert blocked.get("error") == "stale_chart_geometry"
    assert blocked.get("revert_price") == "0.04331"