"""Chart-assign / stale-drag observability routing (isolated DEV, production-path emitters)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hlm.observability import ComponentId, configure_observability, shutdown_observability
from research_charts.hlm_live_chart_sync_obs_v1 import (
    obs_chart_assign,
    obs_preview_chart_assignment,
    obs_preview_save,
    obs_stale_chart_drag_blocked,
)


@pytest.fixture
def chart_sync_obs_env(tmp_path, monkeypatch):
    root = tmp_path / "obs"
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    configure_observability(force=True)
    yield root
    shutdown_observability()


def _events(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def test_chart_sync_component_log_routing(chart_sync_obs_env):
    root = chart_sync_obs_env
    obs_chart_assign(
        decision="ok",
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        drawing_id="d-test",
        hedge_action="hedge_close_25",
        old_price_exchange="0.04308",
        new_price_exchange="0.04331",
        preview_id="hlm-prev-epoch",
        preview_revision=4,
        setup_reset_epoch="epoch-qa",
        live_line_ref="ll-qa",
        writer="real_chart_assign",
        mutation_reason="chart_assign",
    )
    obs_preview_chart_assignment(
        decision="ok",
        symbol="DOGEUSDT",
        hedge_action="hedge_close_25",
        drawing_id="d-test",
        price_exchange="0.04331",
        preview_id="hlm-prev-epoch",
        preview_revision=4,
        setup_reset_epoch="epoch-qa",
    )
    obs_stale_chart_drag_blocked(
        symbol="DOGEUSDT",
        hedge_action="hedge_close_25",
        error="stale_chart_geometry",
        reason="drag_release_matches_stale_chart_start",
        authoritative_preview_exchange="0.04331",
        chart_drag_start_exchange="0.04308",
        request_exchange="0.04308",
        setup_reset_epoch="epoch-qa",
        preview_revision=4,
    )
    obs_preview_save(
        decision="ok",
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        preview_id="hlm-prev-epoch",
        preview_revision=4,
        line_count=2,
        path=str(root / "preview.json"),
    )
    shutdown_observability()
    chart_log = root / "chart.log"
    preview_log = root / "preview.log"
    persistence_log = root / "persistence.log"
    main_log = root / "hlm_app.log"
    assert any(e.get("event_name") == "live_chart_assign" for e in _events(chart_log))
    assert any(e.get("event_name") == "preview_chart_assign" for e in _events(preview_log))
    assert any(e.get("event_name") == "stale_chart_drag_blocked" for e in _events(chart_log))
    assert any(e.get("event_name") == "live_preview_save" for e in _events(persistence_log))
    assert _events(main_log), "main log should mirror structured events"