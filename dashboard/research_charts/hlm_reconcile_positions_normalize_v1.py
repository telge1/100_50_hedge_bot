"""Canonical parse of HlmLiveRealExecutor.reconcile_positions payloads (dict or CCXT list)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any


def _norm_row(row: dict[str, Any]) -> dict[str, Any]:
    info = row.get("info") if isinstance(row.get("info"), dict) else row
    return info if isinstance(info, dict) else row


def _row_position_idx(row: dict[str, Any]) -> int | None:
    info = _norm_row(row)
    raw = info.get("positionIdx", row.get("positionIdx"))
    try:
        idx = int(raw)
    except (TypeError, ValueError):
        return None
    if idx not in (1, 2):
        return None
    return idx


def _row_symbol(row: dict[str, Any], *, default: str) -> str | None:
    info = _norm_row(row)
    sym = str(info.get("symbol") or row.get("symbol") or default).upper()
    return sym if sym else None


def _parse_size(row: dict[str, Any]) -> tuple[Decimal | None, str | None]:
    info = _norm_row(row)
    raw = info.get("size")
    if raw is None:
        raw = info.get("qty")
    if raw is None:
        raw = row.get("size") or row.get("qty")
    if raw is None:
        return None, "size_missing"
    try:
        qty = Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        return None, "size_not_numeric"
    if not qty.is_finite():
        return None, "size_not_finite"
    if qty < 0:
        return None, "size_negative"
    return qty, None


def _side_ok(*, idx: int, row: dict[str, Any]) -> bool:
    info = _norm_row(row)
    side = str(info.get("side") or row.get("side") or "").strip().lower()
    if not side:
        return True
    if idx == 1:
        return side in ("buy", "long")
    return side in ("sell", "short")


def _validate_rows(
    rows: list[dict[str, Any]],
    *,
    sym: str,
    expected_idx: int,
) -> tuple[list[dict[str, Any]], Decimal, str | None]:
    if len(rows) > 1:
        return [], Decimal("0"), "duplicate_position_idx"
    validated: list[dict[str, Any]] = []
    total = Decimal("0")
    for row in rows:
        if not isinstance(row, dict):
            return [], Decimal("0"), "row_not_object"
        idx = _row_position_idx(row)
        if idx is None:
            return [], Decimal("0"), "position_idx_invalid"
        if idx != expected_idx:
            return [], Decimal("0"), "position_idx_unexpected"
        rsym = _row_symbol(row, default=sym)
        if rsym != sym:
            return [], Decimal("0"), "symbol_mismatch"
        if not _side_ok(idx=idx, row=row):
            return [], Decimal("0"), "side_inconsistent"
        qty, err = _parse_size(row)
        if err:
            return [], Decimal("0"), err
        validated.append(_norm_row(row))
        total += qty
    return validated, total, None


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
        "long_qty": None,
        "short_qty": None,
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
    long_rows_in: list[dict[str, Any]] = []
    short_rows_in: list[dict[str, Any]] = []

    if isinstance(positions, dict):
        if positions.get("ok") is False:
            out["reason"] = "positions_bundle_not_ok"
            return _finish(out)
        for leg_key, dest in (("long", long_rows_in), ("short", short_rows_in)):
            if leg_key not in positions:
                out["reason"] = f"{leg_key}_missing"
                return _finish(out)
            leg_val = positions.get(leg_key)
            if leg_val is None:
                out["reason"] = f"{leg_key}_null"
                return _finish(out)
            if not isinstance(leg_val, list):
                out["reason"] = f"{leg_key}_not_list"
                return _finish(out)
            for row in leg_val:
                if not isinstance(row, dict):
                    out["reason"] = f"{leg_key}_row_invalid"
                    return _finish(out)
                dest.append(row)
    elif isinstance(positions, list):
        matched_rows = 0
        for row in positions:
            if not isinstance(row, dict):
                out["reason"] = "positions_list_row_invalid"
                return _finish(out)
            idx = _row_position_idx(row)
            if idx is None:
                out["reason"] = "position_idx_invalid"
                return _finish(out)
            rsym = _row_symbol(row, default=sym)
            if rsym and rsym != sym:
                continue
            matched_rows += 1
            norm_row = _norm_row(row)
            if idx == 1:
                long_rows_in.append(norm_row)
            elif idx == 2:
                short_rows_in.append(norm_row)
        if positions and matched_rows == 0:
            out["reason"] = "wrong_symbol_rows"
            return _finish(out)
    else:
        out["reason"] = "positions_shape_unknown"
        return _finish(out)

    long_rows, long_qty, long_err = _validate_rows(long_rows_in, sym=sym, expected_idx=1)
    if long_err:
        out["reason"] = long_err
        return _finish(out)
    short_rows, short_qty, short_err = _validate_rows(short_rows_in, sym=sym, expected_idx=2)
    if short_err:
        out["reason"] = short_err
        return _finish(out)

    out["ok"] = True
    out["long_qty"] = long_qty
    out["short_qty"] = short_qty
    out["long_rows"] = long_rows
    out["short_rows"] = short_rows
    return _finish(out)