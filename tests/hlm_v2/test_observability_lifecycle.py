"""Observability lifecycle reliability (Phase 1e.1)."""

from __future__ import annotations

import atexit
import json
import os
import statistics
import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.observability import (
    ComponentId,
    ObservabilityConfig,
    StructuredLogEvent,
    configure_observability,
    dropped_event_count,
    emit_structured_event,
    reset_dropped_event_count,
    shutdown_observability,
)
from hlm.observability.bootstrap import _BoundedQueue, listener_thread_count


@pytest.fixture
def obs_tmp(tmp_path, monkeypatch):
    reset_dropped_event_count()
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BYTES", "400")
    monkeypatch.setenv("HLM_OBSERVABILITY_ROTATE_BACKUPS", "2")
    monkeypatch.setenv("HLM_OBSERVABILITY_QUEUE_MAX", "32")
    shutdown_observability()
    yield tmp_path
    shutdown_observability()


def _atexit_shutdown_handlers() -> int:
    c = atexit._ncallbacks()
    return c if isinstance(c, int) else len(list(c))


def _count_lines(path: Path) -> int:
    if not path.is_file():
        return 0
    return sum(1 for _ in path.read_text(encoding="utf-8").splitlines() if _.strip())


def _open_fd_count() -> int:
    if os.path.isdir("/proc/self/fd"):
        return len(os.listdir("/proc/self/fd"))
    return -1


def test_repeated_force_reconfigure_single_listener_thread(obs_tmp):
    configure_observability(force=True)
    assert listener_thread_count() == 1
    for _ in range(5):
        configure_observability(force=True)
        assert listener_thread_count() == 1
    shutdown_observability()
    assert listener_thread_count() == 0


def test_atexit_does_not_accumulate_on_reconfigure(obs_tmp):
    configure_observability(force=True)
    after_one = _atexit_shutdown_handlers()
    configure_observability(force=True)
    after_two = _atexit_shutdown_handlers()
    configure_observability(force=True)
    after_three = _atexit_shutdown_handlers()
    assert after_two == after_one
    assert after_three == after_one


def test_shutdown_idempotent(obs_tmp):
    from hlm.observability.bootstrap import is_configured

    configure_observability(force=True)
    shutdown_observability()
    shutdown_observability()
    assert listener_thread_count() == 0
    assert is_configured() is False


def test_bounded_queue_shutdown_sentinel_admitted_when_full():
    q = _BoundedQueue(2)
    q.put_nowait(1)
    q.put_nowait(2)
    q.put_nowait(None)
    drained = []
    while not q.empty():
        drained.append(q.get_nowait())
    assert None in drained


def test_full_queue_shutdown_completes(obs_tmp, monkeypatch):
    monkeypatch.setenv("HLM_OBSERVABILITY_QUEUE_MAX", "4")
    configure_observability(force=True)
    logger = __import__("hlm.observability", fromlist=["get_component_logger"]).get_component_logger(
        ComponentId.GLOBAL
    )
    big = "x" * 200
    for _ in range(50):
        logger.info(big)
    shutdown_observability()
    assert listener_thread_count() == 0


def test_no_duplicate_lines_from_stale_listener_on_reconfigure(obs_tmp):
    cfg = configure_observability(force=True)
    emit_structured_event(
        StructuredLogEvent(
            component=ComponentId.GLOBAL,
            level="INFO",
            event_name="once",
            message="first",
        )
    )
    time.sleep(0.2)
    path = cfg.log_path_for(ComponentId.GLOBAL)
    count_after_first = _count_lines(path)

    configure_observability(force=True)
    emit_structured_event(
        StructuredLogEvent(
            component=ComponentId.GLOBAL,
            level="INFO",
            event_name="once",
            message="second",
        )
    )
    time.sleep(0.2)
    count_after_second = _count_lines(path)
    assert count_after_second == count_after_first + 1


def test_concurrent_configure_and_shutdown(obs_tmp):
    errors: list[Exception] = []

    def worker():
        try:
            for _ in range(8):
                configure_observability(force=True)
                emit_structured_event(
                    StructuredLogEvent(
                        component=ComponentId.STATE_MACHINE,
                        level="INFO",
                        event_name="cc",
                        message="x",
                    )
                )
                shutdown_observability()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors
    assert listener_thread_count() == 0


def test_unwritable_log_root_raises_and_leaves_unconfigured(obs_tmp, monkeypatch):
    bad = obs_tmp / "nope"
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(bad))

    def fail_mkdir(*_a, **_k):
        raise OSError("read-only")

    monkeypatch.setattr(Path, "mkdir", fail_mkdir)
    from hlm.observability.bootstrap import is_configured

    with pytest.raises(OSError):
        configure_observability(force=True)
    assert is_configured() is False
    assert listener_thread_count() == 0


def test_handler_closure_drops_fd_growth(obs_tmp):
    fds_before = _open_fd_count()
    configure_observability(force=True)
    fds_mid = _open_fd_count()
    shutdown_observability()
    time.sleep(0.1)
    fds_after = _open_fd_count()
    if fds_before >= 0:
        assert fds_mid >= fds_before
        assert fds_after <= fds_mid + 2


def test_enqueue_latency_benchmark_500_events(obs_tmp):
    configure_observability(force=True)
    reset_dropped_event_count()
    lat_us: list[float] = []
    for i in range(500):
        t0 = time.perf_counter()
        emit_structured_event(
            StructuredLogEvent(
                component=ComponentId.STATE_MACHINE,
                level="INFO",
                event_name="bench",
                message=f"n={i}",
            )
        )
        lat_us.append((time.perf_counter() - t0) * 1e6)
    lat_us.sort()
    p95 = lat_us[int(0.95 * len(lat_us))]
    median = statistics.median(lat_us)
    assert median < 5000.0, f"median enqueue {median:.1f}µs"
    assert p95 < 20000.0, f"p95 enqueue {p95:.1f}µs"
    shutdown_observability()


@pytest.mark.slow
def test_enqueue_benchmark_10k_and_100k(obs_tmp):
    configure_observability(force=True)
    for n in (10_000, 100_000):
        reset_dropped_event_count()
        start = time.perf_counter()
        for i in range(n):
            emit_structured_event(
                StructuredLogEvent(
                    component=ComponentId.ACCOUNTING,
                    level="INFO",
                    event_name="bulk",
                    message=f"i={i}",
                )
            )
        elapsed = time.perf_counter() - start
        eps = n / elapsed if elapsed > 0 else 0
        assert eps > 5000, f"{n} events: {eps:.0f} eps"
    shutdown_observability()


def test_concurrent_producers(obs_tmp):
    configure_observability(force=True)
    reset_dropped_event_count()

    def produce(tag: str, n: int) -> None:
        for i in range(n):
            emit_structured_event(
                StructuredLogEvent(
                    component=ComponentId.RECONCILIATION,
                    level="INFO",
                    event_name="parallel",
                    message=f"{tag}-{i}",
                )
            )

    threads = [threading.Thread(target=produce, args=(f"t{j}", 200)) for j in range(4)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - t0
    assert elapsed < 15.0
    shutdown_observability()


def test_rotation_under_load(obs_tmp):
    cfg = configure_observability(force=True)
    logger = __import__("hlm.observability", fromlist=["get_component_logger"]).get_component_logger(
        ComponentId.CHART
    )
    payload = "y" * 250
    for _ in range(8):
        logger.info(payload)
    time.sleep(0.25)
    assert any(cfg.log_root.glob("chart.log*"))
    shutdown_observability()


def test_redaction_and_correlation_preserved_after_reconfigure(obs_tmp):
    from hlm.observability import ObservabilityContext, observability_context_scope

    cfg = configure_observability(force=True)
    with observability_context_scope(ObservabilityContext(correlation_id="cid-1", trade_generation=9)):
        emit_structured_event(
            StructuredLogEvent(
                component=ComponentId.SAFETY,
                level="INFO",
                event_name="sec",
                message="ok",
                inputs={"api_key": "secret"},
            )
        )
    time.sleep(0.2)
    configure_observability(force=True)
    with observability_context_scope(ObservabilityContext(correlation_id="cid-2")):
        emit_structured_event(
            StructuredLogEvent(
                component=ComponentId.SAFETY,
                level="INFO",
                event_name="sec2",
                message="ok2",
                inputs={"api_key": "still-secret"},
            )
        )
    time.sleep(0.2)
    text = cfg.log_path_for(ComponentId.SAFETY).read_text(encoding="utf-8")
    assert text.count("[REDACTED]") >= 1
    assert "cid-2" in text
    shutdown_observability()