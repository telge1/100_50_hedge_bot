"""Central chart line write commands (single authoritative mutation vocabulary)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping

from .exchange_projection import ChartPricePrecision
from .models import ChartSessionScope


class ChartLineWriteKind(str, Enum):
    CREATE_LINE = "create_line"
    UPDATE_OPERATOR_PRICE = "update_operator_price"
    UPDATE_CALCULATED_LINE = "update_calculated_line"
    REMOVE_LINE = "remove_line"
    BIND_CONFIRMED_ORDER = "bind_confirmed_order"
    UPDATE_LIFECYCLE_PROJECTION = "update_lifecycle_projection"


@dataclass(frozen=True, slots=True)
class ChartLineWriteCommand:
    kind: ChartLineWriteKind
    scope: ChartSessionScope
    expected_preview_revision: int | None = None
    live_line_ref: str | None = None
    hedge_action: str | None = None
    trigger_direction: str | None = None
    operator_trigger_raw: str | None = None
    sim_drawing_id: str | None = None
    ownership: str | None = None
    precision: ChartPricePrecision | None = None
    calculated_trigger_raw: str | None = None
    calculated_trigger_exchange: str | None = None
    close_rest_signed_offset_pct: str | None = None
    hedge_executed_price: str | None = None
    order_id: str | None = None
    order_link_id: str | None = None
    generation: int | None = None
    lifecycle_patch: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    internal_projection: bool = False


@dataclass(frozen=True, slots=True)
class ChartLineWriteOutcome:
    ok: bool
    blockers: tuple[str, ...] = ()
    preview_revision: int | None = None
    live_line_ref: str | None = None
    command_kind: ChartLineWriteKind | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
    requires_exchange_cancel: bool = False
    bound_order_id: str | None = None