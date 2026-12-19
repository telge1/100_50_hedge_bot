"""LOG-1 — durable hedge_line_submit timing in execution trace JSONL (isolated)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session
from research_charts.hlm_execution_trace_v1 import (
    central_trace_path,
    flush_execution_trace_for_tests,
)
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.tests.test_hlm_p1hfld_real_hedge_dispatch_v1 import (
    _HedgeDispatchFakeOM,
    _patch_exchange,
    _pending_doc,
    _preview,
    _SID,
    _SYM,
    p1hfld_env,
)


def _load_trace_rows(trace_dir: Path) -> list[dict]:
    rows: list[dict] = []
    path = central_trace_path(symbol=_SYM, live_setup_id=_SID)
    if path.parent != trace_dir:
        path = trace_dir / path.name
    for p in [path, *sorted(trace_dir.glob(f"{_SYM}_{_SID}_e2e_execution_trace*.jsonl"))]:
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _run_priority_hedge_tick(env: dict, monkeypatch, *, trace_mode: str) -> dict:
    trace_dir = env["ud"] / "trace"
    trace_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", trace_mode)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(trace_dir))
    om = _HedgeDispatchFakeOM(long_qty="400", positions_shape="list")
    _patch_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=env["real_exec"])
    save_preview(_preview(), root=env["preview"])
    hint = {
        "exec_id": "log1-test-exec",
        "exec_time": "1796395268437",
        "symbol": _SYM,
        "live_setup_id": _SID,
    }
    out = reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=env["real_exec"])
    flush_execution_trace_for_tests()
    tick = out.get("worker_tick") or out.get("worker_tick_error") or {}
    rows = _load_trace_rows(trace_dir)
    return {"out": out, "tick": tick, "rows": rows, "om": om, "trace_dir": trace_dir}


@pytest.mark.parametrize("trace_mode", ["FULL", "NORMAL"])
def test_hedge_line_submit_timing_persisted_with_correlation(p1hfld_env, monkeypatch, trace_mode: str):
    bundle = _run_priority_hedge_tick(p1hfld_env, monkeypatch, trace_mode=trace_mode)
    tick = bundle["tick"]
    p1hfg = tick.get("p1hfg_hedge_tick") or {}
    in_memory = ((p1hfg.get("timing") or {}).get("meta") or {}).get("hedge_line_submit")
    assert isinstance(in_memory, dict) and in_memory.get("intervals_ms"), p1hfg

    timing_rows = [r for r in bundle["rows"] if r.get("event_type") == "hedge_line_submit_timing"]
    assert len(timing_rows) >= 1, bundle["rows"][-3:]
    row = timing_rows[-1]
    assert row.get("symbol") == _SYM
    assert row.get("live_setup_id") == _SID
    assert row.get("stage") == "worker"
    worker_ticks = [r for r in bundle["rows"] if r.get("event_type") == "worker_tick"]
    assert worker_ticks, bundle["rows"]
    wt_id = worker_ticks[0].get("worker_tick_id")
    if wt_id:
        assert row.get("worker_tick_id") == wt_id
    payload = row.get("payload") or {}
    traced = payload.get("hedge_line_submit") or {}
    assert traced.get("intervals_ms") == in_memory.get("intervals_ms")
    assert traced.get("perf_marks") == in_memory.get("perf_marks")


def test_hedge_line_submit_timing_skipped_when_hedge_gate_off(p1hfld_env, monkeypatch):
    trace_dir = p1hfld_env["ud"] / "trace_gate_off"
    trace_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(trace_dir))
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: False,
    )
    om = _HedgeDispatchFakeOM(long_qty="400", positions_shape="list")
    _patch_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview(), root=p1hfld_env["preview"])
    hint = {
        "exec_id": "log1-gate-off",
        "exec_time": "1796395268437",
        "symbol": _SYM,
        "live_setup_id": _SID,
    }
    reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=p1hfld_env["real_exec"])
    flush_execution_trace_for_tests()
    rows = _load_trace_rows(trace_dir)
    assert not [r for r in rows if r.get("event_type") == "hedge_line_submit_timing"]


def test_hedge_line_submit_trace_emit_failure_isolated(p1hfld_env, monkeypatch):
    import research_charts.hlm_execution_trace_v1 as trace_mod

    real_emit = trace_mod.trace_emit

    def _raising_emit(*args, **kwargs):
        if kwargs.get("event_type") == "hedge_line_submit_timing":
            raise RuntimeError("trace_sink_down")
        return real_emit(*args, **kwargs)

    monkeypatch.setattr(trace_mod, "trace_emit", _raising_emit)
    bundle = _run_priority_hedge_tick(p1hfld_env, monkeypatch, trace_mode="FULL")
    p1hfg = (bundle["tick"].get("p1hfg_hedge_tick") or {})
    assert int(p1hfg.get("actual_exchange_writes") or 0) == 1
    assert not p1hfg.get("execution_fault"), p1hfg
    session = load_real_session(_SYM, _SID, root=p1hfld_env["real_exec"]) or {}
    assert (session.get("order_map") or {}).get("ll-654743eb16ca", {}).get("order_id")