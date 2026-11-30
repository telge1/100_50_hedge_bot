"""Dry-run position TP/SL book (trading-stop shape, no network)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

LegKind = Literal["long_tp", "short_sl"]


@dataclass
class DryExitOrder:
    order_id: str
    symbol: str
    leg: LegKind
    position_idx: int
    trigger_price: float
    qty: float
    reduce_only: bool = True
    status: str = "OPEN"
    last_message: str = ""
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "leg": self.leg,
            "position_idx": self.position_idx,
            "trigger_price": self.trigger_price,
            "qty": self.qty,
            "reduce_only": self.reduce_only,
            "status": self.status,
            "last_message": self.last_message,
            "updated_at": self.updated_at,
        }


class HlmExitOrderDryBook:
    """In-memory reduce-only exit orders (canonical dry pattern, HLM-specific legs)."""

    def __init__(self) -> None:
        self._by_id: dict[str, DryExitOrder] = {}
        self._by_leg: dict[tuple[str, str, LegKind], str] = {}

    def _leg_key(self, symbol: str, setup_id: str, leg: LegKind) -> tuple[str, str, LegKind]:
        return (symbol.upper(), setup_id, leg)

    def get_leg(self, symbol: str, setup_id: str, leg: LegKind) -> DryExitOrder | None:
        oid = self._by_leg.get(self._leg_key(symbol, setup_id, leg))
        if not oid:
            return None
        return self._by_id.get(oid)

    def place_or_replace(
        self,
        *,
        symbol: str,
        setup_id: str,
        leg: LegKind,
        position_idx: int,
        trigger_price: float,
        qty: float,
    ) -> dict[str, Any]:
        if qty <= 0:
            return {"ok": False, "error": "qty_zero", "leg": leg}
        if trigger_price <= 0:
            return {"ok": False, "error": "invalid_trigger", "leg": leg}
        existing = self.get_leg(symbol, setup_id, leg)
        if existing and existing.status == "OPEN":
            existing.trigger_price = float(trigger_price)
            existing.qty = float(qty)
            existing.updated_at = time.time()
            existing.last_message = "amend_confirmed"
            return {
                "ok": True,
                "action": "AMEND",
                "order_id": existing.order_id,
                "confirmed_price": existing.trigger_price,
                "order": existing.to_dict(),
            }
        if existing:
            del self._by_id[existing.order_id]
            self._by_leg.pop(self._leg_key(symbol, setup_id, leg), None)
        oid = f"dry-hlm-{uuid.uuid4().hex[:14]}"
        order = DryExitOrder(
            order_id=oid,
            symbol=symbol.upper(),
            leg=leg,
            position_idx=position_idx,
            trigger_price=float(trigger_price),
            qty=float(qty),
        )
        order.last_message = "create_confirmed"
        self._by_id[oid] = order
        self._by_leg[self._leg_key(symbol, setup_id, leg)] = oid
        return {
            "ok": True,
            "action": "CREATE",
            "order_id": oid,
            "confirmed_price": order.trigger_price,
            "order": order.to_dict(),
        }

    def cancel_leg(self, symbol: str, setup_id: str, leg: LegKind) -> dict[str, Any]:
        existing = self.get_leg(symbol, setup_id, leg)
        if not existing:
            return {"ok": True, "action": "NOOP", "leg": leg}
        existing.status = "CANCELLED"
        existing.last_message = "cancel_confirmed"
        existing.updated_at = time.time()
        del self._by_id[existing.order_id]
        self._by_leg.pop(self._leg_key(symbol, setup_id, leg), None)
        return {"ok": True, "action": "CANCEL", "order_id": existing.order_id, "leg": leg}


_GLOBAL_BOOK = HlmExitOrderDryBook()


def dry_book() -> HlmExitOrderDryBook:
    return _GLOBAL_BOOK


def reset_dry_book_for_tests() -> None:
    global _GLOBAL_BOOK
    _GLOBAL_BOOK = HlmExitOrderDryBook()