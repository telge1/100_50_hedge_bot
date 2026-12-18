"""Fake exchange order ledger for harness lifecycle tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class HarnessExchangeOrderBook:
    orders: dict[str, dict[str, Any]] = field(default_factory=dict)

    def upsert(
        self,
        order_id: str,
        *,
        qty: str | None = None,
        trigger_price: str | None = None,
        order_link_id: str | None = None,
        live_line_ref: str | None = None,
    ) -> None:
        row = dict(self.orders.get(order_id) or {})
        row["order_id"] = order_id
        if qty is not None:
            row["qty"] = qty
        if trigger_price is not None:
            row["trigger_price"] = trigger_price
        if order_link_id is not None:
            row["order_link_id"] = order_link_id
        if live_line_ref is not None:
            row["live_line_ref"] = live_line_ref
        self.orders[order_id] = row

    def apply_amend(
        self,
        order_id: str,
        *,
        qty: str | None = None,
        trigger_price: str | None = None,
    ) -> None:
        row = dict(self.orders.get(order_id) or {"order_id": order_id})
        if qty is not None:
            row["qty"] = qty
        if trigger_price is not None:
            row["trigger_price"] = trigger_price
        self.orders[order_id] = row

    def get(self, order_id: str) -> dict[str, Any] | None:
        return self.orders.get(order_id)