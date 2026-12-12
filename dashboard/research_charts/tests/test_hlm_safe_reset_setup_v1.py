"""SAFE RESET SETUP — flat-gated prepared cleanup (polluted fixture)."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, list_hedge_lines  # noqa: E402
from research_charts.hlm_live_service_v1 import live_safe_reset_setup  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview  # noqa: E402
from research_charts.hlm_safe_reset_setup_v1 import assess_safe_reset_flat_gate, safe_reset_setup  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "hlm_canonical_setup_isolation_v1"
_CANON = "hlm-dogeusdt-baee881d"
_TEST = "hlm-doge-test"


def _tag_setup(ws, drawing_id: str, setup_id: str) -> None:
    d = ws.drawings.get_drawing(drawing_id)
    meta = dict(d.metadata or {})
    meta["hedge_setup_id"] = setup_id
    updated = ws._trp["dc_replace"](d, metadata=meta)
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()


def _seed_polluted(ws, preview_root) -> dict:
    rows = [
        (_CANON, "hedge_open_50", 0.04613, "down"),
        (_TEST, "hedge_open_50", 0.04658, "down"),
        (_TEST, "hedge_close_25", 0.04641, "down"),
        (_TEST, "re_hedge_50", 0.04617, "down"),
    ]
    for setup, action, price, direction in rows:
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction)
        _tag_setup(ws, d.drawing_id, setup)
    raw = json.loads((_FIXTURE / "preview_polluted_rev226.json").read_text(encoding="utf-8"))
    preview = deepcopy(raw)
    preview["hedge_setup_id"] = _CANON
    save_preview(preview, root=preview_root)
    return preview


@pytest.fixture
def reset_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    (iso["sim"] / "hlm_symbol_setups.json").write_text(json.dumps({"DOGEUSDT": _CANON}), encoding="utf-8")
    sim_path = iso["sim"] / "sim_lab" / f"DOGEUSDT_{_CANON}-manual-sim.json"
    sim_path.parent.mkdir(parents=True, exist_ok=True)
    sim_raw = json.loads((_FIXTURE / "sim_lab_pending_entry_400.json").read_text(encoding="utf-8"))
    sim_path.write_text(json.dumps(sim_raw, indent=2), encoding="utf-8")
    ws = reset_workspace_for_tests()
    preview = _seed_polluted(ws, iso["preview"])
    return {"ws": ws, "preview_root": iso["preview"], "preview": preview}


def test_safe_reset_blocked_without_confirm(reset_env):
    ws = reset_env["ws"]
    with pytest.raises(HlmHedgeValidationError, match="confirm"):
        safe_reset_setup(ws, {"symbol": "DOGEUSDT"})


def test_safe_reset_cleans_polluted_state(reset_env, monkeypatch, tmp_path):
    ws = reset_env["ws"]
    sid = "hlm-dogeusdt-baee881d-live"

    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {
            "ok": True,
            "blockers": [],
            "long_size": "0",
            "short_size": "0",
            "open_orders_count": 0,
            "actual_exchange_writes": 0,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )

    out = live_safe_reset_setup(
        ws,
        {
            "symbol": "DOGEUSDT",
            "confirm": True,
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "close_rest_offset_pct": "0.3",
        },
    )
    assert out["ok"] is True
    assert out["preview_discarded"] is True
    assert out["removed_sim_hedge_lines"] >= 3
    assert load_preview("DOGEUSDT", sid, root=reset_env["preview_root"]) is None
    assert len(list_hedge_lines(ws, symbol="DOGEUSDT")) == 0
    assert out["preserved_preferences"]["planned_long_qty"] == "500"
    assert out["preserved_preferences"]["entry_type"] == "Limit"
    assert "limit_price" not in out["preserved_preferences"]


def test_safe_reset_blocked_when_gate_fails(reset_env, monkeypatch):
    ws = reset_env["ws"]
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {"ok": False, "blockers": ["exchange:long_not_flat"]},
    )
    with pytest.raises(HlmHedgeValidationError, match="blocked"):
        safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True})


def test_assess_gate_fails_closed_in_isolated_test_env(reset_env):
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is False
    blockers = gate.get("blockers") or []
    assert any("isolated" in str(b) for b in blockers)


def test_safe_reset_suppresses_dev_scenario_snapshot(reset_env, monkeypatch, tmp_path):
    ws = reset_env["ws"]
    from research_charts.hlm_hedge_service_v1 import hlm_status
    from research_charts.hlm_manual_sim_lab_v1 import manual_sim_reset_pending

    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {
            "ok": True,
            "blockers": [],
            "long_size": "0",
            "short_size": "0",
            "open_orders_count": 0,
            "actual_exchange_writes": 0,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )
    out = live_safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True, "planned_long_qty": "400"})
    assert out["ok"] is True
    setup = out["hedge_setup_id"]
    assert manual_sim_reset_pending(symbol="DOGEUSDT", hedge_setup_id=setup)
    st = hlm_status(ws, symbol="DOGEUSDT")
    assert st["position"]["long_size"] in ("0", None, "")
    assert st["position"]["short_size"] in ("0", None, "")
    assert st.get("data_source") in (None, "")
    assert st.get("simulation") is False
    assert Decimal(str(st["pnl"].get("total_net_pnl") or "0")) == 0


REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_safe_reset_setup_browser_e2e.mjs"
STALE_ACTIVE_MJS = REPO / "hedge_line_manager_v1/tools/hlm_safe_reset_stale_active_api_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"


def test_safe_reset_stale_active_metadata_api_e2e():
    import os
    import subprocess

    if not STALE_ACTIVE_MJS.is_file():
        pytest.skip("stale active api e2e missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env.setdefault("POOLS_OB_DELTA_BOT_ROOT", str(REPO.parent / "pools+ob+delta_bot"))
    proc = subprocess.run(
        [node, str(STALE_ACTIVE_MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-4000:]
    assert '"ok":true' in proc.stdout.replace(" ", "")


def test_safe_reset_setup_browser_e2e():
    import os
    import subprocess

    if not MJS.is_file():
        pytest.skip("safe reset browser e2e missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env.setdefault("POOLS_OB_DELTA_BOT_ROOT", str(REPO.parent / "pools+ob+delta_bot"))
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=240,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-4000:]
    assert "HLM_SAFE_RESET_SETUP_BROWSER_VERIFIED" in proc.stdout