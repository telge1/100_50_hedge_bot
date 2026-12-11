"""P6-WS OBS-C — chart correlation, clocks, CLI, overhead, writer isolation."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from research_charts.hlm_execution_trace_obs_v1 import (
    classify_exec_dedupe_membership,
    DEDUPE_CASE_C,
    reset_obs_runtime_for_tests,
)
from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    central_trace_path,
    execution_trace_mode,
    flush_execution_trace_for_tests,
    resolve_trace_dir,
    sanitize_for_trace,
    trace_emit,
    trace_ingest_frontend_batch,
    trace_is_active,
    trace_metrics_snapshot,
)
from research_charts.hlm_live_entry_fill_authority_v1 import authoritative_long_entry_fill_price
from research_charts.hlm_live_real_projection_v1 import (
    apply_projection_to_status_position,
    build_canonical_real_projection,
)
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.scripts.hlm_execution_trace_timeline_v1 import main as timeline_main


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    reset_obs_runtime_for_tests()
    clear_position_authority_store()
    yield tmp_path
    reset_obs_runtime_for_tests()
    clear_position_authority_store()


def _rows(symbol="DOGEUSDT", live_setup_id="obs-c-live"):
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=symbol, live_setup_id=live_setup_id)
    fallback = resolve_trace_dir() / "hlm_e2e_execution_trace.jsonl"
    rows = []
    for p in (path, fallback):
        if p.is_file():
            rows.extend(json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip())
    return rows


def test_modes_backward_compatible(monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "STANDARD")
    assert execution_trace_mode() == "STANDARD"
    assert trace_is_active()
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "NORMAL")
    assert execution_trace_mode() == "NORMAL"
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "")
    assert execution_trace_mode() == "OFF"


def test_frontend_clock_fields_not_combined(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-c-live")
    out = trace_ingest_frontend_batch(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "obs-c-live",
            "events": [
                {
                    "stage": "chart",
                    "event_type": "drag_release",
                    "client_wall_ms": 1_700_000_000_000,
                    "client_monotonic_ms": 12.5,
                    "client_mono_ms": 1_700_000_000_000,
                    "client_perf_ms": 12.5,
                    "payload": {"requested_local_price": "0.05"},
                }
            ],
        }
    )
    assert out["ok"] is True
    rows = [r for r in _rows() if r.get("event_type") == "drag_release"]
    assert rows
    clock = rows[-1]["payload"]["client_clock"]
    assert clock["client_wall_ms"] == 1_700_000_000_000
    assert clock["client_monotonic_ms"] == 12.5
    assert clock["client_wall_ms"] != clock["client_monotonic_ms"]
    note = rows[-1]["payload"]["client_clock_note"]
    assert "Date.now" in note


def test_projection_emits_backend_and_panel(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="hlm-doge-test-live")
    ingest_rest_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=18,
        reconcile={
            "ok": True,
            "positions": {"long": [{"size": "500", "avgPrice": "0.04711", "positionIdx": 1}], "short": []},
            "positions_read": {"ok": True},
        },
    )
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-test-live",
        "trade_generation": 18,
        "direction": "LONG",
        "real_session_active": True,
        "order_map": {},
    }
    proj = build_canonical_real_projection(sess, symbol="DOGEUSDT")
    apply_projection_to_status_position({"position": {}}, proj)
    types = {r.get("event_type") for r in _rows("DOGEUSDT", "hlm-doge-test-live")}
    assert "chart_projection" in types
    assert "panel_projection" in types


def test_stale_generation_overlay_rejection_traced(env):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-c-live")
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "obs-c-live",
        "trade_generation": 18,
        "confirmed_snapshot": {"trade_generation": 17, "long_qty": "500", "long_avg": "0.04"},
    }
    # confirmed_snapshot helper may not use this key; inject via monkeypatch below if needed.
    from research_charts import hlm_live_entry_fill_authority_v1 as auth

    orig = auth.confirmed_snapshot
    auth.confirmed_snapshot = lambda session: {"trade_generation": 17, "long_qty": "500", "long_avg": "0.04"}
    try:
        px = authoritative_long_entry_fill_price(sess)
    finally:
        auth.confirmed_snapshot = orig
    assert px is None
    rows = [r for r in _rows() if r.get("event_type") == "overlay_stale_generation"]
    assert rows
    assert rows[-1]["payload"]["session_trade_generation"] == 18
    assert rows[-1]["payload"]["snapshot_trade_generation"] == 17


def test_secret_redaction_fake_credentials():
    leaked = sanitize_for_trace(
        {
            "op": "auth",
            "api_key": "fake-key-aaaaaaaa",
            "api_secret": "fake-secret-bbbbbbbb",
            "signature": "deadbeef",
            "Authorization": "Bearer tok",
            "args": ["fake-key-aaaaaaaa", 1, "deadbeef"],
            "password": "pw",
        }
    )
    blob = json.dumps(leaked)
    assert "fake-key-aaaaaaaa" not in blob
    assert "fake-secret-bbbbbbbb" not in blob
    assert "deadbeef" not in blob
    assert "Bearer tok" not in blob
    assert "pw" not in blob


def test_writer_saturation_does_not_change_ingest_result(env, monkeypatch):
    import research_charts.hlm_execution_trace_v1 as tr

    def _boom(*_a, **_k):
        raise RuntimeError("writer down")

    monkeypatch.setattr(tr, "trace_emit", _boom)
    engine = HlmWorkerEngine()
    out = engine.ingest_ws_message(
        {"topic": "position.linear", "id": "x", "data": [{"symbol": "DOGEUSDT", "positionIdx": 1, "size": "0"}]}
    )
    assert isinstance(out, list)


def test_logging_overhead_off_normal_debug_full(env, monkeypatch):
    results = {}
    for mode in ("OFF", "NORMAL", "DEBUG", "FULL"):
        monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", mode)
        bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-c-live")
        t0 = time.perf_counter()
        for i in range(200):
            trace_emit(stage="worker", event_type="ws_heartbeat_timeout" if i % 20 == 0 else "ws_heartbeat", payload={"i": i})
        elapsed = time.perf_counter() - t0
        flush_execution_trace_for_tests()
        results[mode] = elapsed
    assert results["OFF"] <= results["FULL"] + 0.5
    (env / "overhead.json").write_text(json.dumps(results), encoding="utf-8")


def test_cli_reconstructs_synthetic_tg18(env, tmp_path, capsys):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="hlm-dogeusdt-baee881d-live", trade_generation=18)
    trace_emit(stage="worker", event_type="ws_readiness_transition", payload={"ready": True})
    trace_emit(
        stage="worker",
        event_type="accounting_recovery_decision",
        payload={"phase": "recovery_trigger", "order_id": "ab2332a1-d14a-4ff8-a97e-9d309965803d"},
    )
    trace_emit(
        stage="worker",
        event_type="exec_dedupe_membership",
        payload={"case": DEDUPE_CASE_C, "exec_id": "tg18-exec-1", "resolved": False, "result": "proceed"},
    )
    trace_emit(
        stage="worker",
        event_type="coordinator_write_gate",
        payload={"authorized": False, "requested_action": "HEDGE_OPEN_50", "reason": "completed_no_new_orders"},
    )
    flush_execution_trace_for_tests()
    rc = timeline_main(
        [
            "--trace-dir",
            str(resolve_trace_dir()),
            "--symbol",
            "DOGEUSDT",
            "--setup-id",
            "hlm-dogeusdt-baee881d-live",
            "--trade-generation",
            "18",
            "--json",
        ]
    )
    assert rc == 0
    body = json.loads(capsys.readouterr().out)
    summary = body["summary"]
    assert summary["event_count"] >= 3
    assert any("cannot prove Bybit" in n for n in summary["trace_gaps_and_limitations"])
    assert summary["execution_accounting"]["case_c_unresolved"]
    assert classify_exec_dedupe_membership(marker_present=False, ledger_present=True) == DEDUPE_CASE_C


def test_cli_does_not_treat_resolved_case_c_as_unresolved(env, tmp_path, capsys):
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="obs-c-live")
    trace_emit(
        stage="worker",
        event_type="exec_dedupe_membership",
        payload={
            "case": DEDUPE_CASE_C,
            "exec_id": "exec-c-resolved",
            "resolved": True,
            "result": "duplicate",
            "resolver": "try_apply_ledger_seen_union",
        },
    )
    flush_execution_trace_for_tests()
    rc = timeline_main(
        [
            "--trace-dir",
            str(resolve_trace_dir()),
            "--symbol",
            "DOGEUSDT",
            "--setup-id",
            "obs-c-live",
            "--json",
        ]
    )
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)["summary"]
    assert not summary["execution_accounting"]["case_c_unresolved"]
    assert summary["execution_accounting"]["case_c_resolved"]


def test_missing_coverage_reported_when_empty(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "empty-trace"))
    (tmp_path / "empty-trace").mkdir()
    rc = timeline_main(["--trace-dir", str(tmp_path / "empty-trace"), "--json"])
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)["summary"]
    assert summary["event_count"] == 0
    assert summary["trace_gaps_and_limitations"]
