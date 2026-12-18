"""Typed accounting fill and ledger state (no persistence I/O)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .constants import ZERO


@dataclass(frozen=True)
class AccountingFill:
    """One exchange execution applied to the setup ledger."""

    hedge_setup_id: str
    symbol: str
    execution_id: str
    order_id: str | None
    order_link_id: str | None
    timestamp: str
    side: str
    position_idx: int
    action: str
    qty: Decimal
    fill_price: Decimal
    fee: Decimal | None
    fee_currency: str
    data_source: str
    funding_delta: Decimal = field(default_factory=lambda: ZERO)

    @property
    def fee_monetary_known(self) -> bool:
        return self.fee is not None

    @property
    def exchange_reported_fee(self) -> Decimal | None:
        """Exchange ``execFee`` preserved for reconciliation; not summed into ``fees_paid``."""
        return self.fee

    def to_dict(self) -> dict[str, Any]:
        return {
            "hedge_setup_id": self.hedge_setup_id,
            "symbol": self.symbol,
            "execution_id": self.execution_id,
            "order_id": self.order_id,
            "order_link_id": self.order_link_id,
            "timestamp": self.timestamp,
            "side": self.side,
            "positionIdx": self.position_idx,
            "action": self.action,
            "qty": format(self.qty, "f"),
            "fill_price": format(self.fill_price, "f"),
            "fee": format(self.fee, "f") if self.fee is not None else None,
            "fee_currency": self.fee_currency,
            "data_source": self.data_source,
            "funding_delta": format(self.funding_delta, "f"),
        }


@dataclass
class AccountingState:
    hedge_setup_id: str
    symbol: str
    original_main_position_qty: Decimal | None
    long_qty: Decimal
    long_avg: Decimal | None
    short_qty: Decimal
    short_avg: Decimal | None
    realized_gross_pnl: Decimal
    fees_paid: Decimal
    funding_net: Decimal
    fill_count: int
    ledger_revision: str
    data_source: str
    accounting_status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "hedge_setup_id": self.hedge_setup_id,
            "symbol": self.symbol,
            "original_main_position_qty": (
                format(self.original_main_position_qty, "f")
                if self.original_main_position_qty is not None
                else None
            ),
            "long_qty": format(self.long_qty, "f"),
            "long_avg": format(self.long_avg, "f") if self.long_avg is not None else None,
            "short_qty": format(self.short_qty, "f"),
            "short_avg": format(self.short_avg, "f") if self.short_avg is not None else None,
            "realized_gross_pnl": format(self.realized_gross_pnl, "f"),
            "fees_paid": format(self.fees_paid, "f"),
            "funding_net": format(self.funding_net, "f"),
            "fill_count": self.fill_count,
            "ledger_revision": self.ledger_revision,
            "data_source": self.data_source,
            "accounting_status": self.accounting_status,
        }