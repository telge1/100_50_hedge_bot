"""Passive WS execution pipeline counters (no secrets, P1HF-D RCA)."""

from __future__ import annotations

import threading
from collections import Counter
from typing import Any

_lock = threading.Lock()
_COUNTERS: Counter[str] = Counter()
_REJECT_SAMPLES: list[dict[str, str]] = []
_MAX_SAMPLES = 40


def _inc(key: str, n: int = 1) -> None:
    with _lock:
        _COUNTERS[key] += n


def record_ws_message_received(topic: str = "") -> None:
    _inc("ws_messages_received")
    t = str(topic or "").strip().lower()
    if "execution.fast" in t:
        _inc("execution_fast_messages_received")
    if t.startswith("execution"):
        _inc("execution_messages_received")


def record_parser_rejection(reason: str, *, topic: str = "", order_id: str = "") -> None:
    _inc("parser_rejected")
    with _lock:
        if len(_REJECT_SAMPLES) < _MAX_SAMPLES:
            _REJECT_SAMPLES.append(
                {
                    "reason": str(reason or "unknown")[:80],
                    "topic": str(topic or "")[:40],
                    "order_id": str(order_id or "")[:40],
                }
            )


def record_parsed_execution(*, source: str, duplicate: bool, ignored: bool) -> None:
    _inc("parsed_executions")
    if source == "fast":
        _inc("parsed_fast_executions")
    if duplicate:
        _inc("duplicate_executions")
    if ignored:
        _inc("ignored_executions")


def record_match_result(*, matched: bool, quarantine: bool, reason: str | None) -> None:
    if matched:
        _inc("matched_hlm_entries")
    else:
        _inc("unmatched_executions")
        if quarantine:
            _inc("quarantined_executions")
        if reason:
            _inc(f"unmatched_reason:{reason}")


def record_worker_wake(*, ws_hint: bool) -> None:
    _inc("worker_wake_events")
    if ws_hint:
        _inc("worker_wake_ws_hint")


def record_promotion(*, via: str) -> None:
    _inc("promotion_events")
    _inc(f"promotion_via:{via}")


def record_reconcile_deferred(reason: str) -> None:
    _inc("reconcile_deferred")
    _inc(f"reconcile_deferred:{reason}")


def snapshot() -> dict[str, Any]:
    with _lock:
        return {
            "counters": dict(_COUNTERS),
            "reject_samples": list(_REJECT_SAMPLES),
        }


def reset_for_tests() -> None:
    with _lock:
        _COUNTERS.clear()
        _REJECT_SAMPLES.clear()