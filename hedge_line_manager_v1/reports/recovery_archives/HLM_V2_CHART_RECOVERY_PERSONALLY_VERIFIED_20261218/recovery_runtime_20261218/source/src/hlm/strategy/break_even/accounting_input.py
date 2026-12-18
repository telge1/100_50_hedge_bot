"""Map fill-driven accounting snapshots to calculator input (no accounting import)."""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol

from .models import BreakEvenAccountingInput


class AccountingSnapshotLike(Protocol):
    accounting_status: str
    long_qty: Decimal
    long_avg: Decimal | None
    short_qty: Decimal
    short_avg: Decimal | None
    realized_gross_pnl: Decimal
    fees_paid: Decimal
    funding_net: Decimal
    ledger_revision: str


def break_even_input_from_accounting(state: AccountingSnapshotLike) -> BreakEvenAccountingInput:
    return BreakEvenAccountingInput(
        accounting_status=state.accounting_status,
        long_qty=state.long_qty,
        long_avg=state.long_avg,
        short_qty=state.short_qty,
        short_avg=state.short_avg,
        realized_gross_pnl=state.realized_gross_pnl,
        fees_paid=state.fees_paid,
        funding_net=state.funding_net,
        ledger_revision=state.ledger_revision,
    )