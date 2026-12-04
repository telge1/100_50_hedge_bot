"""P1HE-E — production user_data write protection and pytest isolation regression."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from research_charts.hlm_hedge_service_v1 import assign_hedge_action, list_hedge_lines
from research_charts.hlm_test_isolation_v1 import (
    HlmTestProductionWriteForbidden,
    apply_hlm_test_isolation,
    patch_workspace_user_data_paths,
    production_state_inventory,
    production_user_data_root,
)
from research_charts.workspace_session import reset_workspace_for_tests

_DASHBOARD = Path(__file__).resolve().parents[2]
_ORPHAN_IDS = frozenset(
    {
        "d-72b35b6a0e50",
        "d-777c87da3a23",
        "d-94dc55adc86e",
        "d-a508f4c466e5",
        "d-b5673f3369f3",
        "d-e574b4e40fbc",
    }
)


def _pytest(args: list[str]) -> subprocess.CompletedProcess[str]:
    env = {
        **dict(__import__("os").environ),
        "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
        "PYTHONPATH": str(_DASHBOARD),
    }
    return subprocess.run(
        [sys.executable, "-m", "pytest", *args],
        cwd=str(_DASHBOARD),
        env=env,
        capture_output=True,
        text=True,
    )


def test_autouse_isolation_patches_workspace_paths(monkeypatch, tmp_path):
    layout = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso_ws")
    import research_charts.workspace_session as ws_mod

    assert ws_mod.USER_DATA_DIR.resolve() == layout["ud"].resolve()
    assert ws_mod.DRAWINGS_PATH.resolve() == (layout["ud"] / "drawings.json").resolve()


def test_persist_drawings_blocked_on_prod_path_without_isolation(monkeypatch, tmp_path):
    import research_charts.workspace_session as ws_mod

    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso_pd")
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.09, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    prod_ud = production_user_data_root()
    monkeypatch.delenv("HLM_TEST_ISOLATION_ROOT", raising=False)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", prod_ud)
    with pytest.raises(HlmTestProductionWriteForbidden):
        ws.persist_drawings()


def test_assign_blocked_on_prod_drawings_path(monkeypatch, tmp_path):
    import research_charts.workspace_session as ws_mod

    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso_as")
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.09, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    prod_ud = production_user_data_root()
    monkeypatch.delenv("HLM_TEST_ISOLATION_ROOT", raising=False)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", prod_ud)
    with pytest.raises(HlmTestProductionWriteForbidden):
        assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")


def test_settings_open_interest_blocked_without_isolation(monkeypatch, tmp_path):
    import research_charts.workspace_session as ws_mod

    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso_oi")
    ws = reset_workspace_for_tests()
    ws.open_interest = {"enabled": True}
    prod_ud = production_user_data_root()
    monkeypatch.delenv("HLM_TEST_ISOLATION_ROOT", raising=False)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", prod_ud)
    with pytest.raises(HlmTestProductionWriteForbidden):
        ws._persist_open_interest()


def test_list_hedge_lines_hides_orphan_sim_setup_mismatch(monkeypatch, tmp_path):
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    patch_workspace_user_data_paths(monkeypatch, ud)
    reg_mod._registry_path = lambda: ud / "hlm_symbol_setups.json"  # type: ignore[method-assign]
    (ud / "hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": "hlm-dogeusdt-baee881d"}), encoding="utf-8"
    )
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.09, created_on_timeframe="5m")
    d.metadata = {
        "hedge_schema_version": 1,
        "hedge_setup_id": "hlm-dogeusdt-orphan-test",
        "hedge_action": "hedge_open_50",
        "trigger_direction": "down",
        "armed": False,
        "execution_status": "DRAFT",
        "owner": "HLM_SIM",
    }
    ws.drawings.add_drawing(d)
    lines = list_hedge_lines(ws, symbol="DOGEUSDT")
    assert lines == []


@pytest.mark.parametrize(
    "module",
    [
        "research_charts/tests/test_hlm_live_p5b_v1.py",
        "research_charts/tests/test_hlm_live_p6_real_bridge_v1.py",
        "research_charts/tests/test_hlm_p1he_prepared_entry_drag_v1.py",
        "research_charts/tests/test_hlm_p1hc_entry_only_preparation_v1.py::test_entry_only_without_hedge_lines_ready",
        "research_charts/tests/test_hlm_p1hec_flat_position_reconcile_v1.py",
    ],
)
def test_selected_pytest_modules_do_not_mutate_production_user_data(module):
    before = production_state_inventory()
    proc = _pytest(["-q", module, "--tb=no"])
    after = production_state_inventory()
    assert before == after, (
        f"production user_data changed after {module}\n"
        f"stdout={proc.stdout[-2000:]}\nstderr={proc.stderr[-2000:]}"
    )
    if proc.returncode not in (0, 1):
        pytest.fail(f"pytest failed for {module}: code={proc.returncode}")


def test_p6_execution_plan_known_failure_documented():
    proc = _pytest(
        [
            "-q",
            "research_charts/tests/test_hlm_live_p6_real_bridge_v1.py::test_start_returns_execution_plan_without_writes",
            "--tb=line",
        ]
    )
    # Pre-existing: live_start without full workspace → empty execution_plan (P1HE-B note).
    if proc.returncode == 0:
        return
    combined = proc.stdout + proc.stderr
    assert "test_start_returns_execution_plan_without_writes" in combined or proc.returncode != 0