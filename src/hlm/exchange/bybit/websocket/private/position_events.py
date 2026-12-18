"""Position.linear private WebSocket row normalization."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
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


def _legacy_dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not d.is_finite():
        return None
    return d


def canonical_avg_entry_from_row(row: dict[str, Any]) -> Decimal | None:
    """WS entryPrice and REST avgPrice → one canonical average entry."""
    return _legacy_dec(row.get("entryPrice") or row.get("avgPrice") or row.get("avg_price"))


def normalize_ws_position_row(raw: dict[str, Any]) -> dict[str, Any]:
    """Return {ok, leg, row} or {ok: False, reason}. Does not interpret strategy roles."""
    if not isinstance(raw, dict):
        return {"ok": False, "reason": "row_not_object"}
    try:
        idx = int(raw.get("positionIdx") or 0)
    except (TypeError, ValueError):
        return {"ok": False, "reason": "position_idx_invalid"}
    if idx not in (PHYSICAL_LONG_IDX, PHYSICAL_SHORT_IDX):
        return {"ok": False, "reason": "position_idx_unexpected"}
    sym = str(raw.get("symbol") or "").upper()
    if not sym:
        return {"ok": False, "reason": "symbol_missing"}
    size_raw = raw.get("size")
    if size_raw is None:
        return {"ok": False, "reason": "size_missing"}
    size = _legacy_dec(size_raw)
    if size is None:
        return {"ok": False, "reason": "size_not_numeric"}
    if size < 0:
        return {"ok": False, "reason": "size_negative"}
    size_explicit = True
    leg = "long" if idx == PHYSICAL_LONG_IDX else "short"
    try:
        updated_ms = int(raw.get("updatedTime") or raw.get("updated_time") or 0)
    except (TypeError, ValueError):
        updated_ms = 0
    try:
        seq = int(raw.get("seq")) if raw.get("seq") is not None else None
    except (TypeError, ValueError):
        seq = None
    try:
        creation_ms = int(raw.get("creationTime") or raw.get("creation_time") or 0)
    except (TypeError, ValueError):
        creation_ms = 0
    row = {
        "category": str(raw.get("category") or "linear"),
        "symbol": sym,
        "positionIdx": idx,
        "side": str(raw.get("side") or ""),
        "size": format(size, "f") if size is not None else None,
        "size_explicit": size_explicit,
        "avg_entry_price": (
            format(avg, "f") if (avg := canonical_avg_entry_from_row(raw)) is not None else None
        ),
        "mark_price": (
            format(mp, "f") if (mp := _legacy_dec(raw.get("markPrice") or raw.get("mark_price"))) is not None else None
        ),
        "unrealised_pnl": (
            format(up, "f")
            if (up := _legacy_dec(raw.get("unrealisedPnl") or raw.get("unrealised_pnl"))) is not None
            else None
        ),
        "take_profit": (
            format(tp, "f") if (tp := _legacy_dec(raw.get("takeProfit") or raw.get("take_profit"))) is not None else None
        ),
        "stop_loss": (
            format(sl, "f") if (sl := _legacy_dec(raw.get("stopLoss") or raw.get("stop_loss"))) is not None else None
        ),
        "position_status": str(raw.get("positionStatus") or raw.get("position_status") or ""),
        "updated_time_ms": updated_ms,
        "creation_time_ms": creation_ms,
        "seq": seq,
    }
    return {"ok": True, "leg": leg, "position_idx": idx, "row": row}