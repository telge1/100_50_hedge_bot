"""P1H-E — draggable prepared LONG limit + LIVE preview sync (no exchange writes)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_exit_service_v1 import (  # noqa: E402
    _parse_exit_overlay_id,
    handle_exit_chart_event,
)
from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview  # noqa: E402
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry  # noqa: E402
from research_charts.hlm_prepared_entry_drag_v1 import prepared_entry_limit_drag  # noqa: E402
from research_charts.hlm_sim_overlays_v1 import append_manual_lab_prepared_overlays  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def p1he_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab
    import research_charts.hlm_live_store_v1 as store
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    preview_dir = tmp_path / "preview"
    preview_dir.mkdir()
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    (tmp_path / "pools").mkdir()
    (tmp_path / "sim_lab").mkdir()
    monkeypatch.setattr(lab, "_LAB_DIR_FN", lambda: tmp_path / "sim_lab")
    monkeypatch.setattr(store, "resolve_live_preview_dir", lambda: preview_dir)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    setup = "hlm-dogeusdt-p1he"
    (ud / "hlm_symbol_setups.json").write_text('{"DOGEUSDT": "' + setup + '"}', encoding="utf-8")
    ws = reset_workspace_for_tests()
    sid = f"{setup}-live"
    save_preview(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "status": "PREVIEW",
            "revision": 3,
            "strategy": {
                "entry_type": "Limit",
                "planned_long_qty": "200",
                "limit_price": "0.05500",
                "preparation_mode": "entry_only",
            },
            "action_lines": [
                {
                    "live_line_ref": "live-entry",
                    "trigger_price_exchange": "0.05500",
                    "trigger_price_raw": "0.05500",
                }
            ],
            "sync_state": {"status": "SYNCED", "reasons": []},
        },
        root=preview_dir,
    )
    yield ws, setup, sid, preview_dir


def test_prepared_overlay_draggable_metadata(p1he_env):
    ws, setup, _sid, _pd = p1he_env
    sim_prepare_entry(
        ws,
        {"symbol": "DOGEUSDT", "order_type": "Limit", "qty": "200", "limit_price": "0.05500"},
    )
    from research_charts.hlm_hedge_service_v1 import hlm_status

    st = hlm_status(ws, symbol="DOGEUSDT")
    ovs = append_manual_lab_prepared_overlays([], status=st)
    row = next(o for o in ovs if (o.get("metadata") or {}).get("hlm_exit_kind") == "long_limit_prepared")
    meta = row["metadata"]
    assert meta["draggable"] is True
    assert meta["prepared_entry"] is True
    assert row["style"]["line_style"] == "dashed"


def test_prepared_drag_updates_lab_and_preview(p1he_env, monkeypatch):
    ws, setup, sid, preview_dir = p1he_env
    sim_prepare_entry(
        ws,
        {"symbol": "DOGEUSDT", "order_type": "Limit", "qty": "200", "limit_price": "0.05500"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_prepared_entry_drag_v1.trigger_block_for_last_price",
        lambda **_: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_finalize_v1.finalize_preview_from_session",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_sync_coordinator_v1.schedule_full_validate",
        lambda *a, **k: None,
    )
    out = prepared_entry_limit_drag(
        ws,
        {"symbol": "DOGEUSDT", "hedge_setup_id": setup, "price": "0.05537"},
    )
    assert out["success"] is True
    assert out["prepared_entry_drag"]["limit_price"] == "0.05537"
    assert out["exchange_writes"] == 0
    preview = load_preview("DOGEUSDT", sid, root=preview_dir)
    assert preview["strategy"]["limit_price"] == "0.05537"
    assert int(preview["revision"]) == 4


def test_exit_chart_event_parses_prepared_kind(p1he_env, monkeypatch):
    ws, setup, _sid, _pd = p1he_env
    sim_prepare_entry(
        ws,
        {"symbol": "DOGEUSDT", "order_type": "Limit", "qty": "200", "limit_price": "0.05500"},
    )
    oid = f"hlm-exit:{setup}:long_limit_prepared"
    assert _parse_exit_overlay_id(oid) == (setup, "long_limit_prepared")
    monkeypatch.setattr(
        "research_charts.hlm_prepared_entry_drag_v1.trigger_block_for_last_price",
        lambda **_: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_finalize_v1.finalize_preview_from_session",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_sync_coordinator_v1.schedule_full_validate",
        lambda *a, **k: None,
    )
    resp = handle_exit_chart_event(
        ws,
        {
            "type": "drag",
            "overlay_id": oid,
            "symbol": "DOGEUSDT",
            "price": 0.0555,
        },
    )
    assert resp.get("prepared_entry_drag", {}).get("ok") is True
    assert resp.get("success") is True


def test_frontend_prepared_drag_hooks_present():
    chart = (DASHBOARD_ROOT / "static/research_trp/chart.js").read_text(encoding="utf-8")
    rc = (DASHBOARD_ROOT / "static/js/research/research_charts.js").read_text(encoding="utf-8")
    assert "long_limit_prepared" in chart
    assert chart.count("long_limit_prepared") >= 5
    assert "prepared_entry_drag" in rc