"""TG24-A — planned Partial TP / Re-Hedge survive REAL overlay composition after LONG fill."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from research_charts.hlm_live_partial_tp_overlay_v1 import append_real_partial_tp_overlay
from research_charts.hlm_live_rehedge_overlay_v1 import append_real_rehedge_overlay
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_BASE = "hlm-dogeusdt-baee881d"
_LIVE = f"{_BASE}-live"

_REPO_ROOT = Path(__file__).resolve().parents[3]
_TG24_SESS = (
    _REPO_ROOT
    / "dashboard/research_charts/user_data/hlm_live_real_exec_v1/backups/"
    "pre_flat_position_reconcile_DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json.20261220T091704Z"
)
_TG24_PREVIEW = (
    _REPO_ROOT
    / "dashboard/research_charts/user_data/hlm_live_preview_v1/"
    "DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json"
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_SIM_MODE", "1")
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path().write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    yield


def _planned_sim_overlays() -> list[dict]:
    out: list[dict] = []
    for action in ("hedge_close_25", "re_hedge_50"):
        out.append(
            {
                "id": f"sim-{action}:line",
                "type": "hline",
                "metadata": {
                    "hedge_action": action,
                    "hedge_setup_id": _BASE,
                    "drawing_id": f"d-{action}",
                    "owner": "HLM_SIM",
                },
                "visible": True,
            }
        )
    return out


def _patch_live_stores(monkeypatch, sess: dict, preview: dict):
    monkeypatch.setattr("research_charts.hlm_live_gate_v1.live_preview_enabled", lambda: True)
    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.load_real_session", lambda *a, **k: sess)
    monkeypatch.setattr("research_charts.hlm_live_store_v1.load_preview", lambda *a, **k: preview)
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.resolve_live_preview_dir",
        lambda: _TG24_PREVIEW.parent,
    )


@pytest.mark.skipif(not _TG24_SESS.is_file(), reason="TG24 production backup fixture missing")
@pytest.mark.skipif(not _TG24_PREVIEW.is_file(), reason="TG24 preview fixture missing")
def test_tg24_planned_partial_and_rehedge_survive_real_append_chain(env, monkeypatch):
    sess = json.loads(_TG24_SESS.read_text(encoding="utf-8"))
    preview = json.loads(_TG24_PREVIEW.read_text(encoding="utf-8"))
    assert sess.get("real_session_active")
    assert int(sess.get("trade_generation") or 0) == 24
    _patch_live_stores(monkeypatch, sess, preview)

    base = _planned_sim_overlays()
    after_pt = append_real_partial_tp_overlay(list(base), symbol=_SYM)
    assert any((o.get("metadata") or {}).get("hedge_action") == "hedge_close_25" for o in after_pt)
    after_rh = append_real_rehedge_overlay(after_pt, symbol=_SYM)
    actions = {str((o.get("metadata") or {}).get("hedge_action") or "") for o in after_rh}
    assert "hedge_close_25" in actions
    assert "re_hedge_50" in actions


def test_terminal_partial_tp_still_stripped_via_append(env, monkeypatch):
    sess = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 24,
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"tp_state": "TP_FILLED", "first_tp_done": True},
        "order_map": {},
    }
    preview: dict = {"action_lines": []}
    _patch_live_stores(monkeypatch, sess, preview)

    overlays = _planned_sim_overlays()
    out = append_real_partial_tp_overlay(overlays, symbol=_SYM)
    assert not any((o.get("metadata") or {}).get("hedge_action") == "hedge_close_25" for o in out)


def test_terminal_rehedge_still_stripped_via_append(env, monkeypatch):
    sess = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 24,
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"rehedge_state": "REHEDGE_FILLED", "rehedge_order_id": "rh-1"},
        "order_map": {
            "rh": {"order_id": "rh-1", "hedge_action": "re_hedge_50"},
        },
    }
    preview: dict = {"action_lines": []}
    _patch_live_stores(monkeypatch, sess, preview)

    overlays = _planned_sim_overlays()
    out = append_real_rehedge_overlay(overlays, symbol=_SYM)
    assert not any((o.get("metadata") or {}).get("hedge_action") == "re_hedge_50" for o in out)


@pytest.mark.skipif(not _TG24_SESS.is_file(), reason="TG24 production backup fixture missing")
@pytest.mark.skipif(not _TG24_PREVIEW.is_file(), reason="TG24 preview fixture missing")
def test_tg24_composed_overlays_pipeline_retains_planned_exit_lines(env, monkeypatch, tmp_path):
    """Full WorkspaceSession.composed_overlays with TG24 session + preview fixtures."""
    import research_charts.workspace_session as ws_mod
    import research_charts.hlm_panel_state_v1 as panel_mod

    sess = json.loads(_TG24_SESS.read_text(encoding="utf-8"))
    preview = json.loads(_TG24_PREVIEW.read_text(encoding="utf-8"))
    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(panel_mod, "_state_path", lambda: ud / "hlm_panel_state.json")
    monkeypatch.setattr("research_charts.hlm_live_gate_v1.live_preview_enabled", lambda: True)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda sym, sid: sess if str(sym).upper() == _SYM else None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda sym, sid, **k: preview,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.resolve_live_preview_dir",
        lambda: _TG24_PREVIEW.parent,
    )

    from research_charts.hlm_hedge_schema_v1 import build_hedge_metadata
    from research_charts.workspace_session import reset_workspace_for_tests

    ws = reset_workspace_for_tests()
    trp = ws._trp
    for action, price, direction in (
        ("hedge_close_25", 0.04850, "down"),
        ("re_hedge_50", 0.04920, "up"),
        ("hedge_open_50", 0.04880, "down"),
    ):
        d = trp["make_hline"](symbol=_SYM, price=price, created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        d.metadata.update(
            build_hedge_metadata(
                hedge_action=action,
                trigger_direction=direction,
                hedge_setup_id=_BASE,
            )
        )
        if action in ("hedge_close_25", "re_hedge_50"):
            d.metadata["owner"] = "HLM_SIM"
    ws.persist_drawings()

    ovs = ws.composed_overlays(_SYM, "5m")
    actions = {str((o.get("metadata") or {}).get("hedge_action") or "") for o in ovs}
    assert "hedge_close_25" in actions
    assert "re_hedge_50" in actions
    assert "hedge_open_50" in actions