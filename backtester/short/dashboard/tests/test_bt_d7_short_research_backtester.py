"""BT-D11 — BT-D7 short research viewer integration tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_charts.bt_d7_short_research_backtester import (
    discover_runs,
    load_validated_run,
    resolve_run_path,
)

REPO = Path(__file__).resolve().parents[4]
FIXTURE_RUN = (
    REPO
    / "results/phase_bt_d6_config_experiments_v1/historical_pilot_24h_ac6147168271_20261025T102359Z"
)


def test_discover_runs_includes_validated_historical_pilot():
    runs = discover_runs()
    ids = {r["run_id"] for r in runs}
    assert FIXTURE_RUN.name in ids


def test_resolve_run_rejects_path_traversal():
    assert resolve_run_path("../etc/passwd") is None
    assert resolve_run_path("../../../secrets") is None


def test_load_historical_pilot_pending_only():
    if not (FIXTURE_RUN / "integration_result.json").is_file():
        pytest.skip("fixture run missing")
    _raw, bundle, summary, errs = load_validated_run(FIXTURE_RUN.name, symbol="DOGEUSDT")
    assert not errs
    assert bundle is not None
    assert summary["signal_count"] >= 1
    assert summary["filled_trade_count"] == 0
    assert all(r["lifecycle_state"] in ("PENDING", "CANCELLED") for r in bundle["records"])


def test_workspace_import_bt_d7_no_positions_for_pending_only(tmp_path, monkeypatch):
    import research_charts.workspace_session as ws_mod
    from research_charts.workspace_session import reset_workspace_for_tests

    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", tmp_path)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", tmp_path / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", tmp_path / "indicator_settings.json")
    ws = reset_workspace_for_tests()
    if not (FIXTURE_RUN / "integration_result.json").is_file():
        pytest.skip("fixture run missing")
    _raw, bundle, summary, errs = load_validated_run(FIXTURE_RUN.name, symbol="DOGEUSDT")
    assert not errs
    snap = ws.import_bt_d7_short_research("DOGEUSDT", bundle, summary, visible=True)
    assert snap["backtester"]["loaded"] == 0
    pos = [
        d
        for d in ws.drawings.get_drawings("DOGEUSDT")
        if d.drawing_type in ("short_position", "long_position")
    ]
    assert len(pos) == 0
    hlines = [d for d in ws.drawings.get_drawings("DOGEUSDT") if d.drawing_type == "hline"]
    assert len(hlines) >= 1


def test_overlay_test_unchanged(tmp_path, monkeypatch):
    import research_charts.workspace_session as ws_mod
    from research_charts.workspace_session import reset_workspace_for_tests

    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", tmp_path)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", tmp_path / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", tmp_path / "indicator_settings.json")
    ws = reset_workspace_for_tests()
    snap = ws.set_overlay_test(True, "DOGEUSDT")
    assert snap.get("overlay_test") is True
    ovs = ws.composed_overlays("DOGEUSDT", "5m")
    assert any((o.get("metadata") or {}).get("source") == "test_overlay" for o in ovs)
