"""Structured observability event models (stdlib only)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Mapping

from .components import ComponentId


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


@dataclass(frozen=True, slots=True)
class ObservabilityContext:
    """Correlation fields propagated across component boundaries (no fabrication)."""

    correlation_id: str | None = None
    event_id: str | None = None
    symbol: str | None = None
    live_setup_id: str | None = None
    trade_generation: int | None = None
    lifecycle_state_prev: str | None = None
    lifecycle_state_next: str | None = None
    exchange_order_id: str | None = None
    execution_id: str | None = None

    def merged(self, **updates: Any) -> ObservabilityContext:
        allowed = {f.name for f in ObservabilityContext.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        filtered = {k: v for k, v in updates.items() if k in allowed}
        return replace(self, **filtered)


@dataclass(frozen=True, slots=True)
class StructuredLogEvent:
    """Single structured diagnostic record."""

    component: ComponentId
    level: str
    event_name: str
    message: str
    timestamp_utc: str = field(default_factory=utc_now_iso)
    context: ObservabilityContext = field(default_factory=ObservabilityContext)
    inputs: Mapping[str, Any] | None = None
    result: Mapping[str, Any] | None = None
    decision: str | None = None
    rejection_reason: str | None = None
    duration_ms: float | None = None
    extra: Mapping[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "timestamp_utc": self.timestamp_utc,
            "component": self.component.value,
            "level": self.level,
            "event_name": self.event_name,
            "message": self.message,
        }
        ctx = {
            "correlation_id": self.context.correlation_id,
            "event_id": self.context.event_id,
            "symbol": self.context.symbol,
            "live_setup_id": self.context.live_setup_id,
            "trade_generation": self.context.trade_generation,
            "lifecycle_state_prev": self.context.lifecycle_state_prev,
            "lifecycle_state_next": self.context.lifecycle_state_next,
            "exchange_order_id": self.context.exchange_order_id,
            "execution_id": self.context.execution_id,
        }
        payload["context"] = {k: v for k, v in ctx.items() if v is not None}
        if self.inputs is not None:
            payload["inputs"] = dict(self.inputs)
        if self.result is not None:
            payload["result"] = dict(self.result)
        if self.decision is not None:
            payload["decision"] = self.decision
        if self.rejection_reason is not None:
            payload["rejection_reason"] = self.rejection_reason
        if self.duration_ms is not None:
            payload["duration_ms"] = self.duration_ms
        if self.extra:
            payload["extra"] = dict(self.extra)
        return payload