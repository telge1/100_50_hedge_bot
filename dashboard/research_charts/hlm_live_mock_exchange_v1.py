"""Isolated mock exchange spy — records attempted writes (must stay 0 in P3)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .hlm_live_gate_v1 import assert_live_execution_locked


@dataclass
class MockExchangeSpy:
    writes: list[dict[str, Any]] = field(default_factory=list)
    cancels: list[dict[str, Any]] = field(default_factory=list)

    def record_create(self, payload: dict[str, Any]) -> None:
        assert_live_execution_locked()
        self.writes.append({"op": "create", "payload": dict(payload)})

    def record_cancel(self, order_id: str) -> None:
        assert_live_execution_locked()
        self.cancels.append({"op": "cancel", "order_id": order_id})


def assert_exchange_writes_zero(spy: MockExchangeSpy) -> None:
    assert len(spy.writes) == 0, spy.writes
    assert len(spy.cancels) == 0, spy.cancels