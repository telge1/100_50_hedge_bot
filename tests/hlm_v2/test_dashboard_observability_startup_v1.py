"""Dashboard FastAPI startup/shutdown wires observability once per process."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_DASH = _REPO / "dashboard"
_SRC = _REPO / "src"
_POOLS = Path(os.environ.get("POOLS_OB_DELTA_BOT_ROOT", "/home/telgenbuescher/projects/pools+ob+delta_bot"))
for p in (_SRC, _DASH, _REPO, _POOLS):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


@pytest.fixture
def observability_app_env(tmp_path, monkeypatch):
    """Mirror production paths: router build configures obs; shutdown runs via stop_autonomous_worker."""
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    iso_root = tmp_path / "dash_obs_isolation"
    apply_hlm_test_isolation(monkeypatch, iso_root)
    log_root = iso_root / "observability_files"
    log_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(log_root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    from hlm.observability import shutdown_observability
    from hlm.observability.bootstrap import is_configured, listener_thread_count

    shutdown_observability()
    yield {"log_root": log_root, "is_configured": is_configured, "listener_thread_count": listener_thread_count}
    shutdown_observability()


def _run_dashboard_lifecycle(app) -> None:
    for handler in app.router.on_startup:
        handler()


def _shutdown_dashboard_lifecycle(app) -> None:
    for handler in app.router.on_shutdown:
        handler()


def test_fastapi_startup_shutdown_configures_single_observability_stack(observability_app_env) -> None:
    from hlm.observability.bootstrap import is_configured, listener_thread_count
    from app import app
    from research_charts.api import build_router
    from research_charts.hlm_autonomous_worker_v1 import start_autonomous_worker_background

    build_router(require_auth=lambda: {}, render_template=lambda *_a, **_k: "")
    _run_dashboard_lifecycle(app)
    try:
        assert is_configured() is True
        assert listener_thread_count() == 1
        assert start_autonomous_worker_background() is False or listener_thread_count() == 1
    finally:
        _shutdown_dashboard_lifecycle(app)
    assert is_configured() is False
    assert listener_thread_count() == 0


def test_reconciliation_events_route_to_component_and_main_log(observability_app_env) -> None:
    import time

    from hlm.observability import ComponentId
    from hlm.observability.config import load_observability_config
    from hlm.reconciliation.post_fill_reconcile import STATUS_PENDING, dependent_position_writes_blocked
    from app import app
    from research_charts.api import build_router

    build_router(require_auth=lambda: {}, render_template=lambda *_a, **_k: "")
    _run_dashboard_lifecycle(app)
    try:
        session = {
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-dash-obs-live",
            "primary_side": "long",
            "trade_generation": 3,
            "confirmed_position_snapshot": {
                "status": STATUS_PENDING,
                "trade_generation": 3,
                "reconciliation_blockers": ["rest_lag"],
            },
        }
        assert dependent_position_writes_blocked(session, caller="dashboard_startup_test", blocked_action="partial_tp")
        time.sleep(0.25)
        recon = load_observability_config().log_path_for(ComponentId.RECONCILIATION)
        main = load_observability_config().log_path_for(ComponentId.GLOBAL)
        assert recon.is_file() and main.is_file()
        assert "dependent_position_writes_blocked" in recon.read_text(encoding="utf-8")
        assert "dependent_position_writes_blocked" in main.read_text(encoding="utf-8")
    finally:
        _shutdown_dashboard_lifecycle(app)


def test_structured_log_redacts_credential_keys() -> None:
    from hlm.observability.redaction import redact_mapping

    payload = {"api_key": "secret-val", "symbol": "DOGEUSDT", "nested": {"authorization": "Bearer abc123"}}
    red = redact_mapping(payload)
    assert red["api_key"] == "[REDACTED]"
    assert red["symbol"] == "DOGEUSDT"
    assert "REDACTED" in str(red["nested"]["authorization"])