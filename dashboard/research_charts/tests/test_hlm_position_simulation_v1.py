"""HLM-P4A simulated position provider and snapshot model."""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_position_model_v1 import (
    compute_hedge_ratio_pct,
    compute_unrealised_long_pnl,
    compute_unrealised_short_pnl,
    parse_bybit_position_row,
    SNAPSHOT_MISSING,
    SNAPSHOT_STALE,
)
from research_charts.hlm_position_simulation_v1 import (
    build_snapshot_for_scenario,
    resolve_simulation_snapshot,
    scenario_ids,
)
from research_charts.hlm_hedge_service_v1 import hlm_status
from research_charts.workspace_session import reset_workspace_for_tests


@pytest.fixture
def dev_env(monkeypatch, tmp_path):
    import research_charts.workspace_session as ws_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    (tmp_path / "pools").mkdir()
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    return reset_workspace_for_tests()


def test_scenario_a_doge_pnl_and_hedge_50(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    snap = resolve_simulation_snapshot(symbol="DOGEUSDT", hedge_setup_id="hlm-doge-test")
    assert snap is not None
    assert snap.data_source == "SIMULATION"
    long_l = snap.long_position
    short_l = snap.short_position
    assert long_l is not None and long_l.position_idx == 1
    assert short_l is not None and short_l.position_idx == 2
    assert long_l.size == Decimal("10000")
    assert short_l.size == Decimal("5000")
    assert long_l.avg_price == Decimal("0.060000")
    assert short_l.avg_price == Decimal("0.058000")
    assert snap.mark_price == Decimal("0.057000")
    assert long_l.unrealised_pnl == Decimal("-30.000000")
    assert short_l.unrealised_pnl == Decimal("5.000000")
    assert snap.hedge_ratio_pct == Decimal("50.000000")
    assert snap.original_main_position_qty == Decimal("10000")


def test_hedge_ratio_25_and_0(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    b = resolve_simulation_snapshot(symbol="BNBUSDT", hedge_setup_id="x")
    c = resolve_simulation_snapshot(symbol="XRPUSDT", hedge_setup_id="x")
    assert b and b.hedge_ratio_pct == Decimal("25.000000")
    assert c and c.hedge_ratio_pct == Decimal("0.000000")
    assert c.short_position is None


def test_missing_inactive_stale(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    d = resolve_simulation_snapshot(symbol="ETHUSDT", hedge_setup_id="x")
    e = resolve_simulation_snapshot(symbol="BTCUSDT", hedge_setup_id="x")
    f = resolve_simulation_snapshot(symbol="LINKUSDT", hedge_setup_id="x")
    assert d and d.snapshot_status == "inactive"
    assert e and e.snapshot_status == "missing"
    assert f and f.snapshot_status == SNAPSHOT_STALE
    unk = resolve_simulation_snapshot(symbol="ADAUSDT", hedge_setup_id="x")
    assert unk and unk.snapshot_status == SNAPSHOT_MISSING


def test_symbol_isolation_no_doge_in_sol(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    doge = resolve_simulation_snapshot(symbol="DOGEUSDT", hedge_setup_id="a")
    sol = resolve_simulation_snapshot(symbol="SOLUSDT", hedge_setup_id="b")
    assert doge and sol
    assert doge.long_position and doge.long_position.size == Decimal("10000")
    assert sol.long_position and sol.long_position.size == Decimal("50")
    assert sol.symbol == "SOLUSDT"
    assert doge.symbol == "DOGEUSDT"


def test_parse_bybit_position_row_indices():
    row = {
        "side": "Buy",
        "positionIdx": 1,
        "size": "100",
        "avgPrice": "0.5",
        "symbol": "DOGEUSDT",
        "unrealisedPnl": "-1",
    }
    leg = parse_bybit_position_row("DOGEUSDT", row)
    assert leg is not None
    assert leg.position_idx == 1
    assert leg.side == "Buy"
    row2 = {
        "info": {"side": "Sell", "positionIdx": 2, "size": "50", "avgPrice": "0.6", "symbol": "DOGEUSDT"},
    }
    leg2 = parse_bybit_position_row("DOGEUSDT", row2)
    assert leg2 and leg2.position_idx == 2


def test_compute_helpers_match_fixture_a():
    mark = Decimal("0.057000")
    assert compute_unrealised_long_pnl(
        size=Decimal("10000"), avg_price=Decimal("0.060000"), mark_price=mark
    ) == Decimal("-30.000000")
    assert compute_unrealised_short_pnl(
        size=Decimal("5000"), avg_price=Decimal("0.058000"), mark_price=mark
    ) == Decimal("5.000000")
    assert compute_hedge_ratio_pct(short_size=Decimal("5000"), original_main_qty=Decimal("10000")) == Decimal(
        "50.000000"
    )


def test_hlm_status_wires_simulation(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="DOGEUSDT")
    assert st["simulation"] is True
    assert st["data_source"] == "SIMULATION"
    assert st["position"]["long_size"] == "10000"
    assert st["pnl"]["long_pnl"] == "-30.000000"
    assert st["pnl"]["break_even"] is not None
    assert st["combined_be"]["calculation_status"] == "ok"
    assert st["pnl"]["realized_hedge_pnl"] in ("0", "0.00000000")


def test_simulation_module_has_no_exchange_imports():
    root = Path(__file__).resolve().parents[1]
    for rel in ("hlm_position_simulation_v1.py", "hlm_position_model_v1.py", "hlm_hedge_service_v1.py"):
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "exchange" not in alias.name
                    assert "bybit" not in alias.name.lower()
                    assert "order_manager" not in alias.name
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "exchange_adapter" not in mod
                assert "build_order_manager" not in mod


def test_all_scenario_ids_build():
    for sid in sorted(scenario_ids()):
        snap = build_snapshot_for_scenario(sid, hedge_setup_id="x")
        assert snap is not None
        assert snap.data_source == "SIMULATION"