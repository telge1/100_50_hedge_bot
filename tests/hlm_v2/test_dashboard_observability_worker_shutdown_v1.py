"""Autonomous worker stop — bounded joins, observability cleanup, status persist failure."""

from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
for p in (_REPO / "src", _REPO / "dashboard", _REPO):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


@pytest.fixture
def worker_shutdown_env(tmp_path, monkeypatch):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path / "worker-shutdown")
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "0")
    from hlm.observability import configure_observability, is_configured, shutdown_observability

    shutdown_observability()
    configure_observability()
    yield {"is_configured": is_configured}
    shutdown_observability()


def test_stop_flushes_observability_when_status_persist_fails(worker_shutdown_env, monkeypatch) -> None:
    from research_charts import hlm_autonomous_worker_v1 as aw

    monkeypatch.setattr(aw, "save_worker_status", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("status fail")))
    assert worker_shutdown_env["is_configured"]() is True
    aw.stop_autonomous_worker()
    assert worker_shutdown_env["is_configured"]() is False


def test_shutdown_join_budget_rejects_invalid_config(worker_shutdown_env, monkeypatch) -> None:
    from research_charts import hlm_autonomous_worker_v1 as aw

    monkeypatch.setenv("HLM_WORKER_SHUTDOWN_JOIN_SEC", "not-a-number")
    assert aw._worker_shutdown_join_budget_sec() == 5.0
    monkeypatch.setenv("HLM_WORKER_SHUTDOWN_JOIN_SEC", "120")
    assert aw._worker_shutdown_join_budget_sec() == 60.0


def test_stop_joins_live_worker_threads_and_warns_on_timeout(
    worker_shutdown_env, monkeypatch, caplog
) -> None:
    from research_charts import hlm_autonomous_worker_v1 as aw

    caplog.set_level(logging.WARNING)
    monkeypatch.setenv("HLM_WORKER_SHUTDOWN_JOIN_SEC", "0.15")
    monkeypatch.setattr(aw, "save_worker_status", lambda *a, **k: None)
    aw._STOP.clear()
    aw._STARTED = True

    def _slow_loop() -> None:
        time.sleep(0.5)
        while not aw._STOP.is_set():
            time.sleep(0.05)

    aw._WS_THREAD = threading.Thread(target=_slow_loop, name="hlm-autonomous-ws", daemon=True)
    aw._RECONCILE_THREAD = threading.Thread(target=_slow_loop, name="hlm-autonomous-reconcile", daemon=True)
    aw._WS_THREAD.start()
    aw._RECONCILE_THREAD.start()
    assert worker_shutdown_env["is_configured"]() is True

    aw.stop_autonomous_worker()

    assert worker_shutdown_env["is_configured"]() is False
    assert any("still alive" in rec.message for rec in caplog.records)