"""Chart-sync observability via production assign/drag/save paths (isolated)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2] / "dashboard"
sys.path.insert(0, str(DASHBOARD_ROOT))

from hlm.observability import configure_observability, shutdown_observability
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
from research_charts.hlm_live_real_chart_sync_v1 import real_chart_assign
from research_charts.hlm_live_service_v1 import live_prepare
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.workspace_session import reset_workspace_for_tests

_SYM = "DOGEUSDT"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


def _log_events(root: Path, name: str) -> list[dict]:
    path = root / name
    if not path.is_file():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


@pytest.fixture
def integration_obs_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    obs_root = tmp_path / "obs"
    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    pools = tmp_path / "pools"
    for p in (obs_root, ud, preview, pools):
        p.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(obs_root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(pools))
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    monkeypatch.setattr(
        "research_charts.hlm_live_sync_coordinator_v1.schedule_full_validate",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    shutdown_observability()
    configure_observability(force=True)
    ws = reset_workspace_for_tests()
    yield {"ws": ws, "preview_root": preview, "obs_root": obs_root}
    shutdown_observability()


def test_integration_paths_emit_chart_preview_persistence_logs(integration_obs_env):
    ws = integration_obs_env["ws"]
    root = integration_obs_env["preview_root"]
    obs_root = integration_obs_env["obs_root"]
    prep = live_prepare(ws, {"symbol": _SYM, "planned_long_qty": "400"})
    sid = prep["preview"]["live_setup_id"]
    d = ws._trp["make_hline"](symbol=_SYM, price=float("0.04331"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action="hedge_close_25",
        trigger_direction="up",
        drawing_lane="live",
    )
    assign_out = real_chart_assign(
        ws,
        {
            "symbol": _SYM,
            "drawing_id": d.drawing_id,
            "hedge_action": "hedge_close_25",
            "trigger_direction": "up",
            "setup_reset_epoch": "epoch-integration",
        },
        preview_root=root,
    )
    preview_disk = load_preview(_SYM, sid, root=root)
    assert preview_disk is not None
    save_preview(preview_disk, root=root)
    assert assign_out.get("ok") is True
    shutdown_observability()
    chart_events = _log_events(obs_root, "chart.log")
    preview_events = _log_events(obs_root, "preview.log")
    persistence_events = _log_events(obs_root, "persistence.log")
    main_events = _log_events(obs_root, "hlm_app.log")
    assert any(e.get("event_name") == "live_chart_assign" for e in chart_events)
    assert any(e.get("event_name") == "preview_chart_assign" for e in preview_events)
    assert any(e.get("event_name") == "live_preview_save" for e in persistence_events)
    assert main_events, "main log should receive mirrored events"
    assign_row = next(e for e in chart_events if e.get("event_name") == "live_chart_assign")
    assert assign_row.get("inputs", {}).get("setup_reset_epoch") == "epoch-integration"
    save_row = next(e for e in persistence_events if e.get("event_name") == "live_preview_save")
    assert save_row.get("inputs", {}).get("preview_revision") is not None


def _preview_partial_tp(*, drawing_id: str, price: str, sid: str, preview_id: str) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": sid,
        "preview_id": preview_id,
        "setup_reset_epoch": "epoch-integration",
        "revision": 4,
        "primary_side": "long",
        "action_lines": [
            {
                "live_line_ref": "ll-integration-drag",
                "sim_drawing_id": drawing_id,
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": price,
                "trigger_price_raw": price,
            }
        ],
    }


@pytest.mark.skip(
    reason="HLM_V2_CHART_BASELINE_RESTORE_DEC16_DEACTIVATED: drag path no longer emits stale_chart_drag_blocked"
)
def test_integration_drag_emits_stale_chart_warning_obs(integration_obs_env):
    ws = integration_obs_env["ws"]
    root = integration_obs_env["preview_root"]
    obs_root = integration_obs_env["obs_root"]
    d = ws._trp["make_hline"](symbol=_SYM, price=float("0.04331"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_25", trigger_direction="up")
    preview = _preview_partial_tp(
        drawing_id=d.drawing_id,
        price="0.04331",
        sid="hlm-dogeusdt-live",
        preview_id="hlm-prev-drag-obs",
    )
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
    assert blocked.get("error") == "stale_chart_geometry"
    shutdown_observability()
    chart_events = _log_events(obs_root, "chart.log")
    main_events = _log_events(obs_root, "hlm_app.log")
    stale_row = next(e for e in chart_events if e.get("event_name") == "stale_chart_drag_blocked")
    assert stale_row.get("decision") == "block"
    assert stale_row.get("level") == "WARNING"
    assert stale_row.get("inputs", {}).get("authoritative_preview_exchange")
    assert any(e.get("event_name") == "stale_chart_drag_blocked" for e in main_events)