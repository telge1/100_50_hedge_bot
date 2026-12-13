"""Position.linear private WebSocket row normalization."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ._decimal_parse import ParsedDecimal, parse_bool_field, parse_decimal, parse_decimal_field, parse_int_field

PHYSICAL_LONG_IDX = 1
PHYSICAL_SHORT_IDX = 2


@dataclass(frozen=True, slots=True)
class NormalizedPositionRow:
    category: str
    symbol: str
    side: str
    size: Decimal
    size_present: bool
    position_idx: int
    leg: str
    entry_price: ParsedDecimal
    mark_price: ParsedDecimal
    break_even_price: ParsedDecimal
    position_value: ParsedDecimal
    leverage: ParsedDecimal
    position_im: ParsedDecimal
    position_mm: ParsedDecimal
    liq_price: ParsedDecimal
    take_profit: ParsedDecimal
    stop_loss: ParsedDecimal
    trailing_stop: ParsedDecimal
    unrealised_pnl: ParsedDecimal
    cur_realised_pnl: ParsedDecimal
    cum_realised_pnl: ParsedDecimal
    position_status: str
    is_reduce_only: bool | None
    created_time_ms: int
    updated_time_ms: int
    open_time_ms: int | None
    seq: int | None


@dataclass(frozen=True, slots=True)
class PositionRowResult:
    ok: bool
    reason: str | None = None
    row: NormalizedPositionRow | None = None


def normalize_position_row(raw: Any) -> PositionRowResult:
    if not isinstance(raw, dict):
        return PositionRowResult(False, "row_not_object")
    idx = parse_int_field(raw, "positionIdx", alt_key="position_idx")
    if idx not in (PHYSICAL_LONG_IDX, PHYSICAL_SHORT_IDX):
        return PositionRowResult(False, "position_idx_unexpected")
    sym = str(raw.get("symbol") or "").upper()
    if not sym:
        return PositionRowResult(False, "symbol_missing")
    if "size" not in raw:
        return PositionRowResult(False, "size_missing")
    size_raw = raw.get("size")
    if size_raw is None:
        return PositionRowResult(False, "size_missing")
    size = parse_decimal(size_raw)
    if size is None:
        return PositionRowResult(False, "size_not_numeric")
    if size < 0:
        return PositionRowResult(False, "size_negative")
    leg = "long" if idx == PHYSICAL_LONG_IDX else "short"
    seq_val = parse_int_field(raw, "seq")
    row = NormalizedPositionRow(
        category=str(raw.get("category") or "linear"),
        symbol=sym,
        side=str(raw.get("side") or ""),
        size=size,
        size_present=True,
        position_idx=idx,
        leg=leg,
        entry_price=parse_decimal_field(raw, "entryPrice", alt_key="entry_price"),
        mark_price=parse_decimal_field(raw, "markPrice", alt_key="mark_price"),
        break_even_price=parse_decimal_field(raw, "breakEvenPrice", alt_key="break_even_price"),
        position_value=parse_decimal_field(raw, "positionValue", alt_key="position_value"),
        leverage=parse_decimal_field(raw, "leverage"),
        position_im=parse_decimal_field(raw, "positionIM", alt_key="position_im"),
        position_mm=parse_decimal_field(raw, "positionMM", alt_key="position_mm"),
        liq_price=parse_decimal_field(raw, "liqPrice", alt_key="liq_price"),
        take_profit=parse_decimal_field(raw, "takeProfit", alt_key="take_profit"),
        stop_loss=parse_decimal_field(raw, "stopLoss", alt_key="stop_loss"),
        trailing_stop=parse_decimal_field(raw, "trailingStop", alt_key="trailing_stop"),
        unrealised_pnl=parse_decimal_field(raw, "unrealisedPnl", alt_key="unrealised_pnl"),
        cur_realised_pnl=parse_decimal_field(raw, "curRealisedPnl", alt_key="cur_realised_pnl"),
        cum_realised_pnl=parse_decimal_field(raw, "cumRealisedPnl", alt_key="cum_realised_pnl"),
        position_status=str(raw.get("positionStatus") or raw.get("position_status") or ""),
        is_reduce_only=parse_bool_field(raw, "isReduceOnly", alt_key="is_reduce_only"),
        created_time_ms=parse_int_field(raw, "createdTime", alt_key="created_time") or 0,
        updated_time_ms=parse_int_field(raw, "updatedTime", alt_key="updated_time") or 0,
        open_time_ms=parse_int_field(raw, "openTime", alt_key="open_time"),
        seq=seq_val,
    )
    return PositionRowResult(True, row=row)