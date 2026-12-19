"""Prepared hedge open / TP / limit — preview drag parity (isolated harness)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_prepared_line_price_sync_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"


@pytest.fixture
def p1hflb_env(monkeypatch, tmp_path):
    from research_charts.hlm_hedge_service_v1 import assign_hedge_action
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.workspace_session import reset_workspace_for_tests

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
    prime_instrument_cache(
        "DOGEUSDT",
        {
            "symbol": "DOGEUSDT",
            "tick_size": "0.00001",
            "qty_step": "1",
            "min_order_qty": "1",
            "min_notional_value": "5",
            "price_scale": 5,
        },
    )
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.05558"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50", drawing_lane="live")
    ws.persist_drawings()
    return {"ws": ws, "drawing_id": d.drawing_id}


def test_preview_drag_prepared_does_not_set_replacing_without_real_session(p1hflb_env, monkeypatch):
    from research_charts.hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT
    from research_charts.hlm_live_service_v1 import live_drag, live_prepare

    ws = p1hflb_env["ws"]
    sym = "DOGEUSDT"
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kw: None,
    )
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.real_session_active", lambda *a, **k: False)
    prep = live_prepare(
        ws,
        {
            "symbol": sym,
            "planned_long_qty": "200",
            "entry_type": "Market",
        },
    )
    line = (prep["preview"].get("action_lines") or [])[0]
    out = live_drag(
        ws,
        {
            "symbol": sym,
            "sim_drawing_id": line["sim_drawing_id"],
            "trigger_price": "0.051",
        },
    )
    assert out["ok"] is True
    assert out["updated_line"]["exchange_status"] == EXECUTION_STATUS_DRAFT


@pytest.mark.timeout(240)
def test_hlm_prepared_line_price_sync_browser_e2e():
    if not MJS.is_file():
        pytest.skip("prepared line sync e2e missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env.setdefault(
        "POOLS_OB_DELTA_BOT_ROOT",
        str(REPO.parent / "pools+ob+delta_bot"),
    )
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=220,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-4000:]
    assert "HLM_PREPARED_LINE_PRICE_SYNC_BROWSER_VERIFIED" in proc.stdout