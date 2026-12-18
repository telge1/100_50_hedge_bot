"""Decimal helpers for position quantities."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def qty_decimal(val: Any) -> Decimal | None:
    if val is None:
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def decimal_from_field(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def avg_from_rows(rows: list[dict[str, Any]]) -> Decimal | None:
    if not rows:
        return None
    total_sz = Decimal("0")
    weighted = Decimal("0")
    for row in rows:
        sz = qty_decimal(row.get("size") or row.get("qty"))
        if sz is None or sz <= 0:
            continue
        ap = qty_decimal(row.get("avgPrice") or row.get("avg_price")) or Decimal("0")
        weighted += sz * ap
        total_sz += sz
    if total_sz <= 0:
        return None
    return weighted / total_sz


def unrealised_from_rows(rows: list[dict[str, Any]]) -> Decimal | None:
    if not rows:
        return None
    total = Decimal("0")
    found = False
    for row in rows:
        up = decimal_from_field(row.get("unrealisedPnl") or row.get("unrealised_pnl"))
        if up is not None:
            total += up
            found = True
    return total if found else None


def mark_from_rows(*row_groups: list[dict[str, Any]]) -> Decimal | None:
    for rows in row_groups:
        for row in rows or []:
            mp = decimal_from_field(row.get("markPrice") or row.get("mark_price"))
            if mp is not None and mp > 0:
                return mp
    return None