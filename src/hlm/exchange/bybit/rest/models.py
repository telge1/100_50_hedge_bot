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
    INCOMPLETE_PAGINATION = "incomplete_pagination"
    INCOMPLETE_DATA = "incomplete_data"
    DATA_CONFLICT = "data_conflict"


class PaginationTerminationReason(str, Enum):
    """Why cursor pagination stopped (not necessarily complete)."""

    COMPLETE = "complete"
    NO_MORE_PAGES = "no_more_pages"
    MAX_PAGES_REACHED = "max_pages_reached"
    REPEATED_CURSOR = "repeated_cursor"
    MALFORMED_CURSOR = "malformed_cursor"
    PAGE_FETCH_FAILED = "page_fetch_failed"
    PAGE_INVALID = "page_invalid"
    MID_PAGINATION_EXCHANGE_ERROR = "mid_pagination_exchange_error"


class MonetaryFieldState(str, Enum):
    """Explicit presence semantics — no silent zero substitution."""

    PRESENT = "present"
    CONFIRMED_ZERO = "confirmed_zero"
    MISSING = "missing"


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
class OpenOrderSnapshot:
    order_id: str
    order_link_id: str
    symbol: str
    side: str
    position_idx: int
    order_status: str
    order_type: str
    price: Any | None
    trigger_price: str
    qty: str
    cum_exec_qty: str
    leaves_qty: str
    updated_time: Any | None
    create_time: Any | None
    reduce_only: bool
    stop_order_type: str
    trigger_direction: int | None = None

    @classmethod
    def from_legacy_dict(cls, row: dict[str, Any]) -> OpenOrderSnapshot | None:
        if not isinstance(row, dict):
            return None
        trig = row.get("triggerDirection")
        try:
            trigger_direction = None if trig in (None, "") else int(trig)
        except (TypeError, ValueError):
            trigger_direction = None
        return cls(
            order_id=str(row.get("orderId") or ""),
            order_link_id=str(row.get("orderLinkId") or ""),
            symbol=str(row.get("symbol") or "").upper(),
            side=str(row.get("side") or ""),
            position_idx=int(row.get("positionIdx") or 0),
            order_status=str(row.get("orderStatus") or ""),
            order_type=str(row.get("orderType") or ""),
            price=row.get("price"),
            trigger_price=str(row.get("triggerPrice") or ""),
            qty=str(row.get("qty") or ""),
            cum_exec_qty=str(row.get("cumExecQty") or ""),
            leaves_qty=str(row.get("leavesQty") or ""),
            updated_time=row.get("updatedTime"),
            create_time=row.get("createTime"),
            reduce_only=bool(row.get("reduceOnly")),
            stop_order_type=str(row.get("stopOrderType") or ""),
            trigger_direction=trigger_direction,
        )

    def to_legacy_dict(self) -> dict[str, Any]:
        row: dict[str, Any] = {
            "orderId": self.order_id,
            "orderLinkId": self.order_link_id,
            "symbol": self.symbol,
            "side": self.side,
            "positionIdx": self.position_idx,
            "orderStatus": self.order_status,
            "orderType": self.order_type,
            "price": self.price,
            "triggerPrice": self.trigger_price,
            "qty": self.qty,
            "cumExecQty": self.cum_exec_qty,
            "leavesQty": self.leaves_qty,
            "updatedTime": self.updated_time,
            "createTime": self.create_time,
            "reduceOnly": self.reduce_only,
            "stopOrderType": self.stop_order_type,
        }
        if self.trigger_direction is not None:
            row["triggerDirection"] = self.trigger_direction
        return row


@dataclass(frozen=True, slots=True)
class OpenOrdersQueryScope:
    """Open-order read scope — each filter is independent; omitting StopOrder does not prove absence."""

    symbol: str
    order_filters: tuple[str, ...] = ("Order", "StopOrder")


@dataclass(frozen=True, slots=True)
class PaginatedReadStats:
    page_count: int = 0
    raw_row_count: int = 0
    normalized_row_count: int = 0
    invalid_record_count: int = 0
    duplicate_suppressed: int = 0
    execution_conflict_count: int = 0
    pagination_complete: bool = False
    termination_reason: PaginationTerminationReason | None = None
    filters_queried: tuple[str, ...] = ()
    filters_complete: tuple[str, ...] = ()
    request_started_monotonic: float | None = None
    request_completed_monotonic: float | None = None


@dataclass(frozen=True, slots=True)
class OpenOrdersReadResult:
    outcome: ExchangeReadOutcome
    symbol: str
    orders: tuple[OpenOrderSnapshot, ...] = ()
    ret_code: int | None = None
    message: str | None = None
    fetched_at_monotonic: float | None = None
    source: str | None = None
    snapshot_complete: bool = False
    pagination_complete: bool = False
    scope: OpenOrdersQueryScope | None = None
    stats: PaginatedReadStats | None = None

    @property
    def ok(self) -> bool:
        return self.outcome == ExchangeReadOutcome.SUCCESS and self.snapshot_complete

    @property
    def confirmed_empty(self) -> bool:
        return self.ok and not self.orders

    def to_legacy_dict(self) -> dict[str, Any]:
        if not self.ok:
            return {
                "ok": False,
                "symbol": self.symbol,
                "orders": [],
                "order_writes_disabled": True,
                "reason": self.message or self.outcome.value,
            }
        return {
            "ok": True,
            "symbol": self.symbol,
            "orders": [o.to_legacy_dict() for o in self.orders],
            "order_writes_disabled": True,
        }


@dataclass(frozen=True, slots=True)
class MonetaryAmount:
    value: Decimal | None
    state: MonetaryFieldState

    @property
    def is_missing(self) -> bool:
        return self.state == MonetaryFieldState.MISSING


@dataclass(frozen=True, slots=True)
class CoinWalletSnapshot:
    coin: str
    equity: MonetaryAmount
    wallet_balance: MonetaryAmount
    available_balance: MonetaryAmount
    available_to_withdraw: MonetaryAmount
    used_margin: MonetaryAmount


@dataclass(frozen=True, slots=True)
class AccountWalletSnapshot:
    account_type: str
    total_equity: MonetaryAmount
    total_wallet_balance: MonetaryAmount
    total_margin_balance: MonetaryAmount
    total_available_balance: MonetaryAmount
    coins: tuple[CoinWalletSnapshot, ...] = ()


@dataclass(frozen=True, slots=True)
class WalletReadResult:
    outcome: ExchangeReadOutcome
    account_type: str
    accounts: tuple[AccountWalletSnapshot, ...] = ()
    ret_code: int | None = None
    message: str | None = None
    fetched_at_monotonic: float | None = None
    source: str | None = None
    snapshot_complete: bool = False
    raw_result: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return self.outcome == ExchangeReadOutcome.SUCCESS and self.snapshot_complete

    @property
    def primary_account(self) -> AccountWalletSnapshot | None:
        return self.accounts[0] if self.accounts else None

    def to_legacy_dict(self) -> dict[str, Any]:
        if not self.ok and self.outcome != ExchangeReadOutcome.SUCCESS:
            return {
                "ok": False,
                "retCode": self.ret_code if self.ret_code is not None else -1,
                "retMsg": self.message or self.outcome.value,
                "result": {},
                "order_writes_disabled": True,
            }
        result = dict(self.raw_result) if self.raw_result is not None else {"list": []}
        return {
            "ok": True,
            "result": result,
            "order_writes_disabled": True,
        }


@dataclass(frozen=True, slots=True)
class HistoryQueryScope:
    """Bounded private history query (no trading side effects)."""

    symbol: str
    order_id: str | None = None
    order_link_id: str | None = None
    limit: int = 10
    start_time_ms: int | None = None
    end_time_ms: int | None = None
    cursor: str | None = None


@dataclass(frozen=True, slots=True)
class HistoricalOrderSnapshot:
    symbol: str
    order_id: str
    order_link_id: str
    side: str
    position_idx: int
    order_status: str
    order_type: str
    qty: str
    cum_exec_qty: str
    leaves_qty: str
    avg_price: str | None
    created_time_ms: Any | None
    updated_time_ms: Any | None
    raw: dict[str, Any]

    def to_legacy_row(self) -> dict[str, Any]:
        return dict(self.raw)


@dataclass(frozen=True, slots=True)
class OrderHistoryReadResult:
    outcome: ExchangeReadOutcome
    symbol: str
    scope: HistoryQueryScope
    orders: tuple[HistoricalOrderSnapshot, ...] = ()
    ret_code: int | None = None
    message: str | None = None
    fetched_at_monotonic: float | None = None
    snapshot_complete: bool = False
    next_page_cursor: str | None = None
    raw_orders: tuple[dict[str, Any], ...] = ()
    stats: PaginatedReadStats | None = None
    invalid_record_count: int = 0

    @property
    def ok(self) -> bool:
        return self.outcome == ExchangeReadOutcome.SUCCESS and self.snapshot_complete

    @property
    def confirmed_empty_in_scope(self) -> bool:
        return self.ok and not self.orders

    def to_legacy_dict(self) -> dict[str, Any]:
        sym = self.symbol.strip().upper()
        if not self.ok:
            return {
                "ok": False,
                "symbol": sym,
                "orders": [],
                "order_writes_disabled": True,
                "reason": self.message or self.outcome.value,
                "retCode": self.ret_code,
                "retMsg": self.message,
            }
        rows = list(self.raw_orders) if self.raw_orders else [o.to_legacy_row() for o in self.orders]
        return {"ok": True, "symbol": sym, "orders": rows, "order_writes_disabled": True}


@dataclass(frozen=True, slots=True)
class ExecutionSnapshot:
    symbol: str
    order_id: str
    order_link_id: str
    execution_id: str
    side: str
    position_idx: int | None
    exec_price: Decimal | None
    exec_qty: Decimal | None
    exec_value: Decimal | None
    exec_fee: Decimal | None
    fee_currency: str | None
    exec_time_ms: Any | None
    exec_type: str | None
    is_maker: bool | None
    order_status: str | None
    cum_exec_qty: Decimal | None
    raw: dict[str, Any]

    def to_legacy_row(self) -> dict[str, Any]:
        return dict(self.raw)


@dataclass(frozen=True, slots=True)
class ExecutionHistoryReadResult:
    outcome: ExchangeReadOutcome
    symbol: str
    scope: HistoryQueryScope
    executions: tuple[ExecutionSnapshot, ...] = ()
    ret_code: int | None = None
    message: str | None = None
    fetched_at_monotonic: float | None = None
    snapshot_complete: bool = False
    next_page_cursor: str | None = None
    duplicate_suppressed: int = 0
    raw_row_count: int = 0
    stats: PaginatedReadStats | None = None
    invalid_record_count: int = 0
    execution_conflict_count: int = 0

    @property
    def ok(self) -> bool:
        return self.outcome == ExchangeReadOutcome.SUCCESS and self.snapshot_complete

    @property
    def confirmed_empty_in_scope(self) -> bool:
        return self.ok and not self.executions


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