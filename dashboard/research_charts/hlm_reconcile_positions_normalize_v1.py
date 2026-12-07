"""Canonical parse of HlmLiveRealExecutor.reconcile_positions payloads (dict or CCXT list)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def _row_position_idx(row: dict[str, Any]) -> int:
    info = row.get("info") if isinstance(row.get("info"), dict) else row
    if not isinstance(info, dict):
        info = row
    try:
        return int(info.get("positionIdx") or row.get("positionIdx") or 0)
    except (TypeError, ValueError):
        return 0


def _row_symbol(row: dict[str, Any]) -> str:
    info = row.get("info") if isinstance(row.get("info"), dict) else row
    if not isinstance(info, dict):
        info = row
    return str(info.get("symbol") or row.get("symbol") or "").upper()


def _row_size(row: dict[str, Any]) -> Decimal:
    info = row.get("info") if isinstance(row.get("info"), dict) else row
    if not isinstance(info, dict):
        info = row
    try:
        return Decimal(str(info.get("size") or info.get("qty") or row.get("size") or row.get("qty") or "0"))
    except Exception:
        return Decimal("0")


def normalize_reconcile_positions_bundle(
    rec: dict[str, Any] | None,
    *,
    symbol: str,
) -> dict[str, Any]:
    """
    Fail-closed: unknown or contradictory shapes return ok=False (never treat as confirmed flat).
    """
    sym = symbol.strip().upper()
    out: dict[str, Any] = {
        "ok": False,
        "symbol": sym,
        "long_qty": Decimal("0"),
        "short_qty": Decimal("0"),
        "long_rows": [],
        "short_rows": [],
        "reason": None,
    }

    def _finish(result: dict[str, Any]) -> dict[str, Any]:
        try:
            from .hlm_execution_trace_v1 import trace_positions_normalize_step

            trace_positions_normalize_step(symbol=sym, raw_bundle=rec, normalized=result)
        except Exception:
            pass
        return result

    if not rec or not isinstance(rec, dict):
        out["reason"] = "reconcile_missing"
        return _finish(out)
    if not rec.get("ok"):
        out["reason"] = str(rec.get("reason") or "reconcile_not_ok")
        return _finish(out)
    if rec.get("positions") is None:
        out["reason"] = str(rec.get("reason") or "positions_missing_after_read_failure")
        return _finish(out)
    positions = rec.get("positions")
    long_rows: list[dict[str, Any]] = []
    short_rows: list[dict[str, Any]] = []

    if isinstance(positions, dict):
        if positions.get("ok") is False:
            out["reason"] = "positions_bundle_not_ok"
            return _finish(out)
        for row in positions.get("long") or []:
            if isinstance(row, dict):
                long_rows.append(row)
        for row in positions.get("short") or []:
            if isinstance(row, dict):
                short_rows.append(row)
    elif isinstance(positions, list):
        for row in positions:
            if not isinstance(row, dict):
                out["reason"] = "positions_list_row_invalid"
                return _finish(out)
            idx = _row_position_idx(row)
            norm_row = row.get("info") if isinstance(row.get("info"), dict) else row
            if not isinstance(norm_row, dict):
                out["reason"] = "positions_list_row_invalid"
                return _finish(out)
            rsym = _row_symbol(row)
            if rsym and rsym != sym:
                continue
            if idx == 1:
                long_rows.append(norm_row)
            elif idx == 2:
                short_rows.append(norm_row)
    elif positions is None:
        out["reason"] = "positions_missing"
        return _finish(out)
    else:
        out["reason"] = "positions_shape_unknown"
        return _finish(out)

    long_qty = Decimal("0")
    short_qty = Decimal("0")
    for row in long_rows:
        rsym = str(row.get("symbol") or sym).upper()
        if rsym != sym:
            continue
        long_qty += _row_size(row)
    for row in short_rows:
        rsym = str(row.get("symbol") or sym).upper()
        if rsym != sym:
            continue
        short_qty += _row_size(row)

    out["ok"] = True
    out["long_qty"] = long_qty
    out["short_qty"] = short_qty
    out["long_rows"] = long_rows
    out["short_rows"] = short_rows
    return _finish(out)