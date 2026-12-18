"""Typed inputs and outputs for combined dynamic break-even (P5A accounting convention)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from hlm.core.fee_policy import CONSERVATIVE_TAKER_FEE_RATE

DEFAULT_FEE_CLOSE = CONSERVATIVE_TAKER_FEE_RATE


@dataclass(frozen=True, slots=True)
class BreakEvenAccountingInput:
    """Fill-driven accounting fields used for combined BE (no I/O)."""

    accounting_status: str
    long_qty: Decimal
    long_avg: Decimal | None
    short_qty: Decimal
    short_avg: Decimal | None
    realized_gross_pnl: Decimal
    fees_paid: Decimal
    funding_net: Decimal
    ledger_revision: str


@dataclass(frozen=True)
class CombinedBreakEvenResult:
    price: Decimal | None
    calculation_status: str
    accounting_status: str
    calculation_revision: str
    calculated_at: str
    fees_paid: Decimal | None
    fees_exit_at_be: Decimal | None
    realized_gross_pnl: Decimal | None
    funding_net: Decimal | None
    net_pnl_at_be: Decimal | None
    net_pnl_at_mark: Decimal | None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "price": format(self.price, "f") if self.price is not None else None,
            "calculation_status": self.calculation_status,
            "accounting_status": self.accounting_status,
            "calculation_revision": self.calculation_revision,
            "calculated_at": self.calculated_at,
            "fees_paid": format(self.fees_paid, "f") if self.fees_paid is not None else None,
            "fees_exit_at_be": format(self.fees_exit_at_be, "f") if self.fees_exit_at_be is not None else None,
            "realized_gross_pnl": (
                format(self.realized_gross_pnl, "f") if self.realized_gross_pnl is not None else None
            ),
            "funding_net": format(self.funding_net, "f") if self.funding_net is not None else None,
            "net_pnl_at_be": format(self.net_pnl_at_be, "f") if self.net_pnl_at_be is not None else None,
            "net_pnl_at_mark": format(self.net_pnl_at_mark, "f") if self.net_pnl_at_mark is not None else None,
            "reason": self.reason,
        }


# Legacy alias retained for chart/runtime JSON contracts.
HlmCombinedBeResult = CombinedBreakEvenResult