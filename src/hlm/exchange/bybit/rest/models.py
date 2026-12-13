"""Typed contracts for read-only Bybit REST snapshot reads."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any


class PrivateAuthOutcome(str, Enum):
    AUTHENTICATED = "authenticated"
    BLOCKED = "blocked"
    MISSING_CREDENTIALS = "missing_credentials"
    AUTH_FAILURE = "auth_failure"


class ExchangeReadOutcome(str, Enum):
    SUCCESS = "success"
    UNAVAILABLE = "unavailable"
    EXCHANGE_ERROR = "exchange_error"
    INVALID_PAYLOAD = "invalid_payload"
    AUTH_BLOCKED = "auth_blocked"


@dataclass(frozen=True, slots=True)
class PrivateReadAuthStatus:
    outcome: PrivateAuthOutcome
    private_read_enabled: bool
    order_execution_disabled: bool = True
    reason: str | None = None

    @property
    def allows_private_read(self) -> bool:
        return self.outcome == PrivateAuthOutcome.AUTHENTICATED and self.private_read_enabled


@dataclass(frozen=True, slots=True)
class InstrumentMeta:
    symbol: str
    price_scale: int
    tick_size: str
    min_price: str
    max_price: str
    qty_step: str
    min_order_qty: str
    min_notional_value: str
    source: str

    def to_legacy_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "price_scale": self.price_scale,
            "tick_size": self.tick_size,
            "min_price": self.min_price,
            "max_price": self.max_price,
            "qty_step": self.qty_step,
            "min_order_qty": self.min_order_qty,
            "min_notional_value": self.min_notional_value,
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class PositionLegSnapshot:
    symbol: str
    position_idx: int
    side: str
    size: str
    avg_price: str
    mark_price: str
    liq_price: str
    position_status: str
    is_reduce_only: bool
    leverage: str
    seq: Any | None = None

    def to_legacy_row(self) -> dict[str, Any]:
        row: dict[str, Any] = {
            "symbol": self.symbol,
            "positionIdx": self.position_idx,
            "side": self.side,
            "size": self.size,
            "avgPrice": self.avg_price,
            "markPrice": self.mark_price,
            "liqPrice": self.liq_price,
            "positionStatus": self.position_status,
            "isReduceOnly": self.is_reduce_only,
            "leverage": self.leverage,
        }
        if self.seq is not None:
            row["seq"] = self.seq
        return row


@dataclass(frozen=True, slots=True)
class InstrumentReadResult:
    outcome: ExchangeReadOutcome
    meta: InstrumentMeta | None = None
    ret_code: int | None = None
    message: str | None = None
    fetched_at_monotonic: float | None = None
    source: str | None = None

    @property
    def ok(self) -> bool:
        return self.outcome == ExchangeReadOutcome.SUCCESS and self.meta is not None


@dataclass(frozen=True, slots=True)
class PositionsReadResult:
    outcome: ExchangeReadOutcome
    symbol: str
    long_legs: tuple[PositionLegSnapshot, ...] = ()
    short_legs: tuple[PositionLegSnapshot, ...] = ()
    ret_code: int | None = None
    message: str | None = None
    fetched_at_monotonic: float | None = None
    source: str | None = None
    transport_status: str | None = None
    data_validity: str | None = None

    @property
    def ok(self) -> bool:
        return self.outcome == ExchangeReadOutcome.SUCCESS

    @property
    def confirmed_flat(self) -> bool:
        return self.ok and not self.long_legs and not self.short_legs

    def to_legacy_positions_dict(self) -> dict[str, Any]:
        if not self.ok:
            return {
                "ok": False,
                "symbol": self.symbol,
                "long": [],
                "short": [],
                "source": self.source or "v2_rest_port",
                "order_writes_disabled": True,
                "reason": self.message or self.outcome.value,
            }
        return {
            "ok": True,
            "symbol": self.symbol,
            "long": [leg.to_legacy_row() for leg in self.long_legs],
            "short": [leg.to_legacy_row() for leg in self.short_legs],
            "source": self.source or "bybit_position_list",
            "order_writes_disabled": True,
        }


@dataclass(frozen=True, slots=True)
class ReadonlyExchangeSnapshot:
    """Instrument + positions bundle (subset of legacy exchange bundle)."""

    symbol: str
    instrument: InstrumentReadResult
    positions: PositionsReadResult
    reference_price: Decimal | None = None
    read_error: str | None = None
    fetched_at_monotonic: float | None = None

    @property
    def positions_available(self) -> bool:
        return self.positions.ok

    @property
    def instrument_available(self) -> bool:
        return self.instrument.ok