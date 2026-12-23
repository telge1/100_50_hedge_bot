"""Persistent JSONL trace for worker tick outcome / ws-ingest diagnostics (isolated)."""

from __future__ import annotations

import json

import pytest

from research_charts.hlm_execution_trace_v1 import central_trace_path, flush_execution_trace_for_tests
from research_charts.hlm_live_real_worker_bridge_v1 import (
    emit_worker_tick_outcome_trace,
    emit_ws_ingest_only_complete_trace,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def trace_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "hlm_state")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    yield tmp_path


def _read_rows(sym: str, sid: str) -> list[dict]:
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=sym, live_setup_id=sid)
    assert path.is_file(), f"missing trace file: {path}"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _startup_diag(*, tg: int = 52) -> dict:
    return {
        "authority_before_tick": False,
        "authority_after_tick": False,
        "startup_authority_marked": False,
        "startup_authority_pending_before_tick": True,
        "startup_authority_pending_after_tick": True,
        "startup_authority_skipped": True,
        "skip_mark_reason": "session_durable_persist_not_ok",
        "trade_generation": tg,
        "economics_blocked": True,
    }


def test_worker_tick_outcome_standard_mode_persists_diagnostics(trace_env, monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "STANDARD")
    sym, sid = "DOGEUSDT", "hlm-doge-diag-live"
    emit_worker_tick_outcome_trace(
        symbol=sym,
        live_setup_id=sid,
        worker_tick_id="tick-test-std",
        trade_generation=52,
        session_persist_diagnostics={
            "persist_successful": True,
            "persist_not_required": False,
            "persist_failed": False,
            "stale_revision_conflict": False,
            "error_class": None,
        },
        startup_authority_diagnostics=_startup_diag(),
    )
    rows = _read_rows(sym, sid)
    outcome = [r for r in rows if r.get("event_type") == "worker_tick_outcome"]
    assert len(outcome) == 1
    row = outcome[0]
    assert row["symbol"] == sym
    assert row["live_setup_id"] == sid
    assert row["trade_generation"] == 52
    assert row["payload"]["worker_tick_id"] == "tick-test-std"
    assert row["payload"]["session_persist_diagnostics"]["persist_successful"] is True
    assert row["payload"]["startup_authority_diagnostics"]["trade_generation"] == 52


@pytest.mark.parametrize(
    "persist_diag,label",
    [
        (
            {
                "persist_successful": True,
                "persist_not_required": False,
                "persist_failed": False,
                "stale_revision_conflict": False,
                "error_class": None,
            },
            "ok",
        ),
        (
            {
                "persist_successful": False,
                "persist_not_required": False,
                "persist_failed": True,
                "stale_revision_conflict": True,
                "error_class": "HlmSessionRevisionStaleError",
            },
            "stale",
        ),
        (
            {
                "persist_successful": False,
                "persist_not_required": False,
                "persist_failed": True,
                "stale_revision_conflict": False,
                "error_class": "RealSessionPersistError",
            },
            "persist_failed",
        ),
    ],
)
def test_worker_tick_outcome_distinguishes_persist_outcomes(
    trace_env, monkeypatch, persist_diag, label
):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    sym, sid = "DOGEUSDT", f"hlm-doge-persist-{label}-live"
    emit_worker_tick_outcome_trace(
        symbol=sym,
        live_setup_id=sid,
        worker_tick_id=f"tick-{label}",
        trade_generation=52,
        session_persist_diagnostics=persist_diag,
        startup_authority_diagnostics=_startup_diag(),
    )
    rows = _read_rows(sym, sid)
    payload = rows[-1]["payload"]["session_persist_diagnostics"]
    assert payload == persist_diag


def test_ws_ingest_only_complete_debug_mode_includes_diagnostics(trace_env, monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "DEBUG")
    sym, sid = "DOGEUSDT", "hlm-doge-ingest-live"
    emit_ws_ingest_only_complete_trace(
        symbol=sym,
        live_setup_id=sid,
        worker_tick_id="tick-ingest",
        trade_generation=52,
        results_count=1,
        applied_execution_ids=[],
        lifecycle_followup=False,
        session_persist_diagnostics={
            "persist_not_required": True,
            "persist_successful": False,
            "persist_failed": False,
            "stale_revision_conflict": False,
            "error_class": None,
        },
        startup_authority_diagnostics=_startup_diag(),
    )
    rows = _read_rows(sym, sid)
    ingest = [r for r in rows if r.get("event_type") == "ws_ingest_only_complete"]
    assert len(ingest) == 1
    assert ingest[0]["trade_generation"] == 52
    assert "session_persist_diagnostics" in ingest[0]["payload"]
    assert "startup_authority_diagnostics" in ingest[0]["payload"]
    worker_outcome = [r for r in rows if r.get("event_type") == "worker_tick_outcome"]
    assert worker_outcome == []