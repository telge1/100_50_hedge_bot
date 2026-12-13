"""Decimal parsing for private WS rows — missing vs present-empty vs numeric."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True, slots=True)
class ParsedDecimal:
    value: Decimal | None
    present: bool

    @property
    def confirmed_zero(self) -> bool:
        return self.present and self.value is not None and self.value == 0


def parse_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not d.is_finite():
        return None
    return d


def parse_decimal_field(raw: dict[str, Any], key: str, *, alt_key: str | None = None) -> ParsedDecimal:
    if key not in raw and (alt_key is None or alt_key not in raw):
        return ParsedDecimal(None, False)
    val = raw.get(key) if key in raw else raw.get(alt_key)
    if val is None or val == "":
        return ParsedDecimal(None, True)
    return ParsedDecimal(parse_decimal(val), True)


def parse_int_field(raw: dict[str, Any], key: str, *, alt_key: str | None = None) -> int | None:
    if key not in raw and (alt_key is None or alt_key not in raw):
        return None
    val = raw.get(key) if key in raw else raw.get(alt_key)
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def parse_bool_field(raw: dict[str, Any], key: str, *, alt_key: str | None = None) -> bool | None:
    if key not in raw and (alt_key is None or alt_key not in raw):
        return None
    val = raw.get(key) if key in raw else raw.get(alt_key)
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if str(val).lower() in ("true", "1"):
        return True
    if str(val).lower() in ("false", "0"):
        return False
    return None