"""Injectable read-only transport boundary (no writes, no live network in CI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class TransportEnvelope:
    """Raw exchange payload or error metadata from transport."""

    ok: bool
    payload: dict[str, Any] | list[Any] | None = None
    ret_code: int | None = None
    message: str | None = None
    http_status: int | None = None
    source: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class ReadonlyBybitRestTransport(Protocol):
    """Read-only methods only — implementations must not expose order writes."""

    def fetch_linear_instruments_info(self, symbol: str) -> TransportEnvelope:
        """Public ``/v5/market/instruments-info`` (category=linear)."""

    def fetch_linear_ticker_last_price(self, symbol: str) -> TransportEnvelope:
        """Public ``/v5/market/tickers`` last price."""

    def fetch_position_list(self, symbol: str) -> TransportEnvelope:
        """Private ``/v5/position/list`` — caller must gate auth before invoke."""

    def fetch_open_orders(self, symbol: str) -> TransportEnvelope:
        """Private open orders (regular + conditional pages) — auth gated by port."""

    def fetch_open_orders_page(self, scope_key: str) -> TransportEnvelope:
        """Private open-order page — ``scope_key`` from ``open_orders_page_key``."""

    def fetch_wallet_balance(self, account_type: str) -> TransportEnvelope:
        """Private ``/v5/account/wallet-balance`` — auth gated by port."""

    def fetch_order_history(self, scope_key: str) -> TransportEnvelope:
        """Private ``/v5/order/history`` — scope_key indexes fake transport map."""

    def fetch_execution_list(self, scope_key: str) -> TransportEnvelope:
        """Private ``/v5/execution/list`` — scope_key indexes fake transport map."""


@dataclass
class FakeBybitRestTransport:
    """Deterministic transport for unit tests."""

    instruments: dict[str, TransportEnvelope] = field(default_factory=dict)
    tickers: dict[str, TransportEnvelope] = field(default_factory=dict)
    positions: dict[str, TransportEnvelope] = field(default_factory=dict)
    open_orders: dict[str, TransportEnvelope] = field(default_factory=dict)
    open_orders_paged: dict[str, TransportEnvelope] = field(default_factory=dict)
    wallet: dict[str, TransportEnvelope] = field(default_factory=dict)
    order_history: dict[str, TransportEnvelope] = field(default_factory=dict)
    execution_list: dict[str, TransportEnvelope] = field(default_factory=dict)

    def fetch_linear_instruments_info(self, symbol: str) -> TransportEnvelope:
        sym = symbol.strip().upper()
        if sym not in self.instruments:
            return TransportEnvelope(ok=False, message="instrument_not_configured", source="fake_transport")
        return self.instruments[sym]

    def fetch_linear_ticker_last_price(self, symbol: str) -> TransportEnvelope:
        sym = symbol.strip().upper()
        if sym not in self.tickers:
            return TransportEnvelope(ok=False, message="ticker_not_configured", source="fake_transport")
        return self.tickers[sym]

    def fetch_position_list(self, symbol: str) -> TransportEnvelope:
        sym = symbol.strip().upper()
        if sym not in self.positions:
            return TransportEnvelope(ok=False, message="positions_not_configured", source="fake_transport")
        return self.positions[sym]

    def fetch_open_orders(self, symbol: str) -> TransportEnvelope:
        sym = symbol.strip().upper()
        if sym not in self.open_orders:
            return TransportEnvelope(ok=False, message="open_orders_not_configured", source="fake_transport")
        return self.open_orders[sym]

    def fetch_open_orders_page(self, scope_key: str) -> TransportEnvelope:
        key = scope_key.strip()
        if key not in self.open_orders_paged:
            return TransportEnvelope(ok=False, message="open_orders_page_not_configured", source="fake_transport")
        return self.open_orders_paged[key]

    def fetch_wallet_balance(self, account_type: str) -> TransportEnvelope:
        key = account_type.strip().upper() or "UNIFIED"
        if key not in self.wallet:
            return TransportEnvelope(ok=False, message="wallet_not_configured", source="fake_transport")
        return self.wallet[key]

    def fetch_order_history(self, scope_key: str) -> TransportEnvelope:
        key = scope_key.strip()
        if key not in self.order_history:
            return TransportEnvelope(ok=False, message="order_history_not_configured", source="fake_transport")
        return self.order_history[key]

    def fetch_execution_list(self, scope_key: str) -> TransportEnvelope:
        key = scope_key.strip()
        if key not in self.execution_list:
            return TransportEnvelope(ok=False, message="execution_list_not_configured", source="fake_transport")
        return self.execution_list[key]