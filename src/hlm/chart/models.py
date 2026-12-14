"""Typed chart line contracts (no competing line store)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .constants import ChartLineKind


@dataclass(frozen=True, slots=True)
class ChartSessionScope:
    symbol: str
    live_setup_id: str
    trade_generation: int | str
    primary_side: str

    def normalized_symbol(self) -> str:
        return str(self.symbol or "").strip().upper()


@dataclass(frozen=True, slots=True)
class ChartLineIdentity:
    live_line_ref: str
    hedge_action: str
    kind: ChartLineKind | None = None
    sim_drawing_id: str | None = None


@dataclass(frozen=True, slots=True)
class ChartLinePrices:
    """Operator fields are authoritative; exchange fields are normalized projections."""

    trigger_price_raw: str | None = None
    trigger_price_exchange: str | None = None
    limit_price_exchange: str | None = None

    def operator_price_authority(self) -> str | None:
        return self.trigger_price_raw or self.limit_price_exchange


@dataclass(frozen=True, slots=True)
class ChartLineRecord:
    identity: ChartLineIdentity
    prices: ChartLinePrices
    trigger_direction: str | None = None
    preview_revision: int | None = None
    ownership: str | None = None
    exchange_status: str | None = None
    operator_editable: bool = True
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class OrderMapBinding:
    live_line_ref: str
    order_id: str
    hedge_action: str | None = None
    generation: int | None = None


@dataclass(frozen=True, slots=True)
class LineContractSpec:
    kind: ChartLineKind
    hedge_action: str
    trigger_direction: str
    operator_editable: bool
    price_authority: str


@dataclass(frozen=True, slots=True)
class ChartLineFoundationOutcome:
    scope: ChartSessionScope
    preview_revision: int | None
    lines: tuple[ChartLineRecord, ...]
    order_bindings: tuple[OrderMapBinding, ...]
    blockers: tuple[str, ...] = ()
    revision_rejected: bool = False