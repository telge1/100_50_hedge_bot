"""HLM position snapshot — Bybit-compatible leg fields (no exchange I/O)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

DATA_SOURCE_SIMULATION = "SIMULATION"
DATA_SOURCE_EXCHANGE = "EXCHANGE"

BIAS_LONG = "long"
BIAS_SHORT = "short"
BIAS_NEUTRAL = "neutral"

SNAPSHOT_ACTIVE = "active"
SNAPSHOT_INACTIVE = "inactive"
SNAPSHOT_MISSING = "missing"
SNAPSHOT_STALE = "stale"

_SIDE_LONG = "Buy"
_SIDE_SHORT = "Sell"
_IDX_LONG = 1
_IDX_SHORT = 2

_D0 = Decimal("0")
_D6 = Decimal("0.000001")


def _dec(x: Any) -> Decimal | None:
    if x is None or x == "":
        return None
    try:
        return Decimal(str(x))
    except Exception:
        return None


def _f(x: Decimal | None) -> float | None:
    if x is None:
        return None
    return float(x)


def _int(x: Any) -> int | None:
    try:
        if x is None or x == "":
            return None
        return int(x)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class HlmPositionLeg:
    symbol: str
    side: str
    position_idx: int
    size: Decimal
    avg_price: Decimal
    unrealised_pnl: Decimal | None = None
    position_value: Decimal | None = None
    take_profit: Decimal | None = None
    stop_loss: Decimal | None = None
    updated_time: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "side": self.side,
            "positionIdx": self.position_idx,
            "size": format(self.size, "f"),
            "avgPrice": format(self.avg_price, "f"),
            "unrealisedPnl": format(self.unrealised_pnl, "f") if self.unrealised_pnl is not None else None,
            "positionValue": format(self.position_value, "f") if self.position_value is not None else None,
            "takeProfit": format(self.take_profit, "f") if self.take_profit is not None else None,
            "stopLoss": format(self.stop_loss, "f") if self.stop_loss is not None else None,
            "updatedTime": self.updated_time,
        }


def parse_bybit_position_row(symbol: str, row: dict[str, Any]) -> HlmPositionLeg | None:
    """Map Bybit v5 position list row (or CCXT info) to HlmPositionLeg."""
    info = row.get("info") if isinstance(row.get("info"), dict) else row
    if not isinstance(info, dict):
        return None
    sym = str(info.get("symbol") or symbol or "").strip().upper()
    size = _dec(info.get("size"))
    if size is None or size <= 0:
        return None
    pos_idx = _int(info.get("positionIdx")) or 0
    side_raw = str(info.get("side") or "").strip()
    if side_raw.lower() == "buy" or pos_idx == _IDX_LONG:
        side = _SIDE_LONG
        position_idx = _IDX_LONG
    elif side_raw.lower() == "sell" or pos_idx == _IDX_SHORT:
        side = _SIDE_SHORT
        position_idx = _IDX_SHORT
    else:
        side = side_raw or _SIDE_LONG
        position_idx = pos_idx or _IDX_LONG
    avg = _dec(info.get("avgPrice") or info.get("entryPrice"))
    if avg is None:
        return None
    mark_hint = _dec(info.get("markPrice"))
    pos_val = _dec(info.get("positionValue"))
    if pos_val is None and mark_hint is not None:
        pos_val = (size * mark_hint).quantize(_D6)
    return HlmPositionLeg(
        symbol=sym,
        side=side,
        position_idx=position_idx,
        size=size,
        avg_price=avg,
        unrealised_pnl=_dec(info.get("unrealisedPnl")),
        position_value=pos_val,
        take_profit=_dec(info.get("takeProfit")),
        stop_loss=_dec(info.get("stopLoss")),
        updated_time=_int(info.get("updatedTime")),
    )


def compute_unrealised_long_pnl(*, size: Decimal, avg_price: Decimal, mark_price: Decimal) -> Decimal:
    return (size * (mark_price - avg_price)).quantize(_D6)


def compute_unrealised_short_pnl(*, size: Decimal, avg_price: Decimal, mark_price: Decimal) -> Decimal:
    return (size * (avg_price - mark_price)).quantize(_D6)


def compute_hedge_ratio_pct(*, short_size: Decimal, original_main_qty: Decimal) -> Decimal | None:
    if original_main_qty is None or original_main_qty <= 0:
        return None
    if short_size is None or short_size < 0:
        return None
    return ((short_size / original_main_qty) * Decimal("100")).quantize(_D6)


@dataclass(frozen=True)
class HlmPositionSnapshot:
    hedge_setup_id: str | None
    symbol: str
    data_source: str
    bias: str
    snapshot_timestamp: str
    long_position: HlmPositionLeg | None
    short_position: HlmPositionLeg | None
    mark_price: Decimal | None
    original_main_position_qty: Decimal | None
    snapshot_status: str
    hedge_ratio_pct: Decimal | None = None
    gross_unrealised_pnl: Decimal | None = None
    realized_pnl_included: Decimal | None = field(default=None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hedge_setup_id": self.hedge_setup_id,
            "symbol": self.symbol,
            "data_source": self.data_source,
            "bias": self.bias,
            "snapshot_timestamp": self.snapshot_timestamp,
            "long_position": self.long_position.to_dict() if self.long_position else None,
            "short_position": self.short_position.to_dict() if self.short_position else None,
            "mark_price": format(self.mark_price, "f") if self.mark_price is not None else None,
            "original_main_position_qty": (
                format(self.original_main_position_qty, "f")
                if self.original_main_position_qty is not None
                else None
            ),
            "snapshot_status": self.snapshot_status,
            "hedge_ratio_pct": format(self.hedge_ratio_pct, "f") if self.hedge_ratio_pct is not None else None,
            "gross_unrealised_pnl": (
                format(self.gross_unrealised_pnl, "f") if self.gross_unrealised_pnl is not None else None
            ),
            "realized_pnl_included": (
                format(self.realized_pnl_included, "f") if self.realized_pnl_included is not None else None
            ),
        }


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")