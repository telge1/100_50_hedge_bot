"""Normalize trace port fires on canonical V2 normalize path."""

from __future__ import annotations

from hlm.positions.normalize_trace_port import reconcile_normalize_trace_port
from hlm.positions.reconcile_normalize import normalize_reconcile_positions_bundle


def test_normalize_trace_hook_invoked() -> None:
    calls: list[tuple[str, dict]] = []

    def _hook(*, symbol: str, raw_bundle: object, normalized: dict) -> None:
        calls.append((symbol, normalized))

    port = reconcile_normalize_trace_port()
    prev = port.trace_positions_normalize_step
    port.trace_positions_normalize_step = _hook
    try:
        normalize_reconcile_positions_bundle({"ok": False, "reason": "x"}, symbol="dogeusdt")
    finally:
        port.trace_positions_normalize_step = prev

    assert len(calls) == 1
    assert calls[0][0] == "DOGEUSDT"
    assert calls[0][1]["reason"] == "x"