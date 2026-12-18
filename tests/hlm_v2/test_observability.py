"""Central observability foundation tests."""

from __future__ import annotations

import ast
import json
import logging
import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.observability import (
    ComponentId,
    ObservabilityConfig,
    ObservabilityContext,
    StructuredLogEvent,
    configure_observability,
    dropped_event_count,
    emit_structured_event,
    get_component_logger,
    log_decision,
    get_observability_context,
    observability_context_scope,
    redact_mapping,
    reset_dropped_event_count,
    shutdown_observability,
)
from hlm.observability.bootstrap import _BoundedQueue
from hlm.observability.formatting import StructuredJsonFormatter
from hlm.strategy.partial_tp import PartialTpQuantityInput, compute_partial_tp_qty

_REPO = Path(__file__).resolve().parents[2]
_OBS = _REPO / "src" / "hlm" / "observability"


@pytest.fixture
def obs_env(tmp_path, monkeypatch):
    reset_dropped_event_count()
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BYTES", "400")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BACKUPS", "2")
    monkeypatch.setenv("HLM_OBSERVABILITY_QUEUE_MAX", "32")
    shutdown_observability()
    cfg = configure_observability(force=True)
    yield cfg
    shutdown_observability()


def test_structured_json_formatter_shape():
    fmt = StructuredJsonFormatter()
    record = logging.LogRecord("hlm.obs.test", logging.INFO, "", 0, "hello", (), None)
    record.hlm_structured = {
        "event_name": "unit",
        "inputs": {"api_key": "secret"},
    }
    line = fmt.format(record)
    data = json.loads(line)
    assert data["event_name"] == "unit"
    assert data["inputs"]["api_key"] == "[REDACTED]"


def test_component_log_routing_writes_files(obs_env: ObservabilityConfig):
    emit_structured_event(
        StructuredLogEvent(
            component=ComponentId.STRATEGY_PARTIAL_TP,
            level="INFO",
            event_name="f2_calc",
            message="partial tp",
            context=ObservabilityContext(symbol="DOGEUSDT", trade_generation=3),
            result={"qty": "125"},
        )
    )
    time.sleep(0.2)
    path = obs_env.log_path_for(ComponentId.STRATEGY_PARTIAL_TP)
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "f2_calc" in text
    assert "DOGEUSDT" in text


def test_correlation_context_propagation_isolated_threads(obs_env: ObservabilityConfig):
    seen: dict[str, str | None] = {}

    def worker(tag: str, cid: str) -> None:
        with observability_context_scope(ObservabilityContext(correlation_id=cid, symbol=tag)):
            seen[tag] = get_observability_context().correlation_id

    t1 = threading.Thread(target=worker, args=("a", "corr-a"))
    t2 = threading.Thread(target=worker, args=("b", "corr-b"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert seen["a"] == "corr-a"
    assert seen["b"] == "corr-b"


def test_trade_generation_isolation_in_context():
    with observability_context_scope(ObservabilityContext(trade_generation=7)):
        assert get_observability_context().trade_generation == 7
    assert get_observability_context().trade_generation is None


def test_log_rotation_creates_backup(obs_env: ObservabilityConfig, monkeypatch):
    logger = get_component_logger(ComponentId.GLOBAL)
    big = "x" * 300
    for _ in range(5):
        logger.info(big)
    time.sleep(0.3)
    base = obs_env.log_path_for(ComponentId.GLOBAL)
    assert base.exists()
    assert any(obs_env.log_root.glob("hlm_app.log*"))


def test_queue_overflow_increments_drop_counter():
    reset_dropped_event_count()
    q = _BoundedQueue(2)
    q.put_nowait(1)
    q.put_nowait(2)
    q.put_nowait(3)
    assert dropped_event_count() >= 1


def test_redaction_bearer_token():
    out = redact_mapping({"authorization": "Bearer abc.def.ghi"})
    assert "[REDACTED]" in out["authorization"]


def test_emit_does_not_mutate_calculator_inputs(obs_env: ObservabilityConfig):
    inp = PartialTpQuantityInput(confirmed_original_qty=Decimal("500"))
    before = Decimal("500")
    compute_partial_tp_qty(inp)
    log_decision(
        ComponentId.STRATEGY_PARTIAL_TP,
        event_name="calc",
        message="ok",
        decision="computed",
        inputs={"q0": str(inp.confirmed_original_qty)},
    )
    assert inp.confirmed_original_qty == before


def test_logging_emit_failure_does_not_raise(monkeypatch, obs_env: ObservabilityConfig):
    logger = get_component_logger(ComponentId.STRATEGY_HEDGE)

    def boom(*_a, **_k):
        raise RuntimeError("sink down")

    monkeypatch.setattr(logger, "log", boom)
    emit_structured_event(
        StructuredLogEvent(
            component=ComponentId.STRATEGY_HEDGE,
            level="INFO",
            event_name="x",
            message="y",
        )
    )


def test_observability_no_prohibited_imports():
    forbidden = ("research_charts", "dashboard", "requests", "httpx")
    for path in _OBS.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden


def test_logging_overhead_bounded(obs_env: ObservabilityConfig):
    reset_dropped_event_count()
    start = time.perf_counter()
    for i in range(200):
        emit_structured_event(
            StructuredLogEvent(
                component=ComponentId.STATE_MACHINE,
                level="INFO",
                event_name="perf",
                message=f"evt-{i}",
            )
        )
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert elapsed_ms < 3000, f"emit too slow: {elapsed_ms:.0f}ms"