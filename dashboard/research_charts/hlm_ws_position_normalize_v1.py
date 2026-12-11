"""Normalize Bybit private position.linear rows (physical idx 1/2, direction-neutral)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

PHYSICAL_LONG_IDX = 1
PHYSICAL_SHORT_IDX = 2


def _dec(val: Any) -> Decimal | None:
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
    return _dec(row.get("entryPrice") or row.get("avgPrice") or row.get("avg_price"))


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
    else:
        size = _dec(size_raw)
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
            format(mp, "f") if (mp := _dec(raw.get("markPrice") or raw.get("mark_price"))) is not None else None
        ),
        "unrealised_pnl": (
            format(up, "f")
            if (up := _dec(raw.get("unrealisedPnl") or raw.get("unrealised_pnl"))) is not None
            else None
        ),
        "take_profit": (
            format(tp, "f") if (tp := _dec(raw.get("takeProfit") or raw.get("take_profit"))) is not None else None
        ),
        "stop_loss": (
            format(sl, "f") if (sl := _dec(raw.get("stopLoss") or raw.get("stop_loss"))) is not None else None
        ),
        "position_status": str(raw.get("positionStatus") or raw.get("position_status") or ""),
        "updated_time_ms": updated_ms,
        "creation_time_ms": creation_ms,
        "seq": seq,
    }
    return {"ok": True, "leg": leg, "position_idx": idx, "row": row}