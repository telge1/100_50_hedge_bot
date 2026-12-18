"""Serialize ``AccountingFill`` for worker-compatible ledger JSON."""

from __future__ import annotations

from decimal import Decimal

from hlm.accounting import AccountingFill


def fill_from_worker_row(row: dict, *, hedge_setup_id: str, symbol: str) -> AccountingFill | None:
    try:
        fee_raw = row.get("fee")
        return AccountingFill(
            hedge_setup_id=hedge_setup_id,
            symbol=symbol,
            execution_id=str(row["execution_id"]),
            order_id=row.get("order_id"),
            order_link_id=row.get("order_link_id"),
            timestamp=str(row.get("timestamp") or ""),
            side=str(row.get("side") or ""),
            position_idx=int(row.get("positionIdx") or row.get("position_idx") or 0),
            action=str(row["action"]),
            qty=Decimal(str(row["qty"])),
            fill_price=Decimal(str(row["fill_price"])),
            fee=Decimal(str(fee_raw)) if fee_raw is not None else None,
            fee_currency=str(row.get("fee_currency") or "USDT"),
            data_source=str(row.get("data_source") or "WORKER"),
            funding_delta=Decimal(str(row.get("funding_delta") or "0")),
        )
    except (KeyError, TypeError, ValueError):
        return None


def fills_from_document_rows(doc_fills: list[dict], *, hedge_setup_id: str, symbol: str) -> list[AccountingFill]:
    out: list[AccountingFill] = []
    for row in doc_fills:
        f = fill_from_worker_row(row, hedge_setup_id=hedge_setup_id, symbol=symbol)
        if f is not None:
            out.append(f)
    return out