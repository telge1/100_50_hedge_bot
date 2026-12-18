"""Phase 5a.1 — tiered rotation defaults and diagnostic retention."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from hlm.observability import ComponentId, configure_observability, shutdown_observability
from hlm.observability.config import (
    _COMPONENT_ROTATE_BACKUPS,
    _COMPONENT_ROTATE_BYTES,
    _ERROR_ROTATE_BACKUPS,
    _ERROR_ROTATE_BYTES,
    _MAIN_ROTATE_BACKUPS,
    _MAIN_ROTATE_BYTES,
    load_observability_config,
)
from hlm.observability.retention import (
    cleanup_expired_rotated_diagnostic_logs,
    is_protected_artifact,
    is_rotated_diagnostic_backup,
)


def test_rotation_tier_defaults_without_env_override(monkeypatch):
    monkeypatch.delenv("HLM_OBSERVABILITY_ROTATE_BYTES", raising=False)
    monkeypatch.delenv("HLM_OBSERVABILITY_ROTATE_BACKUPS", raising=False)
    cfg = load_observability_config()
    assert cfg.rotation_tier_override is False
    assert cfg.rotation_for(ComponentId.GLOBAL) == (_MAIN_ROTATE_BYTES, _MAIN_ROTATE_BACKUPS)
    assert cfg.rotation_for(ComponentId.GLOBAL_ERROR) == (_ERROR_ROTATE_BYTES, _ERROR_ROTATE_BACKUPS)
    assert cfg.rotation_for(ComponentId.CHART) == (_COMPONENT_ROTATE_BYTES, _COMPONENT_ROTATE_BACKUPS)


def test_rotation_env_override_applies_to_all_tiers(monkeypatch):
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BYTES", "999")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BACKUPS", "7")
    cfg = load_observability_config()
    assert cfg.rotation_tier_override is True
    assert cfg.rotation_for(ComponentId.GLOBAL) == (999, 7)


def test_retention_deletes_only_stale_rotated_backups(tmp_path: Path):
    allowed = frozenset({"hlm_app.log", "chart.log"})
    root = tmp_path / "logs"
    root.mkdir()
    active = root / "hlm_app.log"
    active.write_text("current\n", encoding="utf-8")
    stale = root / "hlm_app.log.1"
    stale.write_text("old\n", encoding="utf-8")
    fresh = root / "chart.log.2"
    fresh.write_text("recent\n", encoding="utf-8")
    audit = root / "execution_trace_audit.jsonl"
    audit.write_text("{}\n", encoding="utf-8")
    old = time.time() - (20 * 86400)
    recent = time.time() - 3600
    os.utime(stale, (old, old))
    os.utime(audit, (old, old))
    os.utime(fresh, (recent, recent))

    assert is_protected_artifact(audit)
    assert is_rotated_diagnostic_backup(stale, allowed_active_logs=allowed)
    assert not is_rotated_diagnostic_backup(active, allowed_active_logs=allowed)

    out = cleanup_expired_rotated_diagnostic_logs(root, max_age_days=14, allowed_active_logs=allowed, now=time.time())
    assert out["deleted"] == 1
    assert not stale.is_file()
    assert active.is_file()
    assert fresh.is_file()
    assert audit.is_file()


@pytest.fixture
def obs_small_rotate(tmp_path, monkeypatch):
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BYTES", "256")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BACKUPS", "2")
    monkeypatch.setenv("HLM_OBSERVABILITY_QUEUE_MAX", "32")
    monkeypatch.setenv("HLM_OBSERVABILITY_RETENTION_ENABLE", "0")
    shutdown_observability()
    cfg = configure_observability(force=True)
    yield cfg
    shutdown_observability()


def test_main_and_component_rotation_under_load(obs_small_rotate):
    from hlm.observability import get_component_logger

    main = get_component_logger(ComponentId.GLOBAL)
    chart = get_component_logger(ComponentId.CHART)
    chunk = "z" * 120
    for _ in range(12):
        main.info(chunk)
        chart.info(chunk)
    time.sleep(0.25)
    root = obs_small_rotate.log_root
    assert any(root.glob("hlm_app.log*"))
    assert any(root.glob("chart.log*"))