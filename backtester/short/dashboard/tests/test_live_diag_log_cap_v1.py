"""Tests NDJSON size cap in research live_diag (no API breakage)."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_live_diag():
    path = Path(__file__).resolve().parents[1] / "research_charts" / "live_diag.py"
    spec = importlib.util.spec_from_file_location("live_diag_test", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_live_diag_rotation_keeps_prev_and_accepts_writes(tmp_path, monkeypatch):
    mod = _load_live_diag()
    log_path = tmp_path / "research_live_diag.ndjson"
    monkeypatch.setattr(mod, "_LOG_PATH", log_path)
    monkeypatch.setattr(mod, "_MAX_LOG_BYTES", 128)

    big = "x" * 200
    mod._append_log({"payload": big})
    assert log_path.is_file()
    assert log_path.stat().st_size < 300

    mod.record_live_diag({"reason": "painted", "payload": "y" * 50})
    prev = log_path.with_suffix(log_path.suffix + ".prev")
    assert prev.is_file()
    snap = mod.snapshot_live_diag(limit=10)
    assert snap["success"] is True
    assert snap["stats"]["posts"] >= 1


def test_clear_live_diag_resets_memory_and_file(tmp_path, monkeypatch):
    mod = _load_live_diag()
    log_path = tmp_path / "research_live_diag.ndjson"
    monkeypatch.setattr(mod, "_LOG_PATH", log_path)
    mod.record_live_diag({"reason": "test"})
    mod.clear_live_diag()
    assert log_path.read_text(encoding="utf-8") == ""
    snap = mod.snapshot_live_diag()
    assert snap["events"] == []
