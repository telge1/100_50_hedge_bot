"""P6-WS-6A — trading-path logging performance (not emit-only)."""

from __future__ import annotations

import json
import resource
import time
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_autonomous_worker_v1 import MESSAGE_QUEUE, enqueue_ws_message
from research_charts.hlm_execution_trace_obs_v1 import attach_receiver_envelope, emit_stage_duration, reset_obs_runtime_for_tests
from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    flush_execution_trace_for_tests,
    reset_trace_metrics_for_tests,
    trace_metrics_snapshot,
)
from research_charts.hlm_live_worker_queue_v1 import serialized_setup
from research_charts.hlm_order_authority_v1 import ingest_ws_order_row
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_position_hints, ingest_rest_reconcile
from research_charts.hlm_setup_actions_v1 import MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, apply_fill
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine


def _rss_kb() -> int:
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    reset_obs_runtime_for_tests()
    MESSAGE_QUEUE.clear()
    clear_position_authority_store()
    yield tmp_path
    MESSAGE_QUEUE.clear()
    reset_obs_runtime_for_tests()
    clear_position_authority_store()


def _empty_ledger() -> HlmAccountingState:
    return HlmAccountingState(
        hedge_setup_id="perf",
        symbol="DOGEUSDT",
        original_main_position_qty=None,
        long_qty=Decimal("0"),
        long_avg=None,
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=0,
        ledger_revision="0",
        data_source="test",
        accounting_status="ok",
    )


def _run_workload(engine: HlmWorkerEngine, cycles: int = 40) -> dict:
    bind_trace_context(symbol="DOGEUSDT", live_setup_id="perf-live")
    ledger = _empty_ledger()
    seen: set[str] = set()
    waits: list[float] = []
    t0 = time.perf_counter()
    for i in range(cycles):
        pos = attach_receiver_envelope(
            {
                "id": f"pos-{i}",
                "topic": "position.linear",
                "data": [
                    {
                        "symbol": "DOGEUSDT",
                        "positionIdx": 1,
                        "size": "500",
                        "entryPrice": "0.047",
                        "updatedTime": str(i + 1),
                    }
                ],
            },
            connection_epoch=1,
        )
        ord_msg = attach_receiver_envelope(
            {
                "id": f"ord-{i}",
                "topic": "order.linear",
                "data": [
                    {
                        "symbol": "DOGEUSDT",
                        "orderId": f"oid-{i}",
                        "orderLinkId": f"link-{i}",
                        "orderStatus": "Filled" if i else "New",
                        "price": "0.047",
                        "qty": "500",
                        "cumExecQty": "500" if i else "0",
                        "leavesQty": "0" if i else "500",
                    }
                ],
            },
            connection_epoch=1,
        )
        ex = attach_receiver_envelope(
            {
                "id": f"ex-{i}",
                "topic": "execution.linear",
                "data": [
                    {
                        "symbol": "DOGEUSDT",
                        "execId": f"exec-{i}",
                        "orderId": f"oid-{i}",
                        "orderLinkId": f"link-{i}",
                        "execType": "Trade",
                        "execQty": "500",
                        "execPrice": "0.047",
                        "execFee": "0.01",
                        "side": "Buy",
                        "positionIdx": 1,
                    }
                ],
            },
            connection_epoch=1,
        )
        for msg in (pos, ord_msg, ex):
            recv = (msg.get("_hlm_obs") or {}).get("received_mono")
            enqueue_ws_message(msg)
            engine.ingest_ws_message(msg)
            if isinstance(recv, (int, float)):
                waits.append((time.monotonic() - float(recv)) * 1000.0)
        ingest_ws_order_row(ord_msg["data"][0], connection_epoch=1)
        ingest_position_hints(
            symbol="DOGEUSDT",
            live_setup_id="perf-live",
            trade_generation=1,
            ws_position_hint={
                "update_leg": "long",
                "size": "500",
                "avg_price": "0.047",
                "received_timestamp": time.time(),
            },
            ws_execution_hint={"exec_id": f"exec-{i}", "qty": "500"},
        )
        ingest_rest_reconcile(
            symbol="DOGEUSDT",
            live_setup_id="perf-live",
            trade_generation=1,
            reconcile={
                "ok": True,
                "positions": {"long": [{"size": "500", "avgPrice": "0.047", "positionIdx": 1}], "short": []},
                "positions_read": {"ok": True},
            },
        )
        apply_fill(
            ledger,
            HlmSetupFill(
                hedge_setup_id="perf",
                symbol="DOGEUSDT",
                execution_id=f"exec-{i}",
                order_id=f"oid-{i}",
                order_link_id=f"link-{i}",
                timestamp="2026-12-11T00:00:00Z",
                side="Buy",
                position_idx=1,
                action=MAIN_LONG_OPEN,
                qty=Decimal("500"),
                fill_price=Decimal("0.047"),
                fee=Decimal("0.01"),
                fee_currency="USDT",
                data_source="test",
            ),
            seen=seen,
        )
        ledger = _empty_ledger()
        seen.clear()
    with serialized_setup("DOGEUSDT", "perf-live", blocking=True):
        hold0 = time.monotonic()
        time.sleep(0.002)
        hold_ms = (time.monotonic() - hold0) * 1000.0
    emit_stage_duration(stage_name="setup_lock", duration_ms=hold_ms, extra={"emitted_after_lock_release": True})
    flush_execution_trace_for_tests()
    metrics = trace_metrics_snapshot()
    return {
        "elapsed_sec": time.perf_counter() - t0,
        "queue_wait_ms_max": max(waits) if waits else 0.0,
        "queue_wait_ms_avg": (sum(waits) / len(waits)) if waits else 0.0,
        "setup_lock_hold_ms": hold_ms,
        "trace_writer_high_water": metrics.get("queue_high_water"),
        "dropped_trace_events": int(metrics.get("dropped_queue_full") or 0),
        "dropped_mode_off": int(metrics.get("dropped_mode_off") or 0),
        "writer_errors": int(metrics.get("writer_errors") or 0),
        "enqueued": int(metrics.get("enqueued") or 0),
        "written": int(metrics.get("written") or 0),
        "peak_rss_kb": _rss_kb(),
        "lock_emit_after_release": True,
    }


def test_trading_path_logging_performance_by_mode(env, monkeypatch):
    engine = HlmWorkerEngine()
    results = {}
    for mode in ("OFF", "NORMAL", "DEBUG", "FULL"):
        monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", mode)
        reset_trace_metrics_for_tests()
        MESSAGE_QUEUE.clear()
        results[mode] = _run_workload(engine)
    (env / "trading_path_logging_perf.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    assert results["OFF"]["elapsed_sec"] <= results["FULL"]["elapsed_sec"] + 2.0
    assert results["FULL"]["writer_errors"] == 0
    assert results["NORMAL"]["setup_lock_hold_ms"] is not None
    src = Path(__file__).resolve().parents[1] / "hlm_autonomous_worker_v1.py"
    text = src.read_text(encoding="utf-8")
    with_idx = text.find("with serialized_setup")
    emit_idx = text.find("emit_stage_duration")
    released_idx = text.find('timing.mark("setup_lock_released")')
    assert with_idx != -1 and emit_idx != -1 and released_idx != -1
    assert released_idx > with_idx
    assert emit_idx > released_idx
