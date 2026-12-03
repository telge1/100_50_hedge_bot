"""Read-only / mock exchange position snapshot for LIVE prepare-only."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import get_instrument_meta


@dataclass
class LiveExchangeSnapshot:
    """Positions + open orders for planning (mock or fixture)."""

    symbol: str
    data_source: str
    variant: str
    long_qty: Decimal
    short_qty: Decimal
    long_avg: Decimal | None
    short_avg: Decimal | None
    planned_q0: Decimal
    open_orders: list[dict[str, Any]]
    reserved_short_qty: Decimal = Decimal("0")
    reserved_long_qty: Decimal = Decimal("0")
    hedge_close_25_fill_confirmed: bool = False
    adopt_existing_long: bool = False
    mark_price: Decimal | None = None
    last_price: Decimal | None = None

    @property
    def effective_short_qty(self) -> Decimal:
        return max(Decimal("0"), self.short_qty - self.reserved_short_qty)

    def to_dict(self) -> dict[str, Any]:
        return {
            "data_source": self.data_source,
            "variant": self.variant,
            "symbol": self.symbol.upper(),
            "long_qty": format(self.long_qty, "f"),
            "short_qty": format(self.short_qty, "f"),
            "long_avg": format(self.long_avg, "f") if self.long_avg is not None else None,
            "short_avg": format(self.short_avg, "f") if self.short_avg is not None else None,
            "planned_q0": format(self.planned_q0, "f"),
            "open_orders_count": len(self.open_orders),
            "reserved_short_qty": format(self.reserved_short_qty, "f"),
            "hedge_close_25_fill_confirmed": self.hedge_close_25_fill_confirmed,
            "adopt_existing_long": self.adopt_existing_long,
        }


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    return Decimal(str(val))


def snapshot_from_dict(payload: dict[str, Any], *, symbol: str, planned_q0: Decimal) -> LiveExchangeSnapshot:
    return LiveExchangeSnapshot(
        symbol=symbol.upper(),
        data_source=str(payload.get("data_source") or "MOCK"),
        variant=str(payload.get("variant") or "A"),
        long_qty=_dec(payload.get("long_qty")),
        short_qty=_dec(payload.get("short_qty")),
        long_avg=_dec(payload.get("long_avg")) if payload.get("long_avg") is not None else None,
        short_avg=_dec(payload.get("short_avg")) if payload.get("short_avg") is not None else None,
        planned_q0=planned_q0,
        open_orders=list(payload.get("open_orders") or []),
        reserved_short_qty=_dec(payload.get("reserved_short_qty")),
        reserved_long_qty=_dec(payload.get("reserved_long_qty")),
        hedge_close_25_fill_confirmed=bool(payload.get("hedge_close_25_fill_confirmed")),
        adopt_existing_long=bool(payload.get("adopt_existing_long")),
        mark_price=_dec(payload.get("mark_price")) if payload.get("mark_price") is not None else None,
        last_price=_dec(payload.get("last_price")) if payload.get("last_price") is not None else None,
    )


def fixture_snapshot(
    *,
    symbol: str,
    planned_q0: Decimal,
    variant: str = "A",
    long_qty: Decimal | None = None,
    short_qty: Decimal | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    hedge_close_25_fill_confirmed: bool = False,
) -> LiveExchangeSnapshot:
    v = variant.upper()
    lq = Decimal("0") if long_qty is None else long_qty
    sq = Decimal("0") if short_qty is None else short_qty
    if v == "A" and long_qty is None:
        lq = Decimal("0")
    if v == "B" and long_qty is None:
        lq = planned_q0
    return LiveExchangeSnapshot(
        symbol=symbol.upper(),
        data_source="MOCK",
        variant=v,
        long_qty=lq,
        short_qty=sq,
        long_avg=None,
        short_avg=None,
        planned_q0=planned_q0,
        open_orders=list(open_orders or []),
        hedge_close_25_fill_confirmed=hedge_close_25_fill_confirmed,
    )


def qty_step(symbol: str) -> Decimal | None:
    meta = get_instrument_meta(symbol.upper(), allow_fetch=False)
    if not meta:
        return None
    try:
        return Decimal(str(meta.get("qty_step") or "0"))
    except Exception:
        return None